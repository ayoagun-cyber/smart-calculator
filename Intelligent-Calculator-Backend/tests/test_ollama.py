"""The Ollama provider, tested against a fake Ollama server (no model or network needed)."""
import json
import os
os.environ['DATABASE_URL'] = 'sqlite:///./test_calculator.db'

import httpx
import pytest

from app.agent import AgentProviderError, OllamaProvider, build_provider, run_agent


def fake_ollama(replies, seen):
    """A stand-in for Ollama's /api/chat that returns scripted replies and records requests."""
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == '/api/chat'
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=replies.pop(0))
    return httpx.MockTransport(handler)


def tool_call(name, **arguments):
    return {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": arguments}}]},
            "prompt_eval_count": 50, "eval_count": 10}


def answer(text):
    return {"message": {"role": "assistant", "content": text}, "prompt_eval_count": 60, "eval_count": 20}


@pytest.fixture
def anyio_backend():
    return 'asyncio'


@pytest.mark.anyio
async def test_ollama_plans_and_tools_calculate():
    seen = []
    replies = [tool_call("calculate_expression", expression="850 * 1.18"),
               tool_call("calculate_expression", expression="1003 / 5"),
               answer("Each person pays $200.60.")]
    provider = OllamaProvider("http://ollama.test", "qwen2.5:3b", transport=fake_ollama(replies, seen))
    result = await run_agent("Split $850 between 5 with an 18% tip", provider)
    assert [s['output']['result'] for s in result.steps] == [1003, 200.6]
    assert result.answer == "Each person pays $200.60."
    assert result.tokens_used == 60 + 60 + 80
    first = seen[0]
    assert first['model'] == 'qwen2.5:3b' and first['stream'] is False
    assert first['messages'][0]['role'] == 'system'
    assert sorted(t['function']['name'] for t in first['tools']) == ['calculate_expression', 'scientific_calculation']
    # The tool's result was sent back to the model.
    assert seen[1]['messages'][-1] == {"role": "tool", "tool_name": "calculate_expression", "content": json.dumps({"expression": "850 * 1.18", "result": 1003.0})}


@pytest.mark.anyio
async def test_ollama_receives_chat_history():
    seen = []
    history = [{'role': 'user', 'content': 'first question'}, {'role': 'assistant', 'content': 'first answer'}]
    provider = OllamaProvider("http://ollama.test", "qwen2.5:3b", transport=fake_ollama([answer("ok")], seen))
    await run_agent("follow-up", provider, history=history)
    assert [m['role'] for m in seen[0]['messages']] == ['system', 'user', 'assistant', 'user']


@pytest.mark.anyio
async def test_ollama_string_arguments_are_parsed():
    seen = []
    replies = [{"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "calculate_expression", "arguments": "{\"expression\": \"2+3\"}"}}]}},
               answer("5")]
    provider = OllamaProvider("http://ollama.test", "m", transport=fake_ollama(replies, seen))
    result = await run_agent("2+3", provider)
    assert result.steps[0]['output']['result'] == 5


@pytest.mark.anyio
async def test_ollama_not_running_is_a_provider_error():
    def down(request):
        raise httpx.ConnectError("connection refused")
    provider = OllamaProvider("http://ollama.test", "m", transport=httpx.MockTransport(down))
    with pytest.raises(AgentProviderError):
        await run_agent("2+3", provider)


def test_ollama_is_chosen_by_setting(monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.delenv('LLM_MODEL', raising=False)
    provider = build_provider()
    assert provider.name == 'ollama' and provider.model == 'qwen2.5:3b'
