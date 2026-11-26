"""Made-up data for the fetch and pipeline tests where demo/ isn't present (it stays on one computer).

Every outlet, place, person and event here is invented. The shape is demo/data.js's, so the same loader reads it.
`CASE` names what those tests point at, once for the demo and once for this, so both run the same assertions.
"""
from __future__ import annotations


def _article(aid, feed, time, story, headline, text):
    return {"id": aid, "f": feed, "t": time, "h": headline, "link": f"https://www.{feed}.example.test/{aid}",
            "img": f"https://img.{feed}.example.test/{aid}.jpg", "q": "P", "text": text, "s": story}


def _row(outlet, text, quote):
    return {"t": text, "o": [outlet], "q": {"o": outlet, "t": quote}}


def _claim(outlet, who, text, quote):
    return {**_row(outlet, text, quote), "who": who, "kind": "attributed"}


def _figure(outlet, value, quote):
    return {"v": value, "o": [outlet], "q": {"o": outlet, "t": quote}}


def _facts(unique=(), claims=(), numbers=(), dropped=()):
    return {"shared": [], "numbers": list(numbers), "unique": list(unique), "claims": list(claims),
            "dropped": list(dropped)}


def _feed(fid, folder, name, kind, **more):
    return {"id": fid, "name": name, "domain": f"{fid}.example.test", "url": f"https://www.{fid}.example.test/rss",
            "folder": folder, "type": kind, "country": "US", "health": "ok", "note": "", **more}


FEEDS = [
    _feed("harbor", "news", "Harbor Gazette", "Newspaper"),
    _feed("valley", "news", "Valley Courier", "Newspaper"),
    _feed("tideline", "news", "Tideline Report", "Digital"),
    _feed("ledger", "news", "Northgate Ledger", "Newspaper"),   # paywalled
    _feed("meridian", "news", "Meridian Video", "Broadcast", video=True),
    _feed("circuit", "tech", "Circuit Notes", "Digital"),
    _feed("bytewell", "tech", "Bytewell", "Digital"),
    _feed("stackpost", "tech", "Stackpost", "Digital"),
]

