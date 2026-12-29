#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""image_tools.py -- 纯 Python 图片处理与 sansheng-image 调度。

职责：
  1. 成品提示词的直接出图：读取 JSON 计划（jobs: [{id, prompt, aspect, out, refs?}]），
     统一交同级 sansheng-image 的 `sb.py raw-batch`。用哪个服务、是否走批量折扣、额度冷却，
     都由 sansheng-image 自己的配置决定，这里不重复判断。
  2. 品牌水印与微信压缩（纯 Python Pillow，取代 27.8 MB add_logo.js + jimp）：
       - 自动将 .webp / .avif 转为微信支持的 PNG/JPG；
       - 转换或压缩后换了扩展名时，原图移到 过程记录/原图/，并同步改 定稿.md 里的引用；
       - 按 profile 品牌 Logo（brand/logo.png 或 logo-black.png）在右下角半透明合成；
       - 自动跳过封面、二维码、白名单截图与已加水印标记；
       - 压缩至微信正文图片预算内（默认 <= 980 KB，长边 <= 1600 px）。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
DEFAULT_MAX_BYTES = 980 * 1024
DEFAULT_MAX_EDGE = 1600
SKIP_WATERMARK_STEMS = ("cover", "qrcode", "qr", "logo", "音乐封面", "播客封面", "bgm-cover", "podcast-cover")


def find_sansheng_image_sb() -> Path | None:
    """定位同级 sansheng-image 的 scripts/sb.py（优先环境变量，再找兄弟目录）。"""
    env = os.environ.get("SANSHENG_IMAGE_DIR", "").strip()
    candidates = []
    if env:
        candidates.append(Path(env) / "scripts" / "sb.py")
    candidates.append(SKILL_ROOT.parent / "sansheng-image" / "scripts" / "sb.py")
    for c in candidates:
        if c.is_file():
            return c.resolve()
    return None


def _size_for_aspect(aspect: str, long_edge: int = 1536) -> str:
    """画幅比例 → 边长为 16 倍数的像素尺寸。"""
    try:
        w, h = (float(x) for x in aspect.split(":"))
        if w <= 0 or h <= 0:
            raise ValueError
    except ValueError:
        raise ValueError(f"画幅写法应为「宽:高」，收到：{aspect!r}") from None
    if w == h:
        return "1024x1024"
    scale = long_edge / max(w, h)
    return "x".join(str(max(16, round(v * scale / 16) * 16)) for v in (w, h))


