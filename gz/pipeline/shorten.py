"""Whether a written sentence is a true shortening of one line an outlet printed (rule 11: nothing the model writes is
shown on its say-so).

`fails(text, line)` gives the reason it is not, or "". `overtaken` tells a line the story has since moved on from. Every number, name, quoted word and content word must be in the
line; a negation, a hedge, a condition and a source must stay; a claim keeps its speaker; and something still to come,
or near a place, is not told as done, or as at it. Both sides are put in one spelling first ("Dec. 6" and "December 6",
"$5bn" and "$5 billion", "fell" and "falls"), so a sentence is not refused for how it is written. Wordings count as
one only when they say the same or less: never a stronger word, a new event or a new speaker.
"""
from __future__ import annotations

import re
from collections.abc import Sequence

from .verify import _fold, _lacking, other_speaker, says

MAX_WORDS = 40

_WORD = re.compile(r"[A-Za-z][A-Za-z'’\-]*")
# Words that join facts, not facts: a sentence may use them though its line does not. Hedges and negations are
# here too; their own rule (_HEDGE, _NEG) decides them.
JOINERS = frozenset("""
a an the and or but nor so yet for of to in on at by from with without into onto over under after before during
while as than then that this these those there here it its it's they them their he him his she her we our you your
i is are was were be been being has have had do does did will would can could may might must shall should also
not no never who whom whose which what when where why how all any both each more most some such only just about
up out off again once said says say saying told tell according claimed claims alleged added adds stated
states noted announced reported report reports though although however including like other
""".split())
_ATTRIB = re.compile(r"\b(?:said|says|say|told|tells|according to|per|claimed|claims|claim|claiming|alleged|alleges|"
                     r"alleging|accused|accuses|accusing|stated|states|announced|announces|added|adds|noted|notes|"
                     r"argued|argues|warned|warns|insisted|insists|denied|denies|wrote|writes|reported|reports|stating|"
                     r"saying|called|calling|calls|urged|urges|urging)\b", re.I)
_NEG = re.compile(r"\b(?:not|no|never|none|nobody|neither|nor|without|declined|denied|denies)\b|n[’']t\b", re.I)
_HEDGE = re.compile(r"\b(?:could|may|might|reportedly|allegedly|alleged|believed|likely|possibly|possible|suspected|"
                    r"expected|would|if|unconfirmed|appears?|apparently|potential|potentially|seems?|seemingly)\b", re.I)
# The line says where its fact comes from; a sentence that keeps the fact must keep that it was said or reported.
_SOURCED = re.compile(r"\b(?:according to|said|says|told|reported|reports|reportedly)\b", re.I)
_QUOTED = re.compile(r"[“\"]([^“”\"]{3,})[”\"]")
_SUFFIX = re.compile(r"(?:'s|’s|ies|es|s|ed|ing|ly)$")


def _stem(w: str) -> str:
    w = w.lower().replace("’", "'").strip("'-")
    cut = _SUFFIX.sub("", w)
    return (cut if len(cut) >= 3 else w).rstrip("e")


def words(t: str) -> list[str]:
    return [w.strip("'-") for w in _WORD.findall(t.replace("’", "'")) if w.strip("'-")]


def names(t: str) -> list[str]:
    """Capitalised words and acronyms, each part of a hyphenated name on its own, minus a possessive. The first
    word counts too, unless it is a joining word ("The", "After")."""
    out = []
    for i, w in enumerate(words(t)):
        for part in w.split("-"):
            part = re.sub(r"['’]s?$", "", part)
            if not part or not part[0].isupper():
                continue
            if i == 0 and part.lower() in JOINERS:
                continue
            out.append(part)
    return out


def verbatim(text: str, line_text: str) -> bool:
    """The sentence is the line's own words, ignoring case, punctuation and quote marks. A headline shown whole is
    the outlet's text; one that is shortened or rewritten as prose is refused ("headline used as prose")."""
    norm = lambda t: re.sub(r"[^0-9a-z]", "", t.lower().replace("\u2019", "'").replace("\u201c", '"')  # noqa: E731
                            .replace("\u201d", '"'))
    return bool(norm(text)) and norm(text) == norm(line_text)


