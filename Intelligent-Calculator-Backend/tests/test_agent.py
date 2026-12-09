"""Agent tests use a scripted fake model, so CI needs no API key and costs nothing."""
import os
os.environ['DATABASE_URL'] = 'sqlite:///./test_calculator.db'

import pytest
from fastapi.testclient import TestClient

from app.agent import AgentLimits, ModelTurn, ToolCall, run_agent
from app.main import app, agent_provider


class FakeConversation:
    def __init__(self, script, log):
        self.script = list(script)
        self.log = log

    async def next_turn(self):
        if not self.script:
            return ModelTurn(text="Done.")
        return self.script.pop(0)

    def add_tool_results(self, results):
        self.log.extend(results)


class FakeProvider:
    name = "fake"
    model = "fake-model"

    def __init__(self, script):
        self.script = script
        self.tool_results = []
        self.prompt = None
        self.tool_names = None

    def conversation(self, system, prompt, tools):
        self.prompt = prompt
        self.tool_names = sorted(t.name for t in tools)
        return FakeConversation(self.script, self.tool_results)


def call(name, **arguments):
    return ToolCall(id=f"call-{name}", name=name, arguments=arguments)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def use_provider(provider):
    app.dependency_overrides[agent_provider] = lambda: provider


def test_multi_step_bill_split(client):
    provider = FakeProvider([
        ModelTurn(text="", tool_calls=[call("calculate_expression", expression="850 * 1.18")]),
        ModelTurn(text="", tool_calls=[call("calculate_expression", expression="1003 / 5")]),
        ModelTurn(text="With an 18% tip the bill is $1003, so each person pays $200.60."),
    ])
    use_provider(provider)
    r = client.post('/api/v1/agent', json={'prompt': 'Split $850 between 5 people with an 18% tip'})
    assert r.status_code == 200
    body = r.json()
    assert [s['output']['result'] for s in body['steps']] == [1003, 200.6]
    assert '200.60' in body['answer']
    assert body['provider'] == 'fake'


def test_agent_only_sees_math_tools(client):
    provider = FakeProvider([ModelTurn(text="Hello")])
    use_provider(provider)
    client.post('/api/v1/agent', json={'prompt': 'hi'})
    assert provider.tool_names == ['calculate_expression', 'scientific_calculation']


def test_disallowed_tool_is_refused(client):
    provider = FakeProvider([
        ModelTurn(text="", tool_calls=[call("interpret_math_request", prompt="anything")]),
        ModelTurn(text="I can't use that tool."),
    ])
    use_provider(provider)
    body = client.post('/api/v1/agent', json={'prompt': 'try it'}).json()
    assert body['steps'][0]['error'] is True
    assert 'not allowed' in body['steps'][0]['output']['error']


def test_tool_error_is_reported_to_model(client):
    provider = FakeProvider([
        ModelTurn(text="", tool_calls=[call("calculate_expression", expression="1/0")]),
        ModelTurn(text="You can't divide by zero."),
    ])
    use_provider(provider)
    body = client.post('/api/v1/agent', json={'prompt': 'what is 1/0'}).json()
    assert body['steps'][0]['error'] is True
    assert provider.tool_results[0][2] is True  # the model was told the tool failed


@pytest.mark.anyio
async def test_step_limit_stops_runaway_agent():
    loop = [ModelTurn(text="", tool_calls=[call("calculate_expression", expression="1+1")]) for _ in range(10)]
    from app.agent import AgentLimitError
    with pytest.raises(AgentLimitError):
        await run_agent("loop forever", FakeProvider(loop), AgentLimits(max_steps=3))


@pytest.mark.anyio
async def test_token_budget_is_enforced():
    from app.agent import AgentLimitError
    expensive = [ModelTurn(text="", tool_calls=[call("calculate_expression", expression="1+1")], tokens_used=5000)]
    with pytest.raises(AgentLimitError):
        await run_agent("big", FakeProvider(expensive), AgentLimits(max_tokens=1000))


def test_prompt_length_is_limited(client):
    use_provider(FakeProvider([]))
    assert client.post('/api/v1/agent', json={'prompt': 'x' * 501}).status_code == 422


def test_agent_not_configured_returns_503(client, monkeypatch):
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    monkeypatch.setenv('LLM_PROVIDER', 'claude')
    r = client.post('/api/v1/agent', json={'prompt': '2+2'})
    assert r.status_code == 503
    assert r.json()['detail']['code'] == 'AGENT_NOT_CONFIGURED'


@pytest.fixture
def anyio_backend():
    return 'asyncio'
