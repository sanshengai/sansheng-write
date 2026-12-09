#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""handoff.py -- 纯数据中立交接包导出（交给 sansheng-distribute）与文章首层上传件整理。

原则：
  - publish-manifest.json 是跨 Skill 的纯数据契约（schema_version=4），
    sansheng-distribute 只需读本 JSON，绝不反向 import sansheng-write 内部私有模块；
  - 同步把需人工上传微信的封面、主题曲、播客整理到文章第一层，不另建平行手工上传目录。
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import checks
import profile_config as pc


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_name(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "-", text).strip(" .") or "article"


def stage_shallow_assets(article_dir: Path, meta: dict[str, Any]) -> dict[str, str]:
    """把人工上传微信所需的封面与音频镜像到文章目录第一层（不另建平行目录）。"""
    d = Path(article_dir).resolve()
    staged: dict[str, str] = {}

    # 1. 公众号封面 -> cover.png / cover.jpg
    for cand in (d / "素材" / "cover.png", d / "素材" / "cover.jpg"):
        if cand.is_file():
            dst = d / cand.name
            if not dst.exists() or _sha256(dst) != _sha256(cand):
                shutil.copy2(cand, dst)
            staged["cover"] = dst.name
            break
    if "cover" not in staged:
        for cand in (d / "cover.png", d / "cover.jpg"):
            if cand.is_file():
                staged["cover"] = cand.name
                break

    # 2. 主题曲与封面（已在第一层时直接登记）
    m_file = d / "_music-manifest.json"
    if m_file.is_file():
        try:
            m = json.loads(m_file.read_text(encoding="utf-8"))
            af = str(m.get("audio_file") or "")
            if af and (d / af).is_file():
                staged["bgm_audio"] = af
            cf = str(m.get("cover_file") or "音乐封面.png")
            if cf and (d / cf).is_file():
                staged["bgm_cover"] = cf
        except Exception:
            pass
    if "bgm_cover" not in staged and (d / "音乐封面.png").is_file():
        staged["bgm_cover"] = "音乐封面.png"

    # 3. 播客 -> 第一层 `播客 | {title}.mp3` + 播客封面.png
    pod_src = d / "dist" / "podcast" / "audio.mp3"
    if pod_src.is_file():
        title = _safe_name(str(meta.get("title") or d.name))
        dst = d / f"播客 | {title}.mp3"
        if not dst.exists() or _sha256(dst) != _sha256(pod_src):
            shutil.copy2(pod_src, dst)
        staged["podcast_audio"] = dst.name
    if (d / "播客封面.png").is_file():
        staged["podcast_cover"] = "播客封面.png"

    return staged


def export_publish_manifest(article_dir: Path, *, skip_check: bool = False) -> Path:
    """导出中立 publish-manifest.json 供 sansheng-distribute 消费。"""
    import yaml

    d = Path(article_dir).resolve()
    pc.bind_workspace(d)

    if not skip_check:
        chk = checks.check_article_dir(d, dash_style=pc.dash_style())
        if not chk["ok"]:
            raise RuntimeError("导出交接包前防泄底检查未通过：\n" + "\n".join(f"  - {e}" for e in chk["errors"]))

    meta_path = d / "article-meta.yaml"
    meta = yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {} if meta_path.is_file() else {}
    staged = stage_shallow_assets(d, meta)

    md_path = d / "定稿.md"
    html_path = d / "定稿.html"
    preview_path = d / "preview.html"
    dist_cfg = pc.distribute_config()

    body_images: list[dict[str, Any]] = []
    if md_path.is_file():
        for m in re.finditer(r"!\[([^\]]*)\]\(([^)\s]+)", md_path.read_text(encoding="utf-8")):
            rel = m.group(2).strip()
            if rel.startswith(("http://", "https://", "data:")):
                continue
            p = (d / rel).resolve()
            if p.is_file():
                body_images.append({"alt": m.group(1), "path": rel, "sha256": _sha256(p)})

    manifest = {
        "schema_version": 4,
        "producer": "sansheng-write",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "article_dir": str(d),
        "article": {
            "title": str(meta.get("title") or ""),
            "digest": str(meta.get("digest") or ""),
            "mode": str(meta.get("mode") or "essay"),
            "category": str(meta.get("category") or "OBS"),
            "outward_category": str(meta.get("outward_category") or "insight"),
            "tags": list(meta.get("tags") or []),
            "source_url": str(meta.get("source_url") or (pc.brand().get("publish") or {}).get("source_url_default") or ""),
        },
        "files": {
            "markdown": "定稿.md" if md_path.is_file() else "",
            "markdown_sha256": _sha256(md_path) if md_path.is_file() else "",
            "html": "定稿.html" if html_path.is_file() else "",
            "html_sha256": _sha256(html_path) if html_path.is_file() else "",
            "preview_html": "preview.html" if preview_path.is_file() else "",
        },
        "media": {
            **staged,
            "body_images": body_images,
        },
        "social_hints": {
            "delegated_to": str(dist_cfg.get("delegated_to") or "sansheng-distribute"),
            "shared_image_aspect": str(dist_cfg.get("shared_image_aspect") or "3:4"),
            "safe_crop_center_square": True,
        },
    }

    out_path = d / "publish-manifest.json"
    out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out_path
