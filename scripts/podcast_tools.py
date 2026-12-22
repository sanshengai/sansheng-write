#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""podcast_tools.py -- 文章播客双引擎（NotebookLM 后台命令行 / Drama 3 外部脚本，严格 64k 单声道）。

红线：
  - 严禁自动拉起前台浏览器登录（绝不调用会弹窗抢焦点的 `nlm login`）；
  - 输出统一转码为合规 64k 单声道（MP3 供微信原生上传 + AAC .m4a faststart 供官网 COS+R2 播放）；
  - 可选调用 profile music.cover_command 为播客生成同系方向 A 无字封面（播客封面.png）。
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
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


POLL_INTERVAL = 30
POLL_TIMEOUT = 45 * 60
DOWNLOAD_RETRIES = 10  # 状态显示完成后，音频文件可能还要几分钟才能下载


def _check_notebooklm_cli() -> tuple[str | None, str]:
    """找一个登录有效的 NotebookLM 命令行；只读检查，绝不触发会弹窗的登录。"""
    problems = []
    for name, check, kind, fix in (
        ("notebooklm", ["auth", "check", "--test", "--json"], "notebooklm-py", "notebooklm auth refresh"),
        ("nlm", ["login", "--check"], "nlm", "nlm login"),
    ):
        cli = shutil.which(name)
        if not cli:
            continue
        proc = subprocess.run([cli, *check], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        if proc.returncode == 0:
            return cli, kind
        problems.append(f"{name} 登录已失效，请作者自己运行 `{fix}` 后重试")
    return None, "；".join(problems) or "未安装 NotebookLM 命令行（notebooklm-py 或 nlm），也可改用 --engine drama3 或 --audio <文件>"


def _json_call(cmd: list[str], timeout: float = 600) -> Any:
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"{Path(cmd[0]).name} {' '.join(cmd[1:3])} 失败：{(proc.stderr or proc.stdout).strip()[-400:]}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return proc.stdout


def _pick_id(payload: Any, *keys: str) -> str:
    if isinstance(payload, dict):
        for key in keys:
            if isinstance(payload.get(key), str) and payload[key].strip():
                return payload[key].strip()
        for value in payload.values():
            if isinstance(value, dict) and (found := _pick_id(value, *keys)):
                return found
        return ""
    m = re.search(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b", str(payload))
    return m.group(0) if m else ""


def _generate_with_nlm(cli: str, source: Path, title: str, focus: str, lang: str, raw_out: Path) -> dict[str, Any]:
    """nlm：建笔记本 → 传正文 → 生成 → 轮询 → 下载。进度落盘，中断后重跑接着等，不重复消耗额度。"""
    state_file = raw_out.parent / "_nlm-state.json"
    digest = hashlib.sha256(source.read_bytes() + focus.encode("utf-8") + lang.encode()).hexdigest()
    state: dict[str, Any] = {}
    if state_file.is_file():
        saved = json.loads(state_file.read_text(encoding="utf-8"))
        state = saved if saved.get("source_sha256") == digest else {}

    def save(**changes: Any) -> None:
        state.update(source_sha256=digest, **changes)
        state_file.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if not state.get("notebook_id"):
        nb = _pick_id(_json_call([cli, "notebook", "create", f"文章播客 {title[:30]}", "--json"]), "notebook_id", "id")
        if not nb:
            raise RuntimeError("nlm 没有返回笔记本 ID")
        save(notebook_id=nb)
    nb = state["notebook_id"]
    if not state.get("source_added"):
        _json_call([cli, "source", "add", nb, "--file", str(source), "--wait"], timeout=660)
        save(source_added=True)
    if not state.get("artifact_id"):
        cmd = [cli, "audio", "create", nb, "--format", "deep_dive", "--language", lang, "--confirm", "--json"]
        if focus:
            cmd += ["--focus", focus[:5000]]
        art = _pick_id(_json_call(cmd), "artifact_id", "id")
        if not art:
            raise RuntimeError(f"nlm 没有返回音频 ID，请先在笔记本里核对是否已在生成：https://notebooklm.google.com/notebook/{nb}")
        save(artifact_id=art)
    art = state["artifact_id"]

    deadline, status = time.monotonic() + POLL_TIMEOUT, "unknown"
    while True:
        res = _json_call([cli, "studio", "status", nb, "--artifact-id", art, "--json"])
        items = res if isinstance(res, list) else (res.get("artifacts") or [res]) if isinstance(res, dict) else []
        item = next((a for a in items if art in (a.get("id"), a.get("artifact_id"))), {})
        status = str(item.get("status") or status)
        if status == "completed":
            break
        if status == "failed":
            save(artifact_id="")
            raise RuntimeError(f"NotebookLM 报告生成失败：https://notebooklm.google.com/notebook/{nb}")
        if time.monotonic() > deadline:
            raise RuntimeError(f"等待超过 {POLL_TIMEOUT // 60} 分钟（状态 {status}）；进度已保存，稍后重跑同一命令会继续等")
        time.sleep(POLL_INTERVAL)

    tmp = raw_out.with_suffix(".m4a")
    for attempt in range(1, DOWNLOAD_RETRIES + 1):
        try:
            _json_call([cli, "download", "audio", nb, "--id", art, "-o", str(tmp), "--no-progress"])
            if tmp.is_file() and tmp.stat().st_size > 0:
                tmp.replace(raw_out)  # 只是中间件，ffmpeg 按内容识别格式
                return {"action": "generated", "engine": "nlm", "notebook_id": nb, "artifact_id": art}
        except RuntimeError:
            if attempt == DOWNLOAD_RETRIES:
                raise
        time.sleep(POLL_INTERVAL)
    raise RuntimeError("音频已生成但下载为空；进度已保存，稍后重跑同一命令")


def _run_notebooklm(article_dir: Path, title: str, raw_out: Path, cfg: dict[str, Any], *, dry_run: bool) -> dict[str, Any]:
    cli, kind = _check_notebooklm_cli()
    if not cli:
        raise RuntimeError(kind)
    md_file = article_dir / "定稿.md"
    if not md_file.is_file():
        raise FileNotFoundError(f"缺少定稿：{md_file}")
    focus_raw = str(cfg.get("focus_prompt") or "").strip()
    focus_file = Path(focus_raw).expanduser()
    if focus_raw and not focus_file.is_file():
        raise FileNotFoundError(f"podcast.focus_prompt 指向的文件不存在：{focus_file}")
    focus_text = focus_file.read_text(encoding="utf-8").strip() if focus_raw else ""
    lang = str(cfg.get("language") or "zh")
    if dry_run:
        return {"action": "dry-run", "engine": kind, "title": title, "source": str(md_file), "language": lang, "raw_out": str(raw_out)}

    raw_out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sansheng-podcast-") as td:
        # 只喂作者正文；音频卡里的占位提示不该被主持人念出来
        source = Path(td) / "article.md"
        source.write_text(audio_cards.strip_audio_cards(md_file.read_text(encoding="utf-8")), encoding="utf-8")
        if kind == "nlm":
            return _generate_with_nlm(cli, source, title, focus_text, lang, raw_out)

        nb_id = _pick_id(_json_call([cli, "create", f"Article: {title[:40]}", "--json"]), "id")
        src_id = _pick_id(_json_call([cli, "source", "add", str(source), "-n", nb_id, "--json"]), "id")
        subprocess.run([cli, "source", "wait", src_id, "-n", nb_id], check=True)
        gen_cmd = [cli, "generate", "audio", "-n", nb_id, "--language", lang, "--json"]
        if focus_text:
            gen_cmd += ["--instructions", focus_text[:1800]]
        task_id = _pick_id(_json_call(gen_cmd), "task_id", "artifact_id")
        subprocess.run([cli, "artifact", "wait", task_id, "-n", nb_id], check=True)
        subprocess.run([cli, "download", "audio", str(raw_out), "-a", task_id, "-n", nb_id], check=True)
        return {"action": "generated", "engine": "notebooklm-py", "notebook_id": nb_id, "artifact_id": task_id}


def _load_script_lines(script_json: Path) -> list[dict[str, Any]]:
    data = json.loads(script_json.read_text(encoding="utf-8"))
    lines = data.get("lines") if isinstance(data, dict) else data
    if not isinstance(lines, list) or not lines:
        raise ValueError(f"对谈剧本应为非空数组 [{{\"voice\": \"host_a\", \"text\": \"…\"}}]：{script_json}")
    jobs = []
    for i, line in enumerate(lines, 1):
        voice, text = str(line.get("voice") or "").strip(), str(line.get("text") or "").strip()
        if not voice or not text:
            raise ValueError(f"对谈剧本第 {i} 句缺 voice 或 text：{script_json}")
        # 编号带内容指纹：改过的台词会重新合成，没改的沿用上次成品
        tag = hashlib.sha256(f"{voice}|{text}".encode("utf-8")).hexdigest()[:8]
        jobs.append({"id": f"line-{i:04d}-{tag}", "voice": voice, "text": text})
    return jobs


def _run_drama3(article_dir: Path, raw_out: Path, cfg: dict[str, Any], *, dry_run: bool) -> dict[str, Any]:
    script_json = article_dir / "dist" / "podcast" / "script.json"
    if not script_json.is_file():
        raise FileNotFoundError(
            f"drama3 模式需要先准备双人对谈剧本：{script_json}（由写作模型按文章生成 JSON 台词表）"
        )
    drama3_py = Path(str(cfg.get("drama3_script") or "")).expanduser()
    if not drama3_py.is_file():
        raise FileNotFoundError(f"profile 未配置有效 podcast.drama3_script：{drama3_py}")
    voice_raw = str(cfg.get("drama3_voice_dir") or "").strip()
    voice_dir = Path(voice_raw).expanduser()
    if not voice_raw or not (voice_dir / "prompt_text").is_file():
        raise FileNotFoundError("profile 未配置有效 podcast.drama3_voice_dir（目录内需有 <角色>.wav 与 prompt_text）")

    jobs = _load_script_lines(script_json)
    jobs_file, parts_dir = raw_out.parent / "drama3-jobs.jsonl", raw_out.parent / "drama3-lines"
    cmd = [
        sys.executable, str(drama3_py),
        "--jobs", str(jobs_file), "--voice-dir", str(voice_dir), "--out-dir", str(parts_dir),
        "--account", "auto", "--normalize", "--trim-silence", "--format", "wav",
    ]
    if dry_run:
        return {"action": "dry-run", "engine": "drama3", "lines": len(jobs), "command": cmd}
    raw_out.parent.mkdir(parents=True, exist_ok=True)
    jobs_file.write_text("".join(json.dumps(j, ensure_ascii=False) + "\n" for j in jobs), encoding="utf-8")
    subprocess.run(cmd, check=True)
    concat_lines(jobs, parts_dir, raw_out)
    return {"action": "generated", "engine": "drama3", "lines": len(jobs), "raw_out": str(raw_out)}


def concat_lines(jobs: list[dict[str, Any]], parts_dir: Path, raw_out: Path) -> None:
    """按剧本顺序把逐句音频拼成一条；缺任何一句都报错，不产出漏句的节目。"""
    parts = [parts_dir / f"{j['id']}.wav" for j in jobs]
    missing = [p.name for p in parts if not p.is_file() or p.stat().st_size == 0]
    if missing:
        raise RuntimeError(f"对谈有 {len(missing)} 句没有合成成功：{missing[:5]}")
    listing = parts_dir / "concat.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
         "-c:a", "libmp3lame", "-b:a", "192k", str(raw_out)],
        check=True,
    )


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
