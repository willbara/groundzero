"""The app fetches each article's one headline image itself and serves its own copy: the page contacts no
publisher. What comes back is never served as it came, and an article without a usable picture has none."""
from __future__ import annotations

import io
import shutil
from datetime import timedelta

import httpx
import pytest
import respx
from conftest import serve_app
from fastapi.testclient import TestClient
from feedfix import fake_resolver
from PIL import Image

from gz import db as gzdb
from gz import repo
from gz.ingest import images
from gz.models import Article, Feed, FeedCfg, Folder
from gz.pipeline import text
from gz.server import create_app
from gz.time import utc_now


def picture(w=1600, h=900, fmt="JPEG", mode="RGB", color=(180, 40, 40), **save) -> bytes:
    out = io.BytesIO()
    Image.new(mode, (w, h), color).save(out, fmt, **save)
    return out.getvalue()


def opened(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))


def test_a_picture_is_remade_small_without_its_metadata():
    exif = Image.Exif()
    exif[0x010E] = "where the photographer was"  # ImageDescription
    for source in (picture(exif=exif.tobytes()), picture(fmt="PNG"), picture(fmt="WEBP"), picture(fmt="GIF", mode="P", color=3)):
        out = images.shrink(source)
        got = opened(out)
        assert got.format == "JPEG" and got.width <= 960 and got.height <= 720 and got.size == (960, 540)
        assert not got.getexif() and b"photographer" not in out


def test_a_small_feed_picture_is_kept_and_a_see_through_one_gets_a_dark_back():
    assert opened(images.shrink(picture(240, 135))).size == (240, 135)  # some feeds give only thumbnails
    clear = opened(images.shrink(picture(400, 300, "PNG", "RGBA", (255, 255, 255, 0))))
    assert max(clear.getpixel((10, 10))) < 60


@pytest.mark.parametrize("body, why", [
    (picture(1, 1), "too small"),               # a tracking pixel
    (picture(96, 96), "too small"),             # an icon
    (picture(1200, 90), "odd shape"),           # a banner strip
    (picture(7000, 7000, "PNG"), "too many pixels"),
    (picture(400, 300, "BMP"), "not a readable picture"),
    (picture(400, 300, "TIFF"), "not a readable picture"),
    (b'<svg xmlns="http://www.w3.org/2000/svg" width="500" height="300"><script>1</script></svg>', "not a readable"),
    (b"<!doctype html><title>Not found</title>", "not a readable"),
    (picture()[:300], "not a readable picture"),
    (b"", "not a readable picture"),
])
def test_what_is_not_a_usable_picture(body, why):
    with pytest.raises(images.Unusable, match=why):
        images.shrink(body)


def test_a_database_from_before_the_stored_copies_can_still_be_read(tmp_path):
    """Frozen test databases are opened read-only, never upgraded."""
    older = tmp_path / "migrations"
    older.mkdir()
    for p in gzdb.MIGRATIONS.glob("[0-9]*.sql"):
        if int(p.name[:4]) < 6:
            shutil.copy(p, older / p.name)
    c = gzdb.connect(tmp_path / "frozen.db")
    gzdb.init_schema(c, older)
    repo.upsert_folder(c, Folder(id="news", name="News"))
    repo.upsert_feed(c, Feed(id="a", folder="news", name="a"))
    c.execute("INSERT INTO articles(id,feed_id,url,title,img,published_at,first_seen_at) VALUES"
              "(1,'a','https://x.test/1','t','https://cdn.example.test/p.jpg','2026-11-23T10:00:00Z','2026-11-23T10:00:00Z')")
    assert repo.get_article(c, 1).image is None and repo.list_articles(c)[0].img.endswith("p.jpg")


