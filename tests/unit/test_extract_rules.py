"""Which articles a story's extraction reads, and three rules from the first live trial results."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from gz.ingest import fulltext
from gz.models import Article, Feed
from gz.pipeline import cluster, diff, extract, verify
from gz.pipeline.digest import Derived

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def art(i, feed, hours, text="Something happened.", quality="F"):
    return Article(id=i, feed=feed, title=f"t{i}", text=text, quality=quality, at=T0 + timedelta(hours=hours))


def picks(arts, latest=False, **paywalled):
    order = list(dict.fromkeys(a.feed for a in arts))
    d = Derived(id="s", folder="f", arts=arts, indep=len(order), copy_of={}, feeds=order, first=arts[0].at,
                last=arts[-1].at, lead=arts[0])
    feeds = {f: Feed(id=f, folder="f", name=f, video=f in paywalled) for f in order}
    return [a.id for a in extract.pick_articles(d, feeds, set(), latest=latest)[0]]


def test_reads_the_stretch_with_most_outlets_newest_first():
    # an earlier event grouped with the story (hours 0-1), the event itself (40-45), one stray follow-up (100)
    arts = [art(1, "a", 0), art(2, "b", 1), art(3, "a", 40), art(4, "c", 41), art(5, "d", 42),
            art(6, "e", 45, quality="P"), art(7, "a", 100)]
    assert picks(arts) == [5, 4, 3, 6]  # full text first, then newest; nothing 24 h away


def test_a_tie_goes_to_the_later_stretch_and_unreadable_outlets_do_not_count():
    arts = [art(1, "a", 0), art(2, "b", 1), art(3, "c", 60), art(4, "d", 61)]
    assert picks(arts) == [4, 3]
    assert picks(arts, c=True, d=True) == [2, 1]


def test_one_article_per_outlet_and_at_most_six():
    arts = [art(i, f"f{i % 8}", i) for i in range(16)]
    got = picks(arts)
    assert len(got) == extract.MAX_ARTICLES and got == sorted(got, reverse=True)
    assert len({i % 8 for i in got}) == len(got)


def test_closeness_chooses_before_newest_and_side_pieces_wait():
    # three reports point one way, a newer side piece points another; "a" has both kinds
    arts = [art(1, "a", 0), art(2, "b", 1), art(3, "c", 2), art(4, "a", 9), art(5, "d", 8), art(6, "e", 3, quality="P")]
    main, side = np.array([1.0, 0.0]), np.array([0.0, 1.0])
    vecs = {1: main, 2: main, 3: main, 4: side, 5: np.array([0.28, 0.96]), 6: main}
    d = Derived(id="s", folder="f", arts=arts, indep=5, copy_of={}, feeds=list("abcde"), first=arts[0].at,
                last=arts[-1].at, lead=arts[0])
    feeds = {f: Feed(id=f, folder="f", name=f) for f in "abcde"}
    got = [a.id for a in extract.pick_articles(d, feeds, set(), vecs)[0]]
    assert got == [3, 2, 1, 5, 6]  # full text first, then closest (equally close: newest); "a" reads its report
    del vecs[3]
    assert [a.id for a in extract.pick_articles(d, feeds, set(), vecs)[0]] == [2, 1, 5, 3, 6]  # no vector: last


@pytest.mark.parametrize("title", [
    "Councillors say Mayor Alder risked city security over Orvane as Quint apologises | First Thing",
    "Daily on Energy: How the Alder Falls solvent detonation went",
    "Alder Falls residents prepare for toxic solvent detonation: Morning Rundown",
    "News Wrap: Inspectors report 'zero' airborne solvent in Alder Falls",
])
def test_a_briefing_is_not_read(title):
    arts = [art(1, "a", 0), art(2, "b", 1)]
    arts[1].title = title
    assert picks(arts) == [1]


@pytest.mark.parametrize("title", [
    "The first thing to know about the Alder Falls detonation",
    "Army calls Alder Falls solvent detonation a huge success – as it happened",  # live pages are still read
    "Rafe Collins, guitarist, dies at 65; bandmates pay emotional tribute",
])
def test_one_story_headlines_are_still_read(title):
    arts = [art(1, "a", 0)]
    arts[0].title = title
    assert picks(arts) == [1]


def rows(*items):
    full = [{"who": "", "label": "", "value": "", "text": "", **x} for x in items]
    a = art(1, "a", 0)
    return extract.StoryResult(story=None, picks=[a], skipped=[],
                               articles=[extract.ArticleResult(article=a, items=full)]).rows()


def test_a_figure_of_none_is_checked_as_the_sentence():
    quote = "There were no reports of injuries after the plane ran off the runway"
    text = "There were no reported injuries after the plane ran off the runway."
    r = rows({"kind": "figure", "quote": quote, "text": text, "value": "0", "label": "injuries"})[0]
    assert (r["kind"], r["t"]) == ("unique", text)
    assert verify.check_row(r, "unique", [art(1, "a", 0, text=f"{quote}.")])[0] == "ok"
    # still a figure: the quote doesn't say there were none, it gives a real 0, or the value isn't nothing
    for q, v in (("Injuries were reported after the crash", "0"), ("there were 0 injuries, no more", "0"),
                 ("no fewer than 12 people were hurt", "12")):
        assert rows({"kind": "figure", "quote": q, "text": text, "value": v, "label": "injuries"})[0]["kind"] == "figure"


def test_a_hyphenated_model_name_is_not_a_number():
    article = "The aircraft was an MD-11. It is the second overrun in under 3 months. Under-18s are barred."
    quote = "It is the second overrun in under 3 months"
    arts = [art(1, "a", 0, text=article)]
    row = {"t": "The MD-11 overrun is the second in under 3 months.", "q": {"o": "a", "t": quote}}
    assert verify.check_row(row, "unique", arts)[0] == "ok"
    row = {"t": "The Under-18 overrun is the second in under 3 months.", "q": {"o": "a", "t": quote}}
    assert verify.check_row(row, "unique", arts)[1]["miss"] == ["18"]
    row = {"t": "The MD-80 overrun is the second in under 3 months.", "q": {"o": "a", "t": quote}}
    assert verify.check_row(row, "unique", arts)[1]["miss"] == ["80"]  # not the article's spelling


def test_link_headlines_are_never_shown():
    head = "AIR TRAFFIC CONTROLLERS SUGGEST FAA RULE CHANGE MAY TRIGGER FLIGHT DELAYS"
    assert verify._link_headline(head) and verify._link_headline("FAA ISSUES GROUND DELAY AT CHICAGO O'HARE")
    for kept in ("The FAA issued a ground stop at Miami.", "BREAKING NEWS", "NASA, FEMA, EPA, FAA said."):
        assert not verify._link_headline(kept)
    line = {"a": 1, "f": "text", "s": 0, "e": len(head), "t": head, "o": "a", "q": head, "said": "x"}
    f = {"shared": [], "numbers": [], "unique": [], "dropped": [],
         "claims": [{"who": None, "t": "x", "o": ["a"], "q": {"o": "a", "t": head}, "lines": [line]}]}
    arts = [art(1, "a", 0, text=head)]
    assert verify.line_ok(arts, line) and verify.check_lines(f, arts)["claims"] == []


@pytest.mark.parametrize("text, left", [
    ("Keyvault disclosed it", []), ("3DMark and 8BitDo and 23andMe and 7-Eleven", []),
    ("Keyvault lost 2 tokens on November 19", ["2", "19"]),
    # quantities written into letters stay numbers
    ("a 16GB drive at 10Gbps on 5kWh for 65-Inch screens in the 100th year of the 1980s", ["16", "10", "5", "65", "100", "1980"]),
    ("3M said so; 5GHz, 120Hz, 40GBytes", ["3", "5", "120", "40"]),
    ("killed 31The driver", ["31"]),  # a number run into the next sentence by bad page text
])
def test_digits_that_start_a_name_are_not_numbers(text, left):
    assert verify.nums_in(text) == left


def test_a_figure_of_one_from_a_is_checked_as_the_sentence():
    quote = "Army personnel set off a stockpile of solvent that had degraded"
    text = "The Army detonated a stockpile of solvent that had degraded."
    r = rows({"kind": "figure", "quote": quote, "text": text, "value": "1", "label": "stockpile"})[0]
    assert (r["kind"], r["t"]) == ("unique", text)
    for q in ("Officials said 1 worker was hurt", "Officials said one worker was hurt"):
        r = rows({"kind": "figure", "quote": q, "text": "A worker was hurt.", "value": "1", "label": "hurt"})[0]
        assert r["kind"] == "figure", q


def test_a_morning_rundown_stands_alone():
    assert cluster.stands_alone("Hundreds of flights canceled as storms hit: Morning Rundown")
    assert not cluster.stands_alone("The Harbor Rundown: Phoenix has returned")


def test_a_photo_credit_run_into_a_paragraph_is_cut():
    page = "A beach. —Maren Calloway—AP PhotoLocal residents relax.\nFood waste. —iStock—Getty Images PlusFor millions."
    assert fulltext._CREDIT.sub("\n", page) == "A beach. \nLocal residents relax.\nFood waste. \nFor millions."
    agency = "Forecasters said so.\n—Tomas Reyes—AFP via Getty ImagesThe service sent an advisory."
    assert fulltext._CREDIT.sub("\n", agency) == "Forecasters said so.\n\nThe service sent an advisory."
    kept = "The photo—by Getty Images—was widely shared. He left—Reuters—then returned."
    assert fulltext._CREDIT.sub("\n", kept) == kept


def test_a_caption_credit_run_on_after_its_caption_is_cut():
    page = ("Orvane founder Mara Quint in 2017.Jim Hale/Getty Images\nMara Quint founded it in 1997.\n"
            "Shoppers in Alder Falls, Mass., on Nov. 27.Dev Okafor / AFP via GettyThe association reported more.\n"
            "The inspector general's office said.Sam Ortega/AP\nIt highlighted delays.")
    assert fulltext._CAPTION_CREDIT.sub("\n", page) == (
        "Orvane founder Mara Quint in 2017.\n\nMara Quint founded it in 1997.\n"
        "Shoppers in Alder Falls, Mass., on Nov. 27.\nThe association reported more.\n"
        "The inspector general's office said.\n\nIt highlighted delays.")
    kept = ("A Kestrel/Ipsos poll found support fell. Shares rose.Analysts at Bloomberg Intelligence agreed.\n"
            "He said. Photographers from AP and Getty were there. The U.S./AP agreement holds.")
    assert fulltext._CAPTION_CREDIT.sub("\n", kept) == kept


def test_an_elided_quote_is_found_from_a_later_start():
    body = ("The suspects were held. " + "Police searched the grounds for hours. " * 8
            + "Prosecutors said the suspects, both unhoused, scaled a drainpipe and got in.")
    arts = [art(1, "a", 0, text=body)]
    quote = {"o": "a", "t": "the suspects... scaled a drainpipe and got in"}
    assert verify.verify_quote(arts, quote)
    assert verify.source_line(arts, quote)["t"].startswith("Prosecutors said")  # the tightest fit, one sentence
    # still a splice: out of order, or too far apart
    assert not verify.verify_quote(arts, {"o": "a", "t": "scaled a drainpipe... The suspects were held"})
    assert not verify.verify_quote(arts, {"o": "a", "t": "The suspects were held... scaled a drainpipe"})


def test_the_pronoun_one_is_not_a_number():
    for text in ("The judge ruled it was not a close one.", "It was an easy one, she said."):
        assert verify.nums_in(text) == [], text
    for text in ("The toll is one.", "a total of one", "a one year ban", "only one person"):
        assert verify.nums_in(text) == ["1"], text


def test_one_beside_a_counts_when_it_is_the_same_thing():
    quote = "stealing six pairs of cufflinks and a clock"
    arts = [art(1, "a", 0, text=f"They were charged with {quote}.")]

    def check(t):
        return verify.check_row({"t": t, "q": {"o": "a", "t": quote}}, "unique", arts)[0]

    assert check("stolen items: 6 pairs of cufflinks and 1 clock") == "ok"
    for wrong in ("6 pairs of cufflinks and 1 watch", "1 clock and 1 man", "6 pairs of cufflinks and a clock, count 1"):
        assert check(wrong) == "dropped", wrong


def test_a_day_the_quote_contradicts_keeps_a_row_out_of_matches():
    body = "The men were taken back into custody after court on Wednesday. They were arrested nearby."
    arts = [art(1, "a", 0, text=body)]
    row = {"t": "Police arrested the men on Monday.", "q": {"o": "a", "t": "taken back into custody after court"}}
    assert verify.day_clash(row, arts)
    assert not verify.day_clash({**row, "t": "The men went back into custody Wednesday."}, arts)
    assert not verify.day_clash({**row, "t": "The men went back into custody."}, arts)
    assert not verify.day_clash({**row, "q": {"o": "a", "t": "They were arrested nearby"}}, arts)  # no day there
    vecs = np.ones((2, 2)) / 2 ** 0.5
    assert diff._groups(vecs, ["x", "y"], ["a", "b"], 0.88) == [[0, 1]]
    assert diff._groups(vecs, ["x", "y"], ["a", "b"], 0.88, {0}) == [[0], [1]]


@pytest.mark.parametrize("sentence, name", [
    ("Lead was not found, according to the Environmental Protection Agency.", "Environmental Protection Agency"),
    ("Sentencing is next year, according to the Justice Department.", "Justice Department"),
    ("The Norfolk Constabulary confirmed that two men were arrested.", "Norfolk Constabulary"),
    ("Six people were killed, the U.S. Coast Guard said.", "U.S. Coast Guard"),
    ("“It was fraud,” said Assistant Attorney General Tysen Duva of the Justice Department.",
     "Assistant Attorney General Tysen Duva of the Justice Department"),
    ("Klitschko said missiles struck a mall.", "Klitschko"),  # the article also names him mid-sentence
    # no name: a general word, a first word that proves nothing, or a second speaker
    ("The agency said it is extending deadlines.", None),
    ("The fire was out by noon, according to officials.", None),
    ("Neighbors said they heard a blast.", None),
    ("Flights were stopped, according to Russian data.", None),
    ("Seven were hurt, the Norfolk Constabulary said, while Moscow said it hit drone sites.", None),
    ("The EPA reported no lead, but Widmer noted that risk remains, according to the EPA.", None),
])
def test_a_speaker_the_sentence_names_outright(sentence, name):
    article = f"{sentence} Officials met Mayor Klitschko on Monday. The neighbors stayed home."
    assert verify.named_speaker(sentence, article) == name


def test_one_name_is_not_put_over_two_speakers():
    two = "Seven were hurt, Mayor Vitali Klitschko said, while Moscow said it had struck drone sites."
    assert verify.says("Moscow", two) and verify.other_speaker("Moscow", two)  # the label the first trial showed
    assert verify.other_speaker("EPA", "The EPA reported no lead, but Widmer noted that the risk remains.")
    for who, one in (("Todd Curtis", "Todd Curtis, an expert, said nothing was odd. But he noted that ice is a risk."),
                     ("Blanche", "“No one is above the law,” Blanche said, adding: “none.”"),
                     ("FCC", "The FCC said the ruling was wrong, and added that it would appeal."),
                     ("Mayor Ana Ruiz", "“We are done,” said Mayor Ana Ruiz."),
                     ("Musk", "Musk said it will be built, “and we said so first.”")):
        assert not verify.other_speaker(who, one), one


def shown(body, quote):
    return verify.source_line([art(1, "a", 0, text=body)], {"o": "a", "t": quote})["t"]


def test_a_sentence_from_inside_a_quotation_is_shown_with_the_whole_quotation():
    body = "Police spoke. “Two men were arrested. They remain in custody,” police said. The house was empty."
    whole = "“Two men were arrested. They remain in custody,” police said."
    assert shown(body, "Two men were arrested") == whole  # forward to where it closes
    assert shown(body, "They remain in custody") == whole  # back to where it opens
    straight = 'He wrote. "We will not stop. We will vote again," the union said.'
    assert shown(straight, "We will not stop") == '"We will not stop. We will vote again," the union said.'
    # left as the one sentence: it closes in another paragraph, or too far on
    assert shown("“We will not stop.\nWe will vote again,” they said.", "We will not stop") == "“We will not stop."
    long = "“We will not stop. " + "And we go on and on. " * 40 + "The end,” they said."
    assert shown(long, "We will not stop") == "“We will not stop."
    assert shown("The 6\" pipe broke. Crews came.", "pipe broke") == 'The 6" pipe broke.'
    # a stray closing mark must not pull in the end of the quotation before it
    two = 'She said "no. Never" and left at noon. Then we won."'
    assert shown(two, "Then we won") == 'Then we won."'
    assert not verify._paired("end,” he said. “New one") and verify._paired("“One.” Two. “Three.”")


def test_a_price_note_does_not_end_a_sentence():
    body = "- Vantor Watch 3: from $209 (Reg. $279)\n- Pico Buds 5: $99"
    assert shown(body, "Vantor Watch 3") == "- Vantor Watch 3: from $209 (Reg. $279)"


def test_a_followed_story_is_read_from_its_newest_day_once_two_outlets_are_in_it():
    """"Has it moved?" (pipeline/refresh.py): the story's news moved on with fewer outlets than its first day had."""
    first = [art(1, "a", 0), art(2, "b", 1), art(3, "c", 2), art(4, "d", 3)]
    assert picks(first + [art(5, "a", 50)], latest=True) == [4, 3, 2, 1]  # one outlet later: not a development yet
    moved = first + [art(5, "a", 50), art(6, "e", 52)]
    assert picks(moved) == [4, 3, 2, 1]                 # a run that doesn't follow it still reads the busiest day
    assert picks(moved, latest=True) == [6, 5]          # followed: what the story is about now
    assert picks(moved, latest=True, e=True) == [4, 3, 2, 1]  # an unreadable outlet doesn't count toward the two


