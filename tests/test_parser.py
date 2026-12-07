"""Tests for URL parsing and filesystem naming utilities."""

from __future__ import annotations

from easypixiv.parser import (
    clean_title,
    extract_artwork_id,
    normalize_artwork_url,
    parse_artwork_inputs,
    safe_dir_name,
    safe_filename_from_url,
)


def test_extract_artwork_id_and_normalize():
    assert extract_artwork_id("https://www.pixiv.net/artworks/149312528") == "149312528"
    assert extract_artwork_id("https://www.pixiv.net/en/artworks/123456#1") == "123456"
    assert (
        extract_artwork_id("https://www.pixiv.net/member_illust.php?mode=medium&illust_id=98765")
        == "98765"
    )
    assert extract_artwork_id("  149312528  ") == "149312528"
    assert extract_artwork_id("https://example.com/nope") is None
    assert extract_artwork_id("") is None

    assert normalize_artwork_url("149312528") == "https://www.pixiv.net/artworks/149312528"
    assert normalize_artwork_url("invalid") is None


def test_parse_artwork_inputs_deduplicates_and_preserves_order():
    raw = """
    https://www.pixiv.net/artworks/111
    222, https://www.pixiv.net/en/artworks/111#2
    https://www.pixiv.net/member_illust.php?illust_id=333
    not-a-url
    """
    assert parse_artwork_inputs(raw) == [
        "https://www.pixiv.net/artworks/111",
        "https://www.pixiv.net/artworks/222",
        "https://www.pixiv.net/artworks/333",
    ]


def test_clean_title_and_safe_dir_and_filename():
    assert clean_title("Test Title - pixiv") == "Test Title"
    assert clean_title("  ") == ""

    assert safe_dir_name('foo:bar/baz*?"<>|  ...') == "foo_bar_baz______"
    assert safe_dir_name("CON") == "_CON"
    assert safe_dir_name("   ", fallback="artwork_1") == "artwork_1"
    assert len(safe_dir_name("a" * 200, max_length=50)) == 50

    assert safe_filename_from_url("https://i.pximg.net/img-original/img/123_p0.png?foo=1") == "123_p0.png"
    assert safe_filename_from_url("https://example.com/", index=3) == "image_0003.jpg"