class Publisher:
    """Answers for picture addresses; counts what was asked."""

    def __init__(self):
        self.asked: list[str] = []
        self.answers = {
            "good": httpx.Response(200, content=picture()),
            "twin": httpx.Response(200, content=picture()),
            "other": httpx.Response(200, content=picture(color=(20, 90, 200))),
            "gone": httpx.Response(404),
            "busy": httpx.Response(503),
            "page": httpx.Response(200, content=b"<html>no</html>", headers={"content-type": "image/jpeg"}),
            "huge": httpx.Response(200, content=b"\xff\xd8" + b"0" * (images.MAX_BYTES + 1)),
            "sneaks-in": httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"}),
            "sneaks-home": httpx.Response(302, headers={"location": "https://nas.internal-lan.test/p.jpg"}),
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1].removesuffix(".jpg")
        self.asked.append(name)
        return self.answers[name]


def article(c, name: str, img: str | None, days: float = 0.1, feed: str = "a") -> int:
    at = utc_now() - timedelta(days=days)
    aid = repo.insert_article(c, Article(id=0, feed=feed, title=name, text=name, url=f"https://x.test/{name}",
                                         guid=name, img=img, at=at, first_seen_at=at))
    repo.create_story(c, f"s-{name}", "news", at)
    repo.add_to_story(c, f"s-{name}", aid, at)
    return aid


def cdn(name: str) -> str:
    return f"https://cdn.example.test/{name}.jpg"


@pytest.fixture
def site(cfg, empty_db):
    cfg.ingest.fulltext_rate_per_host_s = 0
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        for f in ("a", "b"):
            repo.upsert_feed(c, Feed(id=f, folder="news", name=f, url=f"https://x.test/{f}.xml", cfg=FeedCfg(ft="feed")))
    publisher = Publisher()
    with respx.mock(assert_all_called=False) as mock:
        reached_inside = mock.route(url__regex=r"https?://(169\.254\.169\.254|nas\.internal-lan\.test|127\.0\.0\.1)[:/].*").mock(
            return_value=httpx.Response(200, content=picture()))
        mock.get(url__regex=r"https://cdn\.example\.test/.*").mock(side_effect=publisher)
        with TestClient(create_app(cfg, empty_db, resolver=fake_resolver)) as client:
            yield client, publisher, empty_db, reached_inside


def run(client) -> dict:
    r = client.post("/api/runs", json={"stages": ["quality"], "wait": True}).json()
    assert r["status"] == "ok", r["log"]
    return r


def rows(db) -> dict[str, tuple]:
    return {r["title"]: (r["image"], r["image_tries"], r["image_note"]) for r in db.conn.execute("SELECT * FROM articles")}


def files(db) -> set[str]:
    folder = images.directory(db.path)
    return {p.name for p in folder.iterdir()} if folder.exists() else set()


def test_a_run_fetches_each_headline_image_once_and_serves_its_own_copy(site):
    client, publisher, db, reached_inside = site
    names = ["good", "twin", "other", "gone", "busy", "page", "huge", "sneaks-in", "sneaks-home"]
    with db.tx() as c:
        for n in names:
            article(c, n, cdn(n))
        article(c, "no-picture", None)
        article(c, "local-file", "file:///etc/passwd")
        article(c, "loopback", "http://127.0.0.1:8000/api/state")
    r = run(client)
    assert r["stats"]["images_tried"] == 11 and r["stats"]["images_ok"] == 3
    got = rows(db)
    stored = {n: got[n][0] for n in ("good", "twin", "other")}
    assert stored["good"] == stored["twin"] != stored["other"]  # one picture, one file
    assert files(db) == set(stored.values()) and all(images.NAME.fullmatch(f) for f in files(db))
    final = {"gone": "HTTP 404", "page": "not a readable", "huge": "over 10 MB", "sneaks-in": "refused",
             "sneaks-home": "refused", "local-file": "refused", "loopback": "refused"}
    for name, why in final.items():
        assert got[name][:2] == (None, images.TRIES) and why in got[name][2], (name, got[name])
    assert got["busy"][:2] == (None, 1) and "503" in got["busy"][2]
    assert got["no-picture"] == (None, 0, None)
    assert not reached_inside.called  # the guard stopped every address inside the network

    # the page gets the app's copies, and nothing for the rest: never a publisher's address
    sent = {a["h"]: a["img"] for a in client.get("/api/state").json()["articles"]}
    assert sent["good"] == f"api/images/{stored['good']}"
    assert {sent[n] for n in sent if n not in stored} == {None}

    # only what may pass is asked for again, and only so often
    publisher.asked.clear()
    for _ in range(4):
        run(client)
    assert publisher.asked == ["busy"] * (images.TRIES - 1) and rows(db)["busy"][1] == images.TRIES


