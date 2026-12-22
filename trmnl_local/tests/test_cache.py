import re

from app.cache import ViewCache, filename_for


def test_filename_is_hash_prefix():
    assert re.fullmatch(r"[0-9a-f]{16}\.png", filename_for(b"a"))
    assert filename_for(b"a") != filename_for(b"b")


def test_put_and_latest():
    c = ViewCache()
    fn = c.put("home", b"a")
    assert fn == filename_for(b"a")
    assert c.latest("home") == (fn, b"a")
    assert c.by_filename(fn) == b"a"


def test_same_bytes_same_filename():
    c = ViewCache()
    c.put("home", b"a")
    c.put("home", b"b")
    assert c.put("home", b"b") == filename_for(b"b")
    assert c.by_filename(filename_for(b"a")) == b"a"  # a re-put of b doesn't evict a
    assert c.latest("home") == (filename_for(b"b"), b"b")


def test_previous_image_still_served():
    c = ViewCache()
    c.put("home", b"a")
    c.put("home", b"b")
    assert c.by_filename(filename_for(b"a")) == b"a"


def test_third_image_evicts_oldest():
    c = ViewCache()
    for b in (b"a", b"b", b"c"):
        c.put("home", b)
    assert c.by_filename(filename_for(b"a")) is None
    assert c.by_filename(filename_for(b"b")) == b"b"
    assert c.by_filename(filename_for(b"c")) == b"c"


def test_views_are_independent():
    c = ViewCache()
    c.put("home", b"a")
    c.put("energy", b"b")
    c.put("energy", b"c")
    c.put("energy", b"d")
    assert c.by_filename(filename_for(b"a")) == b"a"


def test_unknown_view():
    c = ViewCache()
    assert c.latest("x") is None
    assert c.by_filename("nope.png") is None
