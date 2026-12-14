from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import FastAPI, Depends, HTTPException, Header, Query, Request
from app.trace import trace, request_id
from fastapi.middleware.cors import CORSMiddleware
from typing import Literal
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, delete, text
from sqlalchemy.orm import Session
from app.config import BUILD_VERSION, COMMIT_SHA, ENVIRONMENT, HISTORY_LIMIT
from app.database import SessionLocal, Calculation, engine, init_db
from app.engine import evaluate, scientific, interpret
from fastmcp.exceptions import ToolError
from app.mcp_server import mcp
from fastmcp import Client
from app.agent import AgentLimitError, AgentLimits, AgentProviderError, build_provider, run_agent
from app.config import AGENT_MAX_PROMPT_CHARS, AGENT_MAX_STEPS, AGENT_MAX_TOKENS, AGENT_MAX_TOOL_CALLS
from app.config import AGENT_RATE_GLOBAL_PER_DAY, AGENT_RATE_PER_DAY, AGENT_RATE_PER_MINUTE
from app.config import AGENT_MAX_HISTORY_CHARS, AGENT_MAX_HISTORY_MESSAGES
from app.ratelimit import AgentRateLimiter, RateLimited

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app=FastAPI(title='Intelligent Calculator API',version='1.0.0',lifespan=lifespan)
# Browser UI normally accesses the same-origin Next.js BFF. Local direct access is explicit.
app.add_middleware(CORSMiddleware,allow_origins=['http://localhost:3000'],allow_methods=['GET','POST','DELETE'],allow_headers=['Content-Type','X-Session-ID'])

@app.middleware("http")
async def trace_request(request: Request, call_next):
    incoming = request.headers.get("X-Request-ID", "")
    token = request_id.set(incoming if incoming and len(incoming) <= 64 and incoming.isascii() and incoming.replace("-", "").isalnum() else str(uuid4()))
    try:
        trace("FASTAPI", "Request received", method=request.method, path=request.url.path)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id.get()
        trace("FASTAPI", "Response returned", status=response.status_code)
        return response
    finally:
        request_id.reset(token)

def db_session():
    db=SessionLocal()
    try: yield db
    finally: db.close()

def current_session(x_session_id: str = Header(default='demo',min_length=1,max_length=80)):
    return x_session_id

class BasicRequest(BaseModel):
    expression: str=Field(min_length=1,max_length=256)
class ScientificRequest(BaseModel):
    operation: str
    value: float
    second: float|None=None
    angle_mode: str='degrees'
class AIRequest(BaseModel):
    prompt: str=Field(min_length=1,max_length=500)
class ChatMessage(BaseModel):
    role: Literal['user','assistant']
    content: str=Field(min_length=1,max_length=2000)

class AgentRequest(BaseModel):
    prompt: str=Field(min_length=1,max_length=AGENT_MAX_PROMPT_CHARS)
    # Earlier turns of the conversation, kept by the browser (the server stores no chats).
    history: list[ChatMessage]=Field(default_factory=list,max_length=AGENT_MAX_HISTORY_MESSAGES)

    @field_validator('history')
    @classmethod
    def check_history(cls, history):
        # Turns must alternate user/assistant, starting with the user and ending with the
        # assistant, so the new prompt is the user's next turn. This is also what Claude expects.
        for i, message in enumerate(history):
            if message.role != ('user' if i % 2 == 0 else 'assistant'):
                raise ValueError('history must alternate user and assistant messages, starting with user')
        if history and history[-1].role != 'assistant':
            raise ValueError('history must end with an assistant message')
        if sum(len(m.content) for m in history) > AGENT_MAX_HISTORY_CHARS:
            raise ValueError('conversation is too long; start a new chat')
        return history

def save(db,session,mode,expression,result,original_input=None,explanation=None):
    trace('DATABASE', 'Saving calculation', mode=mode, expression=expression, result=result, original_input=original_input, explanation=explanation)
    item=Calculation(session_id=session,mode=mode,expression=expression,result=f'{result:.14g}',original_input=original_input,explanation=explanation)
    db.add(item);db.commit();db.refresh(item)
    trace('DATABASE', 'Calculation committed', id=item.id, mode=mode, expression=item.expression, stored_result=item.result)
    response = {"id":item.id,"mode":mode,"expression":expression,"result":result,"explanation":explanation,"created_at":item.created_at.isoformat()}
    trace('FASTAPI', 'Response payload', payload=response)
    return response