def test_the_copy_is_served_as_a_picture_a_browser_may_keep(site):
    client, _, db, _ = site
    with db.tx() as c:
        article(c, "good", cdn("good"))
    run(client)
    name = rows(db)["good"][0]
    r = client.get(f"/api/images/{name}")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and opened(r.content).size == (960, 540)
    assert "immutable" in r.headers["cache-control"] and r.headers["x-content-type-options"] == "nosniff"
    assert "content-encoding" not in r.headers
    (images.directory(db.path) / "secret.txt").write_text("not a picture")
    for bad in ("secret.txt", "0" * 32 + ".jpg", name.upper(), name + ".part", "..%2Ftest.db", "%2e%2e%2f" + name):
        r = client.get(f"/api/images/{bad}")
        assert r.status_code == 404, bad
        assert b"not a picture" not in r.content


def test_pictures_are_kept_only_while_the_page_shows_them(site):
    client, publisher, db, _ = site
    folder = images.directory(db.path)
    with db.tx() as c:
        fresh = article(c, "good", cdn("good"))
        saved = article(c, "other", cdn("other"), days=30)
        article(c, "twin", cdn("gone"), days=30)  # old and not saved: never asked for
        repo.bookmark_set(c, saved, True)
    run(client)
    assert sorted(publisher.asked) == ["good", "other"]  # an old saved article's picture is fetched
    assert len(files(db)) == 2
    (folder / "notes.txt").write_text("someone else's file")
    (folder / ("f" * 32 + ".jpg.0123abcd.part")).write_bytes(b"half written")
    with db.tx() as c:  # both leave the window; only the saved one is still shown
        c.execute("UPDATE articles SET published_at='2020-01-01T00:00:00Z' WHERE id IN (?,?)", (fresh, saved))
    run(client)
    assert rows(db)["good"] == (None, 0, "") and rows(db)["other"][0]
    assert files(db) == {rows(db)["other"][0], "notes.txt"}
    (folder / rows(db)["other"][0]).unlink()  # as after restoring a database backup: named, but not there
    publisher.asked.clear()
    run(client)
    assert publisher.asked == ["other"] and files(db) == {rows(db)["other"][0], "notes.txt"}
    client.delete("/api/feeds/a").raise_for_status()  # its articles go, then their pictures
    run(client)
    assert files(db) == {"notes.txt"}


# Headlines of one story, oldest first. The second titles it; the third is next in line.
HEADLINES = {"early": "Meeting tonight", "titles": "City council approves harbor bridge budget vote",
             "next": "Council approves harbor bridge", "after": "Harbor budget gets a vote"}


@pytest.mark.ui
@pytest.mark.parametrize("pictured, shown", [
    (("early", "titles", "next"), "titles"),   # the title's own article comes first
    (("early", "next", "after"), "next"),      # without one: the next in line for the title, not the earliest
    (("early", "after"), "after"),
    (("early",), "early"),
    ((), None),                                # none at all: the placeholder
])
def test_a_storys_picture_follows_the_choice_of_its_title(cfg, empty_db, pictured, shown):
    sync_api = pytest.importorskip("playwright.sync_api")
    names = list(HEADLINES)
    order = [names[i] for i in text.lead_order(list(HEADLINES.values()))]
    assert order == ["titles", "next", "after", "early"]  # these headlines rank as described
    folder = images.directory(empty_db.path)
    stored = {n: images.files.store(folder, picture(320, 180, color=(40 * i, 90, 120)), "jpg")
              for i, n in enumerate(names) if n in pictured}
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        for i, n in enumerate(names):
            repo.upsert_feed(c, Feed(id=n, folder="news", name=n.title(), url=f"https://x.test/{n}.xml"))
            at = utc_now() - timedelta(hours=4 - i)
            aid = repo.insert_article(c, Article(id=0, feed=n, title=HEADLINES[n], text="x", url=f"https://x.test/{n}",
                                                 guid=n, at=at, first_seen_at=at))
            if not i:
                repo.create_story(c, "s", "news", at)
            repo.add_to_story(c, "s", aid, at)
            repo.set_image(c, aid, stored.get(n), "", 3)
        repo.settings_put(c, {"minSources": 2})  # four sources, under the default
    server = serve_app(create_app(cfg, empty_db, resolver=fake_resolver))
    url = next(server)
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)
            page.wait_for_selector(".ov-lead")
            assert HEADLINES["titles"] in page.inner_text(".ov-lead")

            def check(box: str):
                page.wait_for_selector(f"{box} .thumb", state="attached")
                if shown is None:
                    assert page.locator(f"{box} .thumb.ph").count() == 1
                else:
                    assert page.get_attribute(f"{box} .thumb img", "src") == f"api/images/{stored[shown]}", box

            check(".ov-lead")
            page.click('[data-act="view"][data-v="digest"]')
            check(".s-card")
            check(".r-head")
            browser.close()
    finally:
        next(server, None)
    assert not errors, errors


