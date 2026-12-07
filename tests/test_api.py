"""Tests for Pixiv AJAX payload parsing and API client."""

from __future__ import annotations

from easypixiv.api import PixivApiClient, parse_illust_payload


def test_parse_illust_payload_single_multi_ugoira_and_errors():
    single = parse_illust_payload(
        "100",
        {
            "error": False,
            "body": {
                "title": "Single Piece",
                "pageCount": 1,
                "illustType": 0,
                "urls": {"original": "https://i.pximg.net/img-original/img/100_p0.png"},
            },
        },
    )
    assert single is not None
    assert single.title == "Single Piece"
    assert single.image_urls == ["https://i.pximg.net/img-original/img/100_p0.png"]
    assert single.is_ugoira is False

    multi = parse_illust_payload(
        "200",
        {
            "error": False,
            "body": {
                "title": "Multi Piece - pixiv",
                "pageCount": 2,
                "illustType": 0,
                "urls": {"original": "https://i.pximg.net/img-original/img/200_p0.jpg"},
            },
        },
        pages_json={
            "error": False,
            "body": [
                {"urls": {"original": "https://i.pximg.net/img-original/img/200_p0.jpg"}},
                {"urls": {"original": "https://i.pximg.net/img-original/img/200_p1.png"}},
            ],
        },
    )
    assert multi is not None
    assert multi.title == "Multi Piece"
    assert multi.image_urls == [
        "https://i.pximg.net/img-original/img/200_p0.jpg",
        "https://i.pximg.net/img-original/img/200_p1.png",
    ]

    ugoira = parse_illust_payload(
        "300",
        {
            "error": False,
            "body": {"title": "Anim", "pageCount": 1, "illustType": 2},
        },
        ugoira_json={
            "error": False,
            "body": {"originalSrc": "https://i.pximg.net/img-zip-ugoira/img/300_ugoira1920x1080.zip"},
        },
    )
    assert ugoira is not None
    assert ugoira.is_ugoira is True
    assert ugoira.source == "ugoira"
    assert ugoira.image_urls == [
        "https://i.pximg.net/img-zip-ugoira/img/300_ugoira1920x1080.zip"
    ]

    # Unauthenticated R18 artwork gives null urls.original -> returns None
    unauth = parse_illust_payload(
        "400",
        {"error": False, "body": {"title": "Hidden", "pageCount": 1, "urls": {"original": None}}},
    )
    assert unauth is None

    errored = parse_illust_payload("500", {"error": True, "body": []})
    assert errored is None


class _FakeResp:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class _FakeSession:
    def __init__(self, responses: dict[str, _FakeResp]):
        self._responses = responses
        self.calls: list[str] = []

    def get(self, url: str, headers=None, timeout=None):
        self.calls.append(url)
        return self._responses[url]

    def close(self):
        pass


def test_pixiv_api_client_fetches_multipage():
    fake_session = _FakeSession(
        {
            "https://www.pixiv.net/ajax/illust/777": _FakeResp(
                200,
                {
                    "error": False,
                    "body": {"title": "Comic", "pageCount": 2, "illustType": 0, "urls": {}},
                },
            ),
            "https://www.pixiv.net/ajax/illust/777/pages": _FakeResp(
                200,
                {
                    "error": False,
                    "body": [
                        {"urls": {"original": "https://i.pximg.net/img-original/img/777_p0.jpg"}},
                        {"urls": {"original": "https://i.pximg.net/img-original/img/777_p1.jpg"}},
                    ],
                },
            ),
        }
    )
    client = PixivApiClient(session=fake_session)  # type: ignore[arg-type]
    cookies = [{"name": "PHPSESSID", "value": "sess", "domain": ".pixiv.net"}]

    artwork = client.fetch_artwork("777", cookies=cookies)
    assert artwork is not None
    assert artwork.title == "Comic"
    assert len(artwork.image_urls) == 2
    assert len(fake_session.calls) == 2
