"""Offline tests for the Douyin login flow and cookie priority."""

import json
from collections.abc import Callable
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest

from data.plugins.astrbot_plugin_parser.core.config import PluginConfig
from data.plugins.astrbot_plugin_parser.core.models import LoginStatus
from data.plugins.astrbot_plugin_parser.core.parsers import douyin as douyin_pkg
from data.plugins.astrbot_plugin_parser.core.parsers.douyin import DouyinParser
from data.plugins.astrbot_plugin_parser.core.parsers.douyin import login as dy_login

PNG_BASE64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def make_qr_src() -> str:
    return f"data:image/png;base64,{PNG_BASE64}"


# ---------------- parse_qr_image_src ----------------


def test_parse_qr_image_src_decodes_png():
    png = dy_login.parse_qr_image_src(make_qr_src())
    assert png.startswith(b"\x89PNG\r\n\x1a\n")


@pytest.mark.parametrize(
    "src", [None, "", "https://example.com/qr.png", "data:image/jpeg;base64,AAAA"]
)
def test_parse_qr_image_src_rejects_invalid(src):
    with pytest.raises(ValueError):
        dy_login.parse_qr_image_src(src)


# ---------------- cookie helpers ----------------


def test_cookies_have_session_detects_sessionid():
    cookies = [
        {"name": "ttwid", "value": "x"},
        {"name": "sessionid", "value": "abc"},
    ]
    assert dy_login.cookies_have_session(cookies) is True


def test_cookies_have_session_ignores_empty_session():
    cookies = [{"name": "sessionid", "value": ""}]
    assert dy_login.cookies_have_session(cookies) is False
    assert dy_login.cookies_have_session([]) is False


def test_credential_from_cookies_drops_empty_values():
    cookies = [
        {"name": "sessionid", "value": "abc"},
        {"name": "empty", "value": ""},
        {"name": "", "value": "orphan"},
    ]
    credential = dy_login.credential_from_cookies(cookies)
    assert credential == {"sessionid": "abc"}


# ---------------- credential persistence ----------------


def test_save_credential_writes_file_without_empty_values(
    make_parser_config: Callable[..., PluginConfig],
):
    login = dy_login.DouyinLogin(make_parser_config("douyin"))
    login._save_credential({"sessionid": "abc", "empty": "", "ttwid": "x"})

    saved = json.loads(login.credential_file.read_text(encoding="utf-8"))
    assert saved == {"sessionid": "abc", "ttwid": "x"}


def test_save_credential_skips_empty_mapping(
    make_parser_config: Callable[..., PluginConfig],
):
    login = dy_login.DouyinLogin(make_parser_config("douyin"))
    login._save_credential({})
    assert not login.credential_file.exists()


# ---------------- validity check ----------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"data": {"error_code": 0, "user_id": 123}}, True),
        ({"data": {"error_code": 13}}, False),
        ({"message": "error"}, False),
        (None, False),
    ],
    ids=["valid", "expired", "error", "none"],
)
async def test_check_credential_valid(http, response, payload, expected):
    http.get.side_effect = [response(payload) if payload is not None else None]
    if payload is None:
        http.get.side_effect = [Exception("boom")]
    result = await dy_login.check_credential_valid(http, "sessionid=abc")
    assert result is expected


# ---------------- login flow statuses ----------------


