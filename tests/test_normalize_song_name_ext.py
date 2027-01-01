"""回归：从 FileName 提取歌名时剥掉音频扩展名，且不误伤含点号的歌名。"""

from astrbot_plugin_music_companion.core.source_bridge import _normalize_song_dict


def _parse_file_name(file_name: str):
    return _normalize_song_dict(
        {"FileName": file_name, "FileHash": "H1"}, source="kg", channel="test"
    )


def test_file_name_audio_extension_is_stripped() -> None:
    cand = _parse_file_name("周杰伦 - 晴天.mp3")
    assert cand is not None
    assert cand.name == "晴天"
    assert cand.artist == "周杰伦"


def test_file_name_extension_match_is_case_insensitive() -> None:
    cand = _parse_file_name("Aimer - 六等星の夜.FLAC")
    assert cand is not None
    assert cand.name == "六等星の夜"


def test_file_name_without_extension_keeps_dots_in_song_name() -> None:
    cand = _parse_file_name("ELO - Mr. Blue Sky")
    assert cand is not None
    assert cand.name == "Mr. Blue Sky"


def test_non_file_name_song_name_is_not_touched() -> None:
    cand = _normalize_song_dict(
        {"sid": "1", "name": "Mr. Blue Sky", "ar": [{"name": "ELO"}]},
        source="ncm",
        channel="test",
    )
    assert cand is not None
    assert cand.name == "Mr. Blue Sky"