def _kept_without(rx: re.Pattern, src: str, t: str) -> bool:
    """Whether the sentence keeps a word the line negates or hedges ("not due", "could threaten") but none of the
    line's negations or hedges: the first content word after each one in the line is what it governs. A sentence
    that leaves out the whole negated or hedged part passes."""
    if rx.search(t):
        return False
    mine = {_stem(w) for w in words(t)}
    for m in rx.finditer(src):
        after = [w for w in words(src[m.end():]) if w.lower() not in JOINERS][:1]
        if after and _stem(after[0]) in mine:
            return True
    return False


def _starts_one(name: str, words: set[str]) -> bool:
    """"Iran" for "Iranian": a name of four letters or more that a word of the line starts with."""
    return len(name) >= 4 and any(w.startswith(name) for w in words)


def keeps_speaker(text: str, line: dict) -> bool:
    if not _ATTRIB.search(text):
        return False
    for who in filter(None, line.get("who", "").split(" · ")):
        if says(who, text):
            return True
        # A place qualifier can belong to the subject. Require the full qualified speaker in both sentences.
        qualified = rf"(?<![\w'-]){re.escape(who)} of [A-Z][\w'’-]*(?: [A-Z][\w'’-]*){{0,3}}"
        for name in re.findall(qualified, line["t"]):
            if (says(name, line["t"], allow_surname=False) and says(name, text, allow_surname=False)
                    and not other_speaker(name, text)):
                return True
    return False


# ── one spelling for both sides ─────────────────────────────────────────────

_MONTHS = dict(zip("jan feb mar apr jun jul aug sep sept oct nov dec".split(),
                   "January February March April June July August September September October November December".split(),
                   strict=True))
_UNITS = {"k": "thousand", "m": "million", "mn": "million", "b": "billion", "bn": "billion", "t": "trillion",
          "tn": "trillion"}
CALENDAR = {m.lower() for m in _MONTHS.values()} | set(
    "may monday tuesday wednesday thursday friday saturday sunday".split())
_MONTH = r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec"


