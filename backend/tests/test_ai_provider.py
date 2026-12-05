import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.services.ai_provider import NullAIProvider, OpenAICompatibleProvider, parse_draft
from app.services.errors import Unavailable

DRAFT = {
    "title": "Pfannkuchen mit Apfelmus",
    "description": "Teig rühren, ausbacken.",
    "prep_minutes": 30,
    "category_key": "trockensortiment",
    "ingredients": [
        {"name": "Mehl", "quantity": 300, "unit": "g", "category_key": "trockensortiment"},
        {"name": "Salz", "quantity": None, "unit": "", "category_key": "gewuerze"},
        {"name": "Apfelmus", "quantity": 1, "unit": "Glas", "category_key": "erfunden"},
    ],
}


def settings():
    return Settings(ai_api_key="k", ai_base_url="http://ai.test/v1", ai_model="m", _env_file=None)


def run(coro):
    return asyncio.run(coro)


def test_structured_output_request():
    seen = {}

    def handler(request: httpx.Request):
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(DRAFT)}}]})

    provider = OpenAICompatibleProvider(settings(), transport=httpx.MockTransport(handler))
    draft = run(provider.draft_recipe("pfannkuchen"))
    assert seen["auth"] == "Bearer k"
    assert seen["body"]["response_format"]["type"] == "json_schema"
    assert draft.prep_minutes == 30
    assert draft.ingredients[2].category_key == "sonstiges"  # unbekannte Kategorie abgefangen


def test_falls_back_to_json_object_mode():
    calls = []

    def handler(request: httpx.Request):
        fmt = json.loads(request.content)["response_format"]["type"]
        calls.append(fmt)
        if fmt == "json_schema":
            return httpx.Response(400, json={"error": "unsupported"})
        content = "```json\n" + json.dumps(DRAFT) + "\n```"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    provider = OpenAICompatibleProvider(settings(), transport=httpx.MockTransport(handler))
    assert run(provider.draft_recipe("x")).title == DRAFT["title"]
    assert calls == ["json_schema", "json_object"]


def test_errors_become_unavailable():
    provider = OpenAICompatibleProvider(
        settings(), transport=httpx.MockTransport(lambda r: httpx.Response(500))
    )
    with pytest.raises(Unavailable):
        run(provider.draft_recipe("x"))
    with pytest.raises(Unavailable):
        parse_draft("kein json")
    with pytest.raises(Unavailable):
        run(NullAIProvider().draft_recipe("x"))


def test_config_errors_get_specific_message():
    provider = OpenAICompatibleProvider(
        settings(), transport=httpx.MockTransport(lambda r: httpx.Response(404, json={}))
    )
    with pytest.raises(Unavailable, match="AI_MODEL"):
        run(provider.draft_recipe("x"))
