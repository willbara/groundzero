from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np

from gz import repo
from gz.models import Article, Feed, Folder
from gz.pipeline import diff, facts_job, groupcheck, summary, verify
from gz.time import utc_now


@dataclass
class A:
    id: int
    feed: str
    title: str
    text: str
    at: int = 0


ARTS = [A(1, "a", "Storm", "The storm killed 12 people. Officials said the bridge collapsed. Damage reached $3 million.", 1),
        A(2, "b", "Storm", "At least 12 people died in the storm. Damage reached $5 million, the mayor said.", 2),
        A(3, "c", "Storm", "Twelve people were killed. Losses hit $3 million.", 3)]


def row(kind, t, feed, quote, **kw):
    return {"kind": kind, "t": t, "o": [feed], "q": {"o": feed, "t": quote}, **kw}


def unit(*xs):
    v = np.array(xs + (0,) * (4 - len(xs)), dtype=np.float32)
    return v / np.linalg.norm(v)


def test_shared_unique_and_figures():
    rows = [row("unique", "The storm killed 12 people.", "a", "The storm killed 12 people"),
            row("unique", "Twelve people died in the storm.", "b", "12 people died in the storm"),
            row("unique", "The bridge collapsed.", "a", "the bridge collapsed"),           # attributed → moved
            row("figure", "$3 million", "a", "Damage reached $3 million", label="Storm damage"),
            row("figure", "$5 million", "b", "Damage reached $5 million", label="Damage from storm"),
            row("figure", "$3 million", "c", "Losses hit $3 million", label="Storm losses"),
            row("unique", "A dam broke.", "c", "a dam broke")]                            # quote missing
    diff.verify_rows(rows, ARTS)
    assert [r["status"] for r in rows] == ["verified", "verified", "moved", "verified", "verified", "verified", "dropped"]
    fv = np.stack([unit(1, 0.1), unit(1, 0.12)])                 # the two death-toll facts
    lv = np.stack([unit(0, 1), unit(0, 1, 0.1), unit(0, 1, 0.05)])  # three damage labels
    out = diff.build(rows, fv, lv, ARTS, ["a", "b", "c"])
    assert [(r["t"], r["o"]) for r in out["shared"]] == [("The storm killed 12 people.", ["a", "b"]),
                                                       ("Storm damage: $3 million", ["a", "c"])]
    assert [(r["o"], r["t"]) for r in out["unique"]] == [(["b"], "Damage from storm: $5 million")]
    assert out["moved"] == 1 and out["claims"][0]["who"] == "Officials" and "numbers" not in out
    assert out["dropped"][0]["why"] == "missing" and all(r["ok"] for r in out["shared"])


def test_agreeing_figures_become_a_shared_fact_and_no_vectors_means_no_grouping():
    rows = [row("figure", "$3 million", "a", "Damage reached $3 million", label="Storm damage"),
            row("figure", "$3 million", "c", "Losses hit $3 million", label="Storm losses")]
    diff.verify_rows(rows, ARTS)
    out = diff.build(rows, None, np.stack([unit(1), unit(1)]), ARTS, ["a", "b", "c"])
    assert out["shared"][0]["t"] == "Storm damage: $3 million" and out["shared"][0]["o"] == ["a", "c"]
    out = diff.build(rows, None, None, ARTS, ["a", "b", "c"])
    assert len(out["unique"]) == 2


def sentences(*rows, vecs):
    """Run build over (outlet, sentence) facts that all pass the gate."""
    arts = [A(n, f, "t", " ".join(t for o, t in rows if o == f), n) for n, f in enumerate("abc", 1)]
    made = [row("unique", t, o, t) for o, t in rows]
    diff.verify_rows(made, arts)
    assert all(r["status"] == "verified" for r in made), made
    return diff.build(made, np.stack(vecs), None, arts, list("abc"))


def angle(deg):
    return unit(np.cos(np.radians(deg)), np.sin(np.radians(deg)))


