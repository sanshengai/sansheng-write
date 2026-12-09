#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""draft_publish.py -- 微信公众号草稿箱幂等创建与官方读回校验（v4.0 精简核心）。

守住三条不可妥协的工程护栏：
  1. 幂等防重：创建后立即写入 过程记录/_release-attempt.json；草稿已创建但读回网络失败时复用同一 media_id，绝不重复建稿；
  2. 真实上传：经 wechat_api.publish_draft 上传封面与正文图（含 GIF 动画保留与自动 SSH 白名单隧道回退），绝不把本机路径带进草稿；
  3. 官方读回：创建后调用 wechat_api.get_draft 核对标题与图片落盘，读回通过才算交付。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import checks
import profile_config as pc
import wechat_api as wx


def _extract_body(html: str) -> str:
    m = re.search(r'<div\s+id="output"[^>]*>([\s\S]*?)</div>\s*</body>', html, re.I)
    if m:
        return m.group(1).strip()
    m_b = re.search(r"<body[^>]*>([\s\S]*?)</body>", html, re.I)
    return m_b.group(1).strip() if m_b else html.strip()


def _resolve_source_url(meta: dict[str, Any]) -> str:
    pub = pc.brand().get("publish") or {}
    raw = str(meta.get("source_url") or "").strip()
    if raw == "treasure":
        return str(pub.get("source_url_treasure") or pub.get("source_url_default") or "")
    if raw and raw != "default":
        return raw
    return str(pub.get("source_url_default") or "")


def _locate_cover(article_dir: Path, meta: dict[str, Any]) -> Path:
    custom = str(meta.get("cover") or "").strip()
    candidates = []
    if custom:
        candidates.append(Path(custom) if Path(custom).is_absolute() else (article_dir / custom))
    candidates.extend([
        article_dir / "cover.png",
        article_dir / "cover.jpg",
        article_dir / "素材" / "cover.png",
        article_dir / "素材" / "cover.jpg",
    ])
    for c in candidates:
        if c.is_file():
            return c
    raise FileNotFoundError(f"找不到公众号封面图（检查 {article_dir}/素材/cover.png 或 article-meta.yaml cover）")


def publish_draft(article_dir: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """校验、上传并幂等创建微信公众号草稿，随后官方 draft/get 读回核验。"""
    import yaml

    d = Path(article_dir).resolve()
    pc.bind_workspace(d)

    # 1. 防泄底硬检
    chk = checks.check_article_dir(d, dash_style=pc.dash_style())
    if not chk["ok"]:
        raise RuntimeError("发布前防泄底检查未通过：\n" + "\n".join(f"  - {e}" for e in chk["errors"]))

    html_path = d / "定稿.html"
    if not html_path.is_file():
        raise FileNotFoundError(f"缺少排版后的 {html_path}，请先运行 write.py render")
    meta_path = d / "article-meta.yaml"
    meta = yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {} if meta_path.is_file() else {}

    title = str(meta.get("title") or "").strip()
    if not title:
        raise ValueError("article-meta.yaml 缺少 title")
    digest = str(meta.get("digest") or "").strip()[:120]
    author = str(meta.get("author") or pc.brand().get("author") or "")
    source_url = _resolve_source_url(meta)
    cover_path = _locate_cover(d, meta)
    body_html = _extract_body(html_path.read_text(encoding="utf-8"))
    content_sha = hashlib.sha256((title + "\n" + body_html).encode("utf-8")).hexdigest()

    attempt_file = d / "过程记录" / "_release-attempt.json"
    attempt_file.parent.mkdir(parents=True, exist_ok=True)
    prev_attempt: dict[str, Any] = {}
    if attempt_file.is_file():
        try:
            prev_attempt = json.loads(attempt_file.read_text(encoding="utf-8"))
        except Exception:
            prev_attempt = {}

    if dry_run:
        return {
            "dry_run": True,
            "title": title,
            "author": author,
            "digest": digest,
            "source_url": source_url,
            "cover": str(cover_path),
            "content_sha256": content_sha,
            "reusable_media_id": prev_attempt.get("media_id") if prev_attempt.get("content_sha256") == content_sha else None,
        }

    app_id, app_secret = wx.load_wechat_credentials(required=True)

    # 2. 幂等建稿：同版本已有 media_id 直接复用并转入读回，防止重复创建多篇草稿
    if prev_attempt.get("content_sha256") == content_sha and prev_attempt.get("media_id"):
        media_id = str(prev_attempt["media_id"])
        uploaded_imgs = int(prev_attempt.get("uploaded_images") or 0)
        reused = True
    else:
        pub_res = wx.publish_draft(
            html=body_html,
            base_dir=d,
            cover=cover_path,
            title=title,
            digest=digest,
            app_id=app_id,
            secret=app_secret,
            author=author,
            source_url=source_url,
        )
        media_id = str(pub_res["media_id"])
        uploaded_imgs = len(pub_res.get("images") or [])
        reused = False
        attempt_file.write_text(
            json.dumps(
                {
                    "media_id": media_id,
                    "title": title,
                    "content_sha256": content_sha,
                    "uploaded_images": uploaded_imgs,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    # 3. 官方 draft/get 读回核验
    readback = wx.get_draft(media_id=media_id, app_id=app_id, secret=app_secret)
    items = readback.get("news_item") or []
    if not items:
        raise RuntimeError(f"官方 draft/get 读回为空（media_id={media_id}）")
    rb_title = str(items[0].get("title") or "")
    rb_content = str(items[0].get("content") or "")
    if rb_title != title:
        raise RuntimeError(f"官方读回标题不一致：期望 {title!r}，读回 {rb_title!r}")
    if "data-local-path" in rb_content:
        raise RuntimeError("官方读回正文仍残留 data-local-path，图片替换未完成")

    receipt = {
        "media_id": media_id,
        "title": rb_title,
        "content_sha256": content_sha,
        "uploaded_images": uploaded_imgs,
        "reused_attempt": reused,
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }
    (d / "过程记录" / "_draft-receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return receipt
