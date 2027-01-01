import logging
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_ollama import ChatOllama
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from engine import agent_node, estimate_input_tokens, fit_input_messages, input_token_budget, prepare_context, run_agent_engine


def test_budget_reserves_output_and_margin():
    assert input_token_budget(16384, 2048) == int(16384 * 0.6)
    assert input_token_budget(24576, 16384) == 24576 - 16384 - 1024
    assert input_token_budget(1024, 2048) == 0


def test_estimate_counts_system_korean_tool_results_and_schema():
    messages = [SystemMessage(content="시스템"), HumanMessage(content="질문")]
    base = estimate_input_tokens(messages, [])
    assert base >= len("시스템질문")
    assert estimate_input_tokens(messages + [ToolMessage(content="결과", tool_call_id="1")], []) > base
    schema = {"type": "function", "function": {"name": "search", "description": "검색", "parameters": {"type": "object", "properties": {}}}}
    assert estimate_input_tokens(messages, [schema]) > base


def test_estimate_counts_ollama_reasoning_content():
    plain = AIMessage(content="답변")
    thinking = AIMessage(content="답변", additional_kwargs={"reasoning_content": "추론" * 100})
    assert estimate_input_tokens([thinking], []) > estimate_input_tokens([plain], [])


def test_ollama_payload_uses_configured_context_and_output_limits():
    model = ChatOllama(model="test", num_ctx=16384, num_predict=2048)
    params = model._chat_params([HumanMessage(content="hello")])
    assert params["options"]["num_ctx"] == 16384
    assert params["options"]["num_predict"] == 2048


def test_fallback_removes_oldest_and_keeps_tool_exchange_valid():
    system = SystemMessage(content="system")
    latest = HumanMessage(content="latest")
    call = AIMessage(content="", tool_calls=[{"name": "search", "args": {}, "id": "call-1"}])
    result = ToolMessage(content="결과" * 100, tool_call_id="call-1")
    messages = [system, HumanMessage(content="old" * 100), latest, call, result]
    budget = estimate_input_tokens([system, latest], [])
    assert fit_input_messages(messages, [], budget) == [system, latest]


def test_fallback_rejects_oversized_current_message():
    with pytest.raises(ValueError, match="컨텍스트 예산"):
        fit_input_messages([SystemMessage(content="system"), HumanMessage(content="한글" * 100)], [], 100)


def test_prepare_summarizes_then_drops_oversized_summary(monkeypatch):
    monkeypatch.setattr("engine._select_target_tools", lambda *args: [])
    main = SimpleNamespace(num_ctx=4096, num_predict=100)
    summary = SimpleNamespace(num_ctx=4096, num_predict=100, invoke=lambda *args, **kwargs: AIMessage(content="요약" * 1500))
    latest = HumanMessage(content="latest")
    state = {"messages": [HumanMessage(content="과거" * 1500), AIMessage(content="old answer"), latest], "selected_tools": []}
    result = prepare_context(state, main, summary, [], "system")
    assert result["messages"][0].id == REMOVE_ALL_MESSAGES
    assert result["messages"][1:] == [latest]
    assert result["summary"] == ""


def test_prepare_falls_back_when_summary_fails(monkeypatch):
    monkeypatch.setattr("engine._select_target_tools", lambda *args: [])
    main = SimpleNamespace(num_ctx=2048, num_predict=100)
    def fail(*args, **kwargs):
        raise TimeoutError("summary timed out")
    summary = SimpleNamespace(num_ctx=2048, num_predict=100, invoke=fail)
    latest = HumanMessage(content="latest")
    state = {"messages": [HumanMessage(content="old" * 3000), latest], "selected_tools": []}
    result = prepare_context(state, main, summary, [], "system")
    assert result["messages"][1:] == [latest]


def test_prepare_can_discard_previously_saved_oversized_summary(monkeypatch):
    monkeypatch.setattr("engine._select_target_tools", lambda *args: [])
    main = SimpleNamespace(num_ctx=4096, num_predict=100)
    summary = SimpleNamespace(num_ctx=4096, num_predict=100)
    latest = HumanMessage(content="latest")
    state = {"messages": [SystemMessage(content="이전 대화 요약: " + "내용" * 1500), latest], "selected_tools": [], "summary": "내용" * 1500}
    result = prepare_context(state, main, summary, [], "system")
    assert result["messages"][1:] == [latest]
    assert result["summary"] == ""


def test_stream_logs_completion_metadata_and_length(monkeypatch, caplog):
    monkeypatch.setattr("engine._select_target_tools", lambda *args: [])
    class Model:
        num_ctx = 16384
        num_predict = 2048

        def stream(self, messages):
            yield AIMessageChunk(content="answer", response_metadata={"done_reason": "length", "prompt_eval_count": 9999, "eval_count": 2048})

    with caplog.at_level(logging.DEBUG, logger="uvicorn.error"):
        agent_node({"messages": [HumanMessage(content="hello")]}, Model(), [], "system")
    assert "done_reason=length prompt_eval_count=9999 eval_count=2048" in caplog.text
    assert "reached its length limit" in caplog.text


