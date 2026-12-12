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
