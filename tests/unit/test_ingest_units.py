from __future__ import annotations

import httpx
import pytest
import respx

from gz.ingest import clean, fulltext, opml, quality
from gz.ingest.fetch import backoff_minutes, parse_feed
from gz.ingest.ssrf import Guard, UnsafeURL
from gz.models import Feed


async def resolve_to(ip):
    async def r(host, port):
        return [ip]
    return r


@pytest.mark.parametrize("url,ok", [
    ("https://example.org/feed", True),
    ("http://169.254.169.254/", False),
    ("http://[fe80::1]/", False),
    ("http://[::1]/", False),
    ("http://0.0.0.0/", False),
    ("http://10.0.0.5/rss", False),
    ("http://192.168.1.20/rss", True),   # allowed by the test's allowlist below
    ("http://100.100.100.200/", False),
    ("ftp://example.org/", False),
    ("http:///nohost", False),
])
async def test_guard_literals(url, ok):
    g = Guard(["192.168.1.0/24"], resolver=await resolve_to("93.184.216.34"))
    if ok:
        await g.check(url)
    else:
        with pytest.raises(UnsafeURL):
            await g.check(url)


async def test_guard_resolves_names():
    with pytest.raises(UnsafeURL):
        await Guard(resolver=await resolve_to("127.0.0.1")).check("http://sneaky.example/")
    with pytest.raises(UnsafeURL):
        await Guard(resolver=await resolve_to("::ffff:169.254.169.254")).check("http://sneaky.example/")
    await Guard(resolver=await resolve_to("2606:4700::1")).check("http://ok.example/")


def test_quality_rule():
    assert quality.classify("x" * 1300, True) == "F"
    assert quality.classify("x" * 1300, False) == "P"   # a long summary is still not full text
    assert quality.classify("x" * 500, True) == "P"
    assert quality.classify("x" * 159, False) == "T"
    assert quality.classify("x" * 160, False) == "P"


def test_clean():
    assert clean.html_to_text("<p>One &amp; two</p><p>Three<script>evil()</script></p>") == "One & two\nThree"
    assert clean.one_line("  A\u0007 <b>bold</b>\n headline ") == "A bold headline"
    # source wrapping inside a paragraph is a space; a <br>, and text outside paragraphs, still break
    assert clean.html_to_text("<p>They should\nat <a href='/x'>least\nstart</a>\nsoon.<br>\nNext.</p>\n<p>Last.</p>") \
        == "They should at least start soon.\nNext.\nLast."
    assert clean.html_to_text("First line\n<a href='/x'>second line</a>") == "First line\nsecond line"
    assert clean.safe_url("javascript:alert(1)") is None and clean.safe_url("HTTPS://x.org/a#frag") == "https://x.org/a"
    assert clean.canonical_url("https://x.org/a?utm_source=rss&id=3&fbclid=9") == "https://x.org/a?id=3"


def test_strip_boilerplate():
    t = ("Real first line.\nThe post Spotted on the Metro appeared first on The American Conservative.\n"
         "Subscribe: http://smarturl.it/AssociatedPress\nhttps://example.org/x\n#news #ap\nReal last line.")
    assert clean.strip_boilerplate(t) == "Real first line.\nReal last line."


