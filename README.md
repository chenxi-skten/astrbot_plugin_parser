
<div align="center">

![:name](https://count.getloli.com/@astrbot_plugin_parser?name=astrbot_plugin_parser&theme=minecraft&padding=6&offset=0&align=top&scale=1&pixelated=1&darkmode=auto)

# astrbot_plugin_parser

_✨ 万能解析 ✨_

[![License](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](https://www.gnu.org/licenses/agpl-3.0.html)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](https://www.python.org/)
[![AstrBot](https://img.shields.io/badge/AstrBot-4.29.4%2B-orange.svg)](https://github.com/Soulter/AstrBot)

</div>

## 📖 介绍

万能解析器致力于解析各大媒体平台的链接，这是插件当前版本内置解析器的适配矩阵（`—` 表示当前内置实现已禁用）：

| 平台 | 触发的消息形态 | 视频 | 图集 | 音频 | 搜索 | 备注 |
| --- | --- | :---: | :---: | :---: | :---: | --- |
| B站 | `av` / `BV` / `bmBV`、视频/动态/直播/收藏夹/专栏/Opus 链接、短链 | ✅ | ✅ | ✅ | ✅ | `bmBV` 提取音频；多 P 视频可在编号后指定分 P |
| 抖音 | 分享短链、电脑端链接、`aweme_id:作品ID` | ✅ | ✅ | ❌ | ✅ | 支持视频与图文作品，部分内容与搜索需要 Cookie |
| 快手 | 标准链接、`v.kuaishou.com` 短链、`chenzhongtech.com` 链接 | ✅ | ✅ | ❌ | ❌ | 支持视频与图集，登录态可提高解析成功率 |
| 小红书 | 标准链接、`xhslink.com` / `xhslink.cn` 短链、卡片 | ✅ | ✅ | ❌ | ❌ | 支持视频笔记与图文笔记，建议配置 Cookie |
| 小黑盒 | 社区帖子、分享链接、游戏详情链接/卡片 | ✅ | ✅ | ❌ | ❌ | 支持图文混排；可配置正文、原图和视频发送方式 |
| 微博 | 博文、视频、`show`、文章及分享链接 | ✅ | ✅ | ❌ | ❌ | Cookie 可提升受限内容和登录态页面的可用性 |
| 知乎 | 专栏、问题、回答、想法链接/卡片 | ✅ | ✅ | ❌ | ❌ | 解析正文中的图片和视频，登录态可改善受限页面访问 |
| A站 | `ac` 号、稿件链接、社区动态链接 | ✅ | ✅ | ❌ | ✅ | 支持视频搜索、动态正文和图片，以及 HLS 视频下载；Cookie 为可选项 |
| CPP | `icp.red` 短链、展品 `/d/`、图文 `/w/` 链接 | ❌ | ✅ | ❌ | ❌ | 未登录时展品试阅会退化为仅封面；正文显示长度可配置 |
| Pixiv | 插画、漫画、小说链接，或 `pid` / `pixivid` 加作品 ID | ❌ | ✅ | ❌ | ❌ | 仅支持非限制级作品。支持动图、漫画 PDF 和小说文本。Cookie 和漫画页数上限可配置 |
| NGA | `ngabbs.com` / `nga.178.com` / `bbs.nga.cn` 主题链接 | ❌ | ✅ | ❌ | ❌ | 返回主题首帖文本与图片；登录可见内容需要 Cookie |
| QQ空间 | `h5.qzone.qq.com/ugc/share`、`mobile.qzone.qq.com/l` 公开分享链接/卡片 | ✅ | ✅ | ❌ | ❌ | 默认关闭。通过已连接的 OneBot 获取 Cookie，支持手填备用和公开页回退 |
| 微信视频号 | `weixin.qq.com/sph` 短链、带 `token`/`eid` 的预览长链 | ✅ | ❌ | ❌ | ❌ | 短链需要腾讯元宝 Cookie；预览长链自带凭证时可直接解析 |
| Tiktok | 标准链接、`vt.tiktok.com` / `vm.tiktok.com` 短链 | ✅ | ✅ | ❌ | ❌ | 照片集使用图文接口解析，失败时会在视频与图文路径间回退 |
| Instagram | `p` / `reel` / `reels` / `tv` / `share` 链接 | ✅ | ✅ | ❌ | ❌ | 支持帖子、图集和 Reels；Cookie 可提高私有或受限内容成功率 |
| X | `x.com` 帖子链接（兼容旧域名） | ✅ | ✅ | ❌ | ❌ | 通过解析服务提取帖子视频、图片和引用内容 |
| YouTube | 视频、Shorts、`youtu.be` 短链；`ym` + 链接 | ✅ | ❌ | ✅ | ❌ | 普通链接下载视频；`ym` 前缀提取音频。Cookie 选填 |
| Metube | YouTube 视频、Shorts、`youtu.be` 短链 | ✅ | ❌ | ❌ | ❌ | 需要独立 Metube 服务；启用后接管 YouTube 视频路由，`ym` 音频仍由 YouTube 解析器处理 |

本插件目标：凡是链接皆可解析！尽请期待更新（如果可以,请提交PR）

---

## 🎨 效果图

插件默认启用 PIL 实现的通用媒体卡片渲染，效果图如下

<div align="center">

<img src="https://raw.githubusercontent.com/fllesser/nonebot-plugin-parser/refs/heads/resources/resources/renderdamine/video.png" width="160" />
<img src="https://raw.githubusercontent.com/fllesser/nonebot-plugin-parser/refs/heads/resources/resources/renderdamine/9_pic.png" width="160" />
<img src="https://raw.githubusercontent.com/fllesser/nonebot-plugin-parser/refs/heads/resources/resources/renderdamine/4_pic.png" width="160" />
<img src="https://raw.githubusercontent.com/fllesser/nonebot-plugin-parser/refs/heads/resources/resources/renderdamine/repost_video.png" width="160" />
<img src="https://raw.githubusercontent.com/fllesser/nonebot-plugin-parser/refs/heads/resources/resources/renderdamine/repost_2_pic.png" width="160" />

</div>

---

## 💿 安装

直接在astrbot的插件市场搜索astrbot_plugin_parser，点击安装，等待完成即可

## ⚙️ 配置

请在astrbot的插件配置面板查看并修改

## ⌨️ 使用说明

### 命令表

|   指令   |         权限          |        说明        |
| :------: | :-------------------: |  :---------------: |
| `开启解析` |      ADMIN            |     开启当前会话的解析功能      |
| `关闭解析` |      ADMIN            |    关闭当前会话的解析功能      |
| `找片 <关键词>、B站找片 <关键词>、抖音找片 <关键词>、A站找片 <关键词>` | 所有人 | 通用搜索依平台顺序试搜，使用首个有结果平台的候选批次；平台专属命令只搜索指定平台，输入序号选择结果，等待时间由 search 配置 |
| `解析登录 <平台>` | ADMIN | 例如使用 `解析登录 B站`即可发起扫码登录。 |

- 平台名可用显示名或内部名称，可忽略大小写。
- 抖音已支持扫码登录：`解析登录 抖音` 会弹出二维码，用抖音 APP 扫码确认后 Cookie 自动保存并在解析时优先使用（高于配置里手填的 Cookies，且不会覆盖手填配置）。Cookie 失效时解析器自动回退未登录状态，重新执行 `解析登录 抖音` 即可。
- 抖音扫码登录依赖 playwright：安装插件后需执行一次 `playwright install chromium` 下载浏览器内核。
- 搜索功能仅支持搜索的平台可用，搜索功能适配情况见上方适配矩阵。


## 插件 API

插件实例通过 parser_api 提供版本化接口，当前版本为 1。其他插件可以通过 context.get_registered_star("astrbot_plugin_parser") 获取 StarMetadata 中的插件实例并访问 parser_api。

API 包含 searchable_platforms()、`search(query, platform="")`、`search_detailed()`、`parse(url)`、`send_result(event, result)`和 `parse_and_send(event, url)`。省略 platform 时会按配置顺序回退到首个有结果的平台；search_detailed() 同时返回命中平台和已尝试平台。

### WebUI

本插件已支持面板操作，方便使用和快速测试，在 AstrBot 控制台打开「万能解析器」插件页即可体验。输入链接、分享文案或作品编号后可解析内容；选择支持搜索的平台并输入关键词后，可搜索视频等内容并通过卡片选择结果，选中后沿用该平台的解析流程预览媒体。支持搜索的平台见上方适配矩阵。

---

## 🧠 插件工作流程

当插件运行后，每一条消息的处理流程如下：

1. **消息接收**  
   监听所有消息事件，获取消息链与原始文本内容  
   - 支持普通文本、链接、卡片（Json 组件）

2. **基础过滤**  
   - 跳过已被禁用的会话  
   - 跳过空消息  
   - 若消息首段为 `@` 且目标不是本 Bot，则不解析

3. **链接提取与匹配**  
   - 若为卡片消息，先从 Json 中提取 URL  
   - 使用「关键词 + 正则」双重匹配，定位对应解析器  
   - 未匹配到解析规则则直接退出

4. **仲裁判定（Emoji Like Arbiter）**  
   - 仅在 `aiocqhttp` 平台生效  
   - 通过固定表情进行 Bot 间仲裁  
   - 未胜出的 Bot 自动放弃解析

5. **防抖判定（Link Debouncer）**  
   - 对同一会话内的相同链接进行时间窗口限制  
   - 命中防抖规则则跳过解析，避免短时间重复处理

6. **内容解析**  
   - 调用对应平台解析器获取媒体信息  
   - 生成统一的 `ParseResult` 数据结构

7. **媒体下载与消息构建**  
   - 下载视频 / 图片 / 音频 / 文件  
   - 根据配置决定音频发送方式  
   - 可按配置提示下载失败项

8. **卡片渲染（可选）**  
   - 在非简洁模式或无直传媒体时生成媒体卡片  
   - 使用 PIL 渲染并缓存图片

9. **消息合并与发送**  
    - 当消息段数量超过阈值时自动合并为转发消息  
    - 最终将结果发送到对应会话

---

## 🧩 扩展

新增或维护解析器时，可从开发指南查看代码示例、注册与配置步骤、平台登录接口和测试写法。 [解析器开发指南](DEVELOPMENT.md)

## 🎉 致谢

本项目初始版本改自 [nonebot-plugin-parser](https://github.com/fllesser/nonebot-plugin-parser) 插件，如果想支持 parser 生态，可以给原仓库点个Star!