@pytest.mark.asyncio
async def test_login_flow_success_saves_credential(monkeypatch, tmp_path):
    login = dy_login.DouyinLogin(SimpleNamespace(data_dir=tmp_path))
    qr_png = dy_login.parse_qr_image_src(make_qr_src())

    browser = MagicMock()
    browser.close = AsyncMock()
    context = MagicMock()
    context.cookies = AsyncMock(
        side_effect=[
            [],
            [{"name": "sessionid", "value": "s1"}, {"name": "ttwid", "value": "t"}],
            [{"name": "sessionid", "value": "s1"}, {"name": "ttwid", "value": "t"}],
        ]
    )
    browser.new_context = AsyncMock(return_value=context)

    pw = MagicMock()
    pw.chromium.launch = AsyncMock(return_value=browser)
    pw.stop = AsyncMock()
    pw.start = AsyncMock(return_value=pw)

    page = MagicMock()
    page.goto = AsyncMock()
    page.locator = Mock(
        return_value=MagicMock(
            first=MagicMock(
                click=AsyncMock(),
                get_attribute=AsyncMock(return_value=make_qr_src()),
            )
        )
    )
    context.new_page = AsyncMock(return_value=page)

    monkeypatch.setattr("playwright.async_api.async_playwright", lambda: pw)
    monkeypatch.setattr(dy_login.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(dy_login, "POLL_INTERVAL", 0)

    statuses = []
    async for event in login.run():
        statuses.append(event.status)
        if event.status == LoginStatus.QR_READY:
            assert event.qr_code == qr_png

    assert statuses == [
        LoginStatus.QR_READY,
        LoginStatus.SCANNED,
        LoginStatus.SUCCESS,
    ]
    saved = json.loads((tmp_path / "cookies" / "douyin_credential.json").read_text())
    assert saved == {"sessionid": "s1", "ttwid": "t"}
    browser.close.assert_awaited_once()
    pw.stop.assert_awaited_once()


@pytest.mark.asyncio
async def test_login_flow_timeout(monkeypatch, tmp_path):
    login = dy_login.DouyinLogin(SimpleNamespace(data_dir=tmp_path))

    browser = MagicMock()
    browser.close = AsyncMock()
    context = MagicMock()
    context.cookies = AsyncMock(return_value=[{"name": "ttwid", "value": "x"}])
    page = MagicMock()
    page.goto = AsyncMock()
    page.locator = Mock(
        return_value=MagicMock(
            first=MagicMock(
                click=AsyncMock(),
                get_attribute=AsyncMock(return_value=make_qr_src()),
            )
        )
    )
    context.new_page = AsyncMock(return_value=page)
    browser.new_context = AsyncMock(return_value=context)

    pw = MagicMock()
    pw.chromium.launch = AsyncMock(return_value=browser)
    pw.stop = AsyncMock()
    pw.start = AsyncMock(return_value=pw)
    monkeypatch.setattr("playwright.async_api.async_playwright", lambda: pw)

    # Fake the loop deadline so the first poll reports TIMEOUT.
    times = iter([0.0, 1000.0, 1000.0, 1000.0])
    monkeypatch.setattr(
        dy_login.asyncio, "get_running_loop", lambda: SimpleNamespace(
            time=lambda: next(times, 1000.0)
        )
    )
    monkeypatch.setattr(dy_login.asyncio, "sleep", AsyncMock())

    statuses = [event.status async for event in login.run()]
    assert statuses == [LoginStatus.QR_READY, LoginStatus.TIMEOUT]
    assert not (tmp_path / "cookies" / "douyin_credential.json").exists()
    browser.close.assert_awaited_once()


# ---------------- parser cookie priority ----------------


@pytest.mark.asyncio
async def test_parser_prefers_login_credential_file(
    make_parser, monkeypatch, tmp_path
):
    credential_file = tmp_path / "cookies" / "douyin_credential.json"
    credential_file.parent.mkdir(parents=True)
    credential_file.write_text(
        json.dumps({"sessionid": "from-login"}), encoding="utf-8"
    )
    monkeypatch.setattr(
        douyin_pkg, "check_credential_valid", AsyncMock(return_value=True)
    )
    parser = make_parser(DouyinParser, cookies="sessionid=manual")

    await parser._apply_login_cookies()

    assert parser.ios_headers["Cookie"] == "sessionid=from-login"
    assert parser.android_headers["Cookie"] == "sessionid=from-login"


@pytest.mark.asyncio
async def test_parser_falls_back_to_manual_cookie_when_login_invalid(
    make_parser, monkeypatch, tmp_path
):
    credential_file = tmp_path / "cookies" / "douyin_credential.json"
    credential_file.parent.mkdir(parents=True)
    credential_file.write_text(
        json.dumps({"sessionid": "stale"}), encoding="utf-8"
    )
    monkeypatch.setattr(
        douyin_pkg, "check_credential_valid", AsyncMock(return_value=False)
    )
    parser = make_parser(DouyinParser, cookies="sessionid=manual")

    await parser._apply_login_cookies()

    assert parser.ios_headers["Cookie"] == "sessionid=manual"


@pytest.mark.asyncio
async def test_parser_without_login_file_uses_cookiejar(make_parser, monkeypatch):
    check = AsyncMock(return_value=False)
    monkeypatch.setattr(douyin_pkg, "check_credential_valid", check)
    parser = make_parser(DouyinParser, cookies="sessionid=manual")

    await parser._apply_login_cookies()

    assert parser.ios_headers["Cookie"] == "sessionid=manual"
    check.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_cookie_overrides_same_name_and_merges_rest(
    make_parser, monkeypatch, tmp_path
):
    credential_file = tmp_path / "cookies" / "douyin_credential.json"
    credential_file.parent.mkdir(parents=True)
    credential_file.write_text(
        json.dumps({"sessionid": "from-login", "extra": "yes"}), encoding="utf-8"
    )
    monkeypatch.setattr(
        douyin_pkg, "check_credential_valid", AsyncMock(return_value=True)
    )
    parser = make_parser(DouyinParser, cookies="sessionid=manual; ttwid=keep")

    await parser._apply_login_cookies()

    merged = parser.ios_headers["Cookie"]
    assert "sessionid=from-login" in merged
    assert "ttwid=keep" in merged
    assert "extra=yes" in merged
    assert "sessionid=manual" not in merged


@pytest.mark.asyncio
async def test_login_cookie_applied_only_once(make_parser, monkeypatch, tmp_path):
    credential_file = tmp_path / "cookies" / "douyin_credential.json"
    credential_file.parent.mkdir(parents=True)
    credential_file.write_text(
        json.dumps({"sessionid": "from-login"}), encoding="utf-8"
    )
    check = AsyncMock(return_value=True)
    monkeypatch.setattr(douyin_pkg, "check_credential_valid", check)
    parser = make_parser(DouyinParser, cookies="sessionid=manual")

    await parser._apply_login_cookies()
    await parser._apply_login_cookies()

    check.assert_awaited_once()


def test_parser_exposes_login_flow(make_parser):
    parser = make_parser(DouyinParser)
    assert callable(parser.login_flow)
    assert parser.login.credential_file.name == "douyin_credential.json"

# ---------------- login proxy resolution ----------------


def _cfg_with_proxy(*, use_proxy, proxy):
    return SimpleNamespace(
        parser=SimpleNamespace(douyin=SimpleNamespace(use_proxy=use_proxy)),
        network=SimpleNamespace(proxy=proxy),
    )


def test_login_proxy_used_when_enabled():
    assert dy_login.DouyinLogin._resolve_proxy(
        _cfg_with_proxy(use_proxy=True, proxy="http://127.0.0.1:7890")
    ) == "http://127.0.0.1:7890"


def test_login_proxy_none_when_disabled():
    assert (
        dy_login.DouyinLogin._resolve_proxy(
            _cfg_with_proxy(use_proxy=False, proxy="http://127.0.0.1:7890")
        )
        is None
    )


def test_login_proxy_none_when_blank():
    assert (
        dy_login.DouyinLogin._resolve_proxy(
            _cfg_with_proxy(use_proxy=True, proxy="   ")
        )
        is None
    )


def test_login_proxy_trims_whitespace():
    assert dy_login.DouyinLogin._resolve_proxy(
        _cfg_with_proxy(use_proxy=True, proxy="  http://10.0.0.1:8080  ")
    ) == "http://10.0.0.1:8080"


def test_login_proxy_none_on_missing_config():
    assert dy_login.DouyinLogin._resolve_proxy(SimpleNamespace()) is None