def test_parse_feed_atom_and_rss():
    atom = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>t</title>
    <entry><id>tag:1</id><title>Hello &lt;b&gt;world&lt;/b&gt;</title><link href="https://x.org/1?utm_medium=feed"/>
    <updated>2026-11-23T10:00:00Z</updated><summary type="html">&lt;p&gt;Body text&lt;/p&gt;</summary></entry>
    <entry><title>bad link</title><link href="javascript:x"/></entry></feed>"""
    es = parse_feed(atom)
    assert len(es) == 1 and es[0].title == "Hello world" and es[0].url == "https://x.org/1" and es[0].summary == "Body text"
    assert es[0].published.isoformat() == "2026-11-23T10:00:00+00:00"


def test_backoff():
    assert [backoff_minutes(n) for n in (1, 2, 3, 10)] == [5, 10, 20, 360]


def test_css_to_xpath():
    assert fulltext.css_to_xpath("article .story-body") == \
        "//article//*[contains(concat(' ', normalize-space(@class), ' '), ' story-body ')]"
    assert fulltext.css_to_xpath("#main, div.a") .startswith("//*[@id='main'] | //div[")
    with pytest.raises(ValueError):
        fulltext.css_to_xpath("div > p")


LONG = " ".join(f"Sentence number {i} explains the council budget vote in some detail." for i in range(40))
ARTICLE = f"<html><head><title>T</title></head><body><nav>menu</nav><article><h1>Budget</h1>" \
          f"<p>{LONG}</p><div class='story-body'><p>{LONG}</p></div></article><footer>c</footer></body></html>"
PAYWALL = "<html><body><article><p>The first paragraph only.</p></article>" \
          "<div class='paywall'>Subscribe to continue reading.</div></body></html>"


def test_reader_keeps_the_words_of_links_classed_as_link():
    """CBS wraps in-text links in <span class="link">; precision mode dropped them, words and all."""
    link = '<span class="link"><a href="https://news.example/x">{}</a></span>'
    para = ("The Justice Department has " + link.format("appealed that decision") + ", and arguments before "
            "the appeals court are scheduled for February.")
    other = ("The party " + link.format("ousted the country's longtime leader") + ", an ally of a foreign "
             "president, in an October election.")
    filler = "".join(f"<p>Paragraph {n} of the report gives more detail about what happened in court that day.</p>"
                     for n in range(8))
    page = f"<html><body><article><h1>Court case</h1><p>{para}</p><p>{other}</p>{filler}</article></body></html>"
    text = fulltext.extract_text(page, "https://news.example/a", "reader")
    assert "has appealed that decision, and arguments" in text
    assert "The party ousted the country's longtime leader, an ally" in text


@respx.mock
async def test_fulltext_reader_selector_and_paywall():
    respx.get("https://news.example/a").mock(return_value=httpx.Response(200, text=ARTICLE))
    respx.get("https://news.example/p").mock(return_value=httpx.Response(200, text=PAYWALL))
    respx.get("https://news.example/gone").mock(return_value=httpx.Response(404))
    g = Guard(resolver=await resolve_to("93.184.216.34"))
    lim = fulltext.HostRateLimit(0)
    async with g.client() as c:
        r = await fulltext.fetch_fulltext(c, lim, "https://news.example/a", "reader", "", "ua")
        assert r.quality == "F" and r.chars >= 1200 and "menu" not in r.text
        s = await fulltext.fetch_fulltext(c, lim, "https://news.example/a", "selector", ".story-body", "ua")
        assert s.quality == "F" and s.text.startswith("Sentence number 0")
        p = await fulltext.fetch_fulltext(c, lim, "https://news.example/p", "reader", "", "ua")
        assert p.paywall and p.quality == "T"
        e = await fulltext.fetch_fulltext(c, lim, "https://news.example/gone", "reader", "", "ua")
        assert e.note == "HTTP 404" and not e.paywall


async def test_rate_limit_spaces_requests():
    import time
    lim = fulltext.HostRateLimit(0.05)
    t0 = time.monotonic()
    for _ in range(3):
        await lim.wait("https://a.example/x")
    await lim.wait("https://b.example/x")  # another host is not delayed
    assert 0.09 <= time.monotonic() - t0 < 0.5


def test_opml_parse_nesting():
    doc = """<opml version="1.0"><head/><body><outline title="News"><outline text="A" xmlUrl="https://a/rss"/>
      <outline title="Sub"><outline text="B" xmlUrl="https://b/rss"/></outline></outline>
      <outline text="C" xmlUrl="https://c/rss"/></body></opml>"""
    got = [(o.folder, o.title, o.xml_url) for o in opml.parse(doc)]
    assert got == [("News", "A", "https://a/rss"), ("Sub", "B", "https://b/rss"), ("Imported", "C", "https://c/rss")]
    with pytest.raises(opml.OPMLError):
        opml.parse("<opml><body><outline")
    with pytest.raises(opml.OPMLError):
        opml.parse('<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><opml><body>&e;</body></opml>')


def test_feed_content_loses_the_publisher_footer():
    body = "".join(f"<p>Paragraph {i} of the article, long enough to count as text.</p>" for i in range(5))
    xml = f"""<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel><title>t</title><item><title>A story</title><link>https://example.com/a</link><description>Short.</description>
<content:encoded><![CDATA[{body}<p>The post A story appeared first on Example News.</p>]]></content:encoded></item></channel></rss>"""
    entry = parse_feed(xml)[0]
    assert entry.content.endswith("Paragraph 4 of the article, long enough to count as text.")
    assert "appeared first on" not in entry.content


def test_parse_feed_takes_a_loosely_formed_feed_and_refuses_what_is_not_one():
    item = "<item><title>T</title><link>https://a.test/1</link></item>"
    assert len(parse_feed(f"<channel><title>x</title>{item}</channel>".encode())) == 1   # no <rss> around it
    assert parse_feed(b'<rss version="2.0"><channel><title>Empty</title></channel></rss>') == []
    for body in (b"", b'{"error": 1}', b"<html><title>Maintenance</title></html>"):
        with pytest.raises(ValueError, match="not a readable RSS or Atom feed"):
            parse_feed(body)


def test_feeds_of_one_site_are_one_publisher_except_on_a_shared_host():
    def publisher(fid, domain):
        return Feed(id=fid, folder="f", name=fid, domain=domain).publisher

    assert publisher("a", "www.Paper.test") == publisher("b", "paper.test")
    assert publisher("a", "youtube.com") != publisher("b", "youtube.com")
    assert publisher("a", "old.reddit.com") != publisher("b", "old.reddit.com")
    assert publisher("a", "") != publisher("b", "")