def test_a_chain_of_similar_pairs_does_not_merge_unlike_sentences():
    """0-1 and 1-2 are close, 0-2 is not. Union-find put all three on one row and showed one of them."""
    out = sentences(("a", "He will resign."), ("b", "He is resigning."), ("c", "He lost the primary."),
                    vecs=[angle(0), angle(20), angle(40)])  # cos 20 deg = .94, cos 40 deg = .77
    assert [r["o"] for r in out["shared"]] == [["a", "b"]] and [r["o"] for r in out["unique"]] == [["c"]]


def test_each_outlet_gives_a_row_only_its_closest_sentence():
    out = sentences(("a", "He will resign."), ("b", "He is in his fifth term."), ("b", "He is resigning."),
                    vecs=[angle(0), angle(20), angle(5)])
    (shared,) = out["shared"]
    assert sorted(m["t"] for m in shared["members"]) == ["He is resigning.", "He will resign."]
    assert [r["t"] for r in out["unique"]] == ["He is in his fifth term."]


def test_sentences_whose_numbers_clash_are_never_one_fact():
    same = [angle(0), angle(0)]
    out = sentences(("a", "The flaw dates to December 5."), ("b", "The flaw was fixed on November 20."), vecs=same)
    assert out["shared"] == [] and len(out["unique"]) == 2
    out = sentences(("a", "They will detonate 68 barrels."), ("b", "A court let them detonate the barrels."), vecs=same)
    assert len(out["shared"]) == 1  # only one side has a number: nothing clashes


def test_a_pair_always_shows_its_first_sentence():
    """Two vectors are equally close to their midpoint; float noise used to pick which sentence was shown."""
    v = np.stack([angle(3), angle(0)])
    assert diff._rep([0, 1], v) == 0 and diff._rep([0, 1], v[::-1]) == 0


def test_the_quote_and_its_context_come_from_the_article_read_by_the_model():
    arts = [A(1, "a", "Earlier report", "The dam was inspected on Monday. The gates opened after the inspection."),
            A(2, "a", "Later report", "The dam was inspected on Tuesday.")]
    supported = row("unique", "The dam was inspected on Tuesday.", "a", "The dam was inspected", article=2)
    borrowed = row("unique", "The gates opened after the inspection.", "a", "The gates opened", article=2)
    missing = row("unique", "The dam was inspected.", "a", "The dam was inspected", article=3)
    crossing = row("unique", "The dam was inspected.", "a", "Later report The dam was inspected", article=2)
    rows = diff.verify_rows([supported, borrowed, missing, crossing], arts)
    assert [x["status"] for x in rows] == ["verified", "dropped", "dropped", "dropped"]
    (voice,) = diff.build(rows, None, None, arts, ["a"])["unique"]
    assert voice["lines"][0]["a"] == 2
    assert voice["lines"][0]["t"] == "The dam was inspected on Tuesday."


FIRST_TEXT = "The council approved the plan at a public hearing. The vote was 6–1."
READ_TEXT = "After a delay, the council approved the plan."


def legacy_saved(db):
    """A result saved before quotes carried an article id. Outlet a's lines cite its earlier article, though the
    model read its later one, and the group check approved the match as it was then."""
    sid, now = "s1", utc_now()
    quote = "the council approved the plan"
    with db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        for outlet in "ab":
            repo.upsert_feed(c, Feed(id=outlet, folder="news", name=outlet))
        repo.create_story(c, sid, "news", now)

        def article(outlet, title, text):
            aid = repo.insert_article(c, Article(id=0, feed=outlet, title=title, text=text, at=now,
                                                 url=f"https://{outlet}.test/{title}"))
            repo.add_to_story(c, sid, aid, now)
            return repo.get_article(c, aid)

        first = article("a", "Earlier", FIRST_TEXT)
        read = article("a", "Read", READ_TEXT)
        second = article("b", "Other", FIRST_TEXT)
        facts = [row("unique", "Council approved the plan", "a", quote, article=read.id),
                 row("unique", "Council approved the plan", "b", quote, article=second.id),
                 row("figure", "6–1", "a", "The vote was 6–1", article=read.id, label="approval vote")]
        repo.save_pipeline_rows(c, sid, facts, None)

        def line(a, q, said):
            return {**verify.source_line([a], q), "o": q["o"], "q": q["t"], "said": said}

        pair = [line(first, facts[0]["q"], facts[0]["t"]), line(second, facts[1]["q"], facts[1]["t"])]
        shared = {"t": facts[0]["t"], "o": ["a", "b"], "q": facts[0]["q"], "lines": pair}
        figure = {"t": "approval vote: 6–1", "o": ["a"], "q": facts[2]["q"],
                  "lines": [line(first, facts[2]["q"], "approval vote: 6–1")]}
        saved = {"checked": True, "shared": [shared], "unique": [figure], "claims": [], "dropped": [],
                 "group_check": {"v": groupcheck.VERSION, "groups": {groupcheck.key(pair): groupcheck.record(pair, pair)}}}
        repo.save_story_facts(c, sid, saved, None, "chat", "v14", None)
    return sid, [first, read, second], saved


