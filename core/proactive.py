"""自主听歌编排器（对标 video_watch ProactiveBrowseOrchestrator）。

完整串联：
1. 后台定时循环（interval ± jitter，持久化 next_listen_at 跨重载防丢失）；
2. 角色状态门禁（有 PC 查睡眠/忙碌/冷却，无 PC 走本地作息静默；主人刷歌可绕过意愿拦截）；
3. 多音源候选拉取 → 去重 → 后台无状态 LLM 挑歌评分（隔离主会话与 ACP 缓存）；
4. 高分主动分享（零孤儿顺序：文案确认送达 → 附发无加密母带文件/卡片/语音）与中分静默听歌；
5. W2/W3 与 MC 长期记忆闭环写入。
"""

from __future__ import annotations

import asyncio
import logging
import math
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from . import SOURCE_LABELS, TAG
from .companion_bridge import MemoryWriteResult, MusicCompanionBridge, ProactiveTextResult
from .config import MusicCompanionConfig, is_unlimited_cap
from .delivery import CarrierDeliveryResult, MusicCarrierDeliverer
from .llm_helper import extract_json_object, invoke_stateless_llm
from .role_gate import MusicRoleDecision, MusicRoleGate
from .source_bridge import MusicSourceBridge
from .store import MusicCompanionStore, SongCandidate

logger = logging.getLogger(TAG)

_KV_NEXT_LISTEN_AT = "next_listen_at_v1"


@dataclass(slots=True)
class ListenRunResult:
    """单次自主听歌 / 主人刷歌执行结果。"""

    status: str
    keyword: str = ""
    dry_run: bool = False
    candidates_discovered: int = 0
    candidates_fresh: int = 0
    selected_song: SongCandidate | None = None
    score: float = 0.0
    taste_reason: str = ""
    role_decision: MusicRoleDecision | None = None
    text_result: ProactiveTextResult | None = None
    carrier_results: list[CarrierDeliveryResult] = field(default_factory=list)
    memory_result: MemoryWriteResult | None = None
    notes: list[str] = field(default_factory=list)
    # 暂时性拦截（最短间隔节流 / 并发锁占用）给出的建议重试秒数；
    # >0 时后台调度按该延迟补跑本轮，而不是推迟整个 interval。
    retry_after_s: float = 0.0

    def to_tool_dict(self) -> dict[str, Any]:
        """返回给 LLM 工具的精简稳定 JSON（避免冗余大文本膨胀 ACP 上下文）。"""
        ok = self.status in ("shared", "listened_silent", "dry_run_ok")
        out: dict[str, Any] = {
            "ok": ok,
            "status": self.status,
            "dry_run": self.dry_run,
            "candidates_discovered": self.candidates_discovered,
            "candidates_fresh": self.candidates_fresh,
        }
        if self.selected_song is not None:
            out["song"] = self.selected_song.to_compact_dict()
            out["score"] = round(self.score, 2)
            if self.taste_reason:
                out["taste_reason"] = self.taste_reason
        if self.text_result is not None:
            out["share_channel"] = self.text_result.channel
            out["share_reason"] = self.text_result.reason
            if self.text_result.channel == "foreground_reply":
                out["reply_in_foreground"] = True
        if self.carrier_results:
            out["carriers"] = [
                {
                    "ok": c.ok,
                    "delivered": c.delivered_carriers,
                    "quality": c.quality_used,
                    "size_mb": round(c.file_size_bytes / (1024 * 1024), 2)
                    if c.file_size_bytes
                    else 0.0,
                    "reason": c.reason,
                }
                for c in self.carrier_results
            ]
        if self.memory_result is not None:
            out["memory"] = {
                "ok": self.memory_result.ok,
                "status": self.memory_result.status,
            }
        if self.notes:
            out["notes"] = self.notes[:5]
        return out