@pytest.mark.ui
def test_the_page_shows_the_copy_or_a_placeholder_in_the_same_place(cfg, empty_db):
    sync_api = pytest.importorskip("playwright.sync_api")
    cfg.ingest.fulltext_rate_per_host_s = 0
    with empty_db.tx() as c:
        repo.upsert_folder(c, Folder(id="news", name="News"))
        for f in ("a", "b"):
            repo.upsert_feed(c, Feed(id=f, folder="news", name=f.upper(), url=f"https://x.test/{f}.xml",
                                     cfg=FeedCfg(ft="feed")))
        with_picture = article(c, "pictured", cdn("good"))
        at = utc_now() - timedelta(hours=1)
        repo.add_to_story(c, "s-pictured", repo.insert_article(c, Article(
            id=0, feed="b", title="pictured too", text="x", url="https://x.test/p2", guid="p2", at=at,
            first_seen_at=at)), at)
        article(c, "bare", None)
        repo.bookmark_set(c, with_picture, True)
    publisher = Publisher()
    with respx.mock(assert_all_called=False) as mock:
        mock.get(url__regex=r"https://cdn\.example\.test/.*").mock(side_effect=publisher)
        mock.route(host="127.0.0.1").pass_through()
        with TestClient(create_app(cfg, empty_db, resolver=fake_resolver)) as client:
            run(client)
    app = create_app(cfg, empty_db, resolver=fake_resolver)
    server = serve_app(app)
    url = next(server)
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            outside, errors = [], []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url)
                       else (outside.append(r.request.url), r.abort()))
            page.goto(url)
            page.wait_for_selector(".ov-sec")
            page.click('[data-act="view"][data-v="saved"]')
            page.wait_for_function("[...document.querySelectorAll('.fcard .thumb img')].some(i => i.naturalWidth > 0)")
            page.click('[data-act="view"][data-v="headlines"]')
            page.click('[data-act="scope"][data-scope="feed:a"]')
            page.wait_for_function("document.querySelectorAll('.fcard').length === 2")
            page.wait_for_function("document.querySelector('.fcard .thumb img')?.naturalWidth > 0")
            assert page.locator(".fcard .thumb").count() == 2 and page.locator(".fcard .thumb.ph").count() == 1
            sizes = {tuple(round(v) for v in (b["width"], b["height"])) for b in
                     (e.bounding_box() for e in page.locator(".fcard .thumb").all())}
            assert len(sizes) == 1, sizes  # the placeholder takes exactly the picture's place
            assert "gradient" in page.eval_on_selector(".thumb.ph", "e => getComputedStyle(e).backgroundImage")
            # a copy that has gone missing turns into the placeholder, not a broken picture
            for f in images.directory(empty_db.path).iterdir():
                f.unlink()
            page.reload()
            page.click('[data-act="view"][data-v="saved"]')
            page.wait_for_function("document.querySelectorAll('.fcard .thumb.ph').length === 1")
            assert page.locator(".fcard .thumb img").count() == 0
            browser.close()
    finally:
        next(server, None)
    assert not outside and not errors, (outside, errors)