def dispatch_image_plan(
    plan_path: Path,
    *,
    article_dir: Path,
    batch_threshold: int | None = None,
    directions: dict | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """把图片计划委派给 sansheng-image；batch_threshold 仅在显式指定时覆盖它的配置。"""
    if not plan_path.is_file():
        raise FileNotFoundError(f"找不到配图计划：{plan_path}")
    data = json.loads(plan_path.read_text(encoding="utf-8"))
    jobs = data.get("jobs") if isinstance(data, dict) else data
    if not isinstance(jobs, list) or not jobs:
        raise ValueError("配图计划 jobs 必须为非空列表")

    sb = find_sansheng_image_sb()
    if sb is None:
        raise FileNotFoundError("未找到同级 sansheng-image/scripts/sb.py（可设置 SANSHENG_IMAGE_DIR）")

    # 归一化输出路径到文章目录
    normalized_jobs: list[dict[str, Any]] = []
    for i, job in enumerate(jobs, 1):
        if not isinstance(job, dict) or not str(job.get("prompt") or "").strip():
            raise ValueError(f"第 {i} 项配图任务缺少 prompt")
        out_raw = str(job.get("out") or f"素材/fig-{i:02d}.png")
        out_path = Path(out_raw) if Path(out_raw).is_absolute() else (article_dir / out_raw)
        if not dry_run:
            out_path.parent.mkdir(parents=True, exist_ok=True)
        role = job.get("role") or job.get("id")
        note = (directions or {}).get(role)
        prompt = str(job["prompt"]).strip()
        if note and job.get("use_direction", True):
            prompt += "\n" + str(note)
        entry = {
            "id": str(job.get("id") or f"fig-{i:02d}"),
            "prompt": prompt,
            "aspect": str(job.get("aspect") or "16:9"),
            "out": str(out_path.resolve()),
        }
        # OpenAI 族只认 size、不看 aspect；两个都给，换服务时画幅才不会变成方图。
        entry["size"] = str(job.get("size") or _size_for_aspect(entry["aspect"]))
        if job.get("refs"):
            entry["refs"] = [str((article_dir / r).resolve() if not Path(r).is_absolute() else Path(r)) for r in job["refs"]]
        normalized_jobs.append(entry)

    batch_file = article_dir / "过程记录" / "image-batch-jobs.json"
    cmd = [sys.executable, str(sb), "raw-batch", "--jobs-file", str(batch_file)]
    if batch_threshold is not None:
        cmd += ["--threshold", str(batch_threshold)]
    if dry_run:
        return {"mode": "raw-batch", "count": len(normalized_jobs), "command": cmd, "jobs": normalized_jobs}
    batch_file.parent.mkdir(parents=True, exist_ok=True)
    batch_file.write_text(json.dumps(normalized_jobs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, text=True)
    missing = [j["id"] for j in normalized_jobs if not Path(j["out"]).is_file()]
    if proc.returncode != 0 or missing:
        raise RuntimeError(f"sansheng-image 出图未完成（退出码 {proc.returncode}，缺 {missing or '无'}）：{proc.stdout.strip()[-800:]}")
    import checks, production_gate
    meta = checks._load_meta(article_dir)
    if "cover" in production_gate.preferred(meta):
        _save_cover_record(article_dir.resolve(), meta, normalized_jobs, proc.stdout)
    return {"mode": "raw-batch", "count": len(normalized_jobs), "outputs": [j["out"] for j in normalized_jobs]}


def _save_cover_record(d, meta, jobs, stdout):
    """只认 sb.py raw-batch 实际返回的成功项。计划、旧文件和 dry-run 不能产生回执。"""
    import article_plan as ap
    from production_gate import COVER_RECORD
    cover = ap.cover_path(d, meta)
    if not cover:
        return
    output = str(d / cover)
    ids = {job["id"] for job in jobs if job["out"] == output}
    if not ids:
        return
    try:
        result = json.loads(stdout)
    except ValueError:
        return
    if not isinstance(result, dict) or result.get("ok") is not True or not isinstance(result.get("items"), list):
        return
    for row in result["items"]:
        if (isinstance(row, dict) and row.get("ok") is True and row.get("out") == output
                and isinstance(row.get("id"), str) and row["id"] in ids):
            receipt = {key: row.get(key) for key in ("id", "provider", "model", "ok")}
            receipt.update(producer="sansheng-image", image=cover, image_sha256=ap.sha256(d/cover))
            dest = d / ap.local_path(d, COVER_RECORD)
            dest.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            return


def _find_logo(profile_dir: Path) -> Path | None:
    for rel in ("brand/logo-black.png", "brand/logo.png"):
        p = profile_dir / rel
        if p.is_file():
            return p
    return None


def _should_skip_watermark(img_path: Path) -> bool:
    low = img_path.stem.lower()
    if any(tok in low for tok in SKIP_WATERMARK_STEMS):
        return True
    # 原始作者截图子目录（如 素材/作者素材/）默认不加水印，保留真实界面原貌
    return "作者素材" in img_path.parts or "看板" in img_path.parts


def apply_watermark_pillow(img_path: Path, logo_path: Path, *, opacity: float = 0.22, width_ratio: float = 0.14) -> bool:
    """用纯 Python Pillow 在右下角叠加半透明品牌水印（幂等标记写入 PNG/JPEG 旁路或尺寸检查）。"""
    from PIL import Image

    with Image.open(img_path) as base_im:
        base = base_im.convert("RGBA")
        w, h = base.size
        if w < 240 or h < 160:
            return False
        with Image.open(logo_path) as logo_im:
            logo = logo_im.convert("RGBA")
            target_w = max(48, min(180, int(w * width_ratio)))
            target_h = max(16, int(logo.height * (target_w / max(1, logo.width))))
            logo = logo.resize((target_w, target_h), Image.Resampling.LANCZOS)
            r, g, b, a = logo.split()
            a = a.point(lambda px: int(px * opacity))
            logo = Image.merge("RGBA", (r, g, b, a))
            pad = max(14, int(min(w, h) * 0.025))
            pos = (w - target_w - pad, h - target_h - pad)
            layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
            layer.paste(logo, pos, logo)
            merged = Image.alpha_composite(base, layer)

        suffix = img_path.suffix.lower()
        if suffix in (".jpg", ".jpeg"):
            merged.convert("RGB").save(img_path, "JPEG", quality=88, optimize=True)
        else:
            merged.save(img_path, "PNG", optimize=True)
    return True


def compress_for_wechat(
    img_path: Path,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_edge: int = DEFAULT_MAX_EDGE,
) -> Path:
    """将图片转换为微信兼容格式并压缩到 max_bytes 内；若为 .webp/.avif 自动转为 .png/.jpg。"""
    from PIL import Image

    ext = img_path.suffix.lower()
    if ext == ".gif":
        return img_path  # GIF 动图不动帧

    out_path = img_path
    converted = False
    if ext in (".webp", ".avif"):
        out_path = img_path.with_suffix(".jpg")
        converted = True

    with Image.open(img_path) as im:
        im.load()
        w, h = im.size
        needs_resize = max(w, h) > max_edge
        if needs_resize:
            scale = max_edge / float(max(w, h))
            im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)

        if not converted and not needs_resize and img_path.stat().st_size <= max_bytes:
            return img_path

        if out_path.suffix.lower() == ".png":
            im.save(out_path, "PNG", optimize=True)
            if out_path.stat().st_size <= max_bytes:
                return out_path
            out_path = out_path.with_suffix(".jpg")
        rgb = im.convert("RGB")
        for q in (88, 82, 75, 68, 60):
            rgb.save(out_path, "JPEG", quality=q, optimize=True, progressive=True)
            if out_path.stat().st_size <= max_bytes:
                break
    return out_path


def _is_cover(path: Path) -> bool:
    return path.stem.lower() in {"cover", "音乐封面", "播客封面", "bgm-cover", "podcast-cover"}


def _retire_original(article_dir: Path, old: Path, new: Path) -> None:
    """换扩展名后收起原图并改正文引用，避免下次重跑又拿原图覆盖已加水印的成品。"""
    keep = article_dir / "过程记录" / "原图" / old.relative_to(article_dir)
    keep.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(old), str(keep))
    md = article_dir / "定稿.md"
    if not md.is_file():
        return
    text = md.read_text(encoding="utf-8")
    before, after = (p.relative_to(article_dir).as_posix() for p in (old, new))
    updated = text
    for src, dst in {before: after, quote(before): quote(after)}.items():
        updated = updated.replace(f"]({src}", f"]({dst}").replace(f"](./{src}", f"](./{dst}")
        updated = updated.replace(f'"{src}"', f'"{dst}"')
    if updated != text:
        md.write_text(updated, encoding="utf-8")


