import json
import re
from dataclasses import dataclass
from random import choice
from typing import TYPE_CHECKING, ClassVar
from urllib.parse import urlparse

import msgspec
from aiohttp import ClientError

from astrbot.api import logger

from ...config import PluginConfig
from ...constants import ANDROID_HEADER, IOS_HEADER
from ...downloaders import AiohttpDownloader
from ...models import (
    Author,
    Content,
    DynamicContent,
    ImageContent,
    SearchResult,
    SendGroup,
    VideoContent,
)
from ...utils.cookie import CookieJar
from ..base import BaseParser, ParseException, Platform, handle
from .login import DouyinLogin, check_credential_valid
from .search import DouyinSearchClient

if TYPE_CHECKING:
    from ...models import ParseResult
    from .video import Image


@dataclass(slots=True)
class ProbedVideo:
    url: str
    size: int
    headers: dict[str, str]


class DouyinParser(BaseParser):
    """抖音解析器"""

    platform: ClassVar[Platform] = Platform(name="douyin", display_name="抖音")
    SHARE_BASE_URL: ClassVar[str] = "https://www.iesdouyin.com"
    PLAY_RATIOS: ClassVar[tuple[str, ...]] = ("1080p", "720p", "540p", "360p")
    TTWID_REGISTER_URL: ClassVar[str] = (
        "https://ttwid.bytedance.com/ttwid/union/register/"
    )

    def __init__(self, config: PluginConfig):
        super().__init__(config)
        self.ios_headers = IOS_HEADER.copy()
        self.android_headers = ANDROID_HEADER.copy()
        self.mycfg = config.parser.douyin
        self.cookiejar = CookieJar(config, self.mycfg, domain="douyin.com")
        self.login = DouyinLogin(config)
        self.login_flow = self.login.run
        self._login_cookies_ready = False
        self._login_cookies: dict[str, str] = {}
        self.search_client = DouyinSearchClient(
            lambda: self.session,
            self.cookiejar,
            retry_times=config.network.download_retry_times,
        )
        self._set_cookies()
        self.downloader = AiohttpDownloader(config, proxy=self.proxy)
        self._resources.push_async_callback(self.downloader.close)

    async def search(
        self, keyword: str, *, page: int = 1, count: int = 10
    ) -> list[SearchResult]:
        """Search Douyin videos and return normalized parser results.

        Args:
            keyword: Text to search for.
            page: One-based result page.
            count: Maximum number of results.

        Returns:
            Search results that can be parsed by their video URLs.
        """
        return await self.search_client.search_videos(keyword, page=page, count=count)

    def search_thumbnail(self, result: SearchResult) -> ImageContent | None:
        if not result.thumbnail:
            return None
        headers = self._sync_headers_for_url(result.thumbnail)
        headers["Referer"] = "https://www.douyin.com/"
        if self.cookiejar.cookies_str:
            headers["Cookie"] = self.cookiejar.cookies_str
        return ImageContent(
            self.downloader.download_img(result.thumbnail, headers=headers)
        )

    def _set_cookies(self, cookies_str: str = ""):
        """设置cookie到请求头"""
        cookies_str = self._merged_cookies_str(cookies_str)
        if cookies_str:
            self.ios_headers["Cookie"] = cookies_str
            self.android_headers["Cookie"] = cookies_str

    def _merged_cookies_str(self, base: str = "") -> str:
        """合并配置 Cookie 与登录凭证，登录凭证优先

        Args:
            base: 基础 Cookie 头，缺省时使用 CookieJar 的当前值。

        Returns:
            去重后的 Cookie 头字符串，空值项被丢弃。
        """
        cookies: dict[str, str] = {}
        for fragment in (base or self.cookiejar.cookies_str).split(";"):
            name, separator, value = fragment.partition("=")
            name = name.strip()
            if separator and name and value.strip():
                cookies[name] = value.strip()
        cookies.update(self._login_cookies)
        return "; ".join(f"{name}={value}" for name, value in cookies.items())

    def _read_login_cookies(self) -> dict[str, str]:
        """读取扫码登录保存的凭证，返回 Cookie 键值对"""
        credential_file = self.login.credential_file
        if not credential_file.exists():
            return {}
        try:
            cookies = json.loads(credential_file.read_text("utf-8"))
        except (OSError, ValueError):
            logger.warning(f"抖音凭证文件读取失败: {credential_file}")
            return {}
        if not isinstance(cookies, dict):
            return {}
        return {
            str(name): str(value) for name, value in cookies.items() if value
        }

    async def _apply_login_cookies(self) -> None:
        """优先使用扫码登录保存的 Cookie，失效则回退到未登录状态

        Cookie 优先级：登录保存的凭证 > 配置里手填的 cookies；
        手填配置不会被覆盖，登录凭证只在本进程内存中生效。
        """
        if self._login_cookies_ready:
            return
        self._login_cookies_ready = True

        cookies = self._read_login_cookies()
        if not cookies:
            return
        cookies_str = "; ".join(f"{name}={value}" for name, value in cookies.items())
        if not await check_credential_valid(self.session, cookies_str):
            logger.warning("抖音 cookie 失效，请发送 解析登录 抖音")
            return
        self._login_cookies = cookies
        self.cookiejar.cookies_str = self._merged_cookies_str()
        self._set_cookies()

    async def parse(self, keyword: str, searched: re.Match[str]) -> "ParseResult":
        """应用登录 Cookie 后按既有规则解析"""
        await self._apply_login_cookies()
        return await super().parse(keyword, searched)

    def _sync_headers_for_url(self, url: str) -> dict[str, str]:
        headers = self.ios_headers.copy()
        headers.pop("Cookie", None)
        if cookies_str := self.cookiejar.get_cookie_header_for_url(url):
            headers["Cookie"] = cookies_str
        elif self._is_iesdouyin_url(url):
            if cookies_str := self.cookiejar.get_cookie_header(domain="iesdouyin.com"):
                headers["Cookie"] = cookies_str
        return headers

    @staticmethod
    def _is_iesdouyin_url(url: str) -> bool:
        hostname = urlparse(url).hostname or ""
        return hostname == "iesdouyin.com" or hostname.endswith(".iesdouyin.com")

    def _has_ttwid(self) -> bool:
        cookies = self.cookiejar.get(domain="iesdouyin.com") or {}
        return bool(cookies.get("ttwid"))

    # https://v.douyin.com/_2ljF4AmKL8
    @handle("v.douyin", r"v\.douyin\.com/[a-zA-Z0-9_\-]+")
    @handle("jx.douyin", r"jx\.douyin\.com/[a-zA-Z0-9_\-]+")
    async def _parse_short_link(self, searched: re.Match[str]):
        url = f"https://{searched.group(0)}"
        return await self.parse_with_redirect(url)

    # https://www.douyin.com/video/7521023890996514083
    # https://www.douyin.com/note/7469411074119322899
    @handle("aweme_id", r"aweme_id[=:/\s]+(?P<vid>\d{10,})")
    @handle("aweme", r"aweme/(?P<vid>\d{10,})")
    @handle("douyin", r"douyin\.com/(?P<ty>video|note)/(?P<vid>\d+)")
    @handle("iesdouyin", r"iesdouyin\.com/share/(?P<ty>slides|video|note)/(?P<vid>\d+)")
    @handle("m.douyin", r"m\.douyin\.com/share/(?P<ty>slides|video|note)/(?P<vid>\d+)")
    # https://jingxuan.douyin.com/m/video/7574300896016862490?app=yumme&utm_source=copy_link
    @handle(
        "jingxuan.douyin",
        r"jingxuan\.douyin.com/m/(?P<ty>slides|video|note)/(?P<vid>\d+)",
    )
    async def _parse_douyin(self, searched: re.Match[str]):
        ty = searched.groupdict().get("ty") or "video"
        vid = searched.group("vid")
        logger.debug(f"[抖音] 解析类型: {ty}, ID: {vid}")
        if ty == "slides":
            return await self.parse_slides(vid)

        await self.ensure_ttwid()
        share_url = self._build_iesdouyin_url(ty, vid)
        logger.debug(f"[抖音] 使用 canonical share 页解析: {share_url}")

        try:
            return await self.parse_video(share_url)
        except ParseException as e:
            logger.warning(f"[抖音] canonical share 页解析失败 {share_url}, 错误: {e}")
            raise ParseException("分享已删除或资源直链提取失败, 请稍后再试") from e

    @classmethod
    def _build_iesdouyin_url(cls, ty: str, vid: str) -> str:
        return f"{cls.SHARE_BASE_URL}/share/{ty}/{vid}/"

    @staticmethod
    def _build_m_douyin_url(ty: str, vid: str) -> str:
        return f"https://m.douyin.com/share/{ty}/{vid}/"

    async def ensure_ttwid(self) -> None:
        if self._has_ttwid():
            return

        logger.debug("[抖音] 当前缺少匿名 ttwid，尝试注册")
        headers = self.ios_headers.copy()
        headers.update(
            {
                "Content-Type": "application/json",
                "Referer": f"{self.SHARE_BASE_URL}/",
            }
        )
        payload = {
            "region": "cn",
            "aid": 1768,
            "needFid": False,
            "service": "www.iesdouyin.com",
            "union": True,
            "fid": "",
        }
        try:
            async with self.session.post(
                self.TTWID_REGISTER_URL,
                json=payload,
                headers=headers,
            ) as resp:
                if resp.status >= 400:
                    raise ParseException(f"ttwid register status: {resp.status}")
                set_cookie_headers = resp.headers.getall("Set-Cookie", [])
                self.cookiejar.update_from_response(set_cookie_headers)
                self._set_cookies()
                body = await resp.json(content_type=None)
        except (ClientError, TimeoutError, ValueError) as e:
            raise ParseException("ttwid register failed") from e

        if not isinstance(body, dict):
            raise ParseException("ttwid register returned invalid body")

        if callback_url := body.get("redirect_url"):
            callback_headers = self._sync_headers_for_url(callback_url)
            callback_headers["Referer"] = f"{self.SHARE_BASE_URL}/"
            try:
                async with self.session.get(
                    callback_url,
                    headers=callback_headers,
                    allow_redirects=False,
                ) as resp:
                    if resp.status >= 400:
                        raise ParseException(f"ttwid callback status: {resp.status}")
                    set_cookie_headers = resp.headers.getall("Set-Cookie", [])
                    self.cookiejar.update_from_response(set_cookie_headers)
                    self._set_cookies()
            except (ClientError, TimeoutError) as e:
                raise ParseException("ttwid callback failed") from e

        if not self._has_ttwid():
            raise ParseException("ttwid register returned no cookie")

    async def parse_with_redirect(
        self,
        url: str,
        headers: dict[str, str] | None = None,
    ) -> "ParseResult":
        """Resolve a short link, update cookies, and parse the destination"""
        logger.debug(f"[抖音] 短链重定向请求: {url}")
        async with self.session.get(
            url, headers=headers or self.ios_headers, allow_redirects=False
        ) as resp:
            logger.debug(f"[抖音] 短链重定向响应状态码: {resp.status}")
            # 从响应中提取 Set-Cookie 并更新
            set_cookie_headers = resp.headers.getall("Set-Cookie", [])
            self.cookiejar.update_from_response(set_cookie_headers)
            self._set_cookies()

            # 只有在状态码是重定向状态码时才获取 Location
            redirect_url = url
            if resp.status in (301, 302, 303, 307, 308):
                redirect_url = resp.headers.get("Location", url)
                logger.debug(f"[抖音] 重定向到: {redirect_url}")

        if redirect_url == url:
            raise ParseException(f"无法重定向 URL: {url}")

        keyword, searched = self.search_url(redirect_url)
        return await self.parse(keyword, searched)

    async def parse_video(self, url: str):
        await self.ensure_ttwid()
        share_headers = self._sync_headers_for_url(url)
        async with self.session.get(
            url, headers=share_headers, allow_redirects=False
        ) as resp:
            if resp.status != 200:
                raise ParseException(f"status: {resp.status}")
            text = await resp.text()
            set_cookie_headers = resp.headers.getall("Set-Cookie", [])
            self.cookiejar.update_from_response(set_cookie_headers)
            self._set_cookies()

        pattern = re.compile(
            pattern=r"window\._ROUTER_DATA\s*=\s*(.*?)</script>",
            flags=re.DOTALL,
        )
        matched = pattern.search(text)

        if not matched or not matched.group(1):
            logger.debug("[抖音] 未在HTML中找到 window._ROUTER_DATA")
            raise ParseException("can't find _ROUTER_DATA in html")

        logger.debug("[抖音] 成功提取 window._ROUTER_DATA")

        from .video import RouterData

        video_data = msgspec.json.decode(
            matched.group(1).strip(), type=RouterData
        ).video_data
        logger.debug(
            f"[抖音] 解析成功 - 作者: {video_data.author.nickname}, 描述: {video_data.desc[:50]}..."
        )
        contents: list[Content] = []
        send_groups: list[SendGroup] = []

        if video_data.images:
            contents, send_groups = self._build_gallery(
                video_data.images, self.ios_headers
            )

        # 添加视频内容
        if not contents and video_data.video:
            cover_url = video_data.cover_url
            duration = video_data.video.duration if video_data.video else 0
            logger.debug(f"[抖音] 检测到视频内容，时长: {duration}秒")
            video_headers = self._build_media_headers(url)
            video_url = None
            size = 0
            if play_token := video_data.play_token:
                try:
                    probed = await self.probe_video_url(play_token, url)
                    video_url = probed.url
                    video_headers = probed.headers
                    size = probed.size
                    logger.debug(
                        f"[抖音] play 端点探测成功，文件大小: {probed.size} 字节"
                    )
                except ParseException as e:
                    logger.warning(f"[抖音] play 端点探测失败，回退 play_addr: {e}")
            video_url = video_url or video_data.video_url
            if video_url:
                contents.append(
                    VideoContent(
                        self.downloader.download_video(
                            video_url, headers=video_headers
                        ),
                        cover=self.downloader.download_img(
                            cover_url, headers=video_headers
                        )
                        if cover_url
                        else None,
                        duration=duration,
                        size=size,
                    )
                )

        # 构建作者
        avatar_url = video_data.author.avatar_url
        author = Author(
            video_data.author.nickname,
            avatar=self.downloader.download_img(avatar_url, headers=self.ios_headers)
            if avatar_url
            else None,
        )

        return self.result(
            title=video_data.desc,
            author=author,
            contents=contents,
            send_groups=send_groups,
            timestamp=video_data.create_time,
        )

    @staticmethod
    def _build_play_url(video_id: str, ratio: str) -> str:
        return (
            f"https://aweme.snssdk.com/aweme/v1/play/?video_id={video_id}&ratio={ratio}"
        )

    def _build_media_headers(self, referer: str) -> dict[str, str]:
        headers = self.ios_headers.copy()
        headers.pop("Cookie", None)
        headers["Referer"] = referer
        return headers

    async def probe_video_url(self, video_id: str, referer: str) -> ProbedVideo:
        probed_by_size: dict[int, ProbedVideo] = {}

        for ratio in self.PLAY_RATIOS:
            play_url = self._build_play_url(video_id, ratio)
            headers = self._build_media_headers(referer)
            headers["Range"] = "bytes=0-1"
            try:
                async with self.session.get(
                    play_url,
                    headers=headers,
                    allow_redirects=True,
                ) as resp:
                    if resp.status >= 400:
                        logger.debug(
                            f"[抖音] ratio={ratio} 探测失败，状态码: {resp.status}"
                        )
                        continue
                    size = self._extract_response_size(resp.headers)
                    if size <= 0:
                        logger.debug(f"[抖音] ratio={ratio} 未拿到有效文件大小")
                        continue
                    final_url = str(resp.url)
            except (ClientError, TimeoutError) as e:
                logger.debug(f"[抖音] ratio={ratio} 探测请求失败: {e}")
                continue

            probed_by_size.setdefault(
                size, ProbedVideo(final_url, size, self._build_media_headers(referer))
            )

        if not probed_by_size:
            raise ParseException("can't probe play endpoint")

        return max(probed_by_size.values(), key=lambda item: item.size)

    @staticmethod
    def _extract_response_size(headers) -> int:
        if content_range := headers.get("Content-Range"):
            if matched := re.search(r"/(\d+)\s*$", content_range):
                return int(matched.group(1))
        if content_length := headers.get("Content-Length"):
            try:
                return int(content_length)
            except ValueError:
                return 0
        return 0

    async def parse_slides(self, video_id: str):
        url = f"{self.SHARE_BASE_URL}/web/api/v2/aweme/slidesinfo/"
        params = {
            "aweme_ids": f"[{video_id}]",
            "request_source": "200",
        }
        logger.debug(f"[抖音] 请求参数: {params}")
        async with self.session.get(
            url, params=params, headers=self.android_headers
        ) as resp:
            logger.debug(f"[抖音] 幻灯片API响应状态码: {resp.status}")
            resp.raise_for_status()
            # 从响应中提取 Set-Cookie 并更新
            set_cookie_headers = resp.headers.getall("Set-Cookie", [])
            self.cookiejar.update_from_response(set_cookie_headers)
            self._set_cookies()

            from .slides import SlidesInfo

            response_text = await resp.read()
            logger.debug(f"[抖音] 幻灯片API响应体大小: {len(response_text)} 字节")
            slides_data = msgspec.json.decode(
                response_text, type=SlidesInfo
            ).aweme_details[0]
        contents, send_groups = self._build_gallery(
            slides_data.images, self.android_headers
        )

        avatar_url = slides_data.author.avatar_url
        author = Author(
            slides_data.author.nickname,
            avatar=self.downloader.download_img(
                avatar_url, headers=self.android_headers
            )
            if avatar_url
            else None,
        )

        return self.result(
            title=slides_data.desc,
            author=author,
            contents=contents,
            send_groups=send_groups,
            timestamp=slides_data.create_time,
        )

    def _build_gallery(
        self, images: list["Image"], headers: dict[str, str]
    ) -> tuple[list[Content], list[SendGroup]]:
        """Build gallery items in page order and retain their chat attachments.

        Args:
            images: Gallery entries from the page or slides API.
            headers: Headers to use for media downloads.

        Returns:
            The ordered gallery and its optional chat send group.
        """
        contents: list[Content] = []
        stills: list[ImageContent] = []
        clips: list[DynamicContent] = []
        for image in images:
            preview = None
            if image.url_list:
                width, height = image.width, image.height
                preview = ImageContent(
                    self.downloader.download_img(
                        choice(image.url_list), headers=headers
                    ),
                    dimensions=(width, height)
                    if width and height and min(width, height) > 0
                    else None,
                    alt=image.alt or "",
                )
                stills.append(preview)
            if image.video and image.video.play_addr.url_list:
                clip = DynamicContent(
                    self.downloader.download_video(
                        choice(image.video.play_addr.url_list), headers=headers
                    ),
                    preview=preview,
                )
                clips.append(clip)
                contents.append(clip)
            elif preview is not None:
                contents.append(preview)

        groups = [SendGroup(contents=[*stills, *clips])] if clips else []
        return contents, groups
