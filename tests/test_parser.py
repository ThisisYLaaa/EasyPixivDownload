"""Tests for URL parsing, original image URL conversion, and filename safety."""

from __future__ import annotations

from easypixiv.parser import (
    clean_title,
    extract_artwork_id,
    normalize_artwork_url,
    organize_original_urls,
    parse_artwork_inputs,
    safe_dir_name,
    safe_filename_from_url,
    to_original_image_url,
)


def test_extract_artwork_id_and_normalize():
    assert extract_artwork_id("https://www.pixiv.net/artworks/149312528") == "149312528"
    assert extract_artwork_id("https://www.pixiv.net/en/artworks/123456#1") == "123456"
    assert extract_artwork_id("https://www.pixiv.net/member_illust.php?mode=medium&illust_id=98765") == "98765"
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


def test_to_original_image_url_preserves_page_suffix_and_converts_variants():
    master = "https://i.pximg.net/img-master/img/2025/01/02/03/04/05/123456_p0_master1200.jpg"
    assert (
        to_original_image_url(master)
        == "https://i.pximg.net/img-original/img/2025/01/02/03/04/05/123456_p0.jpg"
    )

    square = "https://i.pximg.net/c/250x250_80_a2/img-master/img/2025/01/02/03/04/05/123456_p12_square1200.jpg"
    assert (
        to_original_image_url(square)
        == "https://i.pximg.net/img-original/img/2025/01/02/03/04/05/123456_p12.jpg"
    )

    # Regression: a URL without _master suffix must NOT lose _p0
    plain_master = "https://i.pximg.net/img-master/img/2025/01/02/03/04/05/123456_p0.png"
    assert (
        to_original_image_url(plain_master)
        == "https://i.pximg.net/img-original/img/2025/01/02/03/04/05/123456_p0.png"
    )

    orig = "https://i.pximg.net/img-original/img/2025/01/02/03/04/05/123456_p0.png"
    assert to_original_image_url(orig) == orig


def test_organize_original_urls_filters_unrelated_and_sorts_pages():
    raw = [
        "https://i.pximg.net/user-profile/img/2024/01/01/avatar.jpg",
        "https://i.pximg.net/img-master/img/2025/01/01/999999_p0_master1200.jpg",
        "https://i.pximg.net/img-master/img/2025/01/01/123456_p10_master1200.jpg",
        "https://i.pximg.net/img-master/img/2025/01/01/123456_p2_master1200.jpg",
        "https://i.pximg.net/c/250x250_80_a2/img-master/img/2025/01/01/123456_p0_square1200.jpg",
        "https://i.pximg.net/img-original/img/2025/01/01/123456_p0.jpg",
    ]
    assert organize_original_urls(raw, artwork_id="123456") == [
        "https://i.pximg.net/img-original/img/2025/01/01/123456_p0.jpg",
        "https://i.pximg.net/img-original/img/2025/01/01/123456_p2.jpg",
        "https://i.pximg.net/img-original/img/2025/01/01/123456_p10.jpg",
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