class MusicProactiveOrchestrator:
    """自主听歌与主人指令刷歌总编排器。"""

    def __init__(
        self,
        *,
        context: Any,
        config: MusicCompanionConfig,
        store: MusicCompanionStore,
        source_bridge: MusicSourceBridge,
        deliverer: MusicCarrierDeliverer,
        companion_bridge: MusicCompanionBridge,
        role_gate: MusicRoleGate,
        clock: Callable[[], float] | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self._context = context
        self.config = config
        self._store = store
        self._source_bridge = source_bridge
        self._deliverer = deliverer
        self._companion_bridge = companion_bridge
        self._role_gate = role_gate
        self._clock = clock or time.monotonic
        self._rng = rng or random.Random()

        self._run_lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._last_run_mono: float = 0.0
        self._last_status: str = "idle"
        self._next_listen_at: float | None = None

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if self.is_running:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(
            self._background_loop(), name="music_companion_proactive"
        )
        logger.info(
            "%s 自主听歌后台循环已就绪（auto=%s, interval=%dm±%dm, backend=%s, carrier=%s）",
            TAG,
            self.config.auto_listen_enabled,
            self.config.interval_minutes,
            self.config.jitter_minutes,
            self._source_bridge.active_backend_name(),
            self.config.share_carrier_mode,
        )

    async def stop(self) -> None:
        self._stop_event.set()
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    def _compute_next_delay_s(self, recheck_minutes: int | None = None) -> float:
        if recheck_minutes is not None and recheck_minutes > 0:
            return float(max(5, recheck_minutes) * 60)
        base = max(5, int(self.config.interval_minutes))
        jit = max(0, int(self.config.jitter_minutes))
        mins = max(5, base + self._rng.randint(-jit, jit))
        return float(mins * 60)

    async def _schedule_next(self, delay_s: float) -> None:
        """推进下一次自主听歌时刻并持久化；持久化失败不回滚内存调度。"""
        self._next_listen_at = time.time() + max(0.0, float(delay_s))
        try:
            await self._store.set_kv(_KV_NEXT_LISTEN_AT, self._next_listen_at)
        except Exception as exc:
            logger.debug("%s 持久化 next_listen_at 失败（忽略）：%s", TAG, exc)

    def _next_delay_s(self, res: ListenRunResult) -> float:
        """按本轮结果决定下一次自主听歌延迟（秒）。

        - 有建议重试秒数（最短间隔节流 / 并发锁占用）：短延迟补跑本轮；
        - 角色门禁暂缓：按门禁给出的复检分钟数；
        - 其余（正常一轮 / 上游无候选等）：按 interval ± jitter。
        """
        if res.retry_after_s > 0:
            return float(res.retry_after_s)
        if res.status == "role_gate_blocked" and res.role_decision is not None:
            return self._compute_next_delay_s(res.role_decision.suggested_recheck_minutes)
        return self._compute_next_delay_s()

    async def _background_loop(self) -> None:
        # 恢复上次持久化调度时刻，避免重载后立刻重复轰炸
        saved = await self._store.get_kv(_KV_NEXT_LISTEN_AT)
        now_wall = time.time()
        if isinstance(saved, (int, float)) and saved > now_wall:
            self._next_listen_at = float(saved)
        else:
            await self._schedule_next(self._compute_next_delay_s())

        while not self._stop_event.is_set():
            try:
                if not self.config.enable or not self.config.auto_listen_enabled:
                    await asyncio.sleep(60.0)
                    continue
                now_wall = time.time()
                if self._next_listen_at is not None and now_wall < self._next_listen_at:
                    wait_s = min(60.0, max(1.0, self._next_listen_at - now_wall))
                    await asyncio.sleep(wait_s)
                    continue

                res = await self.run_once(is_background=True, respect_min_gap=True)
                await self._schedule_next(self._next_delay_s(res))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("%s 自主听歌后台循环异常（继续待命）：%s", TAG, exc)
                # 异常同样推进调度时刻：否则回到顶部时调度已过期会立即重试，
                # 持续性故障下形成每 120s 一轮的重试风暴。
                await self._schedule_next(self._compute_next_delay_s())
                await asyncio.sleep(120.0)

    async def _pick_and_score_song(
        self,
        candidates: list[SongCandidate],
        *,
        keyword: str = "",
    ) -> tuple[SongCandidate, float, str]:
        """用后台无状态 LLM 从候选中挑选最合胃口的一首并打分（fail-open 随机降级）。"""
        pool = list(candidates)
        self._rng.shuffle(pool)
        pool = pool[: max(1, int(self.config.max_candidates_per_run))]

        if len(pool) == 1 and not self.config.pick_provider_id and self._context is None:
            return pool[0], 8.0, ""

        recent = await self._store.get_recent_taste_summary(limit=8)
        taste_lines = [
            f"- 《{r['name']}》- {r['artist']}（评分 {r['score']:.1f}）"
            for r in recent
            if r.get("name")
        ]
        cand_lines = []
        for idx, s in enumerate(pool, 1):
            src_cn = SOURCE_LABELS.get(s.source, s.source)
            alb = f" / 专辑《{s.album}》" if s.album else ""
            cand_lines.append(f"{idx}. 《{s.name}》- {s.artist}{alb}（{src_cn} · {s.discovery_channel}）")

        prompt_parts = [
            "请从下列候选歌曲中挑选最值得听或最想分享的一首，给出 1.0~10.0 的真实喜好评分与一句简短听感理由。",
        ]
        if keyword.strip():
            prompt_parts.append(f"本次听歌主题/关键词：{keyword.strip()}")
        if taste_lines:
            prompt_parts.append("近期听歌口味参考：\n" + "\n".join(taste_lines))
        prompt_parts.append("候选列表：\n" + "\n".join(cand_lines))
        prompt_parts.append(
            '请严格输出 JSON：{"index": 1, "score": 8.4, "reason": "一句话亮点"}'
        )

        raw = await invoke_stateless_llm(
            self._context,
            self.config,
            prompt="\n\n".join(prompt_parts),
            system_prompt="你是一个音乐品味评审器，只负责从候选列表里挑歌评分并输出合法 JSON。",
            provider_id=self.config.pick_provider_id,
            expect_json=True,
        )
        parsed = extract_json_object(raw or "")
        if parsed is not None:
            try:
                idx = int(parsed.get("index", 1))
                if 1 <= idx <= len(pool):
                    score = max(1.0, min(10.0, float(parsed.get("score", 8.0))))
                    reason = str(parsed.get("reason") or "").strip()[:160]
                    return pool[idx - 1], score, reason
            except (TypeError, ValueError):
                pass

        # 优雅降级：LLM 不可用或解析失败时随机选首曲目，默认给 8.0 保证流程畅通
        picked = pool[0]
        return picked, 8.0, "旋律和氛围很有意思，随手挑出来听听"

    async def run_once(
        self,
        *,
        keyword: str = "",
        source: str = "all",
        carrier_override: str = "",
        dry_run: bool | None = None,
        bypass_browse_gate: bool = False,
        ignore_foreground_busy: bool = False,
        respect_min_gap: bool = False,
        is_background: bool = False,
        reply_in_foreground: bool = False,
        target_umos_override: list[str] | None = None,
        user_id: str = "",
    ) -> ListenRunResult:
        """执行完整一次 门禁 → 多源发现 → 去重 → 挑歌评分 → 交付载体 → 写入 PC/MC 记忆。"""
        eff_dry = self.config.dry_run if dry_run is None else bool(dry_run)
        if not self.config.enable:
            return ListenRunResult(status="disabled", keyword=keyword, dry_run=eff_dry)

        if self._run_lock.locked():
            return ListenRunResult(
                status="already_running",
                keyword=keyword,
                dry_run=eff_dry,
                notes=["已有听歌任务正在执行中，请稍后再试"],
                retry_after_s=float(max(5, int(self.config.min_gap_seconds))),
            )

        async with self._run_lock:
            now_mono = self._clock()
            if respect_min_gap and self._last_run_mono > 0:
                gap = now_mono - self._last_run_mono
                if gap < self.config.min_gap_seconds:
                    wait_s = max(1, int(math.ceil(self.config.min_gap_seconds - gap)))
                    self._last_status = "min_gap_throttled"
                    return ListenRunResult(
                        status="min_gap_throttled",
                        keyword=keyword,
                        dry_run=eff_dry,
                        notes=[f"距离上次刷歌不足 {self.config.min_gap_seconds} 秒，约 {wait_s} 秒后再试"],
                        retry_after_s=float(wait_s),
                    )

            # 1. 前置角色门禁（零上游请求拦截）
            role_decision = await self._role_gate.evaluate(
                ignore_foreground_busy=ignore_foreground_busy
            )
            notes: list[str] = []
            if not role_decision.allow_listen:
                if bypass_browse_gate:
                    notes.append(f"主人主动要求刷歌，已绕过听歌意愿门禁（原判断：{role_decision.reason}）")
                else:
                    self._last_status = "role_gate_blocked"
                    return ListenRunResult(
                        status="role_gate_blocked",
                        keyword=keyword,
                        dry_run=eff_dry,
                        role_decision=role_decision,
                        notes=[f"角色状态门禁暂缓听歌：{role_decision.reason}"],
                    )

            # 2. 每日听歌上限核对
            usage = await self._store.get_daily_usage()
            if (
                not is_unlimited_cap(self.config.daily_listen_limit)
                and usage["listens"] >= self.config.daily_listen_limit
                and not bypass_browse_gate
            ):
                self._last_status = "listen_cap_reached"
                return ListenRunResult(
                    status="listen_cap_reached",
                    keyword=keyword,
                    dry_run=eff_dry,
                    role_decision=role_decision,
                    notes=[f"今日听歌次数已达上限（{usage['listens']}/{self.config.daily_listen_limit}）"],
                )

            if not is_background:
                self._last_run_mono = now_mono

            # 3. 多音源候选发现与去重
            eff_sources = (
                (source.lower(),)
                if source and source.lower() in ("ncm", "qq", "kg")
                else self.config.enabled_sources
            )
            discovered = await self._source_bridge.discover_candidates(
                keyword=keyword,
                sources=eff_sources,
                limit=max(12, self.config.max_candidates_per_run * 3),
            )
            if not discovered:
                self._last_status = "no_candidates"
                return ListenRunResult(
                    status="no_candidates",
                    keyword=keyword,
                    dry_run=eff_dry,
                    role_decision=role_decision,
                    notes=["未从配置的音源拉取到候选歌曲，请检查音源登录态或网络"],
                )

            fresh = await self._store.filter_fresh_candidates(
                discovered, dedup_window_days=self.config.dedup_window_days
            )
            if not fresh:
                # 兜底：当用户显式指令刷歌且全都在去重窗内，放开本轮候选防冷场
                if bypass_browse_gate:
                    fresh = discovered
                    notes.append("当前候选均在去重窗口内，因主人主动指令已临时放开去重")
                else:
                    self._last_status = "no_fresh_candidates"
                    return ListenRunResult(
                        status="no_fresh_candidates",
                        keyword=keyword,
                        dry_run=eff_dry,
                        candidates_discovered=len(discovered),
                        candidates_fresh=0,
                        role_decision=role_decision,
                        notes=["拉取到的候选歌曲近期均已听过/推过"],
                    )

            # 4. 后台无状态 LLM 选歌评分（隔离主会话与 ACP 缓存）
            picked, score, taste_reason = await self._pick_and_score_song(fresh, keyword=keyword)

            if eff_dry:
                self._last_status = "dry_run_ok"
                return ListenRunResult(
                    status="dry_run_ok",
                    keyword=keyword,
                    dry_run=True,
                    candidates_discovered=len(discovered),
                    candidates_fresh=len(fresh),
                    selected_song=picked,
                    score=score,
                    taste_reason=taste_reason,
                    role_decision=role_decision,
                    notes=notes + ["演练模式：未外发消息、未写数据库与记忆"],
                )

            await self._store.mark_listened(picked, score=score, taste_reason=taste_reason)

            # 5. 判断分享 vs 静默听歌
            eff_carrier = (carrier_override or self.config.share_carrier_mode).strip().lower()
            share_quota_ok = (
                is_unlimited_cap(self.config.daily_share_limit)
                or usage["shares"] < self.config.daily_share_limit
            )
            want_share = (
                eff_carrier != "off"
                and (bypass_browse_gate or role_decision.allow_share)
                and (bypass_browse_gate or share_quota_ok)
                and (score >= self.config.share_min_score or bypass_browse_gate)
            )

            if want_share:
                carrier_will_follow = eff_carrier not in ("off", "message_only")
                if reply_in_foreground:
                    # 前台聊天中由 LLM 工具触发：主对话本尊马上就会自然回复，绝不抢发多余推荐语气泡！
                    text_res = ProactiveTextResult(
                        accepted=True,
                        channel="foreground_reply",
                        reason="deferred_to_foreground_llm",
                        confirmed_umos=list(target_umos_override or []),
                    )
                else:
                    text_res = await self._companion_bridge.submit_proactive_text(
                        picked,
                        taste_reason=taste_reason,
                        quality_label=self.config.preferred_quality
                        if self.config.preferred_quality != "auto"
                        else "",
                        carrier_will_follow=carrier_will_follow,
                        target_umos_override=target_umos_override,
                    )

                carrier_results: list[CarrierDeliveryResult] = []
                # 零孤儿顺序：只有文案确认送达的 UMO 才附发无加密母带文件/卡片/语音！
                if text_res.accepted and carrier_will_follow:
                    for umo in text_res.confirmed_umos:
                        c_res = await self._deliverer.deliver_carrier(
                            umo,
                            picked,
                            carrier_mode=eff_carrier,
                            send_link_fallback_if_needed=True,
                        )
                        carrier_results.append(c_res)
                elif not text_res.accepted and not self.config.zero_orphan_ordering and target_umos_override:
                    # 若用户显式关闭零孤儿顺序，允许直接发载体兜底
                    for umo in target_umos_override:
                        c_res = await self._deliverer.deliver_carrier(
                            umo,
                            picked,
                            carrier_mode=eff_carrier,
                            send_link_fallback_if_needed=True,
                        )
                        carrier_results.append(c_res)

                any_delivered = text_res.accepted or any(c.ok for c in carrier_results)
                if any_delivered:
                    await self._store.mark_shared(picked.song_key)
                    mem_res = await self._companion_bridge.record_music_activity_and_memory(
                        picked,
                        silent=False,
                        score=score,
                        taste_reason=taste_reason,
                        user_id=user_id,
                        foreground=reply_in_foreground,
                    )
                    self._last_status = "shared"
                    return ListenRunResult(
                        status="shared",
                        keyword=keyword,
                        dry_run=False,
                        candidates_discovered=len(discovered),
                        candidates_fresh=len(fresh),
                        selected_song=picked,
                        score=score,
                        taste_reason=taste_reason,
                        role_decision=role_decision,
                        text_result=text_res,
                        carrier_results=carrier_results,
                        memory_result=mem_res,
                        notes=notes,
                    )

                notes.append(f"主动分享未送达（{text_res.reason}），未扣分享配额")
                self._last_status = "share_not_delivered"
                return ListenRunResult(
                    status="share_not_delivered",
                    keyword=keyword,
                    dry_run=False,
                    candidates_discovered=len(discovered),
                    candidates_fresh=len(fresh),
                    selected_song=picked,
                    score=score,
                    taste_reason=taste_reason,
                    role_decision=role_decision,
                    text_result=text_res,
                    carrier_results=carrier_results,
                    notes=notes,
                )

            # 6. 静默听歌：达到记录分且开启 allow_silent_listen 时静默记入 W2/W3/MC
            mem_res: MemoryWriteResult | None = None
            if self.config.allow_silent_listen and score >= self.config.promote_min_score:
                mem_res = await self._companion_bridge.record_music_activity_and_memory(
                    picked,
                    silent=True,
                    score=score,
                    taste_reason=taste_reason,
                    user_id=user_id,
                    foreground=reply_in_foreground,
                )
                self._last_status = "listened_silent"
            else:
                self._last_status = "listened_skipped"

            return ListenRunResult(
                status=self._last_status,
                keyword=keyword,
                dry_run=False,
                candidates_discovered=len(discovered),
                candidates_fresh=len(fresh),
                selected_song=picked,
                score=score,
                taste_reason=taste_reason,
                role_decision=role_decision,
                memory_result=mem_res,
                notes=notes,
            )

    def status_snapshot(self) -> dict[str, Any]:
        return {
            "enable": self.config.enable,
            "auto_listen_enabled": self.config.auto_listen_enabled,
            "loop_running": self.is_running,
            "last_status": self._last_status,
            "backend": self._source_bridge.active_backend_name(),
            "pc_connected": self._companion_bridge.discover_pc_api() is not None,
            "mc_connected": self._companion_bridge.discover_mc_bridge() is not None,
            "preferred_quality": self.config.preferred_quality,
            "share_carrier_mode": self.config.share_carrier_mode,
            "download_threads": self.config.download_threads,
            "max_file_mb": self.config.max_file_mb,
            "oversize_strategy": self.config.oversize_strategy,
            "acp_stateless_bg": self.config.acp_stateless_bg,
            "next_listen_at": self._next_listen_at,
        }
