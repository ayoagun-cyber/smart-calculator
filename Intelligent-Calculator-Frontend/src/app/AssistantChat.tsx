'use client';
import { useEffect, useRef, useState } from 'react';
import { ArrowRight, Mic, MicOff, Sparkles, Wrench, RotateCcw } from 'lucide-react';
import { AgentResponse, request, prettify } from '@/lib/api';

// ---------------------------------------------------------------- browser speech (no server, no cost)
// The Web Speech API isn't in TypeScript's standard DOM types yet, so describe the parts we use.
type SpeechResultEvent = { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> };
type Recognizer = {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((e: SpeechResultEvent) => void) | null;
  onend: (() => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  start: () => void; stop: () => void; abort: () => void;
};
type RecognizerCtor = new () => Recognizer;
function getRecognizer(): RecognizerCtor | null {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as { SpeechRecognition?: RecognizerCtor; webkitSpeechRecognition?: RecognizerCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}
// Errors that mean voice can't work right now, so voice mode turns itself off.
const FATAL_VOICE_ERRORS: Record<string, string> = {
  'not-allowed': 'Microphone access was blocked. Allow it in your browser to use voice.',
  'service-not-allowed': 'Your browser does not allow speech recognition here.',
  'audio-capture': 'No microphone was found.',
  'network': 'Voice recognition needs an internet connection.',
};

// ---------------------------------------------------------------- chat
export type ChatSeed = { question: string; answer: string; result: number | null };
type Turn = { role: 'user' | 'assistant'; content: string; response?: AgentResponse };
type VoiceState = 'off' | 'listening' | 'thinking' | 'speaking';
// How long you must stay quiet before a spoken question is sent.
const PAUSE_OPTIONS = [{ ms: 2000, label: '2 s' }, { ms: 3000, label: '3 s' }, { ms: 5000, label: '5 s' }];

// Mirrors the server's limits so the browser never sends a conversation it would reject.
const MAX_HISTORY_MESSAGES = 20;
const MAX_HISTORY_CHARS = 7500;
const MAX_MESSAGE_CHARS = 2000;

function historyFor(turns: Turn[]) {
  // Only completed user→assistant pairs, newest last, trimmed to the limits.
  let pairs: { role: 'user' | 'assistant'; content: string }[] = [];
  for (let i = 0; i + 1 < turns.length; i += 2) {
    if (turns[i].role === 'user' && turns[i + 1].role === 'assistant') {
      pairs.push({ role: 'user', content: turns[i].content.slice(0, MAX_MESSAGE_CHARS) });
      pairs.push({ role: 'assistant', content: turns[i + 1].content.slice(0, MAX_MESSAGE_CHARS) });
    }
  }
  while (pairs.length > MAX_HISTORY_MESSAGES || pairs.reduce((n, m) => n + m.content.length, 0) > MAX_HISTORY_CHARS) {
    pairs = pairs.slice(2); // drop the oldest question and answer
  }
  return pairs;
}

export default function AssistantChat({ onAnswered, onError, seed }: {
  onAnswered: () => void; onError: (message: string) => void; seed: ChatSeed | null;
}) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [voice, setVoice] = useState<VoiceState>('off');
  const [voiceSupported, setVoiceSupported] = useState(false);
  const [pauseMs, setPauseMs] = useState(3000);
  const pauseRef = useRef(3000);

  // Refs hold the latest values for the voice loop, whose callbacks outlive a single render.
  const turnsRef = useRef<Turn[]>([]);
  const busyRef = useRef(false);
  const voiceOn = useRef(false);
  const recognizer = useRef<Recognizer | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  const updateTurns = (next: (t: Turn[]) => Turn[]) => setTurns(t => { const n = next(t); turnsRef.current = n; return n; });

  useEffect(() => { setVoiceSupported(getRecognizer() !== null && typeof window !== 'undefined' && 'speechSynthesis' in window); }, []);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }, [turns, busy]);
  useEffect(() => {
    // Opening an AI item from History starts a new chat from that question and answer.
    if (seed) updateTurns(() => [
      { role: 'user', content: seed.question },
      { role: 'assistant', content: seed.answer, response: { answer: seed.answer, steps: [], provider: '', model: '', tokens_used: 0, result: seed.result, id: null } },
    ]);
  }, [seed]);
  useEffect(() => () => stopVoice(), []); // leaving the tab turns voice off

  // Sends a question and returns the answer text (or null on error).
  const send = async (text: string): Promise<string | null> => {
    const question = text.trim();
    if (!question || busyRef.current) return null;
    const history = historyFor(turnsRef.current);
    updateTurns(t => [...t, { role: 'user', content: question }]);
    setInput('');
    setBusy(true); busyRef.current = true;
    onError('');
    try {
      const response = await request<AgentResponse>('api/v1/agent', { method: 'POST', body: JSON.stringify({ prompt: question, history }) });
      updateTurns(t => [...t, { role: 'assistant', content: response.answer, response }]);
      onAnswered();
      return response.answer;
    } catch (e) {
      // Take the unanswered question back out, and put it back in the box to retry.
      updateTurns(t => t.slice(0, -1));
      setInput(question);
      onError(e instanceof Error ? e.message : 'Unexpected error');
      return null;
    } finally {
      setBusy(false); busyRef.current = false;
    }
  };

  // ---------------------------------------------------------------- hands-free voice loop
  // listen → (you finish speaking) → send → read the answer aloud → listen again …
  // The mic is never on while the answer is being spoken, so it can't hear itself.
  const speakThen = (text: string, after: () => void) => {
    const u = new SpeechSynthesisUtterance(text);
    u.onend = after;
    u.onerror = after;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(u);
  };

  const listen = () => {
    if (!voiceOn.current) return;
    const Ctor = getRecognizer();
    if (!Ctor) return;
    const r = new Ctor();
    r.lang = 'en-US';
    r.interimResults = true;
    // Continuous: the browser keeps listening through short pauses instead of deciding on its
    // own that you've finished. Our own silence timer decides when the question is complete.
    r.continuous = true;
    let finalText = '';
    let interimText = '';
    let fatal = false;
    let silence: ReturnType<typeof setTimeout> | null = null;
    r.onresult = (e) => {
      let interim = '';
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const piece = e.results[i][0].transcript;
        if (e.results[i].isFinal) finalText += piece; else interim += piece;
      }
      interimText = interim;
      setInput((finalText + interim).trim());
      // Every new word restarts the countdown; send only after a full pause.
      if (silence) clearTimeout(silence);
      silence = setTimeout(() => r.stop(), pauseRef.current);
    };
    r.onerror = (e) => {
      if (FATAL_VOICE_ERRORS[e.error]) { fatal = true; onError(FATAL_VOICE_ERRORS[e.error]); }
      // 'no-speech' (silence) and 'aborted' are normal: the loop just listens again.
    };
    r.onend = async () => {
      if (silence) clearTimeout(silence);
      recognizer.current = null;
      if (fatal) { stopVoice(); return; }
      if (!voiceOn.current) return;
      const question = (finalText + ' ' + interimText).trim();
      if (!question) { setTimeout(listen, 250); return; } // silence: keep listening
      setVoice('thinking');
      const answer = await send(question);
      if (!voiceOn.current) return;
      if (answer) { setVoice('speaking'); speakThen(answer, () => { if (voiceOn.current) { setVoice('listening'); listen(); } }); }
      else { setVoice('listening'); listen(); }
    };
    recognizer.current = r;
    setVoice('listening');
    try { r.start(); } catch { setTimeout(listen, 500); }
  };

  function stopVoice() {
    voiceOn.current = false;
    recognizer.current?.abort();
    recognizer.current = null;
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) window.speechSynthesis.cancel();
    setVoice('off');
  }

  const toggleVoice = () => {
    if (voiceOn.current) { stopVoice(); return; }
    voiceOn.current = true;
    onError('');
    listen();
  };

  const newChat = () => { stopVoice(); updateTurns(() => []); setInput(''); onError(''); };

  const voiceLabel = { off: '', listening: 'Listening… speak your question, then pause to send', thinking: 'Working on it…', speaking: 'Answering… (I\'ll listen again when I\'m done)' }[voice];

  return <div className="panel ai-panel chat-panel">
    <div className="chat-head">
      <div className="ai-symbol"><Sparkles size={29}/></div>
      <div><h2>Math in your own words.</h2><p>Ask, then follow up: “Dinner was $850 for 5 people, add an 18% tip and split it”, then “what if 6 came?”{voiceSupported ? ' Or turn on voice mode and just talk.' : ''}</p></div>
    </div>

    {turns.length > 0 && <div className="chat-log" aria-live="polite">
      {turns.map((t, i) => t.role === 'user'
        ? <div key={i} className="bubble user">{t.content}</div>
        : <div key={i} className="bubble assistant">
            {t.response && t.response.result !== null && <strong className="bubble-result">{prettify(t.response.result)}</strong>}
            <p>{t.content}</p>
            {t.response && t.response.steps.length > 0 && <ol className="agent-steps">{t.response.steps.map((s, j) =>
              <li key={j} className={s.error ? 'step-error' : ''}><Wrench size={14}/><code>{s.tool}({Object.values(s.arguments).map(v => String(v)).join(', ')})</code>
                <span>→ {s.error ? String(s.output.error ?? 'error') : typeof s.output.result === 'number' ? prettify(s.output.result) : JSON.stringify(s.output)}</span></li>)}</ol>}
            {t.response && t.response.provider && t.response.provider !== 'rules' && <p className="bubble-meta">
              {t.response.provider === 'ollama' ? 'Local model' : 'Claude'} · {t.response.model} · {t.response.steps.length} tool call{t.response.steps.length === 1 ? '' : 's'} · {t.response.tokens_used} tokens</p>}
            {t.response?.provider === 'rules' && <p className="note">Answered by the basic assistant{t.response.fallback_reason === 'rate_limited' ? ' because you reached the AI limit for now' : t.response.fallback_reason ? ' because the AI is unavailable right now' : ''}. It doesn’t remember the conversation.</p>}
          </div>)}
      {busy && voice === 'off' && <div className="bubble assistant thinking">Working…</div>}
      <div ref={endRef}/>
    </div>}

    {voice !== 'off' && <div className={'voice-banner ' + voice} role="status"><span className="voice-dot"/>{voiceLabel}</div>}

    <form className="chat-input" onSubmit={e => { e.preventDefault(); void send(input); }}>
      <textarea aria-label="Message the AI assistant" value={input} maxLength={500} rows={2}
        placeholder={voice !== 'off' ? 'Voice mode is on: just speak' : turns.length ? 'Ask a follow-up…' : 'Ask a math question…'}
        onChange={e => setInput(e.target.value)}
        onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send(input); } }}/>
      <div className="chat-actions">
        {voiceSupported && <button type="button" className={'icon-button' + (voice !== 'off' ? ' live' : '')} onClick={toggleVoice}
          aria-pressed={voice !== 'off'} aria-label={voice !== 'off' ? 'Turn voice mode off' : 'Turn voice mode on'}
          title={voice !== 'off' ? 'Turn voice mode off' : 'Turn voice mode on (hands-free)'}>
          {voice !== 'off' ? <MicOff size={18}/> : <Mic size={18}/>}</button>}
        {voiceSupported && <label className="pause-select" title="How long to wait after you stop talking before sending">
          Pause<select value={pauseMs} onChange={e => { const v = Number(e.target.value); setPauseMs(v); pauseRef.current = v; }}>
            {PAUSE_OPTIONS.map(o => <option key={o.ms} value={o.ms}>{o.label}</option>)}</select></label>}
        {turns.length > 0 && <button type="button" className="secondary" onClick={newChat}><RotateCcw size={16}/> New chat</button>}
        <button type="submit" className="primary" disabled={busy || !input.trim()}>{busy ? 'Working…' : 'Send'} <ArrowRight size={18}/></button>
      </div>
    </form>
    <p className="note">The assistant can only use the calculator tools. It cannot browse, run code or reach other systems. Voice uses your browser’s built-in speech features; answers are read aloud only in voice mode.</p>
  </div>;
}
