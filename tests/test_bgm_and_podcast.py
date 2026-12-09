# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import bgm_tools  # noqa: E402
import music_manifest  # noqa: E402
import podcast_tools  # noqa: E402
import profile_config as pc  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    pc._reset_cache_for_tests()
    monkeypatch.setenv("SANSHENG_WRITE_PROFILE_DIR", str(SKILL_DIR / "profile.example"))
    yield
    pc._reset_cache_for_tests()


def _make_silent_mp3(path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg 未安装")
    subprocess.run(
        [
            ffmpeg, "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-t", "1.5", "-b:a", "128k", str(path),
        ],
        check=True,
        capture_output=True,
    )


def test_parse_music_brief_and_attach_mp3(tmp_path: Path) -> None:
    brief = tmp_path / "MiniMax-主题曲生成单.md"
    brief.write_text(
        "# 主题曲：清晨的灯\n\n"
        "歌名：清晨的灯\n"
        "色域：zh_folk_warm\n"
        "封面意象：一盏留在木桌上的纸灯笼\n\n"
        "## 风格提示词\n```\nWarm indie folk, acoustic guitar, gentle vocal\n```\n\n"
        "## 完整歌词\n```\n[Verse 1]\n推开窗看到清晨的光\n```\n",
        encoding="utf-8",
    )
    parsed = bgm_tools.parse_music_brief(brief)
    assert parsed["title"] == "清晨的灯"
    assert parsed["palette"] == "zh_folk_warm"
    assert "纸灯笼" in parsed["motif"]
    assert "acoustic guitar" in parsed["prompt"]

    draft_md = tmp_path / "定稿.md"
    draft_md.write_text("# 正文\n\n第一段正文。\n", encoding="utf-8")

    src_mp3 = tmp_path / "raw.mp3"
    _make_silent_mp3(src_mp3)

    res = bgm_tools.generate_or_attach_bgm(tmp_path, mp3_path=src_mp3)
    assert res["audio"]["action"] == "attached"
    assert (tmp_path / "清晨的灯.mp3").is_file()
    manifest = json.loads((tmp_path / "_music-manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 2
    assert manifest["title"] == "清晨的灯"
    assert "<!-- AUDIO-CARD-START -->" in draft_md.read_text(encoding="utf-8")

    # 反例：提供的 MP3 不存在必须报错
    with pytest.raises(FileNotFoundError):
        bgm_tools.generate_or_attach_bgm(tmp_path, mp3_path=tmp_path / "missing.mp3")


def test_web_audio_delivery_validator(tmp_path: Path) -> None:
    wav = tmp_path / "master.wav"
    wav.write_bytes(b"RIFF0000WAVE")
    errs = music_manifest.check_web_audio_delivery(wav)
    assert errs and any("未压缩母版" in e for e in errs)

    missing_errs = music_manifest.check_web_audio_delivery(tmp_path / "absent.m4a")
    assert missing_errs and any("不存在" in e for e in missing_errs)


def test_podcast_attach_transcodes_64k_mono_faststart_and_rejects_bad_engine(tmp_path: Path) -> None:
    draft_md = tmp_path / "定稿.md"
    draft_md.write_text("# 播客测试\n\n这是一篇测试稿。\n", encoding="utf-8")
    raw_mp3 = tmp_path / "input-stereo.mp3"
    _make_silent_mp3(raw_mp3)

    res = podcast_tools.build_podcast(tmp_path, audio_path=raw_mp3)
    assert res["gen"]["action"] == "attached"
    out_mp3 = tmp_path / "dist" / "podcast" / "audio.mp3"
    out_m4a = tmp_path / "dist" / "podcast" / "audio.m4a"
    assert out_mp3.is_file()
    assert out_m4a.is_file()
    # 验证 M4A 开启 +faststart（前 64 KB 含 moov）且符合流媒体门禁
    assert music_manifest.check_web_audio_delivery(out_m4a, max_kbps=72.0) == []
    assert "<!-- PODCAST-CARD-START -->" in draft_md.read_text(encoding="utf-8")
    manifest = json.loads((tmp_path / "dist" / "podcast" / "_podcast-manifest.json").read_text(encoding="utf-8"))
    assert manifest["channels"] == 1
    assert manifest["bitrate"] == "64k"

    # 反例：非法引擎拒绝
    with pytest.raises(ValueError):
        podcast_tools.build_podcast(tmp_path, engine="unknown-engine")

    # 反例：缺少剧本文档时 drama3 拒绝
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(FileNotFoundError):
        podcast_tools.build_podcast(empty_dir, engine="drama3")
