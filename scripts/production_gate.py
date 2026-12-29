"""按作者与本篇模式核对交付约定。开关只控制制作，不能代替作者批准。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import json
import re

import profile_config as pc

LABELS = {
    "cover": "封面", "lead": "导读", "hero": "导读配图", "subtitles": "章节副标题",
    "images": "正文配图", "captions": "图注或替代文字", "tail": "尾图", "theme": "主题曲",
    "song_cover": "歌封", "podcast": "播客", "video": "视频", "mv": "MV",
    "recommend": "推荐阅读", "card": "名片",
}
COVER_RECORD = "过程记录/sansheng-image-cover.json"


def defaults(meta):
    profile = pc.brand().get("production") or {}
    mode = meta.get("mode") or "essay"
    return {**(profile.get("defaults") or {}), **((profile.get("modes") or {}).get(mode) or {})}


def preferred(meta):
    return {key for key, value in defaults(meta).items() if value == "prefer"}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _approved(entry):
    if not isinstance(entry, dict) or entry.get("by") != "author":
        return False
    for key in ("quote", "reason"):
        value = entry.get(key)
        if not _text(value) or len(re.sub(r"\s+", "", value)) < 6:
            return False
        # 格式与明显占位可检查，原话真伪需要人核对。
        words = re.sub(r"[\W_]+", "", value)
        if not words or words.isdecimal() or re.fullmatch(
                r"(?:作者|本人|决定|本篇|这篇|本次)*(?:不需要|不用|无需|不做|跳过|关闭)(?:主题曲|歌封|封面|播客)?了?", words):
            return False
    stamp = str(entry.get("date"))
    try:
        day = date.fromisoformat(stamp)
    except ValueError:
        return False
    return day.isoformat() == stamp and day <= datetime.now(timezone(timedelta(hours=8))).date()


def _digest(value):
    return isinstance(value, str) and bool(re.fullmatch("[a-f0-9]{64}", value))


def _make_receipt(row, digest):
    generation = row.get("generation")
    pixels = row.get("pixel_check")
    return (row.get("status") in ("pending_visual_review", "passed")
            and row.get("visual_review") not in ("failed", "rejected")
            and _text(row.get("id")) and _text(row.get("final")) and row.get("final_sha256") == digest
            and isinstance(generation, dict) and _text(generation.get("provider"))
            and (_text(generation.get("model")) or
                 (generation.get("provider") == "codex_builtin" and generation.get("model", "") is None))
            and _digest(generation.get("raw_sha256"))
            and isinstance(pixels, dict) and pixels.get("passed") is True and not pixels.get("problems"))


def _derived_cover(d, data, cover, digest):
    """路径只在稿内解析。生成日志的 out 可能指向旧工作区，只核对原图文件名。"""
    from article_plan import local_path, sha256
    files, steps = data.get("files"), data.get("steps")
    if (data.get("source") != "sansheng-image" or data.get("derived") is not True
            or not isinstance(files, dict) or not isinstance(steps, list) or len(steps) != 2
            or not all(isinstance(step, dict) for step in steps)
            or [step.get("op") for step in steps] != ["resize", "brand"]):
        return False

    verified = {}

    def checked(ref):
        if not _text(ref) or not _digest(files.get(ref)):
            raise ValueError("派生记录缺少路径或文件摘要")
        if ref in verified:
            return verified[ref]
        path = d/local_path(d, ref)
        if not path.is_file() or not path.stat().st_size or sha256(path) != files[ref]:
            raise ValueError("派生记录与文件不一致")
        verified[ref] = path
        return path

    resize, brand = steps
    receipt = json.loads(checked(data.get("receipt")).read_text(encoding="utf-8"))
    raw = checked(resize.get("input"))
    if (not isinstance(receipt, dict) or not all(_text(receipt.get(k)) for k in ("out", "provider", "model", "style"))
            or Path(receipt["out"]).name != raw.name or receipt.get("error") or receipt.get("ok") is False
            or any(k in data and data[k] != receipt[k] for k in ("provider", "model", "style"))):
        return False
    checked(resize.get("output"))
    checked(brand.get("input"))
    checked(brand.get("logo"))
    final = checked(brand.get("output"))
    return (files[resize["output"]] == files[brand["input"]]
            and final == d/cover and data.get("cover", cover) == cover
            and files[brand["output"]] == digest == data.get("sha256", digest))


def _cover_traced(d, meta, cover):
    """按回执内容和当前封面摘要核验，不依赖回执文件名。"""
    from article_plan import local_path, sha256
    ref = meta.get("cover_record", COVER_RECORD)
    if not _text(ref):
        return False
    try:
        path = d / local_path(d, ref)
        if not path.is_file():
            return False
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("status") in ("failed", "pixel_failed"):
            return False
        digest = sha256(d/cover)
        if "derived" in data or "steps" in data:
            return _derived_cover(d, data, cover, digest)
        if "generation" in data:
            return _make_receipt(data, digest)
        if "items" in data:
            if not isinstance(data["items"], list) or data.get("failed") or data.get("source_unchanged") is False:
                return False
            for row in data["items"]:
                if not isinstance(row, dict):
                    continue
                if "generation" in row:
                    if _make_receipt(row, digest):
                        return True
                elif (row.get("status") == "passed" and row.get("ready") is True and _text(row.get("id"))
                      and _text(row.get("image")) and _digest(row.get("prompt_sha256"))
                      and row.get("image_sha256") == digest):
                    return True
            return False
        return (data.get("producer") == "sansheng-image" and data.get("ok") is True
                and all(_text(data.get(key)) for key in ("id", "provider", "model", "image"))
                and data.get("image_sha256") == digest)
    except (ValueError, OSError, RuntimeError):
        return False


def assess(d, meta, plan, layout, captioned, ends_in_image):
    required = preferred(meta)
    if not required:
        return
    lead = plan["lead_content"]
    empty = [key for key in ("line1", "line2", "subtitle") if not _text(lead.get(key))]
    subs = meta.get("part_subtitles")
    if subs is None:
        subs = []
    count = len(plan["headings"])
    slots = plan["media"]
    theme = next((s for s in slots if s["role"] == "theme" and s["kind"] == "audio"), {})

    waivers = meta.get("waivers")
    if waivers is None:
        waivers = {}
    theme_waived = isinstance(waivers, dict) and _approved(waivers.get("theme"))
    if not theme and plan["options"].get("theme") is not True and ("theme" not in required or theme_waived):
        required.discard("song_cover")

    def nonempty(ref):
        return bool(ref and (d/ref).is_file() and (d/ref).stat().st_size)

    ready = {
        "lead": not empty,
        "hero": plan["lead"] and nonempty(plan["hero"]),
        "subtitles": isinstance(subs, list) and len(subs) == count and all(map(_text, subs)),
        "images": plan["images"] and all(i["path"].startswith(("https://", "http://", "data:"))
                                        or nonempty(i["path"]) for i in plan["images"]),
        "captions": all(_text(i.get("caption")) or _text(i["alt"]) for i in captioned),
        "tail": nonempty(plan["tail"]["path"]) if plan["tail"] else ends_in_image,
        "theme": theme,
        "song_cover": nonempty(theme.get("cover")),
        "podcast": any(s["role"] == "podcast" and s["kind"] == "audio" for s in slots),
        "video": any(s["kind"] == "video" for s in slots),
        "mv": any(s["role"] == "mv" and s["kind"] == "video" for s in slots),
        "recommend": plan["recommendations"],
        "card": plan["card"],
    }
    reasons = {
        "lead": "请填写 lead 的 " + "、".join(empty),
        "subtitles": f"part_subtitles 应与 {count} 个 H2 一一对应，每项都要有文字",
    }
    cover = plan["cover"]
    if "cover" in required and nonempty(cover):
        ready["cover"] = _cover_traced(d, meta, cover)
        reasons["cover"] = (f"缺少与当前文件匹配的 sansheng-image 回执（默认 {COVER_RECORD}）。"
                            "请在 article-meta.yaml 用 cover_record 指向稿内 make、batch、raw-batch "
                            "或 generate 派生回执，或由作者本人在 waivers.cover 记录例外")
    gaps, waived, notices = {}, [], []
    for key, label in LABELS.items():
        if key not in required:
            continue
        if isinstance(waivers, dict) and key in waivers and _approved(waivers[key]):
            waived.append(key)
            continue
        if key in plan["disabled"]:
            reason = "本篇已关闭"
        elif not ready.get(key):
            reason = reasons.get(key, "未备齐")
        elif isinstance(waivers, dict) and key not in waivers:
            continue
        else:
            reason = "例外记录无效"
        if not isinstance(waivers, dict) or key in waivers:
            reason += "，waivers 需逐项写明 by: author、date（不晚于北京当天）、原话 quote 和具体原因 reason（各去空白后至少 6 字）"
        gaps[key] = f"{label}（{key}）：{reason}"
    sources = layout.get("device_sources", {})
    for group, refs in layout.get("device_groups", {}).items():
        if any(sources.get(ref, {}).get("kind") == "browser" for ref in refs):
            notices.append(f"{group} 包含浏览器截图（browser），请标明网页来源，勿标为手机实拍或真机截图")
    plan["preferred"] = sorted(required)
    plan["gaps"] = gaps
    plan["waived"] = waived
    plan["notices"] = notices


def issues(plan):
    return [*plan["missing"], *plan.get("gaps", {}).values()]


def summary(plan):
    if not plan or not plan.get("preferred"):
        return []
    lines = ["⚠ " + note for note in plan["notices"]]
    missing = issues(plan)
    if missing:
        lines += [f"⛔ 离约定还差 {len(missing)} 项，暂不能交接或建稿", *("• " + item for item in missing)]
        if plan["gaps"]:
            lines.append("仅作者本人决定的例外可逐项记入 waivers（by: author、date、quote、reason）")
    return lines
