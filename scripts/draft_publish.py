#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""draft_publish.py -- 微信公众号草稿箱幂等创建与官方读回校验。

守住三条不可妥协的工程护栏：
  1. 幂等防重：提交前先记「提交中」，拿到 media_id 立即落账。内容（正文、图片、封面、元数据）没变就复用同一草稿；
     提交结果不明时停下来让人核对草稿箱，不自动再建一篇；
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
from urllib.parse import unquote

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
import article_plan as ap
import checks
import profile_config as pc
import wechat_api as wx


from preview_wrap import extract_wechat_fragment as _extract_body


def _evidence(fragment: str):
    """忽略布局空白及托管域名变化，保留全文与图、链接、名片的相对位置。"""
    from html.parser import HTMLParser

    class Reader(HTMLParser):
        def __init__(self):
            super().__init__()
            self.parts = []

        def handle_starttag(self, tag, attrs):
            values = dict(attrs)
            if tag == "img":
                self.parts.append(("img",))
            elif tag in ("a", "mp-common-profile"):
                self.parts.append((tag, values.get("href" if tag == "a" else "data-id")))

        def handle_data(self, data):
            clean = re.sub(r"\s+", "", data)
            if clean:
                if self.parts and isinstance(self.parts[-1], str):
                    self.parts[-1] += clean
                else:
                    self.parts.append(clean)

    reader = Reader()
    reader.feed(fragment)
    reader.close()
    return reader.parts


def _locate_cover(article_dir: Path, meta: dict[str, Any]) -> Path:
    custom = str(meta.get("cover") or "").strip()
    candidates = []
    if custom:
        candidates.append(Path(custom) if Path(custom).is_absolute() else (article_dir / custom))
    candidates.extend([
        article_dir / "素材" / "cover.png",
        article_dir / "素材" / "cover.jpg",
        article_dir / "cover.png",
        article_dir / "cover.jpg",
    ])
    for c in candidates:
        if c.is_file():
            return article_dir / ap.local_path(article_dir, c)
    raise FileNotFoundError(f"找不到公众号封面图（检查 {article_dir}/素材/cover.png 或 article-meta.yaml cover）")


def _content_digest(article_dir: Path, body_html: str, cover: Path, fields: dict[str, str]) -> str:
    """草稿的完整指纹：任何读者看得到的东西变了，指纹就变。"""
    h = hashlib.sha256(json.dumps(fields, ensure_ascii=False, sort_keys=True).encode("utf-8"))
    h.update(body_html.encode("utf-8"))
    h.update(cover.read_bytes())
    for tag in wx._IMG.finditer(body_html):
        local = wx._LOCAL.search(tag.group(0))
        ref = local.group(2) if local else tag.group(2).strip()
        path = Path(ref) if Path(ref).is_absolute() else article_dir / unquote(ref)
        if path.is_file():
            h.update(path.read_bytes())
    return h.hexdigest()