def bad(exc):
    trace('FASTAPI', 'Calculation rejected', error_type=type(exc).__name__, message=str(exc))
    raise HTTPException(status_code=422,detail={"code":"CALCULATION_ERROR","message":str(exc)}) from exc

@app.post('/api/v1/calculate')
def calculate(payload:BasicRequest,db:Session=Depends(db_session),session:str=Depends(current_session)):
    trace('FASTAPI', 'Basic calculation received', payload=payload.model_dump())
    try: result=evaluate(payload.expression)
    except ValueError as exc: bad(exc)
    return save(db,session,'basic',payload.expression,result)

@app.post('/api/v1/scientific')
def calculate_scientific(payload:ScientificRequest,db:Session=Depends(db_session),session:str=Depends(current_session)):
    trace('FASTAPI', 'Scientific calculation received', payload=payload.model_dump())
    try: result=scientific(payload.operation,payload.value,payload.second,payload.angle_mode)
    except (ValueError, OverflowError) as exc: bad(exc)
    return save(db,session,'scientific',f'{payload.operation}({payload.value}{", "+str(payload.second) if payload.second is not None else ""})',result)

@app.post('/api/v1/ai/calculate')
async def ai_calculate(payload:AIRequest,db:Session=Depends(db_session),session:str=Depends(current_session)):
    trace('FASTAPI', 'AI calculation received; calling MCP', payload=payload.model_dump())
    # Real in-memory MCP client tool call; deterministic interpretation means CI needs no LLM key.
    try:
        async with Client(mcp) as client:
            trace('MCP CLIENT', 'Calling tool', tool='interpret_math_request', arguments={'prompt': payload.prompt})
            tool_result = await client.call_tool('interpret_math_request', {'prompt': payload.prompt})
        if tool_result.is_error:
            raise ValueError('Agent tool rejected the calculation')
        data = tool_result.data
        trace('FASTAPI', 'MCP response received', payload=data)
        expression, result, explanation = data['expression'], data['result'], data['explanation']
    except (ToolError, ValueError, KeyError, TypeError) as exc:
        bad(exc)
    return save(db,session,'ai',expression,result,payload.prompt,explanation)

agent_rate_limiter = AgentRateLimiter(AGENT_RATE_PER_MINUTE, AGENT_RATE_PER_DAY, AGENT_RATE_GLOBAL_PER_DAY)

def agent_provider():
    """The configured model provider, or None. None is fine: the assistant falls back to rules."""
    return build_provider()

def _describe_step(step):
    args = step.get("arguments") or {}
    if "expression" in args:
        return str(args["expression"])
    if "operation" in args:
        extra = f", {args['second']}" if args.get("second") is not None else ""
        return f"{args['operation']}({args.get('value')}{extra})"
    return step.get("tool", "calculation")

def _final_calculation(steps):
    """The last successful tool call: its expression and numeric result, for History."""
    for step in reversed(steps):
        output = step.get("output") or {}
        if not step.get("error") and isinstance(output.get("result"), (int, float)):
            return _describe_step(step), float(output["result"])
    return None, None

def _rules_answer(prompt, reason):
    """Free, offline fallback: the deterministic rules engine handles common phrasings."""
    expression, result, explanation = interpret(prompt)
    trace('FASTAPI', 'Assistant answered by rules', reason=reason)
    steps = [{"tool": "rules", "arguments": {"expression": expression}, "output": {"result": result}, "error": False}]
    return {"answer": explanation, "steps": steps, "provider": "rules", "model": "built-in", "tokens_used": 0, "fallback_reason": reason}