ARTICLES = [
    # the flood: figures differ, a paywalled and a video outlet
    _article(1, "harbor", "06:10", "n-flood", "Quillan River flood forces evacuations in Alder Falls",
             "The Quillan River flood forced evacuations in Alder Falls early Monday after the water topped the levee "
             "near Mill Road. Officials said 240 homes were evacuated before sunrise. The county opened a shelter at "
             "Alder Falls High School and asked residents to stay away from the low bridges. Bus service on the east "
             "side was suspended until further notice, and two elementary schools cancelled classes. Crews worked "
             "through the night to stack sandbags beside the water treatment plant, which stayed in operation. "
             "Mayor Priya Raman thanked volunteers who knocked on doors along Cedar Street. Forecasters expect the "
             "river to crest on Tuesday afternoon before falling slowly through the rest of the week."),
    _article(2, "valley", "06:40", "n-flood", "Quillan River flood: Alder Falls evacuations as water tops levee",
             "The Quillan River flood brought evacuations to Alder Falls early Monday as water topped the levee near "
             "Mill Road. The county opened a shelter at Alder Falls High School before sunrise. About 300 "
             "homes were evacuated, according to the county sheriff's office. Dana Ortiz, the county engineer, said "
             "seven portable pumps were running along Mill Road overnight. The levee was last repaired in 2019, and "
             "an inspection planned for spring was postponed. Residents who left can return only when the sheriff "
             "lifts the order. The shelter at the high school had cots, food and a room set aside for pets. Utility "
             "crews shut off gas to several blocks as a precaution, and the library became a charging station for "
             "people without power. Road crews placed barriers at both ends of the Cedar Street underpass."),
    _article(3, "tideline", "07:05", "n-flood", "Levee overflow floods Alder Falls neighborhoods",
             "Water from the Quillan River spilled over a levee and flooded neighborhoods in Alder Falls. The "
             "National Guard sent two high-water trucks to help move people who could not drive out. Nobody had "
             "been reported injured by mid-morning. A dairy farm north of town moved its herd to the fairgrounds."),
    _article(4, "ledger", "07:30", "n-flood", "Alder Falls flood tests an aging levee",
             "The flood in Alder Falls is testing a levee that engineers had marked for repair. The Quillan River "
             "rose faster than forecasters expected, and the county is reviewing its warning system."),
    _article(5, "meridian", "07:45", "n-flood", "Video: Quillan River pours over Alder Falls levee",
             "Footage shows the Quillan River pouring over the levee beside Mill Road in Alder Falls on Monday "
             "morning while crews place sandbags near the water treatment plant and trucks leave the east side."),
    # the ferry: three outlets and a claim
    _article(6, "harbor", "08:15", "n-ferry", "Port Sable ferry strike halts island crossings",
             "A ferry strike halted all crossings between Port Sable and Kettle Island on Monday morning. The union "
             "representing deckhands said talks broke down over overtime scheduling late on Sunday night. The ferry "
             "company offered a charter boat for medical appointments and school staff. Island grocers said their "
             "shelves would hold through Wednesday, and the post office said mail would be delayed. State mediators "
             "invited both sides to meet again. The last strike on the route ended after a long weekend, when the "
             "company agreed to publish crew rosters earlier and to add a relief captain during summer months."),
    _article(7, "valley", "08:35", "n-ferry", "Deckhands strike, stopping Port Sable ferry service",
             "Deckhands went on strike Monday and stopped the Port Sable ferry service to Kettle Island. Company "
             "director Lena Voss said the latest offer included a raise of 4 percent. Commuters lined up at the "
             "terminal before learning that boats would not leave. The school district moved island classes online."),
    _article(8, "tideline", "09:00", "n-ferry", "Kettle Island cut off by ferry strike",
             "Kettle Island was cut off from the mainland when ferry workers walked out. A private pilot began "
             "offering short flights from the Port Sable airfield, and seats sold out within the hour. County "
             "officials said emergency transport to the island hospital would continue as normal."),
    # the chip: a second folder with enough outlets for facts
    _article(9, "circuit", "09:20", "t-chip", "Orvane unveils Lark 3 laptop chip",
             "Orvane unveiled its Lark 3 laptop chip at a company event on Monday. The chip has 12 processor cores "
             "and is built for thin computers. Orvane said the first laptops using it will ship in March. The "
             "company showed a video editing demonstration but did not publish test results or prices. Two laptop "
             "makers appeared on stage and said they would offer models in several sizes. The older Lark 2 chip "
             "will stay on sale through next year for lower cost machines."),
    _article(10, "bytewell", "09:45", "t-chip", "Orvane's new Lark 3 chip targets thin laptops",
             "Orvane's new Lark 3 chip targets thin laptops that run all day on one charge. Chief designer Mara Quint "
             "said battery life improves by 30 percent over the previous model. Reviewers have not tested the claim. "
             "The announcement came a week after a rival delayed its own mobile processor."),
    _article(11, "stackpost", "10:05", "t-chip", "Lark 3 is Orvane's answer for lightweight notebooks",
             "The Lark 3 is Orvane's answer for lightweight notebooks. It supports up to 64 gigabytes of memory, "
             "twice what its predecessor allowed. Developers will get early hardware through a loan program that "
             "opens next month. Orvane did not say what the chips will cost laptop makers."),
    # two outlets: a story, below the facts cutoff
    _article(12, "harbor", "10:30", "n-library", "Fenwick library reopens after roof repairs",
             "The Fenwick library reopened on Monday after roof repairs that closed it for most of the autumn. The "
             "children's room has new shelving, and the weekly story hour returns this Friday at the usual time."),
    _article(13, "valley", "10:50", "n-library", "Roof repairs done, Fenwick library opens its doors again",
             "With roof repairs done, the Fenwick library opened its doors again. Staff waived late fees for books "
             "that came due while the building was shut, and the study rooms can be reserved from this week."),
    # one outlet each
    _article(14, "circuit", "11:10", None, "A hobbyist rebuilds a mechanical calculator",
             "A hobbyist spent two years rebuilding a mechanical calculator from salvaged gears. The finished "
             "machine multiplies large numbers by hand crank, and the build notes are free for anyone to read."),
    _article(15, "harbor", "11:30", None, "Orchard growers report a late apple harvest",
             "Orchard growers outside town reported a late apple harvest after a cool September. Cider presses "
             "that usually start in early October only began this week, and farm stands will stay open longer."),
]

