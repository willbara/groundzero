"""What each model file has measured (gz/perf.py): recorded with every call, read back per file."""
from __future__ import annotations

from datetime import timedelta

from gz import perf, repo
from gz.config import Config
from gz.pipeline.extract import ArticleResult, record_call
from gz.time import utc_now


class Art:
    id = 7


def call(c, run, file, *, ms=2000, gen=1000, tokens=50, profile="cpu", reasoning=0, proposed=None, verified=None, ok=1):
    repo.llm_call(c, run_id=run, kind="extract", model="m", file=file, profile=profile, reasoning=reasoning, items=1,
                  prompt_ms=ms, gen_ms=gen, completion_tokens=tokens, ok=ok, proposed=proposed, verified=verified)


def test_extract_numbers_come_from_the_files_own_calls(empty_db):
    with empty_db.tx() as c:
        call(c, None, "A.gguf", ms=3000, gen=1000, tokens=40, proposed=10, verified=9)
        call(c, None, "A.gguf", ms=1000, gen=1000, tokens=60, proposed=10, verified=7)
        call(c, None, "A.gguf", ok=0)
        call(c, None, "B.gguf", ms=500, gen=500)
        s = perf.stats(c, Config())
    a = s[("chat", "A.gguf")]
    assert (a["articles"], a["failed"], a["calls"]) == (2, 1, 3)
    assert a["sec_per_article"] == 3.0 and a["tok_per_s"] == 50.0       # 100 tokens in 2 s of generation
    assert a["verified_pct"] == 80.0 and a["facts_per_article"] == 8.0
    assert s[("chat", "B.gguf")]["verified_pct"] is None                 # no verdicts recorded yet


def test_the_setup_a_file_last_ran_as_is_the_one_shown(empty_db):
    with empty_db.tx() as c:
        call(c, None, "A.gguf", profile="cpu", ms=9000)
        call(c, None, "A.gguf", profile="gpu", ms=1000, gen=0)
        s = perf.stats(c, Config())[("chat", "A.gguf")]
    assert s["profile"] == "gpu" and s["calls"] == 1 and s["sec_per_article"] == 1.0


def test_embedding_speed_is_articles_per_second_and_old_rows_map_by_name(empty_db):
    key = ("embed", "multilingual-e5-small-spm-Q8_0.gguf")
    with empty_db.tx() as c:
        repo.llm_call(c, run_id=None, kind="embed", model="multilingual-e5-small-spm", prompt_ms=2000, ok=1, items=16)
        assert perf.stats(c, Config())[key]["articles"] == 16        # a row from before files were recorded: by name
        repo.llm_call(c, run_id=None, kind="embed", model="multilingual-e5-small-spm", prompt_ms=1000, ok=1, items=16,
                      file=key[1], profile="cpu")
        s = perf.stats(c, Config())[key]
    assert s["articles"] == 16 and s["articles_per_s"] == 16.0       # the setup it last ran as


def test_verdicts_are_added_to_the_articles_extract_call(empty_db):
    with empty_db.tx() as c:
        ar = ArticleResult(article=Art())
        record_call(c, None, "s1", ar, "m", {"file": "A.gguf", "profile": "cpu", "reasoning": True})
        repo.record_verdicts(c, None, [{"article": 7, "status": "verified"}, {"article": 7, "status": "dropped"},
                                    {"article": 7, "status": "moved"}])
        row = c.execute("SELECT file, profile, reasoning, items, proposed, verified FROM llm_calls").fetchone()
    assert tuple(row) == ("A.gguf", "cpu", 1, 1, 3, 1)


def test_retention_keeps_each_files_newest_calls_however_old(empty_db, monkeypatch):
    monkeypatch.setattr(repo, "KEEP_TIMINGS", 2)
    with empty_db.tx() as c:
        for f in ("A.gguf", "B.gguf"):
            for _ in range(4):
                call(c, None, f)
        c.execute("UPDATE llm_calls SET at='2020-01-01T00:00:00Z'")
        repo.trim_history(c, utc_now() - timedelta(days=30))
        kept = dict(c.execute("SELECT file, COUNT(*) FROM llm_calls GROUP BY file"))
    assert kept == {"A.gguf": 2, "B.gguf": 2}


def test_the_middle_time_and_the_slowest_tenth_resist_one_slow_article(empty_db):
    with empty_db.tx() as c:
        for ms in [1000] * 9 + [31000]:
            call(c, None, "A.gguf", ms=ms, gen=1000)
        s = perf.stats(c, Config())[("chat", "A.gguf")]
    assert s["sec_per_article"] == 2.0 and s["sec_slowest"] == 32.0     # one cold start doesn't make it slow


def test_a_busy_file_does_not_push_anothers_calls_out_of_view(empty_db):
    with empty_db.tx() as c:
        call(c, None, "Old.gguf", ms=1000)
        for _ in range(perf.WINDOW + 50):
            repo.llm_call(c, run_id=None, kind="embed", model="x", file="E.gguf", profile="cpu", items=1, prompt_ms=10, ok=1)
        s = perf.stats(c, Config())
    assert ("chat", "Old.gguf") in s and s[("embed", "E.gguf")]["calls"] == perf.WINDOW


def test_the_servers_memory_is_added_to_a_runs_calls_for_that_file(empty_db):
    with empty_db.tx() as c:
        run = repo.run_create(c, "manual", None, None)
        call(c, run, "A.gguf")
        call(c, run, "B.gguf")
        repo.record_memory(c, run, "extract", "A.gguf", {"peak_mb": 4200, "anon_mb": 900})
        repo.record_memory(c, None, "extract", "B.gguf", {"peak_mb": 1, "anon_mb": 1})   # no run: nothing to attach to
        s = perf.stats(c, Config())
    assert (s[("chat", "A.gguf")]["peak_mb"], s[("chat", "A.gguf")]["anon_mb"]) == (4200, 900)
    assert s[("chat", "B.gguf")]["peak_mb"] is None


def test_memory_is_read_only_from_a_llama_server_process(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys

    fake = tmp_path / "llama-server"
    fake.symlink_to(os.path.realpath(sys.executable))   # not `sleep`: some systems refuse to run it by another name
    proc = subprocess.Popen([str(fake), "-c", "import time; time.sleep(30)"])
    try:
        monkeypatch.setattr(perf, "_server_pid", lambda cfg, role: proc.pid)
        mem = perf.memory(Config(), "chat")
        assert mem and mem["peak_mb"] >= 0 and mem["anon_mb"] >= 0
        monkeypatch.setattr(perf, "_server_pid", lambda cfg, role: os.getpid())   # this test run is no model server
        assert perf.memory(Config(), "chat") is None
        monkeypatch.setattr(perf, "_server_pid", lambda cfg, role: None)
        assert perf.memory(Config(), "chat") is None
    finally:
        proc.kill()
        proc.wait()


def test_a_server_nothing_started_is_found_by_its_port():
    import os
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        assert perf._pid_on_port(f"http://127.0.0.1:{port}") == os.getpid()
    assert perf._pid_on_port("http://example.org:8081") is None            # only servers on this computer
    assert perf._pid_on_port("http://127.0.0.1:1") is None
