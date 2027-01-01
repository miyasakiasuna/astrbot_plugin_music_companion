"""astrbot_plugin_music_companion 主入口。

提供：
- 后台自主听歌循环（参考「我会陪你刷视频」astrbot_plugin_video_watch，支持「我会永远陪着你」角色门禁与通用降级）
- 主人指令刷歌 LLM 工具 `music_hub_proactive_browse`（自然融入主对话，兼容「我会永远陪着你」/「我会牢牢记住你」/「Antigravity ACP」）
- 通用聊天指令：`/刷歌`、`/推首歌`、`/听歌订阅`、`/听歌退订`、`/听歌状态`
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .core import PLUGIN_NAME, PLUGIN_VERSION
from .core.companion_bridge import MusicCompanionBridge
from .core.config import MusicCompanionConfig
from .core.delivery import MusicCarrierDeliverer
from .core.proactive import MusicProactiveOrchestrator
from .core.role_gate import MusicRoleGate
from .core.source_bridge import MusicSourceBridge
from .core.store import MusicCompanionStore

try:
    from astrbot.api import AstrBotConfig
    from astrbot.api.event import AstrMessageEvent, filter
    from astrbot.api.star import Context, Star, register
    from astrbot.core.utils.astrbot_path import get_astrbot_data_path

    _HAS_ASTRBOT = True
except ImportError:  # pragma: no cover - 脱离 AstrBot 的纯单测环境兜底
    _HAS_ASTRBOT = False
    AstrBotConfig = dict  # type: ignore[misc, assignment]
    AstrMessageEvent = Any  # type: ignore[misc, assignment]
    Context = Any  # type: ignore[misc, assignment]

    class Star:  # type: ignore[no-redef]
        def __init__(self, context: Any = None) -> None:
            self.context = context

    class _DummyFilter:
        @staticmethod
        def command(*_a: Any, **_kw: Any):
            return lambda fn: fn

        @staticmethod
        def llm_tool(*_a: Any, **_kw: Any):
            return lambda fn: fn

    filter = _DummyFilter()  # type: ignore[assignment]

    def register(*_a: Any, **_kw: Any):  # type: ignore[no-redef]
        return lambda cls: cls

    def get_astrbot_data_path() -> str:  # type: ignore[no-redef]
        return "."


@register(
    PLUGIN_NAME,
    "miyasakiasuna",
    "音乐陪伴桥接与自主听歌插件（多线程母带无加密下载 + 全可选项载体 + Music Hub / 我会永远陪着你 / 我会牢牢记住你 / Antigravity ACP 可选桥接 + 通用降级）",
    PLUGIN_VERSION,
)
class MusicCompanionPlugin(Star):
    """AstrBot 音乐陪伴与自主听歌插件。"""

    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self._raw_config = config if config is not None else {}
        self.cfg = MusicCompanionConfig.from_mapping(self._raw_config)
        self.data_dir = Path(get_astrbot_data_path()) / "plugin_data" / PLUGIN_NAME
        self.temp_dir = (
            Path(self.cfg.temp_dir) if self.cfg.temp_dir else (self.data_dir / "temp_audio")
        )
        self.store: MusicCompanionStore | None = None
        self.source_bridge: MusicSourceBridge | None = None
        self.deliverer: MusicCarrierDeliverer | None = None
        self.companion_bridge: MusicCompanionBridge | None = None
        self.role_gate: MusicRoleGate | None = None
        self.orchestrator: MusicProactiveOrchestrator | None = None
        self._initialized = False

    async def initialize(self) -> None:
        await self._ensure_initialized()
        if self.orchestrator is not None:
            self.orchestrator.start()

    async def terminate(self) -> None:
        if self.orchestrator is not None:
            await self.orchestrator.stop()
        if self.deliverer is not None:
            await self.deliverer.close()
        if self.store is not None:
            await self.store.close()
        self._initialized = False

    async def _ensure_initialized(self) -> None:
        if self._initialized and self.orchestrator is not None:
            return
        self.cfg = MusicCompanionConfig.from_mapping(self._raw_config)
        self.store = MusicCompanionStore(self.data_dir / "music_companion.sqlite3")
        await self.store.initialize()
        self.source_bridge = MusicSourceBridge(self.context, self.cfg)
        self.deliverer = MusicCarrierDeliverer(
            self.context, self.cfg, self.source_bridge, self.temp_dir
        )
        self.companion_bridge = MusicCompanionBridge(self.context, self.cfg, self.store)
        self.role_gate = MusicRoleGate(self.cfg, self.companion_bridge)
        self.orchestrator = MusicProactiveOrchestrator(
            context=self.context,
            config=self.cfg,
            store=self.store,
            source_bridge=self.source_bridge,
            deliverer=self.deliverer,
            companion_bridge=self.companion_bridge,
            role_gate=self.role_gate,
        )
        self._initialized = True

    def _is_owner_event(self, event: AstrMessageEvent) -> bool:
        """校验是否为主人/管理员事件（兼容已安装「我会永远陪着你」与普通独立模式两种环境）。"""
        if not self.cfg.owner_only_browse_tool:
            return True
        sender_id = str(
            getattr(event, "get_sender_id", lambda: "")() or ""
        ).strip()
        if sender_id and sender_id in self.cfg.owner_user_ids:
            return True
        is_admin = getattr(event, "is_admin", None)
        if callable(is_admin):
            try:
                if is_admin():
                    return True
            except Exception:
                pass
        if self.companion_bridge is not None:
            api = self.companion_bridge.discover_pc_api()
            if api is not None and sender_id:
                if sender_id in self.companion_bridge._list_pc_target_ids(api):
                    return True
        return False

    # ──────────── LLM 工具（参考「我会陪你刷视频」video_proactive_browse） ────────────
    @filter.llm_tool(name="music_hub_proactive_browse")
    async def music_hub_proactive_browse(
        self,
        event: AstrMessageEvent,
        keyword: str = "",
        source: str = "all",
        carrier: str = "",
        dry_run: bool = False,
    ) -> str:
        """当用户让你「去刷会儿歌 / 听点歌分享给我 / 找首好歌发我」时立即调用，执行多音源发现→去重→评分→按载体配置发链接或无加密音频文件，并同步写入记忆。本工具不会抢发额外推荐语气泡，拿到返回结果后请直接在当前对话中用你自己的自然口吻推荐歌曲并附上歌曲链接；仅在用户明确要音频文件时才传 carrier="file_only"。

        Args:
            keyword(string): 可选，听歌主题、歌手或风格关键词；留空则按日推/FM/歌单自然刷歌
            source(string): 音源范围，可选 all（全音源）、ncm（网易云）、qq（QQ音乐）、kg（酷狗）
            carrier(string): 可选载体覆盖，如 message_only（仅返回链接由你回复）/ file_only（发无加密音频文件）/ card_only / voice_only / smart_file_card_link / off；留空按插件配置
            dry_run(boolean): 为 true 时仅演练选歌评分，不真正外发文件或写入记忆
        """
        await self._ensure_initialized()
        if not self._is_owner_event(event):
            return json.dumps(
                {"ok": False, "status": "denied", "reason": "owner_only_tool"},
                ensure_ascii=False,
            )
        assert self.orchestrator is not None
        umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
        sender_id = str(getattr(event, "get_sender_id", lambda: "")() or "").strip()
        res = await self.orchestrator.run_once(
            keyword=keyword,
            source=source or "all",
            carrier_override=carrier,
            dry_run=bool(dry_run),
            bypass_browse_gate=True,
            ignore_foreground_busy=True,
            reply_in_foreground=True,
            target_umos_override=[umo] if umo else None,
            user_id=sender_id,
        )
        return json.dumps(res.to_tool_dict(), ensure_ascii=False)

    # ──────────── 通用聊天指令（普通用户无需安装伴侣插件亦可直接使用） ────────────
    @filter.command("刷歌", alias={"推首歌"})
    async def cmd_browse_music(self, event: AstrMessageEvent, keyword: str = ""):
        """立即刷一首好歌推送到当前会话。"""
        await self._ensure_initialized()
        assert self.orchestrator is not None
        umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
        sender_id = str(getattr(event, "get_sender_id", lambda: "")() or "").strip()
        res = await self.orchestrator.run_once(
            keyword=keyword,
            bypass_browse_gate=True,
            ignore_foreground_busy=True,
            target_umos_override=[umo] if umo else None,
            user_id=sender_id,
        )
        if res.status == "shared" and res.selected_song is not None:
            return
        if res.selected_song is not None:
            yield event.plain_result(
                f"刚听了《{res.selected_song.name}》- {res.selected_song.artist}"
                f"（状态：{res.status}，评分 {res.score:.1f}）"
            )
        else:
            note = "；".join(res.notes) if res.notes else res.status
            yield event.plain_result(f"本次刷歌未出结果：{note}")

    @filter.command("听歌订阅")
    async def cmd_sub_music(self, event: AstrMessageEvent):
        """在独立模式下将当前会话加入自主听歌推送目标。"""
        await self._ensure_initialized()
        assert self.store is not None
        umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
        if not umo:
            yield event.plain_result("当前会话不支持主动推送登记。")
            return
        added = await self.store.add_subscriber(umo)
        msg = "已登记当前会话接收自主听歌推送。" if added else "当前会话已在自主听歌推送列表中。"
        yield event.plain_result(msg)

    @filter.command("听歌退订")
    async def cmd_unsub_music(self, event: AstrMessageEvent):
        """将当前会话移出独立模式自主听歌推送目标。"""
        await self._ensure_initialized()
        assert self.store is not None
        umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
        removed = await self.store.remove_subscriber(umo)
        msg = "已取消当前会话的自主听歌推送。" if removed else "当前会话未登记自主听歌推送。"
        yield event.plain_result(msg)

    @filter.command("听歌状态")
    async def cmd_music_status(self, event: AstrMessageEvent):
        """查看音乐陪伴插件当前运行状态与今日统计。"""
        await self._ensure_initialized()
        assert self.orchestrator is not None and self.store is not None
        snap = self.orchestrator.status_snapshot()
        usage = await self.store.get_daily_usage()
        lines = [
            f"♪ Music Companion v{PLUGIN_VERSION}",
            f"- 音源后端：{snap['backend']} | 自主听歌：{'开启' if snap['auto_listen_enabled'] else '关闭'}",
            f"- 伴侣桥接：我会永远陪着你={'已连接' if snap['pc_connected'] else '独立降级'} / 我会牢牢记住你={'已连接' if snap['mc_connected'] else '未安装'}",
            f"- 音质与载体：{snap['preferred_quality']} / {snap['share_carrier_mode']}",
            f"- 下载与大文件：{snap['download_threads']} 线程 | 上限 {snap['max_file_mb']}MB | 超限策略 {snap['oversize_strategy']}",
            f"- Antigravity ACP 后台无状态隔离：{'开启' if snap['acp_stateless_bg'] else '关闭'}",
            f"- 今日统计：听歌 {usage['listens']} 首 | 分享 {usage['shares']} 首 | 记忆写入 {usage['memory_writes']} 条",
        ]
        yield event.plain_result("\n".join(lines))