def _write_attempt(path: Path, record: dict[str, Any]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    with path.with_name("_release-history.jsonl").open("a", encoding="utf-8") as history:
        history.write(json.dumps(record, ensure_ascii=False) + "\n")


def publish_draft(article_dir: Path, *, dry_run: bool = False, confirm_not_created: bool = False) -> dict[str, Any]:
    """校验、上传并幂等创建微信公众号草稿，随后官方 draft/get 读回核验。"""
    d = Path(article_dir).resolve()
    pc.bind_workspace(d)

    # 1. 防泄底硬检
    chk = checks.check_article_dir(d, dash_style=pc.dash_style(), for_delivery=True)
    if not chk["ok"]:
        raise RuntimeError("发布前防泄底检查未通过：\n" + "\n".join(f"  - {e}" for e in chk["errors"]))

    attempt_file = d / "过程记录" / "_release-attempt.json"
    meta = checks._load_meta(d)
    plan = ap.build(d, meta)
    # 有历史提交时，先按原规则核对素材与指纹。只有复用同一 media_id 才是读回。
    has_attempt = attempt_file.is_file()
    if not has_attempt or plan["missing"]:
        ap.require_ready(plan)
    html_path = d / "定稿.html"
    if not html_path.is_file():
        raise FileNotFoundError(f"缺少排版后的 {html_path}，请先运行 write.py render")
    needs_slots = any(item["inline"] or item.get("presentation") == "native" for item in plan["media"])
    title = str(meta.get("title") or "").strip()
    if not title:
        raise ValueError("article-meta.yaml 缺少 title")
    digest = str(meta.get("digest") or "").strip()[:120]
    author = str(meta.get("author") or pc.brand().get("author") or "")
    source_url = pc.resolve_source_url(meta)
    cover_path = _locate_cover(d, meta)
    body_html = _extract_body(html_path.read_text(encoding="utf-8"))
    fields = {"title": title, "digest": digest, "author": author, "source_url": source_url}
    content_sha = _content_digest(d, body_html, cover_path, fields)
    legacy_sha = hashlib.sha256((title + "\n" + body_html).encode("utf-8")).hexdigest()  # ≤4.0.2 的算法

    prev_attempt: dict[str, Any] = {}
    if attempt_file.is_file():
        try:
            prev_attempt = json.loads(attempt_file.read_text(encoding="utf-8"))
            if not isinstance(prev_attempt, dict):
                raise ValueError("提交记录不是映射")
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"提交记录损坏，无法判断是否已建过草稿，请先核对草稿箱：{attempt_file}") from exc
    known = {content_sha} if prev_attempt.get("digest_version") else {content_sha, legacy_sha}
    reusable = prev_attempt.get("media_id") if prev_attempt.get("content_sha256") in known else None

    if has_attempt:
        confirmed = (isinstance(reusable, str) and bool(reusable.strip())
                     and prev_attempt.get("status") in (None, "created"))
        ap.require_ready(plan, readback=confirmed)
    if not dry_run and (needs_slots or meta.get("local_review_only")):
        raise ValueError("仅供本地审阅或包含原位媒体，不能直投。原位媒体请使用 handoff")
    attempt_file.parent.mkdir(parents=True, exist_ok=True)
    if dry_run:
        return {
            "dry_run": True,
            "local_review_only": bool(meta.get("local_review_only")),
            "route": "handoff" if needs_slots else "draft",
            "title": title,
            "author": author,
            "digest": digest,
            "source_url": source_url,
            "cover": str(cover_path),
            "content_sha256": content_sha,
            "reusable_media_id": reusable,
            "status": prev_attempt.get("status") or "",
            "warnings": chk["warnings"],
            **({"action": plan["reading"]["action"]} if "action" in plan["reading"] else {}),
        }

    app_id, app_secret = wx.load_wechat_credentials(required=True)

    # 2. 幂等建稿：同版本已有 media_id 直接复用并转入读回，防止重复创建多篇草稿
    superseded = ""
    if reusable:
        media_id = str(reusable)
        uploaded_imgs = int(prev_attempt.get("uploaded_images") or 0)
        reused = True
    else:
        if prev_attempt.get("status") == "submitting" and not confirm_not_created:
            raise RuntimeError(
                f"上次提交（{prev_attempt.get('started_at')}）没有拿到结果，草稿箱里可能已有这一篇。"
                "请先到公众号后台核对；确认没有后加 --confirm-not-created 重试"
            )
        superseded = str(prev_attempt.get("media_id") or prev_attempt.get("superseded_media_id") or "")
        pending = {
            "status": "submitting", "title": title, "content_sha256": content_sha, "digest_version": 2,
            "started_at": datetime.now(timezone.utc).isoformat(), "superseded_media_id": superseded,
        }
        _write_attempt(attempt_file, pending)
        try:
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
        except wx.WechatError as exc:
            # 建稿之前的步骤失败，或微信明确回了错误码，都能确定没有建成；其余情况保留「提交中」。
            status = "failed" if exc.step != "draft/add" or exc.errcode is not None else "submitting"
            _write_attempt(attempt_file, {**pending, "status": status, "error": str(exc),
                                          "step": exc.step, "errcode": exc.errcode})
            raise
        except FileNotFoundError as exc:  # 本地素材缺失，请求还没发出
            _write_attempt(attempt_file, {**pending, "status": "failed", "error": str(exc)})
            raise
        media_id = str(pub_res["media_id"])
        uploaded_imgs = len(pub_res.get("images") or [])
        reused = False
        _write_attempt(attempt_file, {
            **pending, "status": "created", "media_id": media_id, "uploaded_images": uploaded_imgs,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })

    # 3. 官方 draft/get 读回核验
    try:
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
        want_imgs, got_imgs = len(wx._IMG.findall(body_html)), len(re.findall(r"<img\b", rb_content, re.I))
        if got_imgs < want_imgs:
            raise RuntimeError(f"官方读回缺图：排版稿 {want_imgs} 张，草稿 {got_imgs} 张")

        if _evidence(body_html) != _evidence(rb_content):
            raise RuntimeError("官方读回正文、图文顺序、链接或名片不一致，保留已建草稿待核")

    except (RuntimeError, OSError, ValueError) as exc:
        _write_attempt(attempt_file, {**json.loads(attempt_file.read_text(encoding="utf-8")),
                                      "readback": "pending", "step": "draft/get", "error": str(exc)})
        raise

    receipt = {
        "pending_native_media": [slot["id"] for slot in plan["media"]],
        "media_id": media_id,
        "title": rb_title,
        "content_sha256": content_sha,
        "uploaded_images": uploaded_imgs,
        "reused_attempt": reused,
        "superseded_media_id": superseded,
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }
    if "action" in plan["reading"]:
        # 官方回执能说明地址字段是否保留，无法代替跳转和设备实测。
        receipt["action"] = dict(expected=plan["reading"]["action"],
                                 source_url_matches=items[0].get("content_source_url") == source_url
                                 if "content_source_url" in items[0] else None,
                                 review="重开后分读首尾并实测入口")
    (d / "过程记录" / "_draft-receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    verified = json.loads(attempt_file.read_text(encoding="utf-8"))
    verified.pop("error", None)
    verified.pop("step", None)
    _write_attempt(attempt_file, {**verified, "readback": "verified", "verified_at": receipt["verified_at"]})
    return receipt