def page(db, arts):
    with db.tx(write=False) as c:
        f = repo.list_stories(c)[0].checked
    shown = verify.check_lines(f, arts, require_check=True)
    summary.recheck(shown)
    return shown


def test_legacy_quotes_are_rebound_on_read_without_borrowing_a_sentence(empty_db):
    sid, arts, saved = legacy_saved(empty_db)
    _, read, second = arts
    with empty_db.tx(write=False) as c:
        f = repo.list_stories(c)[0].checked
        assert f["shared"][0]["q"]["a"] == read.id
        assert f["unique"][0]["q"]["a"] == read.id
        assert repo.story_facts_raw(c, [sid])[sid][0] == saved
    shown = page(empty_db, arts)
    assert shown["shared"] == []  # the approval was of another sentence
    assert {(r["lines"][0]["a"], r["lines"][0]["t"]) for r in shown["unique"]} == {
        (read.id, READ_TEXT), (second.id, FIRST_TEXT.split(".")[0] + "."),
    }


class Reader:
    """A stand-in chat model: states every line it is asked about, and summarizes the first two unchanged."""
    over_limit = False

    def __init__(self):
        self.asked: list[str] = []

    async def status(self):
        return SimpleNamespace(ok=True, slots=1, model="chat", n_ctx=4096)

    async def chat(self, messages, **kw):
        text = messages[1]["content"]
        self.asked.append(text)
        if "summary" in kw["schema"]["properties"]:
            lines = [x.split(" — ", 1)[1] for x in text.splitlines() if " — " in x]
            return SimpleNamespace(data={"summary": [{"fact": "Vote", "lines": [n], "text": t} for n, t in enumerate(lines[:2], 1)]})
        if "same" in kw["schema"]["properties"]:
            return SimpleNamespace(data={"first": "Vote", "second": "Vote", "same": True})
        return SimpleNamespace(data={"fact": "Approved.", "state_it": [1, 2]})


async def test_the_model_is_asked_about_the_lines_a_repaired_result_shows(empty_db, cfg):
    sid, arts, saved = legacy_saved(empty_db)
    _, read, _ = arts
    llm = SimpleNamespace(chat=Reader(), embedder=None)
    story = SimpleNamespace(id=sid, arts=arts, title="Council vote")

    assert await facts_job.remake_summary(empty_db, llm, cfg, {}, story, [])
    assert READ_TEXT in llm.chat.asked[-1] and "6–1" not in llm.chat.asked[-1]
    # the two lines the model may cite say the same thing ("the council approved the plan"), so there is no card
    assert "summary" not in page(empty_db, arts)

    assert await facts_job.check_saved(empty_db, llm, {sid: arts}, lambda *a: None) == {sid}
    (match,) = page(empty_db, arts)["shared"]  # the changed sentence is matched again once approved
    assert (read.id, READ_TEXT) in {(x["a"], x["t"]) for x in match["lines"]}

    stored = repo.story_facts_raw(empty_db.conn, [sid])[sid][0]
    assert stored["shared"] == saved["shared"] and stored["unique"] == saved["unique"]  # the repair is never written


def test_a_dropped_number_says_what_it_counts():
    rows = diff.verify_rows([row("figure", "7", "a", "a quote the article lacks", label="adult symptoms"),
                             row("unique", "A dam broke.", "c", "a dam broke")], ARTS)
    assert [r["t"] for r in diff.build(rows, None, None, ARTS, ["a", "c"])["dropped"]] == ["adult symptoms: 7", "A dam broke."]
