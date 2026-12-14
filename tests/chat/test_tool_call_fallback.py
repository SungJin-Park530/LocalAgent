from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langchain_core.tools import tool

from engine import agent_node
from utils.tool_call_fallback import recover_tool_calls


def test_recover_tool_calls_from_tags_and_arrays():
    msg = AIMessage(
        content=(
            "실행합니다.\n"
            "<tool_call>\n"
            '[{"name": "search_files", "arguments": {"pattern": "*.py"}}, '
            '{"name": "get_current_time", "arguments": "{\\"tz\\": \\"Asia/Seoul\\"}"}]\n'
            "</tool_call>"
        )
    )
    recovered = recover_tool_calls(msg, ["search_files", "get_current_time"])
    assert [call["name"] for call in recovered.tool_calls] == ["search_files", "get_current_time"]
    assert recovered.tool_calls[0]["args"] == {"pattern": "*.py"}
    assert recovered.tool_calls[1]["args"] == {"tz": "Asia/Seoul"}
    assert recovered.tool_calls[0]["id"] != recovered.tool_calls[1]["id"]
    assert msg.tool_calls == []


def test_recover_tool_calls_ignores_non_tool_json_and_native_calls():
    non_tool = AIMessage(content='```json\n{"name": "Alice", "age": 30}\n```')
    assert recover_tool_calls(non_tool, ["get_current_time"]).tool_calls == []

    doc_json = AIMessage(content='```json\n{"name": "get_current_time", "description": "docs"}\n```')
    assert recover_tool_calls(doc_json, ["get_current_time"]).tool_calls == []

    native = AIMessage(
        content='{"name": "other", "arguments": {}}',
        tool_calls=[{"name": "get_current_time", "args": {}, "id": "native-1"}],
    )
    assert recover_tool_calls(native, ["get_current_time", "other"]) is native


def test_chat_agent_node_recovers_fenced_json_tool_call():
    @tool
    def lookup_weather(city: str) -> str:
        """Return weather for a city."""
        return city

    class FakeChatModel:
        def bind_tools(self, tools):
            return self

        def stream(self, messages):
            yield AIMessageChunk(content='확인하겠습니다.\n```json\n{"name": "lookup_weather", "arguments": {"city": "Seoul"}}\n```')

    result = agent_node(
        {"messages": [HumanMessage(content="서울 날씨")], "route": "chat", "selected_tools": []},
        FakeChatModel(),
        [lookup_weather],
        "",
    )
    ai_msg = result["messages"][0]
    assert len(ai_msg.tool_calls) == 1
    assert ai_msg.tool_calls[0]["name"] == "lookup_weather"
    assert ai_msg.tool_calls[0]["args"] == {"city": "Seoul"}