STORIES = [
    {"id": "n-flood", "folder": "news", "topic": None, "facts": _facts(
        unique=[
            _row("harbor", "The Quillan River topped the levee near Mill Road.",
                 "after the water topped the levee near Mill Road"),
            _row("harbor", "The county opened a shelter at Alder Falls High School.",
                 "The county opened a shelter at Alder Falls High School"),
            _row("valley", "The levee was last repaired in 2019.", "The levee was last repaired in 2019"),
            _row("valley", "The shelter had cots, food and a room for pets.",
                 "The shelter at the high school had cots, food and a room set aside for pets"),
            _row("tideline", "The National Guard sent two high-water trucks.",
                 "The National Guard sent two high-water trucks"),
            _row("tideline", "A dairy farm moved its herd to the fairgrounds.",
                 "A dairy farm north of town moved its herd to the fairgrounds"),
        ],
        numbers=[{"label": "homes evacuated", "vals": [
            _figure("harbor", "240", "Officials said 240 homes were evacuated before sunrise"),
            _figure("valley", "300", "About 300 homes were evacuated"),
        ]}],
        # words nobody published
        dropped=[_row("harbor", "The inspection was rescheduled for April.",
                      "the inspection has been rescheduled for April")])},
    {"id": "n-ferry", "folder": "news", "topic": None, "facts": _facts(
        unique=[
            _row("harbor", "Crossings between Port Sable and Kettle Island halted.",
                 "A ferry strike halted all crossings between Port Sable and Kettle Island"),
            _row("harbor", "State mediators invited both sides to meet again.",
                 "State mediators invited both sides to meet again"),
            _row("valley", "The school district moved island classes online.",
                 "The school district moved island classes online"),
            _row("tideline", "A private pilot began offering short flights.",
                 "A private pilot began offering short flights from the Port Sable airfield"),
            _row("tideline", "Emergency transport to the island hospital will continue.",
                 "emergency transport to the island hospital would continue as normal"),
        ],
        claims=[_claim("valley", "Lena Voss", "The latest offer included a raise of 4 percent.",
                       "Company director Lena Voss said the latest offer included a raise of 4 percent")],
        dropped=[_row("tideline", "The strike will end on Friday.", "the strike is expected to end on Friday")])},
    {"id": "t-chip", "folder": "tech", "topic": None, "facts": _facts(
        unique=[
            _row("circuit", "The Lark 3 has 12 processor cores.", "The chip has 12 processor cores"),
            _row("circuit", "The older Lark 2 stays on sale through next year.",
                 "The older Lark 2 chip will stay on sale through next year"),
            _row("bytewell", "A rival delayed its own mobile processor.",
                 "a week after a rival delayed its own mobile processor"),
            _row("stackpost", "The chip supports up to 64 gigabytes of memory.",
                 "It supports up to 64 gigabytes of memory"),
            _row("stackpost", "A loan program for developers opens next month.",
                 "Developers will get early hardware through a loan program that opens next month"),
        ])},
    {"id": "n-library", "folder": "news", "topic": None, "facts": None},
]

DATA = {
    "date": "2026-11-23", "now": "12:00", "tz": "America/Chicago",
    "folders": [{"id": "news", "name": "News", "tone": "blue"}, {"id": "tech", "name": "Tech", "tone": "green"}],
    "feeds": FEEDS, "stories": STORIES, "articles": ARTICLES, "paywallHint": ["ledger"],
    "edits": [{"id": 12, "field": "title", "now": "Fenwick library reopens after long roof repairs", "seen": "11:45"}],
}


def _demo_corrupt(art) -> list[dict]:
    start = art.text.index("Ukraine’s security service, the SBU")
    return _wrong_outputs(
        missing=("Ukraine used submarines.", "Ukraine deployed submarines off Libya"),
        number=("Ukraine launched 9 drones.", art.text[start:][:95]),
        unattributed=("The drones were launched from a mothership.",
                      "the SBU, said seven domestically made naval drones were launched from a mothership"))


def _own_corrupt(art) -> list[dict]:
    return _wrong_outputs(
        missing=("Divers inspected the levee.", "Divers inspected the levee from below"),
        number=("Crews ran 9 pumps.", "said seven portable pumps were running along Mill Road"),
        unattributed=("Pumps were running along Mill Road.",
                      "the county engineer, said seven portable pumps were running along Mill Road"))


def _wrong_outputs(missing, number, unattributed) -> list[dict]:
    """What a faulty model might say about one article: words it lacks, a changed number, attribution lost."""
    return [{"kind": "fact", "text": text, "quote": quote, "who": "", "label": "", "value": ""}
            for text, quote in (missing, number, unattributed)]


# What the tests point at. `feeds` are the three the fetch tests use: two news (the second stands in for a paywalled
# page) and one tech.
CASE = {
    "demo": {
        "feeds": ("npr", "pbs", "ars"), "tier_b": 10, "extracted_min": 8, "verified_over": 30,
        "never_sent": {"nyt", "wsj", "wapo", "atlantic", "ap", "reuters"},
        "dropped": ("n-iowa", "rescheduled"), "figures_story": "n-libya",
        "gate_article": 27, "corrupt": _demo_corrupt, "gate_texts": (
            "Ukraine used submarines.", "Ukraine launched 9 drones.", "The drones were launched from a mothership."),
    },
    "standin": {
        "feeds": ("harbor", "valley", "circuit"), "tier_b": 3, "extracted_min": 3, "verified_over": 12,
        "never_sent": {"ledger", "meridian"},
        "dropped": ("n-flood", "rescheduled"), "figures_story": "n-flood",
        "gate_article": 2, "corrupt": _own_corrupt, "gate_texts": (
            "Divers inspected the levee.", "Crews ran 9 pumps.", "Pumps were running along Mill Road."),
    },
}
