from unittest.mock import MagicMock

from openai.types.chat import ChatCompletionChunk

from app.config import Settings
from app.llm.client import LLMClient, LLMStreamCompleted, LLMTextDelta, ToolCall


def build_chunk(*, delta=None, finish_reason=None, usage=None):
    return ChatCompletionChunk(
        id="response-id",
        model="test-model",
        created=0,
        object="chat.completion.chunk",
        choices=[] if delta is None else [
            {"index": 0, "delta": delta, "finish_reason": finish_reason}
        ],
        usage=usage,
    )


def test_stream_collects_tool_call_fragments_and_usage():
    client = LLMClient(Settings(LLM_API_KEY="test-key"))
    stream = MagicMock()
    stream.__enter__.return_value = iter([
        build_chunk(delta={"tool_calls": [
            {"index": 0, "id": "call-id", "type": "function",
             "function": {"name": "lookup", "arguments": '{"id":'}}
        ]}),
        build_chunk(delta={"tool_calls": [
            {"index": 0, "function": {"arguments": '"123"}'}}
        ]}),
        build_chunk(delta={}, finish_reason="tool_calls"),
        build_chunk(usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}),
    ])
    client._client.chat.completions.create = MagicMock(return_value=stream)
    try:
        events = list(client.stream([{"role": "user", "content": "Заказ 123"}]))
        assert events == [
            LLMStreamCompleted(
                model="test-model", finish_reason="tool_calls",
                prompt_tokens=10, completion_tokens=5, total_tokens=15,
                response_id="response-id",
                tool_calls=(ToolCall("call-id", "lookup", '{"id":"123"}'),),
            )
        ]
        stream.__exit__.assert_called_once()
    finally:
        client.close()


def test_stream_releases_connection_when_cancelled():
    client = LLMClient(Settings(LLM_API_KEY="test-key"))
    stream = MagicMock()
    stream.__enter__.return_value = iter([
        build_chunk(delta={"content": "Здравствуйте"}),
        build_chunk(delta={}, finish_reason="stop"),
    ])
    client._client.chat.completions.create = MagicMock(return_value=stream)
    try:
        events = client.stream([{"role": "user", "content": "Привет"}])
        assert next(events) == LLMTextDelta("Здравствуйте")
        events.close()
        stream.__exit__.assert_called_once()
    finally:
        client.close()
