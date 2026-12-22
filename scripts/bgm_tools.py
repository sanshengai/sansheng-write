#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""bgm_tools.py -- 文章主题曲与方向 A 无字版画封面生成（调用 profile 配置的外部命令）。

工作流：
  1. 解析 <文章目录>/MiniMax-主题曲生成单.md（歌名 / 风格提示词 / 歌词 / 封面单一静物意象 / 色域）；
  2. 若 profile 配置了 music.command（如 Colab L4 MiniMax-Music3），自动运行并产出 <歌名>.mp3；
     否则支持 --mp3 <本地音频> 直接接入作者手工生成的音乐；
  3. 若 profile 配置了 music.cover_command（如 音乐总管/scripts/music_steward.py generate-cover），
     自动生成方向 A 编辑版画纸感无字 1:1 封面（音乐封面.png，如 cover_stages 含 podcast_cover 亦可生成 播客封面.png）；
  4. 写入 _music-manifest.json 并在 定稿.md 幂等插入 AUDIO-CARD。
"""
from __future__ import annotations

import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import audio_cards
import profile_config as pc


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_music_brief(brief_path: Path) -> dict[str, str]:
    """解析 MiniMax-主题曲生成单.md 的关键字段（兼容常见中英文标头）。"""
    if not brief_path.is_file():
        raise FileNotFoundError(f"找不到主题曲生成单：{brief_path}")
    text = brief_path.read_text(encoding="utf-8")

    def _field(patterns: list[str], default: str = "") -> str:
        for pat in patterns:
            m = re.search(pat, text, re.M)
            if m:
                val = m.group(1).strip().strip("《》「」\"'`*")
                if val:
                    return val
        return default

    def _section(names: list[str]) -> str:
        for name in names:
            m = re.search(rf"(?ms)^##+\s*[^\n]*{name}[^\n]*\n(.*?)(?=^##+\s|\Z)", text)
            if m:
                body = m.group(1).strip()
                # 优先取围栏代码块内正文
                cb = re.search(r"```[a-zA-Z0-9_-]*\n([\s\S]*?)```", body)
                return cb.group(1).strip() if cb else body
        return ""

    named = _section(["歌名", "曲名"]).strip("《》「」\"'`* ")
    title = (named if "\n" not in named else "") or _field([
        r"(?:歌名|曲名|标题|Title)\s*[:：]\s*(.+)",
        r"^#\s+(?:主题曲[：:\s]*)?(.+)$",
    ], default=brief_path.parent.name)
    palette = _field([
        r"(?:色域|调色板|Palette)\s*[:：]\s*([A-Za-z0-9_-]+)",
    ], default="zh_folk_warm")
    motif = _field([
        r"(?:封面意象|单一意象|Motif)\s*[:：]\s*(.+)",
    ], default="")

    prompt = _section(["风格提示词", "Style Prompt", "音乐风格", "Prompt"])
    lyrics = _section(["完整歌词", "歌词", "Lyrics"])
    if not prompt:
        prompt = _field([r"(?:风格|Style)\s*[:：]\s*(.+)"])

    for label, value in (("歌名", title), ("风格提示词", prompt), ("歌词", lyrics), ("封面意象", motif)):
        if "{{" in value:
            raise ValueError(f"主题曲生成单的「{label}」还是模板占位符：{brief_path}")

    return {
        "title": title,
        "prompt": prompt,
        "lyrics": lyrics,
        "motif": motif,
        "palette": palette,
    }


def _safe_filename(name: str) -> str:
    clean = re.sub(r'[\\/:*?"<>|]+', "-", name).strip(" .")
    return clean or "主题曲"


def generate_cover_from_command(
    *,
    motif: str,
    palette: str,
    out_path: Path,
    dry_run: bool = False,
) -> dict[str, Any]:
    """调用 profile 配置的 music.cover_command 生成方向 A 无字版画封面。"""
    mcfg = pc.music_config()
    cmd_tpl = str(mcfg.get("cover_command") or "").strip()
    if not cmd_tpl:
        return {"action": "skipped", "reason": "profile 未配置 music.cover_command"}
    if not motif.strip():
        return {"action": "skipped", "reason": "缺少封面意象 motif"}

    tokens = shlex.split(cmd_tpl)
    mapping = {"motif": motif.strip(), "palette": palette.strip() or "zh_folk_warm", "output": str(out_path.resolve())}
    cmd = [t.format(**mapping) for t in tokens]
    if dry_run:
        return {"action": "dry-run", "command": cmd, "out": str(out_path)}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(cmd, check=True)
    if not out_path.is_file() or out_path.stat().st_size == 0:
        raise RuntimeError(f"封面生成命令已返回 0，但未产出有效文件：{out_path}")
    return {"action": "generated", "out": str(out_path)}


def generate_or_attach_bgm(
    article_dir: Path,
    *,
    brief_path: Path | None = None,
    mp3_path: Path | None = None,
    motif_override: str = "",
    palette_override: str = "",
    duration: int | None = None,
    seed: int = 42,
    dry_run: bool = False,
) -> dict[str, Any]:
    """生成或接入文章主题曲、可选方向 A 封面、写入 _music-manifest.json 并插入音频卡。"""
    d = Path(article_dir).resolve()
    pc.bind_workspace(d)
    mcfg = pc.music_config()

    brief_file = brief_path or (d / "MiniMax-主题曲生成单.md")
    parsed = parse_music_brief(brief_file) if brief_file.is_file() else {
        "title": mp3_path.stem if mp3_path else d.name,
        "prompt": "",
        "lyrics": "",
        "motif": "",
        "palette": "zh_folk_warm",
    }
    title = parsed["title"]
    motif = motif_override.strip() or parsed["motif"]
    palette = palette_override.strip() or parsed["palette"] or "zh_folk_warm"
    dur = int(duration or mcfg.get("default_duration") or 180)
    target_mp3 = d / f"{_safe_filename(title)}.mp3"

    audio_res: dict[str, Any]
    if mp3_path is not None:
        src = Path(mp3_path).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"找不到提供的音频文件：{src}")
        if not dry_run and src != target_mp3:
            shutil.copy2(src, target_mp3)
        audio_res = {"action": "attached", "provider": "manual", "model": "manual", "audio": str(target_mp3)}
    else:
        cmd_tpl = str(mcfg.get("command") or "").strip()
        if not cmd_tpl:
            return {
                "action": "waiting_manual",
                "message": "profile 未配置 music.command，请按 MiniMax-主题曲生成单.md 生成 MP3 后用 --mp3 接入",
                "brief": str(brief_file),
            }
        if not parsed["prompt"]:
            raise ValueError(f"主题曲生成单缺少「风格提示词」：{brief_file}")
        with TemporaryDirectory() as td:
            p_file = Path(td) / "prompt.txt"
            l_file = Path(td) / "lyrics.txt"
            p_file.write_text(parsed["prompt"], encoding="utf-8")
            l_file.write_text(parsed["lyrics"] or "[Instrumental]", encoding="utf-8")
            mapping = {
                "prompt_file": str(p_file),
                "lyrics_file": str(l_file),
                "output": str(target_mp3),
                "duration": str(dur),
                "seed": str(seed),
            }
            cmd = [t.format(**mapping) for t in shlex.split(cmd_tpl)]
            if dry_run:
                audio_res = {"action": "dry-run", "command": cmd, "audio": str(target_mp3)}
            else:
                subprocess.run(cmd, check=True)
                if not target_mp3.is_file() or target_mp3.stat().st_size == 0:
                    raise RuntimeError(f"音乐生成命令已返回 0，但未产出有效音频：{target_mp3}")
                audio_res = {
                    "action": "generated",
                    "provider": str(mcfg.get("provider") or "external"),
                    "model": str(mcfg.get("model") or "external"),
                    "audio": str(target_mp3),
                }

    cover_res = generate_cover_from_command(
        motif=motif,
        palette=palette,
        out_path=d / "音乐封面.png",
        dry_run=dry_run,
    )

    if not dry_run and target_mp3.is_file():
        manifest = {
            "schema_version": 2,
            "title": title,
            "audio_file": target_mp3.name,
            "audio_sha256": _sha256(target_mp3),
            "provider": audio_res.get("provider", "external"),
            "model": audio_res.get("model", "external"),
            "mode": str(mcfg.get("mode") or "external"),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "cover_file": "音乐封面.png" if (d / "音乐封面.png").is_file() else "",
        }
        (d / "_music-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        md_file = d / "定稿.md"
        if md_file.is_file():
            audio_cards.upsert_card(md_file, "theme", f"《{title}》")

    return {"title": title, "audio": audio_res, "cover": cover_res}
