#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""podcast_tools.py -- 文章播客双引擎（v4.0：notebooklm-py 无弹窗 + sandy-colab-gpu Drama 3，严格 64k 单声道）。

红线：
  - 严禁自动拉起前台浏览器登录（绝不调用会弹窗抢焦点的 `nlm login`）；
  - 输出统一转码为合规 64k 单声道（MP3 供微信原生上传 + AAC .m4a faststart 供官网 COS+R2 播放）；
  - 可选调用 profile music.cover_command 为播客生成同系方向 A 无字封面（播客封面.png）。
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import audio_cards
import bgm_tools
import profile_config as pc


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def transcode_speech_deliverables(source: Path, out_dir: Path, *, bitrate: str = "64k") -> dict[str, Path]:
    """将源人声音频统一压为合规 64k 单声道 MP3（微信）与 64k 单声道 AAC .m4a +faststart（网站 COS）。"""
    if not source.is_file():
        raise FileNotFoundError(f"找不到播客源音频：{source}")
    out_dir.mkdir(parents=True, exist_ok=True)
    mp3_out = out_dir / "audio.mp3"
    m4a_out = out_dir / "audio.m4a"

    if source.resolve() != mp3_out.resolve():
        subprocess.run(
            [
                "ffmpeg", "-nostdin", "-y", "-v", "error",
                "-i", str(source), "-map", "0:a:0",
                "-c:a", "libmp3lame", "-b:a", bitrate, "-ac", "1", "-ar", "44100",
                str(mp3_out),
            ],
            check=True,
        )
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-y", "-v", "error",
            "-i", str(source), "-map", "0:a:0",
            "-c:a", "aac", "-b:a", bitrate, "-ac", "1", "-ar", "44100",
            "-movflags", "+faststart",
            str(m4a_out),
        ],
        check=True,
    )
    data = m4a_out.read_bytes()
    if not (0 < data.find(b"moov") < data.find(b"mdat")):
        raise ValueError("播客 .m4a 未满足 faststart（moov 须在 mdat 前）")
    return {"mp3": mp3_out, "m4a": m4a_out}