def test_stream_logs_timeout(monkeypatch, caplog):
    monkeypatch.setattr("engine._select_target_tools", lambda *args: [])
    class Model:
        num_ctx = 16384
        num_predict = 2048

        def stream(self, messages):
            raise TimeoutError("timed out")
            yield

    with caplog.at_level(logging.ERROR, logger="uvicorn.error"), pytest.raises(TimeoutError):
        agent_node({"messages": [HumanMessage(content="hello")]}, Model(), [], "system")
    assert "Ollama stream failed" in caplog.text
    assert "TimeoutError: timed out" in caplog.text


def test_actual_prompt_count_tightens_future_budget(monkeypatch):
    monkeypatch.setattr("engine._select_target_tools", lambda *args: [])
    main = SimpleNamespace(model="test", num_ctx=4096, num_predict=100)
    summary = SimpleNamespace(num_ctx=4096, num_predict=100, invoke=lambda *args, **kwargs: AIMessage(content="short summary"))
    latest = HumanMessage(content="new question")
    previous = AIMessage(content="old answer", response_metadata={"context_model": "test", "context_estimated_input_tokens": 100, "prompt_eval_count": 300})
    state = {"messages": [HumanMessage(content="과거" * 400), previous, latest], "selected_tools": []}
    assert estimate_input_tokens([SystemMessage(content="system")] + state["messages"], []) < input_token_budget(4096, 100)
    result = prepare_context(state, main, summary, [], "system")
    assert result["summary"] == "short summary"
    assert result["context_calibrations"]["test"] == pytest.approx(3.45)
    next_state = {"messages": [latest], "selected_tools": [], "context_calibrations": result["context_calibrations"]}
    assert prepare_context(next_state, main, summary, [], "system")["context_budget"] == result["context_budget"]


def test_graph_prepares_context_before_subsequent_requests(monkeypatch, tmp_path):
    calls = []
    class Model:
        def __init__(self, **kwargs):
            self.model = kwargs["model"]
            self.num_ctx = kwargs["num_ctx"]
            self.num_predict = kwargs["num_predict"]

        def stream(self, messages):
            calls.append(("stream", messages, self.num_ctx, self.num_predict))
            yield AIMessageChunk(content="대답" * 400, response_metadata={"done_reason": "stop", "prompt_eval_count": 500, "eval_count": 800})

        def invoke(self, messages, **kwargs):
            calls.append(("summary", messages, self.num_ctx, self.num_predict))
            return AIMessage(content="요약")

    monkeypatch.setattr("engine.ChatOllama", Model)
    monkeypatch.setattr("engine.MODEL_PROFILES", {"test": {"name": "test", "options": {"num_ctx": 4096, "num_predict": 100}}})
    monkeypatch.setattr("engine.DEFAULT_PROFILE", "test")
    monkeypatch.setattr("engine.CHECKPOINT_DB_PATH", str(tmp_path / "checkpoints.db"))
    monkeypatch.setattr("engine.classify_intent", lambda message: ("chat", 1.0))
    monkeypatch.setattr("engine.assemble_system_prompt", lambda *args, **kwargs: "system")
    monkeypatch.setattr("engine._select_target_tools", lambda *args: [])
    context = {"room_id": "test"}
    list(run_agent_engine("과거" * 700, None, [], "test", context))
    list(run_agent_engine("새 질문", None, [], "test", context))
    assert [call[0] for call in calls] == ["stream", "summary", "stream"]
    assert calls[-1][2:] == (4096, 100)
    assert calls[-1][1][-1].content == "새 질문"
    assert any("요약" in str(message.content) for message in calls[-1][1])


def test_graph_rechecks_context_after_large_tool_result(monkeypatch, tmp_path):
    calls = []
    from backend.state_store import StateStore
    store = StateStore(tmp_path / "app_state.db")
    store.save_chat({"rooms": {"test": {"messages": []}}})

    @tool
    def large_result() -> str:
        """Return a large result."""
        return "결과" * 2000

    class Model:
        def __init__(self, **kwargs):
            self.model = kwargs["model"]
            self.num_ctx = kwargs["num_ctx"]
            self.num_predict = kwargs["num_predict"]

        def bind_tools(self, tools):
            return self

        def stream(self, messages):
            calls.append(messages)
            if len(calls) == 1:
                yield AIMessageChunk(content="", tool_calls=[{"name": "large_result", "args": {}, "id": "call-1"}])
            else:
                yield AIMessageChunk(content="done", response_metadata={"done_reason": "stop"})

    monkeypatch.setattr("engine.ChatOllama", Model)
    monkeypatch.setattr("engine.MODEL_PROFILES", {"test": {"name": "test", "options": {"num_ctx": 4096, "num_predict": 100}}})
    monkeypatch.setattr("engine.DEFAULT_PROFILE", "test")
    monkeypatch.setattr("engine.CHECKPOINT_DB_PATH", str(tmp_path / "checkpoints.db"))
    monkeypatch.setattr("engine.classify_intent", lambda message: ("chat", 1.0))
    monkeypatch.setattr("engine.assemble_system_prompt", lambda *args, **kwargs: "system")
    monkeypatch.setattr("engine.room_manager.ROOM_STATE_PATH", str(store.db_path))
    monkeypatch.setattr("engine.workspace_tools", lambda *args: [large_result])
    monkeypatch.setattr("engine._select_target_tools", lambda route, selected, active: active)
    list(run_agent_engine("질문", None, [], "test", {"room_id": "test"}, workspace_room_id="test"))
    assert len(calls) == 2
    assert len(calls[-1]) == 2
    assert calls[-1][-1].content == "질문"