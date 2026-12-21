"""Runs with the chat model on an OpenAI-compatible server (Settings → Model → API server)."""
from __future__ import annotations

import json

import pytest
from conftest import offline_resolver, serve_app
from fakeapi import KEY, FakeApi
from fakellama import FakeLlama
from fastapi.testclient import TestClient
from llmfix import router
from pydantic import SecretStr
from test_pipeline_extract import lines, run
from ui_nav import open_view, settings_at

from gz import settings
from gz.config import ChatApiCfg
from gz.llm.services import build
from gz.server import create_app

HOST = "api.example.com"


def app_on(cfg, db, provider="api_server"):
    with db.tx() as c:
        c.execute("DELETE FROM facts")
        settings.save(c, {"provider": provider})
    cfg.chat_api = ChatApiCfg(url=f"https://{HOST}/v1", key=SecretStr(KEY), model="some-model", parallel=1)
    local, emb, api = FakeLlama(), FakeLlama(model="e5.gguf"), FakeApi()
    api.router = router()
    llm = build(cfg, chat_transport=local.transport(), embed_transport=emb.transport(), api_transport=api.transport())
    return create_app(cfg, db, resolver=offline_resolver, llm=llm), local, api


@pytest.fixture
def ex(cfg, pipeline_db):
    app, local, api = app_on(cfg, pipeline_db)
    with TestClient(app) as client:
        yield client, local, api, pipeline_db


def test_a_run_uses_the_api_server_and_never_the_local_one(ex):
    client, local, api, db = ex
    r = run(client)
    assert r["status"] == "ok", lines(r)
    assert r["model"] == "some-model" and r["stats"]["extracted"] > 0 and r["stats"]["verified"] > 0
    assert local.calls == []
    assert r["stats"]["api_tokens_in"] == 1000 * len(api.calls) and r["stats"]["api_tokens_out"] == 100 * len(api.calls)
    calls = db.conn.execute("SELECT DISTINCT model, file, profile, prompt_tokens FROM llm_calls WHERE kind='extract'").fetchall()
    assert [tuple(c) for c in calls] == [("some-model", "api:some-model", "api", 1000)]


def test_the_local_server_is_used_unless_the_api_server_is_chosen(cfg, pipeline_db):
    app, local, api = app_on(cfg, pipeline_db, provider="local")
    with TestClient(app) as client:
        run(client)
        assert local.count("chat") > 0 and api.calls == [] and api.models_asked == 0


def test_the_token_limit_leaves_stories_for_the_next_run(ex):
    client, _, api, _ = ex
    api.usage = {"prompt_tokens": 100_000, "completion_tokens": 0}
    client.put("/api/settings", json={"apiTokens": 100_000})
    r = run(client)
    assert r["status"] == "warn" and any("token limit reached" in x for x in lines(r))
    assert r["stats"]["extracted"] == r["stats"]["tier_b"] == 1 and r["stats"]["extract_failed"] == 0
    client.put("/api/settings", json={"apiTokens": 0})
    assert run(client)["stats"]["extracted"] > 0  # what was left


def test_a_refused_key_is_reported_and_never_shown(ex):
    client, _, api, db = ex
    api.key = "changed"
    r = run(client)
    assert r["status"] == "warn" and any("refused the key" in x for x in lines(r))
    seen = [json.dumps(r)] + [client.get(u).text for u in ("/api/servers", "/api/llm/status", "/api/state", "/api/settings",
                                                           "/api/export")]
    assert not any(KEY in s or "changed" in s for s in seen)
    dump = "\n".join(db.conn.iterdump())
    assert KEY not in dump


def test_the_page_is_told_where_it_is_but_not_the_key(ex):
    client, *_ = ex
    api = client.get("/api/servers").json()["api"]
    assert (api["ready"], api["host"], api["model"], api["place"]) == (True, HOST, "some-model", "outside")
    assert api["health"]["ok"] and client.get("/api/llm/status").json()["chat"]["model"] == "some-model"


def test_chosen_but_not_set_up(cfg, pipeline_db):
    app, *_ = app_on(cfg, pipeline_db)
    cfg.chat_api.url = ""
    with TestClient(app) as client:
        r = run(client)
        assert r["status"] == "warn" and any("no API server is set up" in x for x in lines(r))


@pytest.fixture
def page_on(cfg, pipeline_db):
    app, *_ = app_on(cfg, pipeline_db, provider="local")
    yield from serve_app(app)


def test_choosing_it_says_where_articles_go_first(page_on, tmp_path):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(page_on)
        open_view(page, "settings")
        settings_at(page, "model")
        choice = '[data-act="set"][data-k="provider"][data-val="{}"]'
        page.wait_for_selector(choice.format("api_server") + ":enabled")
        page.click(choice.format("api_server"))
        assert HOST in page.inner_text("dialog")
        page.click("dialog .m-foot [data-act='close']")
        assert page.get_attribute(choice.format("local"), "aria-pressed") == "true"
        page.click(choice.format("api_server"))
        page.click('dialog [data-act="setsure"]')
        page.wait_for_selector("#view >> text=Connected")
        assert HOST in page.inner_text("#view") and page.input_value('[data-set="apiTokens"]') == "500000"
        page.select_option('[data-set="apiTokens"]', "100000")
        page.wait_for_function("async () => { const s = await (await fetch('/api/settings')).json(); "
                               "return s.apiTokens === 100000 && s.provider === 'api_server' }")
        page.click(choice.format("off"))
        page.wait_for_function("async () => (await (await fetch('/api/settings')).json()).provider === 'off'")
        browser.close()
