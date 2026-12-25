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

from gz import chatapi, settings
from gz.config import ChatApiCfg, Config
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
    cards = [json.loads(x["facts"])["summary"] for x in db.conn.execute("SELECT facts FROM story_facts")]
    assert any(s["lines"] for s in cards) and all(s.get("api") for s in cards if s["lines"])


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
    assert r["status"] == "warn" and any("refused the token" in x for x in lines(r))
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


# ── Edit ──
SAME = {"url": f"https://{HOST}/v1", "model": "some-model"}


def put(client, **over):
    return client.put("/api/chat-api", json={**SAME, **over})


def test_a_saved_server_is_used_at_once_and_after_a_restart(ex):
    client, _, api, _ = ex
    chatapi.ENV_FILE.write_text("# mine\nGZ_SERVER__PORT=8000\nGZ_CHAT_API__MODEL=old\n")
    api.key = "a-new-token"
    r = put(client, model="other-model", key="a-new-token")
    assert r.status_code == 200 and r.json()["health"]["ok"] and r.json()["token"] is True
    assert "a-new-token" not in r.text
    assert run(client)["model"] == "other-model" and api.calls[-1]["model"] == "other-model"
    text = chatapi.ENV_FILE.read_text()
    assert text.startswith("# mine\nGZ_SERVER__PORT=8000\n") and text.count("GZ_CHAT_API__MODEL") == 1
    assert chatapi.ENV_FILE.stat().st_mode & 0o777 == 0o600
    again = Config(_env_file=chatapi.ENV_FILE).chat_api
    assert (again.url, again.model, again.key.get_secret_value()) == (SAME["url"], "other-model", "a-new-token")


def test_the_token_is_kept_or_taken_out(ex):
    client, _, api, _ = ex
    assert put(client, model="m2").json()["health"]["ok"]   # nothing said about the token: the saved one stays
    r = put(client, model="m2", key="").json()
    assert r["token"] is False and r["health"]["error"] == "it needs a token"
    assert "GZ_CHAT_API__KEY" not in chatapi.ENV_FILE.read_text()


def test_a_saved_token_never_goes_to_another_server(ex):
    client, _, api, _ = ex
    for url in ("https://elsewhere.example.net/v1", f"https://{HOST}:8443/v1", "http://127.0.0.1:9/v1"):
        r = put(client, url=url)
        assert r.status_code == 422 and "enter the token again" in r.json()["detail"]
    assert client.get("/api/servers").json()["api"]["host"] == HOST and not chatapi.ENV_FILE.exists()
    assert put(client, url=f"https://{HOST}/v2").status_code == 200   # another path of the same server


def test_values_that_are_refused(ex):
    client, *_ = ex
    for bad in ({"url": "http://api.example.com/v1"}, {"url": ""}, {"model": " "}, {"model": "m\nGZ_SERVER__HOST=0.0.0.0"},
                {"key": "a b"}, {"key": "x\nGZ_SERVER__AUTH_TOKEN=y"}, {"key": "${HOME}"}):
        r = put(client, **bad)
        assert r.status_code == 422, bad
    assert not chatapi.ENV_FILE.exists()


def test_with_env_copied_into_the_environment_by_systemd(ex, monkeypatch):
    client, *_ = ex
    chatapi.ENV_FILE.write_text("GZ_CHAT_API__MODEL=old\n")
    monkeypatch.setenv("GZ_CHAT_API__MODEL", "old")
    assert put(client, model="m2").status_code == 200 and put(client, model="m3").status_code == 200
    monkeypatch.setenv("GZ_CHAT_API__MODEL", "from-the-container")   # set by whoever starts the app
    r = put(client, model="m4")
    assert r.status_code == 422 and "environment" in r.json()["detail"]


def test_connecting_and_editing_from_the_page(cfg, pipeline_db):
    from playwright.sync_api import sync_playwright
    app, _, api = app_on(cfg, pipeline_db, provider="local")
    cfg.chat_api = ChatApiCfg()
    local = "http://127.0.0.1:1234/v1"
    served = serve_app(app)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(next(served))
        open_view(page, "settings")
        settings_at(page, "model")
        page.click('[data-act="set"][data-k="provider"][data-val="api_server"]:enabled')
        page.wait_for_selector('#apiForm [name="url"]:focus')
        page.fill('#apiForm [name="url"]', "http://api.example.com/v1")
        page.fill('#apiForm [name="model"]', "some-model")
        page.fill('#apiForm [name="key"]', KEY)
        page.click('[data-act="apisave"]')
        page.wait_for_selector("#apiErr:visible")
        assert "https" in page.inner_text("#apiErr")
        page.fill('#apiForm [name="url"]', local)
        page.keyboard.press("Enter")
        page.wait_for_selector("#view >> text=Connected")   # saved, and chosen
        assert page.locator('#view [title="127.0.0.1:1234, with a token"]').count() == 1
        api.key = "changed"                                  # the page notices by itself
        page.wait_for_selector("#view >> text=it refused the token", timeout=20000)
        page.click('[data-act="apiedit"]')
        page.wait_for_selector('#apiForm [name="key"]:focus')
        assert page.input_value('#apiForm [name="key"]') == "" and KEY not in page.content()
        page.fill('#apiForm [name="key"]', "changed")
        page.click('[data-act="apisave"]')
        page.wait_for_selector("#view >> text=Connected")
        page.click('[data-act="apiedit"]')                   # Remove, Undo: the token stays
        page.click('[data-act="apitoken"]')
        page.click('[data-act="apitoken"]')
        page.click('[data-act="apisave"]')
        page.wait_for_selector("dialog", state="hidden")
        assert cfg.chat_api.key.get_secret_value() == "changed"
        page.click('[data-act="apiedit"]')
        page.click('[data-act="apitoken"]')
        page.click('[data-act="apisave"]')
        page.wait_for_selector("#view >> text=it needs a token")
        assert cfg.chat_api.key is None
        browser.close()
    served.close()