@app.post('/api/v1/agent')
async def agent_calculate(payload:AgentRequest,provider=Depends(agent_provider),session:str=Depends(current_session),db:Session=Depends(db_session)):
    """The AI Assistant. A language model plans the steps and MCP calculator tools do the math.
    If the model is unavailable (not configured, rate limited or down), the free rules engine answers
    instead, so common questions like "15% of 200" keep working. Answers are saved to History."""
    trace('FASTAPI', 'Assistant request received', prompt_chars=len(payload.prompt), history_messages=len(payload.history))
    fallback_reason = None
    if provider is None:
        fallback_reason = "not_configured"
    else:
        # Checked before the model is called, so a refused request costs nothing.
        try:
            agent_rate_limiter.check_and_record(session)
        except RateLimited as exc:
            trace('FASTAPI', 'Agent rate limited', rule=exc.rule.name)
            minutes = (exc.retry_after + 59) // 60
            wait = f"{exc.retry_after} seconds" if exc.retry_after < 120 else f"{minutes} minutes"
            fallback_reason = "rate_limited"
            limited = HTTPException(status_code=429,headers={"Retry-After":str(exc.retry_after)},
                                    detail={"code":"AGENT_RATE_LIMITED","message":f"You've reached the AI assistant's {exc.rule.name}. Try again in {wait}, or ask a simple question like '15% of 200'."})

    if fallback_reason is None:
        limits = AgentLimits(max_steps=AGENT_MAX_STEPS, max_tool_calls=AGENT_MAX_TOOL_CALLS, max_tokens=AGENT_MAX_TOKENS)
        try:
            history = [m.model_dump() for m in payload.history]
            result = await run_agent(payload.prompt, provider, limits, history)
            response = {"answer":result.answer,"steps":result.steps,"provider":provider.name,"model":provider.model,"tokens_used":result.tokens_used}
        except AgentLimitError as exc:
            raise HTTPException(status_code=422,detail={"code":"AGENT_LIMIT","message":str(exc)}) from exc
        except AgentProviderError as exc:
            fallback_reason = "provider_error"
            unavailable = exc

    if fallback_reason is not None:
        try:
            response = _rules_answer(payload.prompt, fallback_reason)
        except ValueError as exc:
            if fallback_reason == "rate_limited":
                raise limited from exc
            if fallback_reason == "provider_error":
                raise HTTPException(status_code=502,detail={"code":"AGENT_PROVIDER_ERROR","message":str(unavailable)}) from exc
            raise HTTPException(status_code=503,detail={"code":"AGENT_NOT_CONFIGURED","message":"The AI model isn't available on this server, and the basic assistant only understands questions like '15% of 200' or 'divide 850 among 5'."}) from exc

    expression, value = _final_calculation(response["steps"])
    response["result"] = value
    response["id"] = None
    if value is not None:
        saved = save(db, session, 'ai', expression, value, payload.prompt, response["answer"])
        response["id"] = saved["id"]
    return response

@app.get('/api/v1/history')
def history(limit:int=Query(30,ge=1,le=100),mode:str|None=None,db:Session=Depends(db_session),session:str=Depends(current_session)):
    stmt=select(Calculation).where(Calculation.session_id==session)
    if mode: stmt=stmt.where(Calculation.mode==mode)
    items=db.execute(stmt.order_by(Calculation.created_at.desc(),Calculation.id.desc()).limit(limit)).scalars().all()
    return [{"id":x.id,"mode":x.mode,"expression":x.expression,"original_input":x.original_input,"result":float(x.result),"explanation":x.explanation,"created_at":x.created_at.isoformat()} for x in items]

@app.delete('/api/v1/history')
def clear_history(db:Session=Depends(db_session),session:str=Depends(current_session)):
    count=db.execute(delete(Calculation).where(Calculation.session_id==session)).rowcount
    db.commit();return {"deleted":count}

@app.delete('/api/v1/history/{item_id}')
def delete_history(item_id:str,db:Session=Depends(db_session),session:str=Depends(current_session)):
    count=db.execute(delete(Calculation).where(Calculation.id==item_id,Calculation.session_id==session)).rowcount
    db.commit()
    if not count: raise HTTPException(404,'History item not found')
    return {"deleted":1}

@app.get('/health/live')
def live(): return {"status":"ok"}

@app.get('/health/ready')
def ready():
    try:
        with engine.connect() as conn: conn.execute(text('SELECT 1'))
        return {"status":"ready"}
    except Exception as exc:
        raise HTTPException(status_code=503,detail='Database unavailable') from exc

@app.get('/api/v1/version')
def version():
    return {"version":BUILD_VERSION,"commit":COMMIT_SHA,"environment":ENVIRONMENT,"timestamp":datetime.now(timezone.utc).isoformat()}