def test_a_date_is_not_a_figure():
    quote = "South Carolina votes first on Jan. 22, 2028, followed by Nevada"
    sentence = "South Carolina votes first on Jan. 22, 2028."
    date = {"kind": "figure", "quote": quote, "text": "The primary opens on Jan. 22, 2028.", "value": "Jan. 22, 2028",
            "label": "first primary"}
    # another sentence has the date: the figure is left out; none has it: its own sentence is shown
    assert [r["t"] for r in rows({"kind": "fact", "quote": "South Carolina votes first", "text": sentence}, date)] == [sentence]
    assert [(r["kind"], r["t"]) for r in rows(date)] == [("unique", date["text"])]
    assert rows({**date, "text": "Jan. 22, 2028"}) == []
    # a count that looks like a year stays a figure
    count = {"kind": "figure", "quote": "2000 people", "text": "2000 people came.", "value": "2000", "label": "people"}
    assert rows(count)[0]["kind"] == "figure"


def test_a_headline_with_no_body_gives_one_fact():
    items = [{"kind": "fact", "quote": "a", "text": "First."}, {"kind": "fact", "quote": "b", "text": "Second."}]
    full = [{"who": "", "label": "", "value": "", **x} for x in items]
    for text, kept in (("", 1), ("A body that says more.", 2)):
        a = art(1, "a", 0, text=text)
        got = extract.StoryResult(story=None, picks=[a], skipped=[],
                                  articles=[extract.ArticleResult(article=a, items=full)]).rows()
        assert len(got) == kept

