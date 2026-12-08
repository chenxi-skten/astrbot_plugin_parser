"""Douyin QR login flow driven by Playwright."""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import AsyncGenerator

from aiohttp import ClientSession

from astrbot.api import logger

from ...config import PluginConfig
from ...models import LoginEvent, LoginStatus

LOGIN_PAGE_URL = "https://www.douyin.com/"
LOGIN_BUTTON_SELECTOR = 'button:has-text("登录")'
LOGIN_MODAL_SELECTOR = "#douyin-login-new-id"
QR_SELECTOR = "#douyin_login_comp_scan_code_qrcode img"
LOGIN_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
SESSION_COOKIE_NAME = "sessionid"
ACCOUNT_INFO_URL = "https://www.douyin.com/passport/account/info/v2/"
ACCOUNT_INFO_OK = 0
ACCOUNT_INFO_EXPIRED = 13
POLL_INTERVAL = 2.0
QR_TIMEOUT = 120.0


def parse_qr_image_src(src: str | None) -> bytes:
    """Decode a Douyin login QR `<img>` data URL into PNG bytes.

    Args:
        src: The `src` attribute, expected to be a base64 PNG data URL.

    Returns:
        Raw PNG bytes.

    Raises:
        ValueError: The `src` is missing or not a base64 PNG data URL.
    """
    prefix = "data:image/png;base64,"
    if not src or not src.startswith(prefix):
        raise ValueError("Douyin login QR image src is not a base64 PNG")
    return base64.b64decode(src[len(prefix) :])


def cookies_have_session(cookies: list[dict]) -> bool:
    """Return whether exported browser cookies contain a Douyin session.

    Args:
        cookies: Playwright cookie dicts to inspect.

    Returns:
        True when a non-empty `sessionid` cookie exists.
    """
    return any(
        cookie.get("name") == SESSION_COOKIE_NAME and cookie.get("value")
        for cookie in cookies
    )


def credential_from_cookies(cookies: list[dict]) -> dict[str, str]:
    """Export douyin.com cookies as a flat name/value credential mapping.

    Args:
        cookies: Playwright cookie dicts covering douyin.com domains.

    Returns:
        Cookie name/value pairs with empty values dropped.
    """
    credential: dict[str, str] = {}
    for cookie in cookies:
        name = str(cookie.get("name") or "")
        value = str(cookie.get("value") or "")
        if name and value:
            credential[name] = value
    return credential


async def check_credential_valid(session: ClientSession, cookies_str: str) -> bool:
    """Check whether a Douyin cookie still carries a logged-in session.

    Args:
        session: HTTP session used for the account-info request.
        cookies_str: Cookie header value for douyin.com.

    Returns:
        True when the account-info API reports a logged-in user.
    """
    headers = {
        "User-Agent": LOGIN_USER_AGENT,
        "Referer": "https://www.douyin.com/",
        "Cookie": cookies_str,
    }
    try:
        async with session.get(ACCOUNT_INFO_URL, headers=headers) as response:
            payload = await response.json(content_type=None)
    except Exception as exc:  # noqa: BLE001 - 检测失败时按未登录处理
        logger.debug("Douyin credential check request failed: %r", exc)
        return False
    if not isinstance(payload, dict):
        return False
    data = payload.get("data") or {}
    error_code = data.get("error_code")
    if error_code == ACCOUNT_INFO_OK and data.get("user_id"):
        return True
    if error_code in (ACCOUNT_INFO_EXPIRED,) or payload.get("message") == "error":
        logger.info("抖音 cookie 失效，请发送 解析登录 抖音")
    return False


