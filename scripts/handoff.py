#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""handoff.py -- 纯数据中立交接包导出（交给 sansheng-distribute）与文章首层上传件整理。

原则：
  - publish-manifest.json（schema_version=4）描述一篇文章有哪些成品，供分发端改编社媒文案与图片；
  - 公众号草稿若要由分发端建稿并补原生音频，另导出 sansheng-distribute「交接合同 v1」的规格文件，
    由对方的 `publish.py seal` 封存。两份都是纯数据，双方互不 import；
  - 同步把需人工上传微信的封面、主题曲、播客整理到文章第一层，不另建平行手工上传目录。
"""
from __future__ import annotations

import hashlib
import html as html_lib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import audio_cards
import checks
import draft_publish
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
        chk = checks.check_article_dir(d, dash_style=pc.dash_style(), for_delivery=True)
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


def export_wechat_spec(article_dir: Path, *, account: str) -> Path:
    """导出公众号草稿的「交接合同 v1」规格；音频占位换成分发端认得的媒体标记。"""
    import yaml

    d = Path(article_dir).resolve()
    pc.bind_workspace(d)
    chk = checks.check_article_dir(d, dash_style=pc.dash_style(), for_delivery=True)
    if not chk["ok"]:
        raise RuntimeError("导出交接单前检查未通过：\n" + "\n".join(f"  - {e}" for e in chk["errors"]))
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}", account):
        raise ValueError(f"公众号账号应填分发配置里的英文别名，收到：{account!r}")
    src = d / "定稿.html"
    if not src.is_file():
        raise FileNotFoundError(f"缺少排版后的 {src}，请先运行 write.py render")
    attempt = d / "过程记录" / "_release-attempt.json"
    if attempt.is_file() and json.loads(attempt.read_text(encoding="utf-8")).get("status") != "failed":
        raise RuntimeError("这一篇已用内置接口提交过公众号草稿；同一篇只走一条路线，避免草稿箱里出现两份")

    meta = yaml.safe_load((d / "article-meta.yaml").read_text(encoding="utf-8")) or {}
    title = str(meta.get("title") or "").strip()
    if not title:
        raise ValueError("article-meta.yaml 缺少 title")
    staged = stage_shallow_assets(d, meta)
    body = draft_publish._extract_body(src.read_text(encoding="utf-8"))
    assets: dict[str, dict[str, Any]] = {}
    slots: list[dict[str, str]] = []

    def add_asset(ident: str, path: Path, kind: str) -> str:
        if not path.is_file() or not path.is_relative_to(d):
            raise FileNotFoundError(f"交接素材缺失或不在文章目录内：{path}")
        assets[ident] = {"id": ident, "path": path.relative_to(d).as_posix(), "kind": kind}
        return ident

    for role, key in (("theme", "bgm_audio"), ("podcast", "podcast_audio")):
        placeholder = audio_cards.CARD_COPY[role]["placeholder"]
        if placeholder not in body:
            continue
        if key not in staged:
            raise FileNotFoundError(f"正文有{audio_cards.CARD_COPY[role]['title']}卡片，但找不到对应音频")
        add_asset(role, d / staged[key], "audio")
        body = body.replace(placeholder, f"【发布媒体:{role}】", 1)
        slots.append({"id": role, "document_id": "article", "asset_id": role, "role": role})

    out_dir = d / "过程记录" / "publish"
    deps = out_dir / "images"

    def rewrite(m: re.Match[str]) -> str:
        tag = m.group(0)
        local = re.search(r'\sdata-local-path="([^"]*)"', tag)
        src_ref = re.search(r'\bsrc="([^"]*)"', tag)
        if not src_ref:
            return tag
        ref = html_lib.unescape(src_ref.group(1))
        if ref.startswith(("https://", "http://", "data:")) and not local:
            return tag
        ref = html_lib.unescape(local.group(1)) if local else unquote(ref)
        path = (Path(ref) if Path(ref).is_absolute() else d / ref).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"正文图不存在：{path}")
        digest = _sha256(path)
        if not path.is_relative_to(d):  # 推荐阅读引用其他文章的封面：复制一份随包走
            deps.mkdir(parents=True, exist_ok=True)
            path = Path(shutil.copy2(path, deps / f"{digest[:16]}{path.suffix.lower()}"))
        add_asset(f"image-{digest[:12]}", path, "image")
        rel = html_lib.escape(Path(os.path.relpath(path, out_dir)).as_posix(), quote=True)
        tag = re.sub(r'\sdata-local-path="[^"]*"', "", tag)
        return re.sub(r'\bsrc="[^"]*"', lambda _: f'src="{rel}"', tag, count=1)

    body = re.sub(r"<img\b[^>]*>", rewrite, body, flags=re.I)
    add_asset("cover", draft_publish._locate_cover(d, meta), "image")

    out_dir.mkdir(parents=True, exist_ok=True)
    article = out_dir / "article.html"
    article.write_text(body + "\n", encoding="utf-8")
    target = {
        "id": "wechat-draft", "platform": "wechat", "account": account, "content_type": "article",
        "endpoint": "draft", "document_id": "article", "title": title, "cover_asset_id": "cover",
        "asset_ids": sorted(assets),
    }
    for key, value in (
        ("digest", str(meta.get("digest") or "").strip()[:120]),
        ("author", str(meta.get("author") or pc.brand().get("author") or "")),
        ("source_url", draft_publish._resolve_source_url(meta)),
    ):
        if value:
            target[key] = value
    spec = {
        "schema_version": 1,
        "job_id": "article-" + hashlib.sha256(d.name.encode("utf-8")).hexdigest()[:12],
        "producer": "sansheng-write",
        "content_status": "final",
        "source_root": str(d),
        "documents": [
            {"id": "source-md", "path": "定稿.md", "format": "markdown"},
            {"id": "article", "path": article.relative_to(d).as_posix(), "format": "html",
             "asset_ids": sorted(assets), "source_document_ids": ["source-md"]},
        ],
        "assets": list(assets.values()),
        "media_slots": slots,
        "targets": [target],
    }
    spec_path = out_dir / "wechat-spec.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return spec_path