def norm(t: str) -> str:
    for a, b in (("\u00a0", " "), ("\u202f", " "), ("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("–", "-"), ("‑", "-")):
        t = t.replace(a, b)
    t = re.sub(r"'([A-Z][^'\"]{2,60}?),?'(?=[\s,.;:)]|$)", r'"\1"', t)  # a title in single quotes
    t = re.sub(rf"\b({_MONTH})\b\.?(?=\s+\d)|(?<=\d )\b({_MONTH})\b\.?", lambda m: _MONTHS[(m[1] or m[2]).lower()], t)
    t = re.sub(r"\b([A-Z])\.([A-Z])\.(?:([A-Z])\.)?", lambda m: m[1] + m[2] + (m[3] or ""), t)  # U.S. is US
    for name, short in ((r"(?:the )?United States", "US"), ("United Kingdom", "UK"), ("European Union", "EU"),
                        ("United Nations", "UN")):
        t = re.sub(rf"\b{name}\b", short, t)
    t = re.sub(r"([$€£¥]\s?\d[\d,.]*)\s?(bn|mn|tn|[KkMmBbTt])\b", lambda m: f"{m[1]} {_UNITS[m[2].lower()]}", t)
    t = re.sub(r"\b(\d[\d,.]*)\s?(bn|mn|tn|M|B)\b", lambda m: f"{m[1]} {_UNITS[m[2].lower()]}", t)
    t = re.sub(r"\bcan't\b|\bcan not\b", "cannot", t)
    t = re.sub(r"\b[Aa]rtificial[- ][Ii]ntelligence\b", "AI", t)
    return re.sub(r"\s?(?:percent|per cent)\b", "%", t)


# The forms of irregular words, the plain one first.
_FORMS = [g.split() for g in (
    "fall fell fallen", "rise rose risen", "win won", "run ran", "take took taken", "make made", "come came",
    "go went gone", "hold held", "lead led", "lose lost", "buy bought", "sell sold", "pay paid", "send sent",
    "build built", "find found", "leave left", "keep kept", "meet met", "break broke broken", "write wrote written",
    "speak spoke spoken", "grow grew grown", "draw drew drawn", "begin began begun", "give gave given",
    "become became", "see saw seen", "know knew known", "shoot shot", "strike struck", "fight fought",
    "bring brought", "think thought", "teach taught", "seek sought", "catch caught", "choose chose chosen",
    "drive drove driven", "steal stole stolen", "wear wore worn", "throw threw thrown", "fly flew flown",
    "show shown", "understand understood", "withdraw withdrew withdrawn", "arise arose", "spend spent", "lay laid",
    "feel felt", "mean meant", "sue suing sued", "die died dying", "lie lying", "child children", "woman women",
    "man men", "person people")]
_PLAIN = {w: g[0] for g in _FORMS for w in g}
_SAME = [g.split() for g in (
    "understand comprehend", "film movie", "tv television", "about roughly approximately around", "nearly almost",
    "buy purchase acquire", "child kid youngster", "phone smartphone handset", "company firm", "start begin commence",
    "us american america", "uk british britain", "russia russian", "china chinese", "israel israeli", "france french",
    "germany german", "cyberattack cyber-attack", "last final", "home house", "injure wound", "car automobile",
    "help aid assist", "show reveal", "use utilize", "more additional", "allow let permit enable", "need require",
    "get receive", "ex former", "fall plummet plunge slump tumble sink slide drop decline decrease",
    "rise surge soar jump climb spike increase")]


def _root(w: str) -> str:
    return re.sub(r"y$", "i", _stem(_PLAIN.get(w, w)))


_GROUP = {_root(w): "=" + g[0] for g in _SAME for w in g}


def key(w: str) -> str:
    """One key for a word's forms and its plain synonyms."""
    r = _root(re.sub(r"'s?$", "", w.lower().strip("'-")))
    return _GROUP.get(r, r)


def _have(source: str) -> set[str]:
    ws = words(source)
    out = {key(w) for w in ws} | {key(p) for w in ws for p in w.split("-") if p}
    out |= {key(w.replace("-", "")) for w in ws if "-" in w}
    return out | {key(a + b) for a, b in zip(ws, ws[1:], strict=False) if a.islower() and b.islower()}


def _in(w: str, have: set[str]) -> bool:
    return key(w) in have or key(w.replace("-", "")) in have or (
        "-" in w and all(key(p) in have or p.lower() in JOINERS for p in w.split("-") if p))


# ── what the story's other lines may lend a sentence ────────────────────────

def _runs(t: str) -> list[list[str]]:
    """Capitalised words standing side by side: "Microsoft President Brad Smith"."""
    out: list[list[str]] = []
    now: list[str] = []
    for tok in [*re.findall(r"[A-Za-z][\w'-]*|[^\sA-Za-z]+", norm(t)), "."]:
        if tok[0].isalpha() and tok[0].isupper() and tok.lower() not in CALENDAR:
            now.append(re.sub(r"'s?$", "", tok).lower())
            continue
        if len(now) > 1:
            out.append([w for w in now if w not in JOINERS])
        now = []
    return out


def full_names(lines: Sequence[dict]) -> dict[str, set[str]]:
    """The names the story's body lines put beside each name: {smith: {brad, president, microsoft}}."""
    out: dict[str, set[str]] = {}
    for x in lines:
        for run in _runs(x["t"]) if x.get("f") != "title" else []:
            for w in run:
                out.setdefault(w, set()).update(set(run) - {w})
    return out


_VERB = re.compile(r"(?:is|are|was|were|has|have|had|will|would|can|could|may|might|said|says|[a-z]{3,}ed)$")


def with_commas(text: str, line: dict) -> str:
    """The sentence with the commas its line has between the same two words: a model may leave them out ("rescind void
    and nullify"). Not before a verb: that comma closes an aside the sentence may have left out. Not beside
    quoted speech ("called it, “a joke,” and"), whose marks may be gone; a quoted title, in capitals, keeps its commas."""
    bare = lambda w: w.strip("\"“”'‘’,.;:()").lower()  # noqa: E731
    src, ws = line["t"].split(), text.split()
    pairs: dict[tuple[str, str], set[bool]] = {}
    for a, b in zip(src, src[1:], strict=False):
        pairs.setdefault((bare(a), bare(b)), set()).add(
            bool(re.search(r"(?:,|[A-Z][\w'’-]*,[”\"]|\d,[”\"])$", a)) and not re.match(r"[“\"'‘][a-z]", b))
    return " ".join([f"{a}," if a[-1].isalnum() and pairs.get((bare(a), bare(b))) == {True} and not _VERB.match(bare(b)) else a
                     for a, b in zip(ws, ws[1:], strict=False)] + ws[-1:])


def shared_nouns(lines: Sequence[dict]) -> frozenset[str]:
    """Plain nouns two or more of the story's outlets write after an article ("the outage")."""
    by: dict[str, set[str]] = {}
    for x in lines:
        for m in re.finditer(r"\b(?:[Tt]he|[Aa]n?|[Tt]his|[Ii]ts)(?: [\w'-]+)? ([a-z]{4,})\b", norm(x["t"])):
            by.setdefault(key(m[1]), set()).add(x["o"])
    return frozenset(k for k, outlets in by.items() if len(outlets) >= 2)


# ── a source put back ───────────────────────────────────────────────────────

_CREDIT = re.compile(
    r",[\"”]? ((?:the |The )?[A-Z][^,;:“”\"]{1,70}? (?:said|says|reported|reports|wrote|writes|announced)|"
    r"(?:the |The )?[A-Z][^,;:“”\"]{1,60}? told [A-Z][^,;:“”\"]{1,40}?)"
    r"(?: (?:on )?(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day)?(?: (?:morning|afternoon|evening|night))?"
    r"(?: in an? [a-z ]{4,40})?\.?$")
_REPORTS = re.compile(r"^((?:The )?[A-Z][\w.&'’-]*(?: [A-Z][\w.&'’-]*){0,4}) (reports|reported|says) that\b")
_LEADING = re.compile(r"^(?:According to|As reported by) ([^,“”\"]{2,60}),")


def credited(text: str, line: dict) -> str | None:
    """The sentence with the line's own source put back at its end ("…, the National Association of Realtors said")."""
    src, body = " ".join(line["t"].split()), text.rstrip().rstrip(".")
    if m := _CREDIT.search(src):
        return f"{body}, {m[1][:1].lower() + m[1][1:] if m[1].startswith('The ') else m[1]}."
    if m := _REPORTS.match(src):
        return f"{body}, {m[1]} {m[2]}."
    if m := _LEADING.search(src):
        return f"{body}, according to {m[1]}."
    return None


# ── what a shortening may not change ────────────────────────────────────────

_TO_COME = set("will would 'll shall to when if should must may might could can cannot won't wouldn't".split())
_MADE_TO = set("forced forcing caused causing led leading prompted prompting managed helped".split())
_PAST = {w for g in _FORMS for w in g[1:2] if g[0] in set(
    "fall rise win run take make come go hold lead lose buy sell pay send build leave keep meet break grow draw begin "
    "give become shoot strike bring seek choose steal withdraw spend".split())} | {"got", "faced"}
_THEN = re.compile(r", when\b")  # "on Monday, when teams sent it": it happened
_TOKEN = re.compile(r"[\w'-]+")


def _past(w: str) -> bool:
    w = w.lower()
    return w in _PAST or len(w) > 4 and w.endswith("ed") and not w.endswith("eed")


def _to_come(ws: list[str], i: int, n: int, but: tuple[str, ...] = ()) -> bool:
    """Whether word i is only to come: "will", "may" or "when" within n words before it, or "to" right before it."""
    near = [w.lower() for w in ws[max(0, i - n):i]]
    if near[-1:] == ["to"] and {w.lower() for w in ws[max(0, i - 9):i]} & _MADE_TO:
        return False  # "forced the airline to cancel": it happened
    return bool(set(near) & (_TO_COME - {"to", *but})) or near[-1:] == ["to"] or near[-2:] == ["to", "be"]


def not_yet(t: str, src: str) -> bool:
    """A past-tense word the line has only for something still to come: "A judge sentenced him" from "when a judge
    sentences him in October"."""
    a, b = _TOKEN.findall(t), _TOKEN.findall(_THEN.sub(", ", src))
    for i, w in enumerate(a):
        if not _past(w) or _to_come(a, i, 4):
            continue
        at = [j for j, q in enumerate(b) if key(q) == key(w)]
        happened = any(_past(b[j]) and not _to_come(b, j, 3, ("when",)) for j in at)
        if at and not happened and any(_to_come(b, j, 4) for j in at):
            return True
    return False


_CLAUSE = re.compile(r"\b(?:when|if|whether|until|unless|once|before|should|forcing|allowing|causing|requiring|ordering|"
                     r"letting|urging|asking)$", re.I)


def from_clause(t: str, src: str) -> bool:
    """The sentence opens on two words the line has only right after "when", "if" or "forcing"."""
    src, first = _THEN.sub(", ", src), _TOKEN.findall(t.lower())[:2]
    if len(first) < 2:
        return False
    at = [m.start() for m in re.finditer(r"\b" + r"\W+".join(map(re.escape, first)) + r"\b", src.lower())]
    return bool(at) and all(_CLAUSE.search(src[:i].rstrip()) for i in at)


_BESIDE = re.compile(r"\b(?:adjacent to|next to|near|outside|close to|off)\b(?: (?:of|the|its|a|an))*"
                     r"((?: [\w'-]+){1,3})", re.I)


def moved(t: str, src: str) -> bool:
    """"near X" in the line, "at X" or "in X" here."""
    if _BESIDE.search(t):
        return False
    places = [next((w for w in m[1].split() if w[:1].isupper()), "") for m in _BESIDE.finditer(src)]
    return any(p and re.search(rf"\b(?:at|in|inside|on)\b(?: [\w'-]+){{0,3}} {re.escape(p)}\b", t) for p in places)


# ── how much, who, and what has happened since ──────────────────────────────

_ABOUT = {p: kind for kind, ps in {
    "nearly": "nearly|almost|just under|close to", "about": "about|roughly|approximately|around|some|an estimated|estimated",
    "more": "more than|over|above|upwards of|north of|exceeding", "least": "at least|no fewer than|a minimum of",
    "most": "up to|as many as|as much as|as high as|at most|no more than", "less": "less than|fewer than|under|below",
    "average": "an average of"}.items() for p in ps.split("|")}
_COUNT = "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|half|a dozen|dozens"
_AMOUNT = re.compile(
    rf"(?:\b(?P<about>{'|'.join(sorted(_ABOUT, key=len, reverse=True))}) )?(?P<n>[$€£¥]?\s?\d[\d,.]*\d|[$€£¥]?\d|\b(?:{_COUNT})\b)"
    r"(?P<unit> (?:thousand|million|billion|trillion|years?|months?|weeks?|days?|hours?|decades?)\b)?", re.I)
_FIXED = re.compile(r"\b(?:the|a|an|its|his|her|their|this|that|these|those|another|every|all)$", re.I)


def _amounts(t: str) -> list[tuple[re.Match, tuple[str, str], str]]:
    """Each amount of a text in one spelling, with what the text says of it: "" when it is given as exact."""
    out = []
    for m in _AMOUNT.finditer(t):
        unit = (m["unit"] or "").strip().lower().rstrip("s")
        about = (m["about"] or "").lower()
        if about in ("over", "under", "about", "around") and unit in ("year", "month", "week", "day", "hour", "decade"):
            continue  # "over 10 years" is a time span as often as a limit
        out.append((m, (m["n"].replace(" ", "").lower(), unit), _ABOUT.get(about, "")))
    return out


def with_limits(text: str, line: dict) -> str:
    """The sentence with the "nearly", "at least" or "up to" its line has before the same amount put back."""
    said: dict[tuple[str, str], set[str]] = {}
    for m, amount, kind in _amounts(norm(line["t"])):
        said.setdefault(amount, set()).add((m["about"] or "").lower() if kind else "")
    for m, amount, kind in reversed(_amounts(text)):
        words_ = said.get(amount, set())
        if kind or len(words_) != 1 or "" in words_ or _FIXED.search(text[:m.start("n")].rstrip()):
            continue
        n, start = m["n"].lstrip(), m.end("n") - len(m["n"].lstrip())
        put = next(iter(words_))
        if not text[:start].strip():
            put, n = put[0].upper() + put[1:], n[0].lower() + n[1:]
        text = f"{text[:start]}{put} {n}{text[m.end('n'):]}"
    return text


def amount_changed(t: str, src: str) -> bool:
    """"$1.4 trillion" where the line has "nearly $1.4 trillion", or the other way round."""
    said: dict[tuple[str, str], set[str]] = {}
    for _, amount, kind in _amounts(src):
        said.setdefault(amount, set()).add(kind)
    return any(amount in said and kind not in said[amount] for _, amount, kind in _amounts(t))


OPEN = "name the line leaves open"
_IT = {"it", "him", "her", "them", "he", "she", "they"}
_AUX = set("is are was were has have had will would also now be been".split())


def misplaced_name(t: str, src: str) -> bool:
    """A name written where the line has only "it" or "they", though the line first gives that name later: "trailing
    Dune 3" from "trailing it … against Dune 3". A name given before may be what it stands for."""
    a, b = _TOKEN.findall(t), _TOKEN.findall(src)
    low = [re.sub(r"'s$", "", w.lower()) for w in b]

    def wrong(verb: str, name: str, step: int) -> bool:
        at = [j for j, w in enumerate(b) if key(w) == key(verb)]
        beside = []
        for j in at:
            k = j + step
            while 0 <= k < len(b) and (low[k] in ("the", "a", "an") if step > 0 else low[k] in _AUX):
                k += step
            beside.append((k, low[k] if 0 <= k < len(b) else ""))
        if not any(w in _IT for _, w in beside) or any(w not in _IT for _, w in beside):
            return False
        return name in low and low.index(name) > min(k for k, _ in beside)

    for i, w in enumerate(a):
        name = re.sub(r"'s$", "", w.lower())
        if not w[0].isupper() or name in CALENDAR or name in JOINERS:
            continue
        j = i - 1
        while j >= 0 and a[j].lower() in ("the", "a", "an"):
            j -= 1
        if j >= 0 and a[j].islower() and a[j] not in JOINERS and wrong(a[j], name, 1):
            return True
        j = i + 1
        while j < len(a) and a[j].lower() in _AUX:
            j += 1
        if j < len(a) and a[j].islower() and a[j] not in JOINERS and wrong(a[j], name, -1):
            return True
    return False


_MAY = re.compile(r"([a-z][\w-]{3,}) (?:could|may|might)\b")


def made_certain(t: str, src: str) -> bool:
    """The sentence keeps the thing the line says only "might" be, and drops the "might": "called for a new agency"
    from "claiming that a new agency might be needed"."""
    if _HEDGE.search(t):
        return False
    mine, have = {key(w) for w in words(t)}, [key(w) for w in words(src)]
    return any(m[1] not in JOINERS and key(m[1]) in mine and have.count(key(m[1])) == 1 for m in _MAY.finditer(src))


_PLAN = re.compile(r"(?:\bwill|'ll|\b(?:is|are|was|were) (?:expected|set|due|scheduled|poised|preparing|planning|about) to|"
                   r"\b(?:plans|expects|intends) to)\b(?: (?:be|also|now|then|formally|officially))*", re.I)
_CALLED_OFF = {key(w) for w in "miss skip cancel postpone scrap abandon".split()}
# Not single events: "lets schools opt out" and "will let schools opt out" are the same news.
_ONGOING = {key(w) for w in "let block serve produce retain keep remain include feature star use continue have be need show "
                            "offer support run work co-chair".split()}
_MIGHT = {"may", "might", "could", "would", "should", "if"}
_NOT = {"not", "never", "won't", "cannot", "isn't", "doesn't", "didn't", "wouldn't"}


def overtaken(text: str, later: Sequence[str]) -> bool:
    """Whether a line tells as still to come what the story's later lines or headlines tell as done, or called off:
    "is expected to sign the farm bill" beside "Trump signs farm bill", "will attend the service" beside "to miss
    Christmas service". Both must name the same doer and the same thing."""
    t = norm(text)
    m = _PLAN.search(t)
    if not m or _NEG.search(t[m.start():m.end() + 5]):
        return False
    content = lambda ws: [key(w) for w in ws if w.lower() not in JOINERS and w.lower() not in CALENDAR]  # noqa: E731
    before = _TOKEN.findall(re.split(r"[.;:] ", t[:m.start()])[-1])[-6:]
    after = _TOKEN.findall(re.split(r"[.;:]", t[m.end():])[0])[:12]
    if not before or not after:
        return False
    verb, who, what = key(after[0]), set(content(before)), content(after[1:])
    numbers = {w for w in after if w[0].isdigit()}
    if not who or not what or verb in _ONGOING:
        return False
    for h in later:
        b = _TOKEN.findall(norm(h))
        for p, w in enumerate(b):
            off = key(w) in _CALLED_OFF - {verb} and b[p + 1:p + 2] != ["out"] \
                and not {x.lower() for x in b[max(0, p - 3):p]} & (_NOT | _MIGHT) or \
                key(w) == verb and bool({x.lower() for x in b[max(0, p - 3):p]} & _NOT)
            done = key(w) == verb and not off and (_past(w) or re.search(r"[^'s]s$", w)) and not _to_come(b, p, 4)
            if not (off or done) or not who & set(content(b[max(0, p - 6):p])):
                continue
            rest = b[p + 1:p + 11]
            if "ahead" in rest:
                continue
            theirs = {x for x in rest if x[0].isdigit()}
            if numbers and theirs and not numbers & theirs:
                continue
            same = set(what) & set(content(rest))
            if len(same) >= 2 or done and what[0] in same:
                return True
    return False


_CUT = re.compile(r"\b(?:v|vs|Mr|Mrs|Ms|Dr|No|St|Sen|Rep|Gov|Gen|Lt|Prof|Sgt|Col)\.?$")


_ENDS = re.compile(r"[.!?][”\"'’)]*$")
_I = re.compile(r"\b(?:I|[Mm]e|[Mm]y|[Mm]yself|[Ww]e|[Oo]ur|[Oo]urs)\b")


def first_person(t: str) -> bool:
    """"I", "me" or "our" outside quote marks: the reader can't tell whose words they are."""
    return bool(_I.search(re.sub(r"[“\"][^“”\"]*[”\"]", "", t)))


def broken(t: str) -> bool:
    """No end to the sentence, one cut off at an abbreviation ("Louisiana v."), or a quote mark or bracket without its
    pair."""
    return not _ENDS.search(t.rstrip()) or bool(_CUT.search(t.rstrip())) or t.count('"') % 2 == 1 or t.count("“") != t.count("”") \
        or t.count("(") != t.count(")")


def in_order(text: str, src: str) -> float:
    """The share of the sentence's content words the line has in the same order."""
    a, b = ([key(w) for w in words(norm(q)) if w.lower() not in JOINERS] for q in (text, src))
    row = [0] * (len(b) + 1)
    for x in a:
        prev = 0
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], prev + 1 if x == y else max(row[j], row[j - 1])
    return row[-1] / max(1, len(a))


# A dateline or bullet that opens an outlet's line.
DATELINE = re.compile(r"^(?:[A-Z][A-Z .,'-]{2,40}(?:\([A-Z]+\))?\s*[—–-]+\s*|[-•·]\s+|(?:WATCH|UPDATE|BREAKING|NEW):\s*)")
# A source line can contain periods in abbreviations and decimal amounts before "until".
_NOT_UNTIL = re.compile(r"(?:n['’]t|\bnot|\bcannot)\b[^;!?]*\buntil\b", re.I)
_TRAILING_CONTEXT = re.compile(r", (?:after|following|which|where)\b", re.I)


def changed_time_bound(text: str, source: str) -> bool:
    """Preserve the whole statement through the date. Only a trailing aside may be cut."""
    if not _NOT_UNTIL.search(source):
        return False

    def wording(s: str) -> str:
        s = DATELINE.sub("", " ".join(s.split()))  # the outlet's own sentence is shown without it
        return s.casefold().replace("’", "'").removesuffix(".")

    whole, kept = wording(source), wording(text)
    if kept == whole:
        return False
    if not whole.startswith(kept) or not _NOT_UNTIL.search(kept):
        return True
    # A bare comma can still be inside a date ("June 18, 2031") or introduce a condition.
    tail = whole[len(kept):]
    return not _TRAILING_CONTEXT.match(tail) or bool(_UNLESS.search(tail) or _SOURCED.search(tail))


_UNLESS = re.compile(r"\b(?:unless|except(?: if| when)?|only if|provided that|as long as)\b", re.I)
_LIMIT = re.compile(r"\b(?:based on|solely|merely|just because|simply because)\b", re.I)  # after a "not": what it is limited to
_RULES = re.compile(r"\b(?:would|will|must|can|cannot|may|ban|bans|banned|require[sd]?)\b")
_TOLD = re.compile(r"\b(?:reports?|reported|reportedly|according to|says?|said)\b", re.I)
# Words a sentence may add beyond its line: joining words, and these, which add no fact.
_FREE = JOINERS | {"between", "among", "ones", "cannot", "still"}


def fails(text: str, line: dict, near: dict[str, set[str]] | None = None, nouns: frozenset[str] = frozenset()) -> str:
    """Why this sentence may not be shown as a shortening of `line`, or "" if it may. `near` (full_names) and `nouns`
    (shared_nouns) let it give a name in full, or write "the outage" for "the disruption", as the story's other lines
    do."""
    t0 = " ".join(text.split())
    if not t0:
        return "empty"
    if len(t0.split()) > MAX_WORDS:
        return "too long"
    if broken(t0):
        return "cut off"
    t, src = norm(t0), norm(line["t"])
    source = src + (f"\n{norm(line['who'])}" if line.get("who") else "")  # a claim's speaker, as the model was shown it
    if _lacking(t, src, False) and _lacking(t0, line["t"], False):
        return "number not in its line"
    low = {re.sub(r"'s?$", "", w.lower()) for w in words(source)}
    low |= {p for w in low for p in w.split("-")}
    have, fuller = _have(source), set()
    given = {q.lower() for q in names(source)}
    for n in names(t):
        name = n.lower()
        if name in low or _starts_one(name, low) or (_in(n, have) and (not n[1:].islower() or name not in (near or {}))):
            continue
        # A fuller form of a name the line has ("Andrew Watt" for "Watt"): beside it here, and in another outlet's line.
        mine = [set(r) for r in _runs(t) if name in r]
        if near and name not in CALENDAR and mine and all(any(w in given and name in near.get(w, ()) for w in r) for r in mine):
            fuller.add(name)
            continue
        return "name not in its line"
    if any(_fold(q.strip())[0].strip(" .,;:") not in _fold(src)[0] for q in _QUOTED.findall(t)):
        return "quote not in its line"
    miss = [w for w in words(t) if w.lower() not in _FREE and not _in(w, have)
            and re.sub(r"'s?$", "", w.lower()) not in fuller]
    if miss and not (len(miss) == 1 and miss[0].islower() and key(miss[0]) in nouns and re.search(
            rf"\b(?:[Tt]he|[Tt]his|[Ii]ts)(?: [\w'-]+)? {re.escape(miss[0])}\b", t)):
        return "word not in its line"
    if from_clause(t, src) or not_yet(t, src):
        return "not said to have happened"
    if moved(t, src):
        return "place changed"
    if _NEG.search(t) and not _NEG.search(src):
        return "negation added"
    if _HEDGE.search(t) and not _HEDGE.search(src):
        return "hedge added"
    if changed_time_bound(t0, line["t"]):
        return "time bound changed"
    if _kept_without(_NEG, src, t):
        return "negation dropped"
    if _kept_without(_HEDGE, re.sub(r"\beven if\b", "", src), t):
        return "hedge dropped"
    if made_certain(t, src):
        return "hedge dropped"
    if amount_changed(t, src):
        return "amount changed"
    if misplaced_name(t, src):
        return OPEN
    if _UNLESS.search(src) and not _UNLESS.search(t) and _RULES.search(t):
        return "condition dropped"
    if _NEG.search(t) and _LIMIT.search(src) and not _LIMIT.search(t):
        return "condition dropped"
    if first_person(t0):
        return "whose words is lost"
    if _REPORTS.match(line["t"]) and not _TOLD.search(t):
        return "attribution dropped"
    if line.get("k") == "claim" and not keeps_speaker(t0, line):
        return "claim written as fact"
    if _SOURCED.search(src) and not (_ATTRIB.search(t) or re.search(r"\breportedly\b", t, re.I)):
        return "attribution dropped"
    return ""