def _check_notebooklm_cli() -> tuple[str | None, str]:
    """优先使用 notebooklm-py（无弹窗后台认证），其次仅只读检查 nlm（绝不触发 nlm login）。"""
    nb = shutil.which("notebooklm")
    if nb:
        proc = subprocess.run([nb, "auth", "check", "--test", "--json"], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if proc.returncode == 0:
            return nb, "notebooklm-py"
        return None, "notebooklm-py 认证已失效，请手动运行 `notebooklm auth refresh` 后重试（本脚本不弹窗）"
    nlm = shutil.which("nlm")
    if nlm:
        return nlm, "nlm-legacy"
    return None, "未安装 notebooklm-py（pip install notebooklm-py），也可改用 --engine drama3"


def _run_notebooklm(article_dir: Path, title: str, raw_out: Path, cfg: dict[str, Any], *, dry_run: bool) -> dict[str, Any]:
    cli, kind = _check_notebooklm_cli()
    if not cli:
        raise RuntimeError(kind)
    md_file = article_dir / "定稿.md"
    if not md_file.is_file():
        raise FileNotFoundError(f"缺少定稿：{md_file}")
    focus_file = Path(str(cfg.get("focus_prompt") or "")).expanduser()
    focus_text = focus_file.read_text(encoding="utf-8").strip() if focus_file.is_file() else ""
    lang = str(cfg.get("language") or "zh")

    if kind == "notebooklm-py":
        plan = {
            "engine": "notebooklm-py",
            "title": title,
            "source": str(md_file),
            "language": lang,
            "raw_out": str(raw_out),
        }
        if dry_run:
            return {"action": "dry-run", **plan}
        # 1. 创建笔记本 → 2. 添加正文 → 3. 异步生成音频 → 4. 等待并下载精确 artifact
        nb_json = json.loads(subprocess.check_output([cli, "create", f"Article: {title[:40]}", "--json"], text=True))
        nb_id = nb_json["notebook"]["id"]
        src_json = json.loads(subprocess.check_output([cli, "source", "add", str(md_file), "-n", nb_id, "--json"], text=True))
        src_id = src_json["source"]["id"]
        subprocess.run([cli, "source", "wait", src_id, "-n", nb_id], check=True)
        gen_cmd = [cli, "generate", "audio", "-n", nb_id, "--language", lang, "--json"]
        if focus_text:
            gen_cmd += ["--instructions", focus_text[:1800]]
        gen_json = json.loads(subprocess.check_output(gen_cmd, text=True))
        task_id = gen_json.get("task_id") or gen_json.get("artifact_id")
        subprocess.run([cli, "artifact", "wait", str(task_id), "-n", nb_id], check=True)
        raw_out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([cli, "download", "audio", str(raw_out), "-a", str(task_id), "-n", nb_id], check=True)
        return {"action": "generated", "engine": "notebooklm-py", "notebook_id": nb_id, "artifact_id": task_id}

    # nlm-legacy：只读不弹窗
    if dry_run:
        return {"action": "dry-run", "engine": "nlm-legacy", "source": str(md_file), "raw_out": str(raw_out)}
    raise RuntimeError(
        "检测到旧版 nlm CLI，建议升级至 `pip install notebooklm-py`（支持无弹窗后台续期），"
        "或改用 `--engine drama3` 走开源 Colab Drama 3，或手工导入 `--audio <mp3>`。"
    )


def _run_drama3(article_dir: Path, raw_out: Path, cfg: dict[str, Any], *, dry_run: bool) -> dict[str, Any]:
    script_json = article_dir / "dist" / "podcast" / "script.json"
    if not script_json.is_file():
        raise FileNotFoundError(
            f"drama3 模式需要先准备双人对谈剧本：{script_json}（由写作模型按文章生成 JSON 台词表）"
        )
    drama3_py = Path(str(cfg.get("drama3_script") or "")).expanduser()
    if not drama3_py.is_file():
        raise FileNotFoundError(f"profile 未配置有效 podcast.drama3_script：{drama3_py}")
    cmd = [
        sys.executable, str(drama3_py),
        "--manifest", str(script_json),
        "--out", str(raw_out),
        "--account", "auto",
        "--normalize", "--trim-silence", "--format", "mp3",
    ]
    if dry_run:
        return {"action": "dry-run", "engine": "drama3", "command": cmd}
    raw_out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(cmd, check=True)
    return {"action": "generated", "engine": "drama3", "raw_out": str(raw_out)}


def build_podcast(
    article_dir: Path,
    *,
    engine: str = "",
    audio_path: Path | None = None,
    cover_motif: str = "",
    cover_palette: str = "zh_folk_warm",
    dry_run: bool = False,
) -> dict[str, Any]:
    """生成或接入播客，统一压为 64k Mono MP3 + .m4a，写清单并插入 PODCAST-CARD。"""
    d = Path(article_dir).resolve()
    pc.bind_workspace(d)
    cfg = pc.podcast_config()
    chosen_engine = (engine or str(cfg.get("engine") or "notebooklm")).strip().lower()
    bitrate = str(cfg.get("audio_bitrate") or "64k")

    meta_file = d / "article-meta.yaml"
    title = d.name
    if meta_file.is_file():
        import yaml
        meta = yaml.safe_load(meta_file.read_text(encoding="utf-8")) or {}
        title = str(meta.get("title") or title)

    pod_dir = d / "dist" / "podcast"
    raw_audio = pod_dir / "raw-source.mp3"

    if audio_path is not None:
        src = Path(audio_path).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"找不到提供的播客音频：{src}")
        gen_res = {"action": "attached", "engine": "manual", "source": str(src)}
        source_for_transcode = src
    elif chosen_engine == "drama3":
        gen_res = _run_drama3(d, raw_audio, cfg, dry_run=dry_run)
        source_for_transcode = raw_audio
    elif chosen_engine == "notebooklm":
        gen_res = _run_notebooklm(d, title, raw_audio, cfg, dry_run=dry_run)
        source_for_transcode = raw_audio
    else:
        raise ValueError(f"不支持的播客引擎：{chosen_engine!r}（可选 notebooklm / drama3）")

    # 若 cover_stages 包含 podcast_cover 且给了意象，统一用方向 A 封面
    mcfg = pc.music_config()
    stages = mcfg.get("cover_stages") or ["theme_cover", "podcast_cover"]
    cover_res: dict[str, Any] = {"action": "skipped"}
    if "podcast_cover" in stages and cover_motif.strip():
        cover_res = bgm_tools.generate_cover_from_command(
            motif=cover_motif,
            palette=cover_palette,
            out_path=d / "播客封面.png",
            dry_run=dry_run,
        )

    if dry_run:
        return {"title": title, "engine": chosen_engine, "gen": gen_res, "cover": cover_res}

    deliverables = transcode_speech_deliverables(source_for_transcode, pod_dir, bitrate=bitrate)
    manifest = {
        "schema_version": 2,
        "title": title,
        "engine": gen_res.get("engine", chosen_engine),
        "mp3": str(deliverables["mp3"].relative_to(d)),
        "mp3_sha256": _sha256(deliverables["mp3"]),
        "m4a": str(deliverables["m4a"].relative_to(d)),
        "m4a_sha256": _sha256(deliverables["m4a"]),
        "bitrate": bitrate,
        "channels": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    (pod_dir / "_podcast-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    md_file = d / "定稿.md"
    if md_file.is_file():
        audio_cards.upsert_card(md_file, "podcast", "双人对谈 · 听全文")

    return {"title": title, "engine": chosen_engine, "gen": gen_res, "deliverables": {k: str(v) for k, v in deliverables.items()}, "cover": cover_res}
