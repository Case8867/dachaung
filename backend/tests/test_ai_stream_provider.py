"""C-4：Provider 流式契约与 OpenAI SSE 解析。"""

import httpx
import pytest

from app.core.config import AiRuntimeConfig
from app.services import llm


def cfg(**overrides):
    base = dict(
        mode="openai",
        base_url="https://stream.example/v1",
        model="gpt-stream",
        api_key="sk-stream-test",
        timeout=3.0,
        max_retries=0,
    )
    base.update(overrides)
    return AiRuntimeConfig(**base)


def sse_response(lines: list[str], status: int = 200) -> httpx.Response:
    return httpx.Response(
        status,
        text="\n".join(lines) + "\n",
        headers={"Content-Type": "text/event-stream"},
        request=httpx.Request("POST", "https://stream.example/v1/chat/completions"),
    )


def sse_line(content: str) -> str:
    import json

    return "data: " + json.dumps(
        {"choices": [{"delta": {"content": content}, "finish_reason": None}]}
    )


def test_openai_stream_yields_deltas():
    seen = []

    def handler(request):
        seen.append(request)
        return sse_response([sse_line("你"), sse_line("好"), "data: [DONE]"])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = llm.OpenAiCompatProvider(cfg(), client=client)
    events = list(provider.stream([{"role": "user", "content": "hi"}]))
    client.close()

    assert events == [
        {"type": "delta", "content": "你"},
        {"type": "delta", "content": "好"},
    ]
    assert seen and '"stream":true' in seen[0].read().decode().replace(" ", "")


def test_stream_ignores_comments_and_non_content():
    lines = [
        ": ping",
        "data: " + '{"choices":[{"delta":{},"finish_reason":null}]}',
        sse_line("A"),
        "event: other",
        "data: [DONE]",
    ]
    client = httpx.Client(transport=httpx.MockTransport(lambda r: sse_response(lines)))
    provider = llm.OpenAiCompatProvider(cfg(), client=client)
    events = list(provider.stream([{"role": "user", "content": "hi"}]))
    client.close()
    assert events == [{"type": "delta", "content": "A"}]


@pytest.mark.parametrize(
    "status, code",
    [(401, llm.AUTHENTICATION_FAILED), (429, llm.RATE_LIMITED), (500, llm.UPSTREAM_ERROR)],
)
def test_stream_http_errors_are_structured(status, code):
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(status, json={"error": "x"}, request=r))
    )
    provider = llm.OpenAiCompatProvider(cfg(), client=client)
    with pytest.raises(llm.AiCallError) as exc:
        list(provider.stream([{"role": "user", "content": "hi"}]))
    client.close()
    assert exc.value.code == code


def test_stream_missing_config_no_network():
    called = []

    def handler(request):
        called.append(request)
        return sse_response([])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = llm.OpenAiCompatProvider(cfg(model=""), client=client)
    with pytest.raises(llm.AiCallError) as exc:
        list(provider.stream([{"role": "user", "content": "hi"}]))
    client.close()
    assert exc.value.code == llm.NOT_CONFIGURED
    assert called == []


def test_mock_provider_stream_emits_single_delta():
    events = list(llm.MockProvider().stream([{"role": "user", "content": "hi"}]))
    assert len(events) == 1
    assert events[0]["type"] == "delta"
    assert "mock" in events[0]["content"]


def test_off_provider_stream_not_configured():
    with pytest.raises(llm.AiCallError) as exc:
        list(llm.stream_once([{"role": "user", "content": "hi"}], provider=llm.OffProvider()))
    assert exc.value.code == llm.NOT_CONFIGURED


def test_stream_once_normalizes_custom_error():
    class Bad:
        model = "bad"
        name = "bad"

        def complete(self, messages, *, timeout=None):
            return ""

        def stream(self, messages, *, timeout=None):
            raise httpx.ConnectError("boom")
            yield {}

    with pytest.raises(llm.AiCallError) as exc:
        list(llm.stream_once([{"role": "user", "content": "hi"}], provider=Bad()))
    assert exc.value.code == llm.UPSTREAM_ERROR


def test_stream_is_incremental_and_closes_on_generator_exit():
    """真正增量：首个 delta 在上游未结束时产出；提前关闭触底流关闭。"""
    import threading

    upstream_done = threading.Event()
    first_delta_seen = threading.Event()
    response_closed = threading.Event()

    def sse_chunk(content: str) -> bytes:
        return (sse_line(content) + "\n\n").encode()

    class StreamingTransport(httpx.BaseTransport):
        def handle_request(self, request):
            def content():
                yield sse_chunk("第一段")
                # 等待消费者确认已收到第一个 delta，才继续；证明无需完整响应体
                assert first_delta_seen.wait(3), "first delta not consumed before upstream continues"
                yield sse_chunk("第二段")
                yield b"data: [DONE]\n\n"
                upstream_done.set()
                yield b""

            class GenStream(httpx.SyncByteStream):
                def __iter__(self):
                    return content()

            return httpx.Response(
                200,
                stream=GenStream(),
                headers={"Content-Type": "text/event-stream"},
                request=request,
            )

    # 用包装 client 监听 close（httpx.Response.close 由 stream 上下文调用）
    transport = StreamingTransport()

    class WatchedTransport(httpx.BaseTransport):
        def handle_request(self, request):
            response = transport.handle_request(request)
            original_close = response.close

            def close():
                response_closed.set()
                original_close()

            response.close = close
            return response

    client = httpx.Client(transport=WatchedTransport())
    provider = llm.OpenAiCompatProvider(cfg(), client=client)
    gen = provider.stream([{"role": "user", "content": "hi"}])

    first = next(gen)
    assert first == {"type": "delta", "content": "第一段"}
    first_delta_seen.set()  # 上游可以继续，但我们选择提前关闭

    # 消费者提前关闭：底层流必须释放，且不应继续消费后续数据
    gen.close()
    client.close()
    assert response_closed.is_set()
    assert not upstream_done.is_set()  # 未读取到 [DONE] 即中止，证明未缓冲完整响应


def test_stream_upstream_exception_is_structured():
    def handler(request):
        raise httpx.ConnectError("boom")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = llm.OpenAiCompatProvider(cfg(), client=client)
    with pytest.raises(llm.AiCallError) as exc:
        list(provider.stream([{"role": "user", "content": "hi"}]))
    client.close()
    assert exc.value.code == llm.UPSTREAM_ERROR