class DouyinLogin:
    """抖音扫码登录类，接口与 BilibiliLogin 保持一致。"""

    def __init__(self, config: PluginConfig):
        self.credential_file = config.data_dir / "cookies" / "douyin_credential.json"
        self._login_lock = asyncio.Lock()
        self.proxy = self._resolve_proxy(config)

    @staticmethod
    def _resolve_proxy(config: PluginConfig) -> str | None:
        """Resolve the proxy used by the login browser.

        Douyin gates login by client region, so the browser must leave through
        the same exit as the parser. Without this the browser falls back to the
        host's direct route, which can land on an overseas node and make the
        login fail or report an unexpected IP.

        Args:
            config: Plugin configuration holding network and parser settings.

        Returns:
            The proxy URL, or None to connect directly.
        """
        try:
            use_proxy = config.parser.douyin.use_proxy
        except (AttributeError, KeyError):
            return None
        if not use_proxy:
            return None
        proxy = getattr(getattr(config, "network", None), "proxy", "") or ""
        return proxy.strip() or None

    async def run(self) -> AsyncGenerator[LoginEvent, None]:
        """Run the QR login flow and persist cookies on success.

        Yields:
            The QR image and subsequent login status updates.
        """
        async with self._login_lock:
            try:
                async for event in self._login_with_playwright():
                    yield event
            except Exception:
                logger.exception("Douyin QR login failed")
                yield LoginEvent(LoginStatus.FAILED)

    def _save_credential(self, cookies: dict[str, str]) -> None:
        """Store the Douyin login cookies, dropping empty values."""
        cleaned = {name: value for name, value in cookies.items() if value}
        if not cleaned:
            logger.warning("抖音凭证为空, 跳过保存")
            return
        self.credential_file.parent.mkdir(parents=True, exist_ok=True)
        self.credential_file.write_text(
            json.dumps(cleaned, ensure_ascii=False), encoding="utf-8"
        )

    async def _log_egress(self, page) -> None:
        """Log the browser's real egress IP and region.

        Douyin gates login by client region, so a mismatch between the
        configured proxy and the actual route is the first thing to check when
        login fails. Failures here are ignored: this is diagnostics only.

        Args:
            page: The Playwright page used for the login flow.
        """
        try:
            response = await page.context.request.get(
                "https://api.ip.sb/geoip", timeout=10000
            )
            if not response.ok:
                return
            data = await response.json()
            logger.info(
                "抖音登录出口 IP: %s (%s %s, %s)",
                data.get("ip"),
                data.get("country"),
                data.get("city") or "",
                data.get("asn_organization") or "",
            )
        except Exception:  # noqa: BLE001 - 诊断失败不影响登录
            logger.debug("抖音登录出口 IP 探测失败", exc_info=True)

    async def _login_with_playwright(self) -> AsyncGenerator[LoginEvent, None]:
        """Open douyin.com headlessly, surface the QR code, and poll cookies.

        Yields:
            QR_READY with the QR PNG, SCANNED once a session cookie appears,
            then SUCCESS after exporting cookies, or EXPIRED/TIMEOUT/FAILED.
        """
        from playwright.async_api import async_playwright

        pw_instance = None
        browser = None
        try:
            pw_instance = await async_playwright().start()
            launch_args: dict[str, object] = {"headless": True}
            if self.proxy:
                launch_args["proxy"] = {"server": self.proxy}
                logger.info("抖音登录浏览器使用代理: %s", self.proxy)
            else:
                logger.info("抖音登录浏览器未配置代理, 将直连")
            browser = await pw_instance.chromium.launch(**launch_args)
            context = await browser.new_context(
                user_agent=LOGIN_USER_AGENT,
                viewport={"width": 1280, "height": 900},
                locale="zh-CN",
            )
            page = await context.new_page()
            await page.goto(
                LOGIN_PAGE_URL, wait_until="domcontentloaded", timeout=45000
            )

            login_button = page.locator(LOGIN_BUTTON_SELECTOR).first
            await login_button.click(timeout=15000)

            qr_image = page.locator(QR_SELECTOR).first
            qr_png: bytes | None = None
            # Douyin renders the QR client-side after the login modal opens, so
            # poll longer than the old fixed 15s: a slow first load through a
            # proxy routinely needs more than that.
            for _ in range(30):
                try:
                    src = await qr_image.get_attribute("src", timeout=2000)
                except Exception:  # noqa: BLE001 - 二维码尚未渲染
                    src = None
                if src:
                    try:
                        qr_png = parse_qr_image_src(src)
                    except ValueError:
                        qr_png = None
                if qr_png:
                    break
                await asyncio.sleep(1)
            if not qr_png:
                logger.warning("抖音登录二维码未出现, 放弃本次登录")
                yield LoginEvent(LoginStatus.FAILED)
                return

            await self._log_egress(page)
            yield LoginEvent(LoginStatus.QR_READY, qr_code=qr_png)

            scanned_reported = False
            deadline = asyncio.get_running_loop().time() + QR_TIMEOUT
            while asyncio.get_running_loop().time() < deadline:
                cookies = await context.cookies()
                if cookies_have_session(cookies):
                    if not scanned_reported:
                        yield LoginEvent(LoginStatus.SCANNED)
                        scanned_reported = True
                    credential = credential_from_cookies(
                        await context.cookies(domain="douyin.com")
                    )
                    self._save_credential(credential)
                    yield LoginEvent(LoginStatus.SUCCESS)
                    return
                await asyncio.sleep(POLL_INTERVAL)

            yield LoginEvent(LoginStatus.TIMEOUT)
        except Exception as exc:  # noqa: BLE001 - 登录流程异常统一报 FAILED
            logger.warning("Douyin QR login flow error: %r", exc)
            yield LoginEvent(LoginStatus.FAILED)
        finally:
            if browser is not None:
                try:
                    await browser.close()
                except Exception:  # noqa: BLE001
                    logger.debug("Douyin login browser close failed", exc_info=True)
            if pw_instance is not None:
                try:
                    await pw_instance.stop()
                except Exception:  # noqa: BLE001
                    logger.debug("Douyin login playwright stop failed", exc_info=True)
