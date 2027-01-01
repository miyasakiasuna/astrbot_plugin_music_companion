"""确保任意单测文件单独执行时均可导入插件包（不依赖收集顺序）。"""

from __future__ import annotations

import sys
from pathlib import Path

_PLUGIN_PARENT = str(Path(__file__).resolve().parents[2])
if _PLUGIN_PARENT not in sys.path:
    sys.path.insert(0, _PLUGIN_PARENT)
