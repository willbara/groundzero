"""A source that doesn't come with an icon gets its site's favicon, or whatever public icon its feed's details name.
A feed's address isn't always its site's. The app serves its own copy; the page asks no other host."""
from __future__ import annotations

import io
from datetime import timedelta

import httpx
import pytest
import respx
from conftest import serve_app
from fastapi.testclient import TestClient
from feedfix import fake_resolver
from PIL import Image
from ui_nav import open_view

from gz import repo
from gz.ingest import icons
from gz.models import Article, Feed, FeedCfg, Folder
from gz.server import create_app
from gz.time import to_iso, utc_now

RED, BLUE, GREEN = (200, 30, 30, 255), (30, 60, 200, 255), (20, 150, 60, 255)


def icon(color=RED, size=(64, 64), fmt="PNG", **save) -> bytes:
    pic = Image.new("RGBA", size, (0, 0, 0, 0))
    pic.paste(color, (size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1] * 3 // 4))
    out = io.BytesIO()
    (pic.convert("RGB") if fmt == "JPEG" else pic).save(out, fmt, **save)
    return out.getvalue()


def color_of(data: bytes) -> tuple:
    pic = Image.open(io.BytesIO(data)).convert("RGBA")
    return pic.getpixel((pic.width // 2, pic.height // 2))


def test_an_icon_is_remade_as_a_small_png_that_keeps_see_through_parts():
    ico = icon(size=(256, 256), fmt="ICO", sizes=[(16, 16), (32, 32), (256, 256)])
    for source in (icon(size=(180, 180)), ico, icon(fmt="GIF"), icon(fmt="WEBP"), icon(fmt="JPEG")):
        pic = Image.open(io.BytesIO(icons.shrink(source)))
        assert pic.format == "PNG" and pic.size == (64, 64)  # the largest picture of an .ico, made small
    assert Image.open(io.BytesIO(icons.shrink(icon()))).getpixel((1, 1))[3] == 0
    assert Image.open(io.BytesIO(icons.shrink(icon(size=(16, 16))))).size == (16, 16)  # never enlarged


@pytest.mark.parametrize("body", [
    icon(size=(8, 8)), icon(size=(600, 90)),                      # a dot, a wide logo
    icon(color=(0, 0, 0, 0)),                                      # nothing to see
    b'<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>', b"<!doctype html>", b"",
    icon(fmt="BMP"), icon(fmt="TIFF"),
])
def test_what_will_not_do_as_an_icon(body):
    with pytest.raises(ValueError):
        icons.shrink(body)


def source(domain, feed_url, *articles) -> icons.Source:
    return icons.Source("f", domain, feed_url, list(articles), "ua")


def test_the_sites_asked_follow_the_articles_not_just_the_feed_address():
    via_service = source("feeds.feedburner.com", "https://feeds.feedburner.com/ign",
                         *[f"https://www.ign.com/{i}" for i in range(5)])
    assert icons.sites(via_service) == ["www.ign.com"]  # never the feed service's own icon
    renamed = source("spin.com", "https://www.spin.com/feed", "https://www.spinmagazine.com/a")
    assert icons.sites(renamed) == ["www.spinmagazine.com", "spin.com"]  # www.spin.com is the same site again
    links_everywhere = source("hn.example", "https://hn.example/rss", *[f"https://site{i}.test/x" for i in range(6)])
    assert icons.sites(links_everywhere) == ["hn.example"]
    channel = source("youtube.com", "https://www.youtube.com/feeds/videos.xml?c=1", "https://www.youtube.com/watch?v=1")
    assert icons.sites(channel) == []


def test_the_icons_a_page_names_best_first():
    page = """<head><base href="https://static.site.test/a/">
      <link rel="mask-icon" href="mask.png"><link rel="icon" type="image/svg+xml" href="logo.svg">
      <link rel="icon" sizes="16x16" href="16.png"><link rel="shortcut icon" href="/favicon-32.ico">
      <link rel="apple-touch-icon" href="touch.png"><link rel="icon" sizes="96x96 48x48" href="96.png">
      <link rel="stylesheet" href="x.css"><link rel="manifest" href="/site.webmanifest"></head>"""
    found, manifest = icons.declared(page, "https://www.site.test/")
    assert found == ["https://static.site.test/a/touch.png", "https://static.site.test/a/96.png",
                     "https://static.site.test/favicon-32.ico", "https://static.site.test/a/16.png"]
    assert manifest == "https://static.site.test/site.webmanifest"
    listed = '{"icons":[{"src":"s.png","sizes":"48x48"},{"src":"v.svg"},{"src":"b.png","sizes":"192x192"}]}'
    assert icons.manifest_icons(listed, "https://x.test/m/app.json") == ["https://x.test/m/b.png", "https://x.test/m/s.png"]
    assert icons.manifest_icons("not json", "https://x.test/") == icons.manifest_icons("[1]", "https://x.test/") == []


def test_the_public_icon_details_a_feed_gives():
    atom = (b'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:webfeeds="http://webfeeds.org/rss/1.0">'
            b'<link rel="alternate" href="https://site.test/"/><icon>/i.png</icon><logo>/logo.png</logo></feed>')
    assert icons.feed_details(atom, "https://feeds.test/x") == (
        "https://site.test/", ["https://feeds.test/i.png", "https://feeds.test/logo.png"])
    rss = (b'<rss version="2.0"><channel><link>https://site.test/</link>'
           b'<image><url>https://cdn.test/mark.png</url></image></channel></rss>')
    assert icons.feed_details(rss, "https://feeds.test/x") == ("https://site.test/", ["https://cdn.test/mark.png"])


# ── a whole run ──
def page(*links: str) -> httpx.Response:
    return httpx.Response(200, html="<html><head>" + "".join(links) + "</head><body>x</body></html>")


def rss(link: str, image: str = "") -> httpx.Response:
    picture = f"<image><url>{image}</url></image>" if image else ""
    return httpx.Response(200, content=f'<rss version="2.0"><channel><link>{link}</link>{picture}</channel></rss>')


def png(color=RED, **kw) -> httpx.Response:
    return httpx.Response(200, content=icon(color, **kw))


WEB = {
    # names its icon
    "https://www.named.test/": page('<link rel="icon" sizes="64x64" href="/static/i.png">'),
    "https://www.named.test/static/i.png": png(RED),
    # read through a feed service: the site is where the articles are
    "https://www.behind.test/": page(),
    "https://www.behind.test/favicon.ico": png(BLUE),
    "https://feeds.feedburner.com/favicon.ico": png(GREEN),
    # refuses its front page but gives the favicon
    "https://shy.test/": httpx.Response(403),
    "https://shy.test/favicon.ico": png(GREEN),
    # nothing on the site; the feed names a square picture (a wide one first would not do)
    "https://bare.test/feed.xml": rss("https://bare.test/", "https://cdn.other.test/mark.png"),
    "https://cdn.other.test/mark.png": png(BLUE),
    # nothing where the feed or articles are; the feed's own link leads to the site
    "https://api.hosted.test/feed.xml": rss("https://home.elsewhere.test/"),
    "https://home.elsewhere.test/": page('<link rel="apple-touch-icon" href="touch.png">'),
    "https://home.elsewhere.test/touch.png": png(RED, size=(180, 180)),
    # every road leads inside the network
    "https://trap.test/": page('<link rel="icon" href="http://169.254.169.254/icon.png">',
                               '<link rel="icon" href="https://nas.internal-lan.test/i.png">'),
    "https://trap.test/favicon.ico": httpx.Response(302, headers={"location": "http://127.0.0.1/favicon.ico"}),
}
FEEDS = {  # id: (stored domain, feed address, article address)
    "named": ("named.test", "https://www.named.test/feed", "https://www.named.test/a1"),
    "burned": ("feeds.feedburner.com", "https://feeds.feedburner.com/behind", "https://www.behind.test/a1"),
    "shy": ("shy.test", "https://shy.test/rss", "https://shy.test/a1"),
    "bare": ("bare.test", "https://bare.test/feed.xml", "https://bare.test/a1"),
    "hosted": ("api.hosted.test", "https://api.hosted.test/feed.xml", None),
    "trap": ("trap.test", "https://trap.test/rss", None),
    "shipped": ("npr.org", "https://feeds.npr.org/rss.xml", "https://www.npr.org/a1"),
}
FOUND = {"named": RED, "burned": BLUE, "shy": GREEN, "bare": BLUE, "hosted": RED}


@pytest.fixture
def world(cfg, empty_db):
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        for i, (fid, (domain, url, art)) in enumerate(FEEDS.items()):
            repo.upsert_feed(c, Feed(id=fid, folder="news", name=f"Source {fid}", domain=domain, url=url,
                                     cfg=FeedCfg(ft="feed"), sort=i))
            if art:
                at = utc_now() - timedelta(hours=1)
                aid = repo.insert_article(c, Article(id=0, feed=fid, title=f"{fid} story", text="x", url=art, guid=art,
                                                     at=at, first_seen_at=at))
                repo.create_story(c, f"s-{fid}", "news", at)
                repo.add_to_story(c, f"s-{fid}", aid, at)
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return WEB.get(str(request.url), httpx.Response(404))

    with respx.mock(assert_all_called=False) as mock:
        inside = mock.route(url__regex=r"https?://(169\.254\.169\.254|nas\.internal-lan\.test|127\.0\.0\.1)[:/].*").mock(
            return_value=png())
        mock.route().mock(side_effect=answer)
        with TestClient(create_app(cfg, empty_db, resolver=fake_resolver)) as client:
            yield client, empty_db, asked, inside


def run(client) -> dict:
    r = client.post("/api/runs", json={"stages": ["quality"], "wait": True}).json()
    assert r["status"] == "ok", r["log"]
    return r


def shown(client) -> dict[str, str | None]:
    return {f["id"]: f["icon"] for f in client.get("/api/state").json()["feeds"]}


def test_each_source_gets_its_own_sites_icon(world):
    client, db, asked, inside = world
    assert shown(client) == {**dict.fromkeys(FEEDS), "shipped": "icons/npr.org.png"}
    r = run(client)
    assert r["stats"]["icons_wanted"] == 6 and r["stats"]["icons_found"] == 5, r["log"]
    got = shown(client)
    for fid, color in FOUND.items():
        assert got[fid] and got[fid].startswith("api/icons/"), (fid, got[fid])
        served = client.get("/" + got[fid])
        assert served.headers["content-type"] == "image/png" and "immutable" in served.headers["cache-control"]
        assert color_of(served.content) == color, fid
    assert got["trap"] is None and got["shipped"] == "icons/npr.org.png"
    assert not inside.called                                         # the guard stopped every one
    assert not any("feedburner.com/favicon" in u or u == "https://feeds.feedburner.com/" for u in asked)
    assert not any("npr.org" in u for u in asked)                    # it came with an icon
    notes = dict(db.conn.execute("SELECT id, icon_note FROM feeds"))
    assert notes["named"] == "https://www.named.test/static/i.png" and notes["trap"] == "no usable icon found"
    for bad in ("0" * 32 + ".png", "..%2Fgz.db", "x.png"):
        assert client.get(f"/api/icons/{bad}").status_code == 404


def test_what_was_found_is_kept_and_what_was_not_is_looked_for_again_later(world):
    client, db, asked, _ = world
    run(client)
    asked.clear()
    run(client)
    assert asked == []  # nothing to look for yet
    with db.tx() as c:  # a day on
        c.execute("UPDATE feeds SET icon_checked=? WHERE icon IS NULL",
                  (to_iso(utc_now() - timedelta(hours=icons.RETRY_HOURS + 1)),))
    run(client)
    assert asked and all("trap.test" in u for u in asked)
    folder = icons.directory(db.path)
    month_ago = to_iso(utc_now() - timedelta(days=icons.REFRESH_DAYS + 1))
    before = shown(client)
    with db.tx() as c:  # a month on, one site has a new icon and another has stopped answering
        c.execute("UPDATE feeds SET icon_checked=? WHERE id IN ('named','shy')", (month_ago,))
    old = {u: WEB[u] for u in ("https://www.named.test/static/i.png", "https://shy.test/favicon.ico")}
    WEB["https://www.named.test/static/i.png"] = png((230, 190, 20, 255))
    WEB["https://shy.test/favicon.ico"] = httpx.Response(500)
    try:
        asked.clear()
        run(client)
    finally:
        WEB.update(old)
    after = shown(client)
    assert after["named"] != before["named"] and color_of(client.get("/" + after["named"]).content) == (230, 190, 20, 255)
    assert after["shy"] == before["shy"] and client.get("/" + after["shy"]).status_code == 200  # kept
    assert not any("behind.test" in u for u in asked)
    name = after["burned"].rsplit("/", 1)[-1]
    (folder / name).unlink()  # as after restoring a database backup
    asked.clear()
    run(client)
    assert (folder / name).exists() and shown(client)["burned"].endswith(name)
    client.delete("/api/feeds/named").raise_for_status()
    run(client)
    assert icons.files.stored(folder, "png") == repo.icons_in_use(db.conn)


@pytest.mark.ui
def test_the_page_shows_the_icon_or_the_initials(world):
    sync_api = pytest.importorskip("playwright.sync_api")
    client, db, _, _ = world
    run(client)
    server = serve_app(create_app(client.app.state.cfg, db, resolver=fake_resolver))
    url = next(server)
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch()
            tab = browser.new_page()
            outside, failed, errors = [], [], []
            tab.on("pageerror", lambda e: errors.append(str(e)))
            tab.on("response", lambda r: r.status >= 400 and failed.append(r.url))
            tab.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url)
                      else (outside.append(r.request.url), r.abort()))
            tab.goto(url)
            open_view(tab, "sources")
            tab.wait_for_function("document.querySelectorAll('#view .src-row .fav img').length === 6 && "
                                  "[...document.querySelectorAll('#view .src-row .fav img')].every(i => i.naturalWidth > 0)")
            assert tab.locator('#view .src-row .fav[data-mono="ST"]:not(:has(img))').count() == 1  # the trap
            browser.close()
    finally:
        next(server, None)
    assert not outside and not errors and not failed, (outside, errors, failed)  # not even a missing-file request
