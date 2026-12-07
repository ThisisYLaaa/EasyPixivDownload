"""Pure parsing, URL normalization, and filesystem naming utilities."""

from __future__ import annotations

import re
from urllib.parse import urlparse

_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *{f"COM{i}" for i in range(1, 10)},
    *{f"LPT{i}" for i in range(1, 10)},
}

_EXCLUDED_IMAGE_SEGMENTS = (
    "/user-profile/",
    "/novel-cover/",
    "/background/",
    "s.pximg.net",
)

_SIZE_SUFFIX_RE = re.compile(
    r"_(?:master1200|master|square1200|custom1200|standard_square0|square0|thumb\w*|mobile)"
    r"(?=\.(?:jpe?g|png|gif|webp)$)",
    flags=re.IGNORECASE,
)


def extract_artwork_id(text: str) -> str | None:
    """Extract a numeric Pixiv artwork ID from a URL or bare ID string."""
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    if re.fullmatch(r"\d+", cleaned):
        return cleaned
    match = re.search(r"artworks/(\d+)", cleaned)
    if match:
        return match.group(1)
    match = re.search(r"[?&]illust_id=(\d+)", cleaned)
    if match:
        return match.group(1)
    return None


def normalize_artwork_url(text: str) -> str | None:
    """Normalize a Pixiv URL or bare artwork ID into canonical artwork URL form."""
    art_id = extract_artwork_id(text)
    if not art_id:
        return None
    return f"https://www.pixiv.net/artworks/{art_id}"


def parse_artwork_inputs(raw_text: str) -> list[str]:
    """Split multi-line/comma/whitespace inputs into unique normalized artwork URLs."""
    if not raw_text:
        return []
    tokens = re.split(r"[\s,;]+", raw_text.strip())
    seen: set[str] = set()
    urls: list[str] = []
    for token in tokens:
        if not token:
            continue
        normalized = normalize_artwork_url(token)
        if normalized and normalized not in seen:
            seen.add(normalized)
            urls.append(normalized)
    return urls


def is_artwork_image_url(url: str) -> bool:
    """Return True if URL looks like an i.pximg.net artwork image (not avatar/bg)."""
    if not url or "i.pximg.net" not in url:
        return False
    lowered = url.lower()
    return not any(seg in lowered for seg in _EXCLUDED_IMAGE_SEGMENTS)


def to_original_image_url(url: str) -> str:
    """Convert a Pixiv master/thumbnail URL into an ``img-original`` URL."""
    if not url or "i.pximg.net" not in url:
        return url
    if "/img-original/" in url:
        return url
    match = re.search(
        r"^(https?://i\.pximg\.net/)(?:c/[^/]+/)?img-master/(img/.+)$",
        url,
    )
    if not match:
        return url
    prefix, tail = match.group(1), match.group(2)
    cleaned_tail = _SIZE_SUFFIX_RE.sub("", tail, count=1)
    return f"{prefix}img-original/{cleaned_tail}"


def organize_original_urls(
    raw_urls: list[str],
    artwork_id: str | None = None,
) -> list[str]:
    """Filter, convert to original URLs, deduplicate, and sort by page index."""
    candidates = [u for u in raw_urls if isinstance(u, str) and is_artwork_image_url(u)]
    if artwork_id:
        matching = [
            u for u in candidates
            if re.search(rf"/{re.escape(artwork_id)}(?:_p\d+|_|\.)", u)
        ]
        if matching:
            candidates = matching

    seen: set[str] = set()
    out: list[str] = []
    for raw_url in candidates:
        orig = to_original_image_url(raw_url)
        if not orig or orig in seen:
            continue
        seen.add(orig)
        out.append(orig)

    def _page_sort_key(item: str) -> tuple[int, int, str]:
        page_match = re.search(r"_p(\d+)(?=\.[^./?]+(?:$|\?)|$)", item)
        if page_match:
            return (0, int(page_match.group(1)), item)
        return (1, 0, item)

    out.sort(key=_page_sort_key)
    return out


def clean_title(text: str) -> str:
    """Remove trailing Pixiv site suffix from a webpage or artwork title."""
    cleaned = (text or "").strip()
    cleaned = re.sub(r"\s*[-–—]\s*pixiv\s*$", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def safe_dir_name(
    name: str,
    fallback: str = "untitled",
    max_length: int = 120,
) -> str:
    """Sanitize an arbitrary title into a safe cross-platform directory name."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        return fallback
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" .")
    if not cleaned:
        return fallback
    stem = cleaned.split(".")[0].upper()
    if stem in _WINDOWS_RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned


def safe_filename_from_url(url: str, index: int = 0) -> str:
    """Derive a safe file basename from an image or archive URL."""
    path = urlparse(url).path
    name = path.rsplit("/", 1)[-1].strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    if not name or "." not in name or len(name) > 120:
        return f"image_{index:04d}.jpg"
    return name
