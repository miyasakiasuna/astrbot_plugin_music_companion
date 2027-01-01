"""回归：后台循环的调度推进。

- 暂时性拦截（min_gap 节流 / 并发锁占用）携带重试提示，后台短延迟补跑本轮，
  而不是把整轮丢弃并推迟整个 interval；
- 循环内 run_once 抛异常时推进调度时刻，避免回到顶部后立即重试形成 120s 重试风暴。
"""

import asyncio
import time

import pytest

from astrbot_plugin_music_companion.core.config import MusicCompanionConfig
from astrbot_plugin_music_companion.core.proactive import (
    ListenRunResult,
    MusicProactiveOrchestrator,
)
from astrbot_plugin_music_companion.core.role_gate import MusicRoleDecision
from astrbot_plugin_music_companion.core.store import MusicCompanionStore


def _make_orch(
    *, interval_minutes: int = 180, min_gap_seconds: int = 30
) -> MusicProactiveOrchestrator:
    cfg = MusicCompanionConfig.from_mapping(
        {
            "proactive": {
                "auto_listen_enabled": True,
                "interval_minutes": interval_minutes,
                "jitter_minutes": 0,
                "min_gap_seconds": min_gap_seconds,
            }
        }
    )
    return MusicProactiveOrchestrator(
        context=None,  # type: ignore[arg-type]
        config=cfg,
        store=None,  # type: ignore[arg-type]
        source_bridge=None,  # type: ignore[arg-type]
        deliverer=None,  # type: ignore[arg-type]
        companion_bridge=None,  # type: ignore[arg-type]
        role_gate=None,  # type: ignore[arg-type]
    )


def test_next_delay_policy_by_result() -> None:
    orch = _make_orch(interval_minutes=180)

    # 普通一轮：按 interval
    assert orch._next_delay_s(ListenRunResult(status="no_candidates")) == 180 * 60
    # 门禁暂缓：按门禁建议的复检分钟数
    blocked = ListenRunResult(
        status="role_gate_blocked",
        role_decision=MusicRoleDecision(
            allow_listen=False,
            allow_share=False,
            reason="role_sleeping",
            suggested_recheck_minutes=60,
        ),
    )
    assert orch._next_delay_s(blocked) == 60 * 60
    # 暂时性拦截：按结果自带的重试秒数短延迟补跑
    throttled = ListenRunResult(status="min_gap_throttled", retry_after_s=12.0)
    assert orch._next_delay_s(throttled) == 12.0


@pytest.mark.asyncio
async def test_min_gap_throttled_carries_retry_hint() -> None:
    orch = _make_orch(min_gap_seconds=30)
    orch._last_run_mono = time.monotonic()  # 模拟主人刚手动刷过一次

    res = await orch.run_once(is_background=True, respect_min_gap=True)

    assert res.status == "min_gap_throttled"
    assert 1.0 <= res.retry_after_s <= 30.0
    assert orch._next_delay_s(res) == res.retry_after_s


@pytest.mark.asyncio
async def test_background_loop_advances_schedule_after_exception(tmp_path, monkeypatch) -> None:
    store = MusicCompanionStore(tmp_path / "s.db")
    await store.initialize()
    try:
        orch = _make_orch(interval_minutes=180)
        orch._store = store

        calls = {"n": 0}

        async def boom(**_kw):
            calls["n"] += 1
            raise RuntimeError("模拟持续性故障")

        monkeypatch.setattr(orch, "run_once", boom)

        real_sleep = asyncio.sleep

        async def fast_sleep(t, *a, **kw):
            await real_sleep(min(t, 0.01) if t and t >= 1 else t)

        monkeypatch.setattr(asyncio, "sleep", fast_sleep)

        task = asyncio.create_task(orch._background_loop())
        try:
            await real_sleep(0.2)  # 等启动恢复完成并进入等待分支
            orch._next_listen_at = time.time() - 1  # 令本轮立即到点
            for _ in range(200):
                await real_sleep(0.01)
                if calls["n"] >= 1 and orch._next_listen_at > time.time() + 600:
                    break
            delta = orch._next_listen_at - time.time()
            assert calls["n"] == 1, f"异常后循环仍在重试(已调用 {calls['n']} 次)"
            assert delta > 600, f"异常后未推进调度时刻(delta={delta:.0f}s)"
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    finally:
        await store.close()
