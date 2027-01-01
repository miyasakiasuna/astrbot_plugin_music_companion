"""音源桥接层：优先零侵入复用 music_hub 三音源与加密解析，缺失时支持网易云直连兜底。

设计原则：
- 不硬 import astrbot_plugin_music_hub，运行期通过 AstrBot Context 动态发现；
- 复用 music_hub 已登录态、音质阶梯（jymaster / hires / lossless / 320 / 128）与解灰能力；
- 提供标准音质降档序列，供大文件超限自愈（oversize_strategy=downgrade_quality）逐档重拉。
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from . import TAG
from .config import MusicCompanionConfig
from .store import SongCandidate

logger = logging.getLogger(TAG)

# 各音源从高到低的音质降档序列（母带 → Hi-Res → 无损 → 320k → 128k）
QUALITY_DOWNGRADE_CHAINS: dict[str, tuple[str, ...]] = {
    "ncm": ("jymaster", "hires", "lossless", "320", "128"),
    "qq": ("master", "flac", "320", "128"),
    "kg": ("flac", "320", "128"),
}

# 统一配置档位到各音源参数名的映射
_QUALITY_MAP: dict[str, dict[str, str]] = {
    "ncm": {
        "auto": "auto",
        "jymaster": "jymaster",
        "hires": "hires",
        "lossless": "lossless",
        "320": "exhigh",
        "128": "standard",
    },
    "qq": {
        "auto": "auto",
        "jymaster": "master",
        "hires": "master",
        "lossless": "flac",
        "320": "320",
        "128": "128",
    },
    "kg": {
        "auto": "auto",
        "jymaster": "flac",
        "hires": "flac",
        "lossless": "flac",
        "320": "320",
        "128": "128",
    },
}

SOURCE_REFERERS: dict[str, str] = {
    "ncm": "https://music.163.com/",
    "qq": "https://y.qq.com/",
    "kg": "https://www.kugou.com/",
}

_AUDIO_EXTENSIONS = frozenset(
    {"mp3", "flac", "m4a", "aac", "wav", "ogg", "ape", "wma", "opus"}
)


@dataclass(slots=True)
class ResolvedStream:
    """解析出的可下载无加密音频流信息。"""

    url: str
    source: str
    quality: str = ""
    quality_label: str = ""
    size_bytes: int = 0
    ext: str = ""
    trial: bool = False
    unblocked: bool = False
    referer: str = ""


def map_quality_for_source(source: str, preferred: str) -> str:
    """将统一配置音质档位映射为具体音源客户端识别的档位名。"""
    src = (source or "ncm").lower()
    pref = (preferred or "auto").lower()
    table = _QUALITY_MAP.get(src, _QUALITY_MAP["ncm"])
    return table.get(pref, "auto")


def next_lower_qualities(source: str, current_quality: str) -> list[str]:
    """返回比当前音质更低的候选降档列表（从高到低）。"""
    src = (source or "ncm").lower()
    chain = QUALITY_DOWNGRADE_CHAINS.get(src, QUALITY_DOWNGRADE_CHAINS["ncm"])
    cur = (current_quality or "").strip().lower()
    # 兼容网易云 exhigh/standard 别名
    alias = {"exhigh": "320", "standard": "128", "higher": "320"}
    cur = alias.get(cur, cur)
    if cur in chain:
        idx = chain.index(cur)
        return list(chain[idx + 1 :])
    # 当前档位未知（如 auto/unblocked）时，从无损以下开始降档
    return [q for q in chain if q in ("lossless", "flac", "320", "128")]


def _parse_duration_ms(raw: dict[str, Any]) -> int:
    """安全解析歌曲时长（毫秒），兼容 music_hub 的 dtMs 与 MM:SS 字符串 duration。"""
    for key in ("dtMs", "dt", "duration_ms", "timelength", "time_length", "duration"):
        val = raw.get(key)
        if val is None or isinstance(val, bool):
            continue
        if isinstance(val, (int, float)):
            return max(0, int(val))
        text = str(val).strip()
        if not text:
            continue
        if text.isdigit():
            return max(0, int(text))
        if ":" in text:
            parts = text.split(":")
            if 2 <= len(parts) <= 3 and all(p.strip().isdigit() for p in parts):
                nums = [int(p.strip()) for p in parts]
                secs = (
                    nums[0] * 3600 + nums[1] * 60 + nums[2]
                    if len(nums) == 3
                    else nums[0] * 60 + nums[1]
                )
                return max(0, secs * 1000)
        try:
            return max(0, int(float(text)))
        except (TypeError, ValueError):
            continue
    interval = raw.get("interval")
    if isinstance(interval, (int, float)) and not isinstance(interval, bool):
        return max(0, int(interval * 1000))
    return 0


def _safe_int(val: Any, default: int = 0) -> int:
    """将可能为字符串/空值/浮点数的整数指标安全转为 int。"""
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        return int(val)
    try:
        return int(float(str(val).strip()))
    except (TypeError, ValueError):
        return default


def _normalize_song_dict(
    raw: dict[str, Any], *, source: str, channel: str
) -> SongCandidate | None:
    """将 music_hub、网易云或 KuGouMusicApi 原始歌曲字典归一化为 SongCandidate。"""
    if not isinstance(raw, dict):
        return None
    base_node = raw.get("base") if isinstance(raw.get("base"), dict) else {}
    ainfo = raw.get("audio_info") if isinstance(raw.get("audio_info"), dict) else {}
    sid = str(
        raw.get("sid")
        or raw.get("id")
        or raw.get("mid")
        or raw.get("hash")
        or raw.get("FileHash")
        or ainfo.get("hash")
        or raw.get("hash_128")
        or ""
    ).strip()
    name = str(
        raw.get("name")
        or base_node.get("songname")
        or base_node.get("audio_name")
        or raw.get("OriSongName")
        or raw.get("songname")
        or raw.get("SongName")
        or raw.get("audio_name")
        or ""
    ).strip()
    fn = str(raw.get("FileName") or raw.get("filename") or "").strip()
    if not name and " - " in fn:
        # FileName 形如 "歌手 - 歌名.mp3"，歌名需剥掉音频扩展名；只认白名单后缀，
        # 避免把 "Mr. Blue Sky" 这类含点号的歌名截断。
        title = fn.partition(" - ")[2].strip()
        stem, ext = os.path.splitext(title)
        if ext.lstrip(".").lower() in _AUDIO_EXTENSIONS:
            title = stem
        name = title.strip()
    if not sid or not name:
        return None
    artist = str(
        raw.get("artist")
        or raw.get("singername")
        or raw.get("SingerName")
        or raw.get("author_name")
        or base_node.get("author_name")
        or ""
    ).strip()
    if not artist:
        ar = (
            raw.get("ar")
            or raw.get("artists")
            or raw.get("singer")
            or raw.get("singers")
            or base_node.get("singers")
            or []
        )
        if isinstance(ar, list):
            artist = " / ".join(
                str(x.get("name") if isinstance(x, dict) else x).strip()
                for x in ar
                if (x.get("name") if isinstance(x, dict) else x)
            )
    if not artist and " - " in fn:
        artist = fn.partition(" - ")[0].strip()
    if not artist and " - " in name:
        left, _, right = name.partition(" - ")
        if left.strip() and right.strip():
            artist, name = left.strip(), right.strip()
    album = str(raw.get("album") or raw.get("album_name") or raw.get("AlbumName") or "").strip()
    if not album and isinstance(raw.get("al"), dict):
        album = str(raw["al"].get("name") or "").strip()
    elif not album and isinstance(raw.get("album"), dict):
        album = str(raw["album"].get("name") or "").strip()
    elif not album and isinstance(raw.get("album_info"), dict):
        album = str(raw["album_info"].get("album_name") or raw["album_info"].get("name") or "").strip()
    sid2 = str(raw.get("sid2") or raw.get("songid") or "").strip()
    dur = _parse_duration_ms(raw)
    if dur == 0 and isinstance(ainfo.get("timelength"), (int, float)):
        dur = max(0, int(ainfo["timelength"]))
    return SongCandidate(
        source=source,
        sid=sid,
        name=name,
        artist=artist or "未知歌手",
        album=album,
        sid2=sid2,
        duration_ms=dur,
        discovery_channel=channel,
        raw=dict(raw),
    )


def _kg_hash_for_quality(song: SongCandidate, quality: str) -> str:
    """按酷狗音质档位挑选对应的音频 hash（兼容 KuGouMusicApi 原始字段与 music_hub 字段）。"""
    raw = song.raw if isinstance(song.raw, dict) else {}
    ainfo = raw.get("audio_info") if isinstance(raw.get("audio_info"), dict) else {}
    q = (quality or "auto").lower()
    if q in ("flac", "lossless", "jymaster", "hires"):
        candidates = (
            raw.get("SQFileHash"),
            raw.get("hash_flac"),
            ainfo.get("hash_flac"),
            raw.get("HQFileHash"),
            raw.get("hash_320"),
            ainfo.get("hash_320"),
            raw.get("FileHash"),
            raw.get("hash_128"),
            raw.get("hash"),
            song.sid,
        )
    elif q == "320":
        candidates = (
            raw.get("HQFileHash"),
            raw.get("hash_320"),
            ainfo.get("hash_320"),
            raw.get("FileHash"),
            raw.get("hash_128"),
            raw.get("hash"),
            song.sid,
        )
    else:
        candidates = (
            raw.get("FileHash"),
            raw.get("hash_128"),
            ainfo.get("hash"),
            raw.get("hash"),
            song.sid,
        )
    for item in candidates:
        val = str(item or "").strip()
        if val:
            return val
    return song.sid


class MusicSourceBridge:
    """三音源发现与流解析桥接器（优先 music_hub，兜底直连网易云 API）。"""

    def __init__(
        self,
        context: Any,
        config: MusicCompanionConfig,
        *,
        music_hub_service: Any = None,
        rng: random.Random | None = None,
    ) -> None:
        self._context = context
        self.config = config
        self._injected_hub_service = music_hub_service
        self._rng = rng or random.Random()
        self._kg_direct_dfid: str = ""
        self._kg_dfid_lock = asyncio.Lock()

    def discover_music_hub_service(self) -> Any | None:
        """零硬依赖反射查找运行中的 music_hub service 实例。"""
        if self._injected_hub_service is not None:
            return self._injected_hub_service
        if self.config.music_backend in ("ncm_direct", "kg_direct", "direct_multi"):
            return None
        ctx = self._context
        if ctx is None:
            return None

        getter = getattr(ctx, "get_registered_star", None)
        if callable(getter):
            for name in ("astrbot_plugin_music_hub", "music_hub"):
                try:
                    meta = getter(name)
                except Exception:
                    continue
                star = getattr(meta, "star_cls", None) if meta is not None else None
                svc = getattr(star, "service", None)
                if svc is not None and callable(getattr(svc, "client_of", None)):
                    return svc

        list_stars = getattr(ctx, "get_all_stars", None)
        if callable(list_stars):
            try:
                for meta in list_stars() or ():
                    star = getattr(meta, "star_cls", None)
                    svc = getattr(star, "service", None)
                    if svc is not None and callable(getattr(svc, "client_of", None)):
                        if hasattr(svc, "resolve_play") and hasattr(svc, "search_songs"):
                            return svc
            except Exception:
                pass
        return None

    def active_backend_name(self) -> str:
        if self.discover_music_hub_service() is not None:
            return "music_hub"
        if self.config.music_backend == "kg_direct":
            return "kg_direct"
        if self.config.music_backend == "ncm_direct":
            return "ncm_direct"
        has_ncm = bool(self.config.ncm_direct_api_base)
        has_kg = bool(self.config.kg_direct_api_base)
        if has_ncm and has_kg:
            return "direct_multi"
        if has_kg:
            return "kg_direct"
        return "ncm_direct"

    async def discover_candidates(
        self,
        *,
        keyword: str = "",
        sources: Sequence[str] | None = None,
        channels: Sequence[str] | None = None,
        limit: int = 24,
    ) -> list[SongCandidate]:
        """从配置的多音源与多发现通道拉取归一化候选歌曲列表。"""
        eff_sources = tuple(sources or self.config.enabled_sources) or ("ncm",)
        eff_channels = tuple(channels or self.config.discovery_channels) or ("daily_recommend",)
        hub = self.discover_music_hub_service()

        results: list[SongCandidate] = []
        if hub is not None:
            results = await self._discover_via_music_hub(
                hub, keyword=keyword, sources=eff_sources, channels=eff_channels, limit=limit
            )
        else:
            use_ncm = (
                self.config.music_backend in ("auto_music_hub", "ncm_direct", "direct_multi")
                and "ncm" in eff_sources
                and bool(self.config.ncm_direct_api_base)
            )
            use_kg = (
                self.config.music_backend in ("auto_music_hub", "kg_direct", "direct_multi")
                and "kg" in eff_sources
                and bool(self.config.kg_direct_api_base)
            )
            if use_ncm:
                results.extend(
                    await self._discover_via_ncm_direct(
                        keyword=keyword, channels=eff_channels, limit=limit
                    )
                )
            if use_kg:
                results.extend(
                    await self._discover_via_kg_direct(
                        keyword=keyword, channels=eff_channels, limit=limit
                    )
                )

        # 按 song_key 去重保序
        deduped: list[SongCandidate] = []
        seen: set[str] = set()
        for item in results:
            if item.song_key not in seen:
                seen.add(item.song_key)
                deduped.append(item)
        return deduped[: max(1, limit)]

    async def _discover_via_music_hub(
        self,
        hub: Any,
        *,
        keyword: str,
        sources: Sequence[str],
        channels: Sequence[str],
        limit: int,
    ) -> list[SongCandidate]:
        out: list[SongCandidate] = []
        cfg = getattr(hub, "config", None)

        def _src_ok(src: str) -> bool:
            if src not in sources:
                return False
            checker = getattr(cfg, "src_enabled", None)
            if callable(checker):
                try:
                    return bool(checker(src))
                except Exception:
                    return True
            return True

        def _src_has_cookie(src: str) -> bool:
            cookie_fn = getattr(cfg, "src_cookie", None)
            if callable(cookie_fn):
                try:
                    return bool(str(cookie_fn(src) or "").strip())
                except Exception:
                    return True
            return True

        def _log_channel_err(label: str, exc: Exception) -> None:
            msg = str(exc)
            if any(tok in msg for tok in ("需登录", "需要登录", "未登录", "扫码", "login")):
                logger.debug("%s %s未登录，已跳过：%s", TAG, label, exc)
            else:
                logger.warning("%s %s失败（已跳过）：%s", TAG, label, exc)

        # 显式关键词搜索（如主人说“去刷点周杰伦/摇滚/日语歌”）
        if keyword.strip():
            for src in sources:
                if not _src_ok(src):
                    continue
                if src == "kg" and not _src_has_cookie("kg"):
                    continue
                try:
                    songs, real_src = await hub.search_songs(keyword.strip(), src, limit=min(12, limit))
                    for raw in songs or ():
                        cand = _normalize_song_dict(
                            raw, source=str(real_src or src), channel="keyword_search"
                        )
                        if cand:
                            out.append(cand)
                except Exception as exc:
                    _log_channel_err(f"music_hub 搜索 {src} ", exc)
            return out

        # 常规多通道自主发现（支持网易云 / QQ 音乐 / 酷狗，未登录源自动静默跳过）
        if "daily_recommend" in channels:
            for src in ("ncm", "qq", "kg"):
                if not _src_ok(src) or not _src_has_cookie(src):
                    continue
                try:
                    cli = hub.client_of(src)
                    fn = getattr(cli, "daily_recommend", None)
                    if callable(fn):
                        rows = await fn()
                        for raw in rows or ():
                            cand = _normalize_song_dict(raw, source=src, channel="daily_recommend")
                            if cand:
                                out.append(cand)
                except Exception as exc:
                    _log_channel_err(f"拉取 {src} 日推", exc)

        if "personal_fm" in channels:
            for src in ("ncm", "kg"):
                if not _src_ok(src) or not _src_has_cookie(src):
                    continue
                try:
                    cli = hub.client_of(src)
                    fm_fn = getattr(cli, "personal_fm", None)
                    if callable(fm_fn):
                        rows = await fm_fn()
                        for raw in rows or ():
                            cand = _normalize_song_dict(raw, source=src, channel="personal_fm")
                            if cand:
                                out.append(cand)
                except Exception as exc:
                    _log_channel_err(f"拉取 {src} 私人 FM", exc)

        if "recommend_playlist" in channels and _src_ok("ncm"):
            try:
                ncm = hub.client_of("ncm")
                rec_fn = getattr(ncm, "recommend_playlists", None)
                pl_fn = (
                    getattr(ncm, "playlist_songs", None)
                    or getattr(ncm, "playlist_tracks", None)
                    or getattr(ncm, "playlist_detail", None)
                )
                if callable(rec_fn) and callable(pl_fn):
                    pls = await rec_fn()
                    if pls:
                        picked_pl = self._rng.choice(list(pls)[:6])
                        pl_id = str(picked_pl.get("id") or "").strip()
                        if pl_id:
                            detail = await pl_fn(pl_id)
                            tracks = (
                                detail.get("songs") or detail.get("tracks") or []
                                if isinstance(detail, dict)
                                else detail
                            )
                            for raw in list(tracks or ())[:12]:
                                cand = _normalize_song_dict(
                                    raw, source="ncm", channel="recommend_playlist"
                                )
                                if cand:
                                    out.append(cand)
            except Exception as exc:
                _log_channel_err("拉取网易云推荐歌单", exc)

        if "recommend_playlist" in channels and _src_ok("qq"):
            try:
                qq = hub.client_of("qq")
                rec_fn = getattr(qq, "recommend_playlists", None)
                pl_fn = getattr(qq, "songlist_songs", None)
                if callable(rec_fn) and callable(pl_fn):
                    pls = await rec_fn()
                    if pls:
                        picked_pl = self._rng.choice(list(pls)[:6])
                        pl_id = str(picked_pl.get("id") or "").strip()
                        if pl_id:
                            detail = await pl_fn(pl_id, 12)
                            tracks = (
                                detail[1]
                                if isinstance(detail, tuple) and len(detail) >= 2
                                else detail
                            )
                            for raw in list(tracks or ())[:12]:
                                cand = _normalize_song_dict(
                                    raw, source="qq", channel="recommend_playlist"
                                )
                                if cand:
                                    out.append(cand)
            except Exception as exc:
                _log_channel_err("拉取 QQ 推荐歌单", exc)

        if "followed_artists" in channels and _src_ok("kg") and _src_has_cookie("kg"):
            try:
                kg = hub.client_of("kg")
                fn = getattr(kg, "followed_new_songs", None)
                if callable(fn):
                    rows = await fn(20)
                    for raw in rows or ():
                        cand = _normalize_song_dict(raw, source="kg", channel="followed_artists")
                        if cand:
                            out.append(cand)
            except Exception as exc:
                _log_channel_err("拉取酷狗关注歌手新歌", exc)

        if "interest_search" in channels and self.config.interests:
            kw = self._rng.choice(list(self.config.interests))
            avail_srcs = [
                s for s in sources if _src_ok(s) and (s != "kg" or _src_has_cookie("kg"))
            ]
            if avail_srcs:
                src = self._rng.choice(avail_srcs)
                try:
                    songs, real_src = await hub.search_songs(kw, src, limit=8)
                    for raw in songs or ():
                        cand = _normalize_song_dict(
                            raw, source=str(real_src or src), channel=f"interest:{kw}"
                        )
                        if cand:
                            out.append(cand)
                except Exception as exc:
                    _log_channel_err("兴趣探索搜索", exc)

        return out

    async def _discover_via_ncm_direct(
        self,
        *,
        keyword: str,
        channels: Sequence[str],
        limit: int,
    ) -> list[SongCandidate]:
        """无 music_hub 时的网易云 API 轻量直连兜底。"""
        base = self.config.ncm_direct_api_base
        if not base:
            return []
        headers = {"User-Agent": "Mozilla/5.0", "Referer": SOURCE_REFERERS["ncm"]}
        if self.config.ncm_direct_cookie:
            headers["Cookie"] = self.config.ncm_direct_cookie

        out: list[SongCandidate] = []
        async with httpx.AsyncClient(timeout=15.0, headers=headers) as client:
            if keyword.strip():
                try:
                    resp = await client.get(
                        f"{base}/cloudsearch",
                        params={"keywords": keyword.strip(), "limit": min(12, limit), "type": 1},
                    )
                    data = resp.json()
                    for raw in ((data.get("result") or {}).get("songs") or []):
                        cand = _normalize_song_dict(raw, source="ncm", channel="keyword_search")
                        if cand:
                            out.append(cand)
                except Exception as exc:
                    logger.debug("%s 网易云直连搜索失败：%s", TAG, exc)
                return out

            if "daily_recommend" in channels:
                try:
                    resp = await client.get(f"{base}/recommend/songs")
                    data = resp.json()
                    for raw in ((data.get("data") or {}).get("dailySongs") or []):
                        cand = _normalize_song_dict(raw, source="ncm", channel="daily_recommend")
                        if cand:
                            out.append(cand)
                except Exception as exc:
                    logger.debug("%s 网易云直连日推失败：%s", TAG, exc)

            if not out and "interest_search" in channels and self.config.interests:
                kw = self._rng.choice(list(self.config.interests))
                try:
                    resp = await client.get(
                        f"{base}/cloudsearch",
                        params={"keywords": kw, "limit": 8, "type": 1},
                    )
                    data = resp.json()
                    for raw in ((data.get("result") or {}).get("songs") or []):
                        cand = _normalize_song_dict(raw, source="ncm", channel=f"interest:{kw}")
                        if cand:
                            out.append(cand)
                except Exception as exc:
                    logger.debug("%s 网易云直连兴趣搜索失败：%s", TAG, exc)
        return out

    async def _ensure_kg_direct_dfid(self, client: httpx.AsyncClient, base: str) -> str:
        """为直连 KuGouMusicApi 注册并缓存设备 dfid（避免每次请求重复注册触发限频）。"""
        if self._kg_direct_dfid:
            return self._kg_direct_dfid
        if "dfid=" in (self.config.kg_direct_cookie or ""):
            return ""
        async with self._kg_dfid_lock:
            if self._kg_direct_dfid:
                return self._kg_direct_dfid
            try:
                resp = await client.get(f"{base}/register/dev")
                body = resp.json() if resp.status_code < 500 else {}
                data = body.get("data") if isinstance(body, dict) else {}
                dfid = str((data or {}).get("dfid") or "").strip() if isinstance(data, dict) else ""
                if dfid:
                    self._kg_direct_dfid = dfid
            except Exception as exc:
                logger.debug("%s KuGouMusicApi 直连设备注册跳过：%s", TAG, exc)
            return self._kg_direct_dfid

    def _build_kg_direct_headers(self, dfid: str = "") -> dict[str, str]:
        headers = {"User-Agent": "Mozilla/5.0", "Referer": SOURCE_REFERERS["kg"]}
        cookie_parts: list[str] = []
        if dfid and "dfid=" not in (self.config.kg_direct_cookie or ""):
            cookie_parts.append(f"dfid={dfid}")
        if self.config.kg_direct_cookie:
            cookie_parts.append(self.config.kg_direct_cookie.strip().strip(";"))
        if cookie_parts:
            headers["Cookie"] = "; ".join(cookie_parts)
        return headers

    async def _discover_via_kg_direct(
        self,
        *,
        keyword: str,
        channels: Sequence[str],
        limit: int,
    ) -> list[SongCandidate]:
        """无 music_hub 时的酷狗 KuGouMusicApi（MakcRe/KuGouMusicApi）可选直连适配器。"""
        base = self.config.kg_direct_api_base
        if not base:
            return []
        has_cookie = bool(self.config.kg_direct_cookie.strip())
        out: list[SongCandidate] = []

        async with httpx.AsyncClient(timeout=15.0) as client:
            dfid = await self._ensure_kg_direct_dfid(client, base)
            headers = self._build_kg_direct_headers(dfid)

            if keyword.strip():
                if not has_cookie:
                    logger.debug("%s KuGouMusicApi 直连搜歌需要登录 Cookie，已跳过", TAG)
                    return out
                try:
                    resp = await client.get(
                        f"{base}/search",
                        params={
                            "keywords": keyword.strip(),
                            "type": "song",
                            "pagesize": min(12, limit),
                            "page": 1,
                        },
                        headers=headers,
                    )
                    body = resp.json()
                    rows = ((body.get("data") or {}).get("lists") or []) if isinstance(body, dict) else []
                    for raw in rows:
                        cand = _normalize_song_dict(raw, source="kg", channel="keyword_search")
                        if cand:
                            out.append(cand)
                except Exception as exc:
                    logger.warning("%s KuGouMusicApi 直连搜索失败：%s", TAG, exc)
                return out

            if has_cookie and "daily_recommend" in channels:
                try:
                    resp = await client.get(
                        f"{base}/everyday/recommend",
                        params={"timestamp": int(time.time() * 1000)},
                        headers=headers,
                    )
                    body = resp.json()
                    data = body.get("data") if isinstance(body, dict) else {}
                    rows = (data.get("song_list") or data.get("songs") or []) if isinstance(data, dict) else []
                    for raw in rows:
                        cand = _normalize_song_dict(raw, source="kg", channel="daily_recommend")
                        if cand:
                            out.append(cand)
                except Exception as exc:
                    logger.warning("%s KuGouMusicApi 直连日推失败：%s", TAG, exc)

            if has_cookie and "personal_fm" in channels:
                try:
                    resp = await client.get(
                        f"{base}/personal/fm",
                        params={"timestamp": int(time.time() * 1000)},
                        headers=headers,
                    )
                    body = resp.json()
                    data = body.get("data") if isinstance(body, dict) else {}
                    rows = (data.get("song_list") or []) if isinstance(data, dict) else []
                    for raw in rows:
                        cand = _normalize_song_dict(raw, source="kg", channel="personal_fm")
                        if cand:
                            out.append(cand)
                except Exception as exc:
                    logger.warning("%s KuGouMusicApi 直连私人 FM 失败：%s", TAG, exc)

            if not out and ("toplist" in channels or "daily_recommend" in channels):
                # 公开新歌榜兜底（无需登录 Cookie 亦可发现曲目）
                try:
                    resp = await client.get(
                        f"{base}/top/song",
                        params={"type": 21608},
                        headers=headers,
                    )
                    body = resp.json()
                    data = body.get("data") if isinstance(body, dict) else None
                    rows = (
                        data
                        if isinstance(data, list)
                        else ((data or {}).get("list") or [] if isinstance(data, dict) else [])
                    )
                    for raw in rows[: min(15, limit)]:
                        cand = _normalize_song_dict(raw, source="kg", channel="toplist")
                        if cand:
                            out.append(cand)
                except Exception as exc:
                    logger.warning("%s KuGouMusicApi 直连公开新歌榜失败：%s", TAG, exc)

            if not out and has_cookie and "interest_search" in channels and self.config.interests:
                kw = self._rng.choice(list(self.config.interests))
                try:
                    resp = await client.get(
                        f"{base}/search",
                        params={"keywords": kw, "type": "song", "pagesize": 8, "page": 1},
                        headers=headers,
                    )
                    body = resp.json()
                    rows = ((body.get("data") or {}).get("lists") or []) if isinstance(body, dict) else []
                    for raw in rows:
                        cand = _normalize_song_dict(raw, source="kg", channel=f"interest:{kw}")
                        if cand:
                            out.append(cand)
                except Exception as exc:
                    logger.warning("%s KuGouMusicApi 直连兴趣搜索失败：%s", TAG, exc)
        return out

    def mark_https_failure(self, song: SongCandidate, url: str) -> None:
        """通知 music_hub 记录 QQ 音乐 HTTPS 失败标记，便于后续取流自动回退 HTTP。"""
        hub = self.discover_music_hub_service()
        fn = getattr(hub, "mark_https_failure", None) if hub is not None else None
        if callable(fn):
            try:
                fn({"source": song.source, "sid": song.sid}, url)
            except Exception:
                pass

    async def resolve_stream(
        self,
        song: SongCandidate,
        *,
        preferred_quality: str | None = None,
    ) -> ResolvedStream | None:
        """解析无加密可下载直链，优先复用 music_hub 加密解析与音质阶梯。"""
        eff_pref = preferred_quality or self.config.preferred_quality
        hub = self.discover_music_hub_service()
        if hub is not None:
            return await self._resolve_via_music_hub(hub, song, preferred_quality=eff_pref)
        if song.source == "ncm":
            return await self._resolve_via_ncm_direct(song, preferred_quality=eff_pref)
        if song.source == "kg":
            return await self._resolve_via_kg_direct(song, preferred_quality=eff_pref)
        return None

    async def _resolve_via_music_hub(
        self,
        hub: Any,
        song: SongCandidate,
        *,
        preferred_quality: str,
    ) -> ResolvedStream | None:
        song_dict = dict(song.raw)
        song_dict.setdefault("source", song.source)
        song_dict.setdefault("sid", song.sid)
        song_dict.setdefault("name", song.name)
        song_dict.setdefault("artist", song.artist)
        if song.sid2:
            song_dict.setdefault("sid2", song.sid2)

        mapped_q = map_quality_for_source(song.source, preferred_quality)
        play: dict[str, Any] | None = None
        try:
            client = hub.client_of(song.source)
            song_url_best = getattr(client, "song_url_best", None)
            if callable(song_url_best):
                play = await song_url_best(song_dict, preferred=mapped_q)
            elif callable(getattr(hub, "resolve_play", None)):
                play = await hub.resolve_play(song_dict)
        except Exception as exc:
            logger.warning("%s 通过 music_hub 解析 %s (%s) 失败：%s", TAG, song.song_key, mapped_q, exc)
            return None

        if not isinstance(play, dict) or not play.get("url"):
            return None
        raw_payload = play.get("raw") if isinstance(play.get("raw"), dict) else {}
        size_val = play.get("size") or raw_payload.get("size") or 0
        return ResolvedStream(
            url=str(play["url"]).strip(),
            source=song.source,
            quality=str(play.get("quality") or mapped_q),
            quality_label=str(play.get("qualityLabel") or play.get("label") or play.get("quality") or ""),
            size_bytes=max(0, _safe_int(size_val, 0)),
            ext=str(play.get("ext") or play.get("type") or "").lstrip(".").lower(),
            trial=bool(play.get("trial")),
            unblocked=bool(play.get("unblocked")),
            referer=SOURCE_REFERERS.get(song.source, ""),
        )

    async def _resolve_via_ncm_direct(
        self, song: SongCandidate, *, preferred_quality: str
    ) -> ResolvedStream | None:
        base = self.config.ncm_direct_api_base
        if not base:
            return None
        level = map_quality_for_source("ncm", preferred_quality)
        if level == "auto":
            level = "lossless"
        headers = {"User-Agent": "Mozilla/5.0", "Referer": SOURCE_REFERERS["ncm"]}
        if self.config.ncm_direct_cookie:
            headers["Cookie"] = self.config.ncm_direct_cookie
        try:
            async with httpx.AsyncClient(timeout=15.0, headers=headers) as client:
                resp = await client.get(
                    f"{base}/song/url/v1",
                    params={"id": song.sid, "level": level},
                )
                rows = (resp.json() or {}).get("data") or []
                if not rows or not rows[0].get("url"):
                    return None
                item = rows[0]
                return ResolvedStream(
                    url=str(item["url"]).strip(),
                    source="ncm",
                    quality=str(item.get("level") or level),
                    quality_label=str(item.get("level") or level),
                    size_bytes=int(item.get("size") or 0),
                    ext=str(item.get("type") or "").lstrip(".").lower(),
                    referer=SOURCE_REFERERS["ncm"],
                )
        except Exception as exc:
            logger.warning("%s 网易云直连解析流失败：%s", TAG, exc)
            return None

    async def _resolve_via_kg_direct(
        self, song: SongCandidate, *, preferred_quality: str
    ) -> ResolvedStream | None:
        """通过自建 KuGouMusicApi 直连解析酷狗播放直链。"""
        base = self.config.kg_direct_api_base
        if not base:
            return None
        mapped_q = map_quality_for_source("kg", preferred_quality)
        qualities = (
            ("flac", "320", "128")
            if mapped_q == "auto"
            else (mapped_q, *next_lower_qualities("kg", mapped_q))
        )
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                dfid = await self._ensure_kg_direct_dfid(client, base)
                headers = self._build_kg_direct_headers(dfid)
                for q in qualities:
                    h = _kg_hash_for_quality(song, q)
                    if not h:
                        continue
                    resp = await client.get(
                        f"{base}/song/url",
                        params={
                            "hash": h,
                            "quality": q,
                            "free_part": 0,
                            "timestamp": int(time.time() * 1000),
                        },
                        headers=headers,
                    )
                    body = resp.json() if resp.status_code < 500 else {}
                    if not isinstance(body, dict):
                        continue
                    url = ""
                    for key in ("url", "backupUrl"):
                        val = body.get(key)
                        if isinstance(val, list):
                            url = next((str(u).strip() for u in val if u), "")
                        elif val:
                            url = str(val).strip()
                        if url:
                            break
                    status = body.get("status")
                    if url and status in (None, 1, "1"):
                        ext = str(body.get("extName") or "").lstrip(".").lower() or (
                            "flac" if q == "flac" else "mp3"
                        )
                        size_b = max(0, _safe_int(body.get("fileSize") or body.get("size"), 0))
                        trial = ("p_0_" in url.lower()) and ("full" not in url.lower())
                        return ResolvedStream(
                            url=url,
                            source="kg",
                            quality=q,
                            quality_label={"flac": "无损 FLAC", "320": "高品 320K", "128": "标准 128K"}.get(q, q),
                            size_bytes=size_b,
                            ext=ext,
                            trial=trial,
                            referer=SOURCE_REFERERS["kg"],
                        )
        except Exception as exc:
            logger.warning("%s KuGouMusicApi 直连解析流失败：%s", TAG, exc)
        return None
