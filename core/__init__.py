"""音乐陪伴桥接与自主听歌插件核心包。"""

from __future__ import annotations

PLUGIN_NAME = "astrbot_plugin_music_companion"
PLUGIN_VERSION = "0.1.10"
TAG = "[music_companion]"

VALID_SOURCES = ("ncm", "qq", "kg")
SOURCE_LABELS = {
    "ncm": "网易云音乐",
    "qq": "QQ音乐",
    "kg": "酷狗音乐",
}
