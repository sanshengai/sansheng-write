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
import article_plan as ap
import layout_contract
import audio_cards
import checks
import draft_publish
import profile_config as pc


_sha256 = ap.sha256


def producer_version():
    import yaml
    front = (SCRIPT_DIR.parent / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[1]
    return str(yaml.safe_load(front)["metadata"]["version"])


def _safe_name(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "-", text).strip(" .") or "article"


def stage_shallow_assets(article_dir, meta, plan=None):
    """首层人工上传件只作镜像，媒体源和正文锚点保持不变。"""
    d = Path(article_dir).resolve()
    plan = plan or ap.build(d, meta)
    staged = {}

    def stage(key, ref, name=None):
        if not ref:
            return
        src = (d / ap.local_path(d, ref))
        if not src.is_file():
            raise FileNotFoundError(f"缺少上传件：{src}")
        dst = d / (name or src.name)
        if dst.is_symlink():
            raise ValueError(f"上传件目标不能是符号链接：{dst.name}")
        if dst != src and (not dst.exists() or _sha256(dst) != _sha256(src)):
            if dst.exists():
                raise ValueError(f"首层已有其他同名文件，请核对：{dst.name}")
            shutil.copy2(src, dst)
        staged[key] = dst.name

    if plan["cover"] and "cover" not in plan["disabled"]:
        stage("cover", plan["cover"])
    for item in plan["media"]:
        role, ref = item["role"], item["path"]
        if item["kind"] != "audio" or role not in audio_cards.ROLE_ORDER:
            continue
        key = "bgm" if role == "theme" else role
        title = _safe_name(str(meta.get("title") or d.name))
        stage(key+"_audio", ref, f"播客 | {title}{Path(ref).suffix}" if role == "podcast" else None)
        stage(key+"_cover", item["cover"])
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
    plan = ap.build(d, meta)
    ap.require_ready(plan)
    staged = stage_shallow_assets(d, meta, plan)

    md_path = d / "定稿.md"
    html_path = d / "定稿.html"
    preview_path = d / "preview.html"
    if html_path.is_file() and not skip_check:
        import md_render, reading_flow
        _, source = md_render.parse_frontmatter(md_path.read_text(encoding="utf-8"))
        plan["reading"]["rendered"] = reading_flow.rendered(
            source, draft_publish._extract_body(html_path.read_text(encoding="utf-8")), plan)
    dist_cfg = pc.distribute_config()

    body_images: list[dict[str, Any]] = []
    for item in plan["images"]:
        ref = item["path"]
        if not ref.startswith(("http://", "https://", "data:")):
            body_images.append({**item, "sha256": _sha256(d / ap.local_path(d, ref))})

    manifest = {
        "schema_version": 4,
        "producer": "sansheng-write", "producer_version": producer_version(),
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "article_dir": str(d),
        "article": {
            "title": str(meta.get("title") or ""),
            "digest": str(meta.get("digest") or ""),
            "mode": str(meta.get("mode") or "essay"),
            "category": str(meta.get("category") or "OBS"),
            "outward_category": str(meta.get("outward_category") or "insight"),
            "tags": list(meta.get("tags") or []),
            "source_url": pc.resolve_source_url(meta),
        },
        "files": {
            "markdown": "定稿.md" if md_path.is_file() else "",
            "markdown_sha256": _sha256(md_path) if md_path.is_file() else "",
            "html": "定稿.html" if html_path.is_file() else "",
            "html_sha256": _sha256(html_path) if html_path.is_file() else "",
            "preview_html": "preview.html" if preview_path.is_file() else "",
        },
        "layout": layout_contract.brief(plan),
        "media": {
            **staged,
            "body_images": body_images, "tail": plan["tail"],
            "slots": plan["media"],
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


def export_wechat_spec(article_dir: Path, *, account: str, verify: bool = False, readback=None) -> Path:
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
    plan = ap.build(d, meta)
    out_dir = d / "过程记录" / "publish"
    deps = out_dir / "images"
    if not deps.resolve().is_relative_to(d):
        raise ValueError("交接目录越界")

    spec_path = out_dir / "wechat-spec.json"
    # 普通 verify 和空白模板都不是已提交证据。仅同一份交接单的保存重开记录可以读回。
    reopened = (verify and isinstance(readback, dict) and readback.get("reopened") is True
                and spec_path.is_file() and readback.get("spec_sha256") == _sha256(spec_path))
    ap.require_ready(plan, readback=reopened)
    permitted = {Path(row["cover"]).resolve() for row in plan["recommendations"] if row["cover"]}
    body = draft_publish._extract_body(src.read_text(encoding="utf-8"))
    assets: dict[str, dict[str, Any]] = {}
    slots: list[dict[str, Any]] = []

    def add_asset(ident: str, path: Path, kind: str) -> str:
        path = path.resolve()
        if not path.is_file() or not path.is_relative_to(d):
            raise FileNotFoundError(f"交接素材缺失或不在文章目录内：{path}")
        if ident in assets and assets[ident]["path"] != path.relative_to(d).as_posix():
            raise ValueError(f"交接素材标识冲突：{ident}")
        assets[ident] = {"id": ident, "path": path.relative_to(d).as_posix(), "kind": kind,
                         "sha256": _sha256(path)}
        return ident

    for item in plan["media"]:
        key = item["id"]
        if not item["inline"] and item.get("presentation") != "native":
            placeholder = audio_cards.CARD_COPY[key]["placeholder"]
            if body.count(placeholder) != 1:
                raise ValueError(f"缺少或重复音频卡：{key}")
            body = body.replace(placeholder, ap.marker(key), 1)
        asset = add_asset("media-" + hashlib.sha256(key.encode()).hexdigest()[:16], d/item["path"], item["kind"])
        slot = {"id": key, "document_id": "article", "asset_id": asset, "role": item["role"]}
        if item["cover"]:
            slot["cover_asset_id"] = add_asset("poster-" + asset[6:], d/item["cover"], "image")
        if item["title"]:
            slot["title"] = item["title"]
        for field in ("display", "presentation"):
            if field in item:
                slot[field] = item[field]
        slots.append(slot)
    ap.audit(body, plan, (d / "定稿.md").read_text(encoding="utf-8"))

    rounded = {d / item["path"] for item in plan["images"] if item.get("transparent_corners")}

    def rewrite(m: re.Match[str]) -> str:
        tag = m.group(0)
        local = re.search(r"""\sdata-local-path=["']([^"']*)["']""", tag, re.I)
        src_ref = re.search(r"""\bsrc=["']([^"']*)["']""", tag, re.I)
        if not src_ref:
            return tag
        ref = html_lib.unescape(src_ref.group(1))
        if ref.startswith(("https://", "http://", "data:")) and not local:
            return tag
        ref = html_lib.unescape(local.group(1)) if local else unquote(ref)
        path = (Path(ref) if Path(ref).is_absolute() else d / ref).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"正文图不存在：{path}")
        if not path.is_relative_to(d) and path not in permitted:
            raise ValueError("禁止携带文章目录外的非推荐图")
        digest = _sha256(path)
        if path in rounded:
            master = path
            # 分发端可能优先压为 JPEG，交给它可直接上传的透明副本，母版留在原位。
            import wechat_api
            if path.stat().st_size > wechat_api.BODY_IMAGE_MAX_BYTES:
                _, mime, data, _ = wechat_api._prepare_body_image(path)
                if mime != "image/png":
                    raise ValueError("并排图未能保留透明外角")
                dest = deps / f"group-{digest[:16]}.png"
                if dest.is_symlink():
                    raise ValueError("禁止写入链接")
                if not verify and not dest.exists():
                    deps.mkdir(parents=True, exist_ok=True)
                    with dest.open("xb") as f:
                        f.write(data)
                if not dest.is_file() or dest.read_bytes() != data:
                    raise ValueError("并排图副本缺失或不一致")
                path = dest
            import device_groups
            for image in plan["images"]:
                if image.get("geometry") and d/image["path"] == master:
                    device_groups.prepared(image, path)
        if not path.is_relative_to(d):  # 推荐阅读引用其他文章的封面：复制一份随包走
            dest = deps / f"{digest[:16]}{path.suffix.lower()}"
            if dest.is_symlink():
                raise ValueError("禁止写入链接")
            if not verify:
                deps.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
            if not dest.exists() or _sha256(dest) != digest:
                raise ValueError("推荐图副本缺失或不一致")
            path = dest
        add_asset("image-" + hashlib.sha256(str(path).encode()).hexdigest()[:16], path, "image")
        rel = html_lib.escape(Path(os.path.relpath(path, out_dir)).as_posix(), quote=True)
        tag = re.sub(r"""\sdata-local-path=["'][^"']*["']""", "", tag, flags=re.I)
        return re.sub(r"""\bsrc=["'][^"']*["']""", lambda _: f'src="{rel}"', tag, count=1, flags=re.I)

    body = re.sub(r"<img\b[^>]*>", rewrite, body, flags=re.I)
    add_asset("cover", draft_publish._locate_cover(d, meta), "image")

    article = out_dir / "article.html"
    target = {
        "id": "wechat-draft", "platform": "wechat", "account": account, "content_type": "article",
        "endpoint": "draft", "document_id": "article", "title": title, "cover_asset_id": "cover",
        "asset_ids": sorted(assets),
    }
    for key, value in (
        ("digest", str(meta.get("digest") or "").strip()[:120]),
        ("author", str(meta.get("author") or pc.brand().get("author") or "")),
        ("source_url", pc.resolve_source_url(meta)),
    ):
        if value:
            target[key] = value
    spec = {
        "schema_version": 1, "local_review_only": bool(meta.get("local_review_only")),
        "meta_sha256": _sha256(d / "article-meta.yaml"),
        "job_id": "article-" + hashlib.sha256(d.name.encode("utf-8")).hexdigest()[:12],
        "producer": "sansheng-write", "producer_version": producer_version(),
        "content_status": "final",
        "source_root": str(d),
        "documents": [
            {"id": "source-md", "path": "定稿.md", "format": "markdown", "sha256": _sha256(d/"定稿.md")},
            {"id": "article", "path": article.relative_to(d).as_posix(), "format": "html",
             "asset_ids": sorted(assets), "source_document_ids": ["source-md"]},
        ],
        "assets": list(assets.values()),
        "media_slots": slots,
        "layout": layout_contract.brief(plan),
        "targets": [target],
    }
    if verify:
        if article.read_text(encoding="utf-8") != body + "\n":
            raise ValueError("交接正文与源稿排版不一致")
        stored = json.loads(spec_path.read_text(encoding="utf-8"))
        if isinstance(stored, dict) and "layout" not in stored and "producer_version" not in stored:
            # 旧包仍逐字段比对原有合同。不能用它证明新加的版式和画幅已经通过。
            del spec["layout"], spec["producer_version"]
            for slot in slots:
                slot.pop("display", None)
                slot.pop("presentation", None)
            print("旧版交接单只核对原有内容。核验新版式请重新渲染和交接。", file=sys.stderr)
        elif isinstance(stored, dict) and re.fullmatch(r"5[.]1[.]\d+", str(stored.get("producer_version"))):
            if "reading" not in (stored.get("layout") or {}):
                spec["producer_version"] = stored["producer_version"]
                spec["layout"].pop("reading")
                for item in spec["layout"]["images"]:
                    item.pop("geometry", None)
                print("按 5.1 旧版范围复核，逐屏及分端记录待核。", file=sys.stderr)
        elif isinstance(stored, dict) and re.fullmatch(r"5[.](?:2|4)[.]\d+", str(stored.get("producer_version"))):
            # 只允许版号差异，原有正文、元数据、版式和实际入口仍逐项比对。
            spec["producer_version"] = stored["producer_version"]
        # 兼容旧单的导读提示和已转为 auto 的播客待办。正文、素材与来源记录仍逐项比对。
        if isinstance(stored, dict) and isinstance(stored.get("layout"), dict):
            # 原单的制图提示可能随作者配置更新。仅在有对应重开记录时沿用旧提示，
            # 绝不替换屏幕位置、来源、图像摘要或本篇有指纹的元数据。
            directions = stored["layout"].get("directions")
            current = spec["layout"]["directions"]
            if (reopened and isinstance(directions, dict) and isinstance(directions.get("devices"), str)
                    and isinstance(current.get("devices"), str)):
                spec["layout"]["directions"] = {**current, "devices": directions["devices"]}
            review = stored["layout"].get("review")
            if isinstance(review, list):
                stored["layout"]["review"] = [
                    "导读待拟，请填写 lead" if note == "导读待拟，填写 lead 或明确关闭" else note
                    for note in review
                    if not (note == "播客待选或制作" and plan["options"].get("podcast") == "auto")]
        if stored != spec:
            raise ValueError("交接单与源稿或素材不一致")
        return spec_path
    out_dir.mkdir(parents=True, exist_ok=True)
    article.write_text(body + "\n", encoding="utf-8")
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return spec_path
