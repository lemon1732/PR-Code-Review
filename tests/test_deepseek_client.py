import json

import httpx
import pytest
import respx

from pr_review.deepseek_client import DeepSeekClient, DEEPSEEK_API_URL


@respx.mock
@pytest.mark.asyncio
async def test_chat_completion_json_mode():
    client = DeepSeekClient()
    route = respx.post(DEEPSEEK_API_URL)
    expected = {"summary": "test", "grade": "approved", "comments": []}
    route.return_value = httpx.Response(200, json={
        "choices": [{"message": {"content": json.dumps(expected)}}]
    })

    result = await client.chat_completion(
        [{"role": "user", "content": "review this code"}]
    )
    assert result == expected


@respx.mock
@pytest.mark.asyncio
async def test_chat_completion_retry_then_succeed():
    client = DeepSeekClient()
    route = respx.post(DEEPSEEK_API_URL)
    route.side_effect = [
        httpx.Response(429),
        httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps({"ok": True})}}]
        }),
    ]

    result = await client.chat_completion(
        [{"role": "user", "content": "hi"}]
    )
    assert result == {"ok": True}


@respx.mock
@pytest.mark.asyncio
async def test_chat_completion_all_retries_fail():
    client = DeepSeekClient()
    route = respx.post(DEEPSEEK_API_URL)
    route.side_effect = [
        httpx.Response(500),
        httpx.Response(500),
        httpx.Response(500),
    ]

    with pytest.raises(RuntimeError, match="DeepSeek API failed"):
        await client.chat_completion(
            [{"role": "user", "content": "hi"}]
        )
