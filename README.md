<div align="center">

<img src="./logo.png" width="140" alt="Music Companion Logo" />

# 音乐陪伴 · Music Companion (`astrbot_plugin_music_companion`)

**让你的 AI 伙伴真正会「自主听歌、按指令去刷歌、发无加密母带大文件、并把听歌经历记住」的 AstrBot 音乐陪伴插件。**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![AstrBot](https://img.shields.io/badge/AstrBot-%3E%3D4.28.0-blueviolet.svg)](https://github.com/AstrBotDevs/AstrBot)
[![CI](https://github.com/miyasakiasuna/astrbot_plugin_music_companion/actions/workflows/ci.yml/badge.svg)](https://github.com/miyasakiasuna/astrbot_plugin_music_companion/actions/workflows/ci.yml)
[![Marketplace](https://img.shields.io/badge/AstrBot%20Cloud-插件市场-success.svg)](https://cloud.astrbot.app/plugin/miyasakiasuna/astrbot_plugin_music_companion)

</div>

---

## ✨ 为什么做这个插件？

普通的点歌插件通常是「你点一首 → 它发一首」，缺乏陪伴感与记忆连续性；而许多自主互动插件又强绑定特定伴侣框架，普通用户装不上。

**Music Companion** 坚持两大底层原则：

1. **普通用户 100% 开箱即用（零硬依赖通用降级）**：不需要强装任何其他插件；缺哪环自动平滑降级，装了哪些生态插件就自动解锁哪些高阶联动。
2. **一切能力皆为用户可选项**：从发现音源、音质档位、载体形式、多线程分片数、大文件超限策略、独立模型槽位到记忆写入上限，全部暴露在面板配置中，按需自由开关。

---

## 🔗 可桥接支持的开源生态插件一览

本插件通过**运行期零硬依赖反射**自动探测并桥接以下开源插件（**全部为可选项，不装也能独立运行**）：

| 插件名称 | GitHub 仓库 | 它是什么 / 干什么用的 | 桥接后解锁的能力 | 未安装时的通用降级 |
|---|---|---|---|---|
| **Music Hub 聚合点歌**<br>`astrbot_plugin_music_hub` | [wbndmqaq/astrbot_plugin_music_hub](https://github.com/wbndmqaq/astrbot_plugin_music_hub) | QQ 音乐 / 酷狗 / 网易云三平台聚合点歌与音源管理插件，提供三音源扫码登录、音质阶梯、加密与解灰解析 | 零侵入复用三音源登录态、日推/私人FM/歌单/关注歌手新歌发现与 `jymaster`/`master`/`flac` 无加密流解析 | 切换 `ncm_direct` / `kg_direct` / `direct_multi` 直连自建网易云 API 或 [KuGouMusicApi](https://github.com/MakcRe/KuGouMusicApi) 独立运行 |
| **我会永远陪着你**<br>`astrbot_plugin_private_companion` | [menglimi/astrbot_plugin_private_companion](https://github.com/menglimi/astrbot_plugin_private_companion) | AstrBot 私人陪伴核心插件，负责角色作息/睡眠/忙碌状态管理、主动联系调度与角色日常活动轨迹 | 启用角色睡眠/忙碌/冷却门禁 → 经「我会永远陪着你」Path 1A 主动联系由主对话链自然发推荐语（零孤儿送达顺序）→ 写入 W3 角色活动轨迹（日记/状态页可见） | 自动降级为独立模式：本地安静时段作息保护 + 读取 AstrBot 默认人格写推荐语 + 原生 `context.send_message` 推送 |
| **我会牢牢记住你**<br>`astrbot_plugin_memory_companion` | [menglimi/astrbot_plugin_memory_companion](https://github.com/menglimi/astrbot_plugin_memory_companion) | AstrBot 长期记忆与摘要检索插件，负责将对话与角色生活事件沉淀为长期记忆并在后续聊天自动召回 | 听歌/推歌高分精选经历按防污染客观边界幂等写入长期记忆（已装「我会永远陪着你」时走 W2 `MemoryPushPort`，未装时直连 `record_persona_life`），以后聊天提到这首歌她能真正记得 | 静默跳过外部记忆写入，本地 SQLite 仍完整保留听歌历史、去重与口味偏好 |
| **Antigravity ACP**<br>`astrbot_plugin_antigravity_acp` | [sl251/astrbot_plugin_antigravity_acp](https://github.com/sl251/astrbot_plugin_antigravity_acp) | 免反代官方 AGY CLI 直连插件，将 Gemini 作为 AstrBot 主聊天模型，支持会话级持久化缓存复用 | 主动文案与工具回复走主聊天链顺滑复用缓存；后台选歌评分强制无状态隔离（不串 `session_id`、不塞大段上下文），避免污染主会话缓存 | 任意 AstrBot 标准 Chat Provider 原生直通 |
| **IM 平台适配** | OneBot / QQ / Telegram / Discord / WebChat 等 | AstrBot 接入的各类聊天平台适配器 | OneBot 平台支持大文件 `upload_private_file` / `upload_group_file` 本地路径直传与原生音乐卡片 | 自动回退通用 `Comp.File` / `Comp.Record` / 纯文本 + 链接 |

---

## 🚀 安装与快速上手

### 方式一：AstrBot 插件市场一键安装（推荐）

1. 打开 AstrBot WebUI → **插件市场**，搜索 **`音乐陪伴`** 或 **`astrbot_plugin_music_companion`** 点击安装。
2. 或访问插件市场页面：[Music Companion - AstrBot Cloud](https://cloud.astrbot.app/plugin/miyasakiasuna/astrbot_plugin_music_companion)。

### 方式二：通过 GitHub 仓库地址安装

在 AstrBot WebUI → 插件管理 → 从 GitHub 安装，填入：

```text
https://github.com/miyasakiasuna/astrbot_plugin_music_companion
```

> 依赖项（`httpx>=0.27.0`、`aiosqlite>=0.20.0`）会随 `requirements.txt` 自动安装。如需使用 `oversize_strategy = transcode` 转码压缩功能，请确保系统 PATH 中已安装 `ffmpeg`。

---

## 🎯 三套推荐配置（直接抄作业）

### 1. 普通用户开箱方案（不装任何其他伴侣插件）
- `discovery.music_backend`: 已装 [Music Hub](https://github.com/wbndmqaq/astrbot_plugin_music_hub) 填 `auto_music_hub`；未装则选 `ncm_direct` 并填自建网易云 API 地址与 Cookie
- `proactive.standalone_quiet_hours`: `"00:00-08:00"`（夜间不打扰）
- 在需要接收推歌的私聊或群聊里发送 **`/听歌订阅`**
- 按需打开 `proactive.auto_listen_enabled = true` 即可定时收歌，或随时发 **`/刷歌`** 手动来一首！

### 2. 发烧友 100MB 超清母带方案
- `delivery.preferred_quality`: `jymaster`（超清母带）或 `hires` / `lossless`
- `delivery.share_carrier_mode`: `smart_file_card_link`（优先发无加密原文件 → 卡片 → 链接）
- `delivery.download_threads`: `8`（支持 1–16 线程 HTTP Range 分片并发下载）
- `delivery.base64_inline_max_mb`: `18`（超过 18MB 绝不转 base64 撑爆内存，自动走磁盘路径上传）
- `delivery.max_file_mb`: `-1`（不限制，或自定义如 `120`）
- `delivery.oversize_strategy`: `downgrade_quality`（超限或协议端拒收时，自动按 `jymaster → hires → lossless → 320 → 128` 优雅降档，绝不直接报错）
- `delivery.verify_unencrypted_magic`: `true`（发送前校验无加密音频魔数头，拦截 `.ncm`/`.kgm` 加密壳与错误页）

### 3. 全栈陪伴方案（桥接 Music Hub 聚合点歌 + 我会永远陪着你 + 我会牢牢记住你 + Antigravity ACP）
- `discovery.music_backend`: `auto_music_hub`（复用 [Music Hub 聚合点歌](https://github.com/wbndmqaq/astrbot_plugin_music_hub) 三音源）
- `companion.companion_mode`: `auto`、`companion.role_gate_mode`: `auto`（自动联动 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion)）
- `companion.record_pc_activity`: `true`、`companion.record_memory`: `true`（同步写入 [我会牢牢记住你](https://github.com/menglimi/astrbot_plugin_memory_companion)）
- `delivery.zero_orphan_ordering`: `true`（先由 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 主对话链发出推荐语并确认送达，再附发无加密音频文件/卡片）
- `llm.pick_provider_id`: 填入轻量快模型（如 `deepseek/deepseek-flash`），零占用主聊天模型额度
- `llm.acp_stateless_bg`: `true`（针对 [Antigravity ACP](https://github.com/sl251/astrbot_plugin_antigravity_acp) 与主会话强制无状态隔离，零干扰主对话缓存）

---

## 💬 指令与 LLM 工具一览

### 聊天指令（普通用户通用）

| 指令 | 别名 | 说明 |
|---|---|---|
| `/刷歌 [关键词]` | `/推首歌 [关键词]` | 立即执行一次发现 → 去重 → 评分 → 载体投递（支持带歌手/风格关键词，绕过忙碌与意愿门禁） |
| `/听歌订阅` | — | 独立模式（未安装 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion)）下将当前会话加入自主听歌推送目标列表 |
| `/听歌退订` | — | 将当前会话移出独立模式自主听歌推送目标列表 |
| `/听歌状态` | — | 查看音源后端、[我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) / [我会牢牢记住你](https://github.com/menglimi/astrbot_plugin_memory_companion) 连接态、音质与载体配置、多线程与大文件策略及今日统计 |

### LLM 函数工具（自然语言「去刷歌」）

插件注册了 `@filter.llm_tool(name="music_hub_proactive_browse")`。当你在私聊中对角色说：
- *“你去刷会儿歌，挑首好听的发我听听”*
- *“找首无损的周杰伦发给我”*
- *“去听点日系摇滚，不用发文件只聊聊就行”*

模型会自动调用 `music_hub_proactive_browse`：

| 参数 | 类型 | 说明 |
|---|---|---|
| `keyword` | `string` | 可选，歌曲/歌手/风格主题；留空则按日推/FM/歌单自然探索 |
| `source` | `string` | `all`（全音源）/ `ncm` / `qq` / `kg` |
| `carrier` | `string` | 可选载体覆盖（如 `file_only` / `card_only` / `message_only` / `off`），留空沿用面板配置 |
| `dry_run` | `boolean` | 为 `true` 时仅演练选歌评分，不外发文件、不写库 |

> 工具默认受 `companion.owner_only_browse_tool = true` 保护（自动放行 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 绑定主人、`owner_user_ids` 及 AstrBot 管理员），返回精简稳定 JSON 以保护主对话上下文与 [Antigravity ACP](https://github.com/sl251/astrbot_plugin_antigravity_acp) 缓存。

---

## 🎧 100MB+ 超清母带下载与大文件防报错机制

针对 QQ 音乐 / 网易云超清母带（单曲常达 **80~120 MB**）在机器人场景下最容易踩的 3 个坑，插件做了全链路防护：

1. **多线程 HTTP Range 分片下载（`core/downloader.py`）**
   - 自动通过 `HEAD` / `Range: bytes=0-0` 探测服务端分片能力与总大小；
   - 支持 Range 时按 `download_threads`（1–16）并发拉取分片、单分片自动重试、落盘校验总字节数；不支持时自动回退单流下载；
   - 内置 SSRF 内网地址拦截，避免重定向攻击。
2. **真·无加密音频魔数头校验**
   - 下载完成后读取文件头魔数，放行 `fLaC`（FLAC）、`ID3`/MPEG 帧头（MP3/AAC）、`ftyp`（M4A）、`RIFF..WAVE`（WAV）、`OggS`（OGG）、`#!AMR`、`#!SILK`；
   - 主动拦截 `.ncm`（`CTENFDAM`）、`.kgm`、`.vpr` 加密壳与 CDN HTML/JSON 错误页，异常时自动降档重拉。
3. **大文件弹性上传（绝不因文件体积直接报错）**
   - 体积超过 `base64_inline_max_mb`（默认 `18 MB`）时，绝不读入内存转 base64，改走本地绝对路径调 OneBot `upload_private_file` / `upload_group_file` 或 AstrBot `Comp.File`；
   - 独立的 `file_upload_timeout_s`（默认 `180s`），临时文件清理倒计时严格放在上传 `await` 完成后再启动（默认缓冲 `120s`）；
   - 当文件超出 `max_file_mb` 或被协议端拒收时，按 `oversize_strategy` 自动执行：**音质逐档降级重拉** / **`ffmpeg` 转码** / **平滑降级为音乐卡片或链接**。

---

## ⚙️ 全量配置项说明（同步标注各桥接插件用途）

<details>
<summary>点击展开查看全部 6 大分组配置项、默认值及所桥接插件说明</summary>

### 顶层开关
| 配置键 | 默认值 | 说明 |
|---|---|---|
| `enable` | `true` | 插件总开关（运行中修改即时生效） |

### 1. `proactive`（自主听歌与调度）
| 配置键 | 默认值 | 说明 |
|---|---|---|
| `auto_listen_enabled` | `false` | 开启后台自主听歌循环 |
| `interval_minutes` | `180` | 自主听歌基础间隔（分钟，最小 5） |
| `jitter_minutes` | `25` | 随机时间抖动（分钟） |
| `min_gap_seconds` | `30` | 两次刷歌最短冷却间隔（秒） |
| `daily_listen_limit` | `20` | 每日听歌上限（`-1` 为不限） |
| `daily_share_limit` | `5` | 每日主动分享上限（`-1` 为不限） |
| `max_shares_per_session` | `1` | 单次刷歌最多分享首数 |
| `allow_silent_listen` | `true` | 达记录分但未达分享分时静默听歌只写记忆 |
| `dry_run` | `false` | 演练模式（仅选歌评分，不外发不落库） |
| `standalone_quiet_hours` | `"00:00-08:00"` | 未安装 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 时的本地安静时段（支持跨午夜，留空不限） |
| `standalone_target_umos` | `[]` | 独立模式手动指定的推送目标 UMO 列表（也可通过 `/听歌订阅` 自动登记） |

### 2. `discovery`（音源桥接与选歌策略）
> **涉及桥接插件**：[**Music Hub 聚合点歌**](https://github.com/wbndmqaq/astrbot_plugin_music_hub)（`astrbot_plugin_music_hub`）—— QQ / 酷狗 / 网易云三平台聚合点歌插件，负责维护三音源登录态、音质阶梯与无加密/解灰流解析。

| 配置键 | 默认值 | 说明 |
|---|---|---|
| `music_backend` | `"auto_music_hub"` | `auto_music_hub`（优先桥接 [Music Hub](https://github.com/wbndmqaq/astrbot_plugin_music_hub)，未安装按已配置地址自动直连）/ `ncm_direct`（仅网易云直连）/ `kg_direct`（仅酷狗 [KuGouMusicApi](https://github.com/MakcRe/KuGouMusicApi) 直连）/ `direct_multi`（同时直连网易云+酷狗） |
| `ncm_direct_api_base` | `"http://127.0.0.1:3000"` | 无 Music Hub 或直连模式时的网易云直连兜底 API 地址 |
| `ncm_direct_cookie` | `""` | 无 Music Hub 或直连模式时的网易云直连兜底 Cookie |
| `kg_direct_api_base` | `""` | 可选：无 Music Hub 或直连模式时的酷狗 [KuGouMusicApi](https://github.com/MakcRe/KuGouMusicApi) 服务地址（如 `http://127.0.0.1:4000`，留空不启用） |
| `kg_direct_cookie` | `""` | 可选：酷狗直连登录 Cookie（搜歌/日推/私人 FM/高音质取流需填写，留空仅拉公开新歌榜） |
| `enabled_sources` | `["ncm", "qq", "kg"]` | 启用音源多选（需对应音源在 Music Hub 中可用） |
| `discovery_channels` | `["daily_recommend", "personal_fm", "recommend_playlist", "followed_artists", "interest_search"]` | 发现频道多选（日推 / 私人FM / 推荐歌单 / 关注歌手新歌 / 榜单 / 兴趣搜索） |
| `interests` | `[]` | 音乐兴趣关键词列表 |
| `max_candidates_per_run` | `8` | 每轮送审的最大候选曲目数 |
| `explore_rate` | `0.25` | 冷门/新风格探索比例（`0.0~1.0`） |
| `share_min_score` | `7.5` | 主动分享最低评分门槛（`1.0~10.0`） |
| `promote_min_score` | `6.0` | 静默写入记忆/活动的最低评分门槛 |
| `dedup_window_days` | `30` | 同曲目去重天数（`0` 为仅当日去重） |

### 3. `delivery`（载体、多线程下载与大文件策略）
| 配置键 | 默认值 | 说明 |
|---|---|---|
| `preferred_quality` | `"auto"` | `auto` / `jymaster`（超清母带）/ `hires` / `lossless` / `320` / `128` |
| `share_carrier_mode` | `"smart_file_card_link"` | `smart_file_card_link` / `smart_voice_card_link` / `file_only` / `voice_only` / `card_only` / `file_and_card` / `message_only` / `off` |
| `zero_orphan_ordering` | `true` | 零孤儿顺序：确认角色文案送达后再附发文件/卡片 |
| `include_url_in_text` | `true` | 纯文案模式是否附带歌曲链接 |
| `download_threads` | `8` | HTTP Range 多线程并发数（`1~16`） |
| `download_chunk_mb` | `4` | 分片目标块大小（MB，`1~32`） |
| `download_timeout_s` | `180` | 单曲下载总超时（秒） |
| `file_upload_timeout_s` | `180` | 大文件上传超时（秒） |
| `base64_inline_max_mb` | `18` | Base64 直传上限（MB，超限自动改磁盘路径直传） |
| `max_file_mb` | `-1` | 最大允许文件体积（MB，`-1` 不限） |
| `oversize_strategy` | `"downgrade_quality"` | `downgrade_quality` / `transcode` / `fallback_card_link` / `force_send` |
| `transcode_format` | `"mp3_320"` | `flac_16bit` / `mp3_320` / `mp3_192` |
| `verify_unencrypted_magic` | `true` | 校验无加密音频魔数头 |
| `keep_temp_file_s` | `120` | 上传后临时文件延迟清理时间（秒） |
| `temp_dir` | `""` | 自定义临时下载目录（留空使用插件数据目录） |

### 4. `llm`（模型槽位与 Antigravity ACP 会话缓存隔离）
> **涉及桥接插件**：[**Antigravity ACP**](https://github.com/sl251/astrbot_plugin_antigravity_acp)（`astrbot_plugin_antigravity_acp`）—— 官方 AGY CLI 直连主模型插件，支持会话级持久化缓存复用；开启下方无状态隔离可避免后台选歌污染主对话缓存。

| 配置键 | 默认值 | 说明 |
|---|---|---|
| `pick_provider_id` | `""` | 选歌评分模型 ID（留空用默认，建议填轻量快模型） |
| `judge_provider_id` | `""` | 门禁判断模型 ID |
| `copy_provider_id` | `""` | 独立模式推荐语文案模型 ID（已装 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 时由其主对话链生成） |
| `acp_stateless_bg` | `true` | 针对 [Antigravity ACP](https://github.com/sl251/astrbot_plugin_antigravity_acp) 及常规主会话的后台隔离：不传聊天 `session_id`、不注入工具集并标记后台结构化请求，保护主会话缓存 |
| `llm_timeout_s` | `30` | 后台 LLM 超时（秒） |
| `use_host_persona_in_standalone` | `true` | 独立模式自动注入 AstrBot 默认人格 |

### 5. `companion`（伴侣与记忆插件联动，未安装自动降级）
> **涉及桥接插件**：
> - [**我会永远陪着你**](https://github.com/menglimi/astrbot_plugin_private_companion)（`astrbot_plugin_private_companion`）：私人陪伴核心插件，提供角色睡眠/忙碌/冷却状态、主动联系（Path 1A）与角色活动轨迹（W3 `RoleActivity`）。
> - [**我会牢牢记住你**](https://github.com/menglimi/astrbot_plugin_memory_companion)（`astrbot_plugin_memory_companion`）：长期记忆插件，负责持久化记住角色听过/推过的歌曲，便于后续聊天自然回忆。

| 配置键 | 默认值 | 说明 |
|---|---|---|
| `companion_mode` | `"auto"` | `auto`（自动探测并桥接 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) / [我会牢牢记住你](https://github.com/menglimi/astrbot_plugin_memory_companion)，未安装自动降级）/ `force_standalone` / `pc_only` |
| `role_gate_mode` | `"auto"` | `auto`（已安装 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 时查角色睡眠/忙碌/冷却，未安装自动退回本地安静时段）/ `off` |
| `record_pc_activity` | `true` | 将听歌/推歌经历写入 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 角色活动轨迹（W3 `RoleActivity`），未安装自动跳过 |
| `record_memory` | `true` | 将高分精选听歌记录按客观第三人称边界（防污染）幂等写入 [我会牢牢记住你](https://github.com/menglimi/astrbot_plugin_memory_companion) 长期记忆，未安装自动跳过 |
| `memory_min_score` | `8.5` | 晋升写入长期记忆的最低评分门槛（1~10），低于门槛仅做本地去重与 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 短期活动，防止普通刷歌污染记忆 |
| `skip_memory_in_foreground` | `true` | 前台聊天刷歌时跳过重复写入长期记忆（主对话已正常进入聊天摘要，仅后台自主听歌高分命中才写入） |
| `daily_memory_write_cap` | `2` | 每日长期记忆写入上限（`-1` 不限，`0` 关闭；参考 [我会陪你刷视频](https://github.com/mofei-114/astrbot_plugin_video_watch) 防污染限额） |
| `companion_delivery_wait_s` | `35.0` | 等待 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 主动文案送达的超时（秒，配合零孤儿发送顺序） |
| `owner_only_browse_tool` | `true` | 限制 `music_hub_proactive_browse` 仅主人/管理员可调 |
| `owner_user_ids` | `[]` | 手动指定主人用户 ID 列表（留空自动读取 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 绑定目标或 AstrBot 管理员） |

</details>

---

## 🏗️ 项目结构与本地测试

```text
astrbot_plugin_music_companion/
├── main.py                      # 插件入口、LLM 工具与通用指令
├── metadata.yaml                # AstrBot 插件市场元数据
├── _conf_schema.json            # 全可选项配置 Schema（含各桥接插件说明）
├── requirements.txt             # 运行依赖（httpx, aiosqlite）
├── core/
│   ├── config.py                # 强类型全可选项配置解析
│   ├── store.py                 # 异步 SQLite 状态与去重存储
│   ├── source_bridge.py         # Music Hub 零侵入三音源桥接 + 网易云 / KuGouMusicApi 直连兜底
│   ├── downloader.py            # HTTP Range 多线程分片下载 + 魔数校验 + ffmpeg 转码
│   ├── delivery.py              # 多载体投递链与大文件弹性自愈
│   ├── llm_helper.py            # Antigravity ACP 无状态后台调用与 <think> 清洗
│   ├── role_gate.py             # 「我会永远陪着你」角色状态门禁 + 本地作息降级
│   ├── companion_bridge.py      # 「我会永远陪着你」Path 1A + W2/W3 与「我会牢牢记住你」直写兜底
│   └── proactive.py             # 自主听歌编排器与后台持久化调度循环
└── tests/
    ├── conftest.py              # 独立测试导入引导
    ├── test_music_companion.py  # 全场景自动化测试（含真实本地 Range HTTP Server）
    ├── test_proactive_reschedule.py   # 后台调度重试与异常恢复回归测试
    └── test_normalize_song_name_ext.py # FileName 音频扩展名剥除回归测试
```

运行本地全量测试：

```bash
pip install -r requirements.txt pytest pytest-asyncio
pytest -p no:cacheprovider -v tests/
```

---

## 🧾 更新日志

- **`v0.1.10`**（2027-01-01）：
  - 规范全部对外文档、插件市场元数据（`metadata.yaml`）、配置面板说明（`_conf_schema.json`）与 `/听歌状态` 文案：将圈内简称统一改为各桥接生态插件完整名称，并补齐对应开源 GitHub 仓库链接，提升新用户阅读与配置清晰度。
- **`v0.1.9`**（2027-01-01）：
  - 优化后台自主听歌循环调度（PR #2，感谢 [@XINGCHINA2789](https://github.com/XINGCHINA2789)）：最短间隔节流（`min_gap_throttled`）与并发锁占用（`already_running`）携带精确重试秒数短延迟补跑，不再丢失整轮等待；循环内发生异常时同样推进下次调度时刻，彻底消除持续性故障下的 120 秒重试风暴；
  - 修复从 `FileName`（如 `歌手 - 歌名.mp3`）解析歌名时残留音频扩展名的问题（PR #3，感谢 [@XINGCHINA2789](https://github.com/XINGCHINA2789)），按常见音频扩展名白名单剥除，保留 `Mr. Blue Sky` 等含点号歌名，避免文案与上传文件名出现双扩展名；
  - 补充 `tests/conftest.py` 保证单个测试文件可独立运行。
- **`v0.1.8`**（2026-12-27）：
  - 新增可选的酷狗 [**KuGouMusicApi**](https://github.com/MakcRe/KuGouMusicApi)（MIT License）独立直连适配器：`discovery.music_backend` 扩展支持 `kg_direct` 与 `direct_multi`，新增 `kg_direct_api_base` / `kg_direct_cookie` 可选项，自动处理 `/register/dev` 设备注册缓存、搜歌、日推、私人 FM、公开新歌榜兜底与按音质 hash 阶梯取流。
- **`v0.1.7`**（2026-12-27）：
  - 新增 QQ 音乐下载 `https → http` 自动兜底重试并回写 `music_hub.mark_https_failure`，彻底解决 QQ CDN 节点 HTTPS 证书/404 导致下载失败的问题；
  - 补齐 QQ 音乐（日推 + 推荐歌单 `songlist_songs`）与酷狗音乐（日推 + 私人 FM + 关注歌手新歌）日常自主发现通道，未登录音源自动静默跳过零刷屏；
  - 补齐酷狗音乐单曲网页链接（`https://www.kugou.com/song/#hash=...`），在纯链接推送模式下三音源均有完整可点击链接。
- **`v0.1.6`**（2026-12-27）：
  - 全面升级长期记忆防污染护栏（参考 [我会陪你刷视频](https://github.com/mofei-114/astrbot_plugin_video_watch)）：强制 `[第三方听歌记录，非角色亲身经历]` 纯客观曲目元数据前缀（绝不写入主观评语）、新增 `memory_min_score`（默认 `8.5`）高分晋升门槛、新增 `skip_memory_in_foreground`（默认 `true`，前台聊天刷歌不重复写长期记忆）、每日上限收紧至 `2` 条并压低写入权重（`0.38 / 0.44`）；
  - 对齐 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 7.x W3 `RoleActivity` 活动记录幂等与通知流程；
  - 清理未登录酷狗通道日志微噪及多处未使用导入与冗余方法。
- **`v0.1.5`**（2026-12-27）：
  - 修正 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 7.x `GovernanceState` 优先从 `companion_v2.sources.models` 导入（兼容旧版 `governance.models` 回退），真机全模型构造校验通过。
- **`v0.1.4`**（2026-12-27）：
  - 优化前台 LLM 工具 `music_hub_proactive_browse` 交互体验：主人在聊天中主动触发刷歌时不再由插件额外抢发独立推荐语气泡（消除“发两遍 + OOC”），由主对话角色用自身口吻直接回复歌曲信息与链接；需要文件时可单次传 `carrier="file_only"` 静默附发无加密音频文件；
  - 完整对齐 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 7.x 后台主动联系（Path 1A）原生契约：`proactive.contact_models.ContactIntent("chat", ...)`、`SourceRef(owner=...)`、`execution.models.encode/digest` 与 `persona_guard` 角色指令 `role_instruction` 透传；
  - 增加治理保护：已安装并绑定 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) 时严格尊重其冷却/授权结果，绝不在后台降级发送割裂人格的独立推送消息。
- **`v0.1.3`**（2026-12-27）：
  - 修复桥接 [Music Hub 聚合点歌](https://github.com/wbndmqaq/astrbot_plugin_music_hub) 时因歌曲字典 `duration` 为 `"MM:SS"` 字符串（毫秒字段为 `dtMs`）导致候选归一化抛出 `ValueError` 并静默返回 `no_candidates` 的缺陷；
  - 修复推荐歌单通道优先调用 [Music Hub 聚合点歌](https://github.com/wbndmqaq/astrbot_plugin_music_hub) 网易云客户端 `playlist_songs` 获取曲目列表；
  - 修复从 `song_url_best` 响应 `raw.size` 提取预估文件体积，确保大文件限额预判与自动降档准确生效；
  - 将音源发现异常日志提升至 `WARNING` 级别便于排查，并补充真实契约回归测试。
- **`v0.1.2`**（2026-12-27）：将下载器 SSRF 校验 DNS 解析改为原生异步 `loop.getaddrinfo`，并将下载链磁盘 IO 下沉至 `asyncio.to_thread`，消除事件循环阻塞。
- **`v0.1.1`**（2026-12-27）：完善文档与配置 Schema 对桥接生态插件的说明与 GitHub 链接。
- **`v0.1.0`**（2026-12-27）：首个开源版本，实现多音源发现、100MB 级多线程无加密下载、大文件弹性投递、普通用户通用降级与 [我会永远陪着你](https://github.com/menglimi/astrbot_plugin_private_companion) / [我会牢牢记住你](https://github.com/menglimi/astrbot_plugin_memory_companion) / [Antigravity ACP](https://github.com/sl251/astrbot_plugin_antigravity_acp) 可选联动。

---

## 📄 开源协议与致谢

- 本项目采用 **[MIT License](./LICENSE)** 开源。
- 致谢以下开源项目提供的扩展契约、三音源能力与架构灵感：
  - [AstrBot](https://github.com/AstrBotDevs/AstrBot) — 核心 AI Agent 聊天框架
  - [Music Hub 聚合点歌 (`astrbot_plugin_music_hub`)](https://github.com/wbndmqaq/astrbot_plugin_music_hub)（MIT License）— 运行期零侵入桥接其三音源与音质解析能力（不捆绑其源码及外部音乐 API 服务）
  - [KuGouMusicApi](https://github.com/MakcRe/KuGouMusicApi)（MIT License）— 可选酷狗独立直连适配器对接的开源 HTTP API 服务
  - [我会永远陪着你 (`astrbot_plugin_private_companion`)](https://github.com/menglimi/astrbot_plugin_private_companion) — 私人陪伴与主动联系扩展契约
  - [我会牢牢记住你 (`astrbot_plugin_memory_companion`)](https://github.com/menglimi/astrbot_plugin_memory_companion) — 长期记忆外部写入契约
  - [我会陪你刷视频 (`astrbot_plugin_video_watch`)](https://github.com/mofei-114/astrbot_plugin_video_watch) — 陪伴级自主浏览、角色门禁与零孤儿投递架构灵感
  - [Antigravity ACP (`astrbot_plugin_antigravity_acp`)](https://github.com/sl251/astrbot_plugin_antigravity_acp) — 会话缓存复用与后台无状态隔离兼容参考