def process_article_images(
    article_dir: Path,
    *,
    profile_dir: Path | None = None,
    watermark: bool = True,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> dict[str, Any]:
    """扫描文章 素材/ 下全部静态图：可选加水印 + 微信兼容压缩。"""
    article_dir = Path(article_dir).resolve()
    assets_dir = article_dir / "素材"
    if not assets_dir.is_dir():
        return {"processed": 0, "watermarked": 0, "converted": [], "files": []}

    logo = _find_logo(profile_dir) if (watermark and profile_dir) else None
    marker_file = Path(article_dir) / "过程记录" / ".watermarked.json"
    done_set: set[str] = set()
    if marker_file.is_file():
        try:
            done_set = set(json.loads(marker_file.read_text(encoding="utf-8")))
        except Exception:
            done_set = set()

    processed, watermarked = 0, 0
    converted: list[tuple[str, str]] = []
    files: list[str] = []

    import checks, layout_contract, profile_config
    import article_plan, production_gate
    article_meta = checks._load_meta(article_dir)
    cfg = layout_contract.settings(article_meta, profile_config.brand().get("production") or {})
    groups = cfg.get("device_groups", {})
    protected = {str((article_dir / name).resolve()) for target, refs in groups.items() for name in [target, *refs]}
    if "cover" in production_gate.preferred(article_meta):
        protected.add(str(article_dir / article_plan.cover_path(article_dir, article_meta)))
    for ref, meta in cfg.get("device_sources", {}).items():
        protected.update(str((article_dir/name).resolve()) for name in (ref, meta.get("origin", ref)))
    for p in sorted(assets_dir.rglob("*")):
        if str(p.resolve()) in protected:
            continue
        if not p.is_file() or p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".avif"):
            continue
        rel = p.relative_to(article_dir).as_posix()
        if _is_cover(p) and p.suffix.lower() not in (".webp", ".avif"):
            continue  # 封面走素材接口，上限与正文图不同，保留原尺寸
        new_p = compress_for_wechat(p, max_bytes=max_bytes)
        if new_p != p:
            _retire_original(article_dir, p, new_p)
            converted.append((rel, new_p.relative_to(article_dir).as_posix()))
            p = new_p
            rel = p.relative_to(article_dir).as_posix()
        if logo and not _should_skip_watermark(p) and rel not in done_set:
            if apply_watermark_pillow(p, logo):
                watermarked += 1
                small = compress_for_wechat(p, max_bytes=max_bytes)
                if small != p:
                    _retire_original(article_dir, p, small)
                    converted.append((rel, small.relative_to(article_dir).as_posix()))
                    rel = converted[-1][1]
                done_set.add(rel)
        processed += 1
        files.append(rel)

    if done_set:
        marker_file.parent.mkdir(parents=True, exist_ok=True)
        marker_file.write_text(json.dumps(sorted(done_set), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {"processed": processed, "watermarked": watermarked, "converted": converted, "files": files}
