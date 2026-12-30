"""Exercise real LangChain and provider SDKs against local HTTP transport fixtures.

These are protocol/integration checks, not live model or paid API calls.
"""

import json

import httpx
from ollama import AsyncClient as OllamaAsyncClient
from openai import AsyncOpenAI

from app.config import Settings
from app.models import build_model
from app.orchestrator import run_orchestration


async def test_ollama_adapter_delegates_through_real_sdk():
    seen = []

    def reply(request: httpx.Request):
        payload = json.loads(request.content)
        seen.append(payload)
        assert request.url.path == "/api/chat"
        name = payload["tools"][0]["function"]["name"]
        called = payload["messages"][-1]["role"] == "tool"
        message = {"role": "assistant", "content": "Completed." if called else ""}
        if not called:
            message["tool_calls"] = [{"function": {"name": name, "arguments": {}}}]
        return httpx.Response(
            200,
            headers={"content-type": "application/x-ndjson"},
            content=(
                json.dumps(
                    {
                        "model": "llama3.2:3b",
                        "message": message,
                        "done": True,
                        "created_at": "2026-12-28T12:00:00Z",
                        "done_reason": "stop",
                        "prompt_eval_count": 30,
                        "eval_count": 10,
                    }
                )
                + "\n"
            ).encode(),
        )

    settings = Settings(_env_file=None, ollama_base_url="http://ollama.test")
    model = build_model(settings, "ollama")
    model._async_client = OllamaAsyncClient(
        host="http://ollama.test", transport=httpx.MockTransport(reply)
    )
    result = await run_orchestration(settings, "ollama", model=model)
    assert result.llm_used
    assert len(result.venues) == 10
    assert len(seen) == 4
    assert [seen[i]["tools"][0]["function"]["name"] for i in [0, 1]] == [
        "run_radius_agent",
        "read_csv_and_filter",
    ]


async def test_openai_responses_adapter_delegates_through_real_sdk():
    seen = []

    def reply(request: httpx.Request):
        payload = json.loads(request.content)
        seen.append(payload)
        assert request.url.path == "/v1/responses"
        assert payload["reasoning"]["effort"] == "none"
        name = payload["tools"][0]["name"]
        completed = payload["input"][-1].get("type") == "function_call_output"
        output = (
            [
                {
                    "type": "message",
                    "id": f"msg_{len(seen)}",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "output_text", "text": "Completed.", "annotations": []}],
                }
            ]
            if completed
            else [
                {
                    "type": "function_call",
                    "id": f"fc_{len(seen)}",
                    "call_id": f"call_{len(seen)}",
                    "name": name,
                    "arguments": "{}",
                    "status": "completed",
                }
            ]
        )
        return httpx.Response(
            200,
            json={
                "id": f"resp_{len(seen)}",
                "object": "response",
                "created_at": 1798459200,
                "model": "gpt-6-luna",
                "status": "completed",
                "output": output,
                "usage": {
                    "input_tokens": 30,
                    "output_tokens": 10,
                    "total_tokens": 40,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
            },
        )

    settings = Settings(_env_file=None, openai_api_key="test-only-not-a-real-key")
    model = build_model(settings, "openai")
    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        model.root_async_client = AsyncOpenAI(
            api_key="test-only-not-a-real-key", http_client=client
        )
        model.async_client = model.root_async_client.chat.completions
        result = await run_orchestration(settings, "openai", model=model)
    assert result.llm_used and result.provider == "openai"
    assert result.model == "gpt-6-luna"
    assert len(result.venues) == 10
    assert len(seen) == 4
    assert [seen[i]["tools"][0]["name"] for i in [0, 1]] == [
        "run_radius_agent",
        "read_csv_and_filter",
    ]
