"""从可编辑正文、元数据、作者偏好与本地材料计算本篇计划。无网络或生成副作用。"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from html import unescape
from urllib.parse import unquote

import audio_cards
import device_groups
import layout_contract
import reading_flow
import media_display
import generate_recommend_html as rec
import music_manifest
import profile_config as pc
import production_gate as gate

MARKER = re.compile(r"【发布媒体:([a-zA-Z0-9][a-zA-Z0-9_-]{0,95})】")
VIDEO = {".mp4", ".mov", ".m4v", ".webm"}
AUDIO = {".mp3", ".m4a", ".wav", ".aac", ".ogg", ".flac"}
IMAGE = {".png", ".jpg", ".jpeg", ".gif"}
OPTIONS = {"lead", "subtitles", "hero", "theme", "song_cover", "podcast", "video", "mv",
           "images", "captions", "tail", "recommend", "card", "cover"}


def marker(key):
    return f"【发布媒体:{key}】"


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def options(meta):
    values = gate.defaults(meta)
    for legacy, name in (("music_enabled", "theme"), ("podcast_enabled", "podcast")):
        if meta.get(legacy) is not None:
            values[name] = meta[legacy]
    if meta.get("components") is False:
        return dict.fromkeys(OPTIONS, False)
    overrides = meta.get("components") or {}
    if not isinstance(overrides, dict):
        raise ValueError("components 需为映射或 false")
    values.update({k: v for k, v in overrides.items() if v is not None})
    for k, v in values.items():
        if k not in OPTIONS or (not isinstance(v, bool) and v not in ("prefer", "auto", None)):
            raise ValueError(f"未知组件或开关值：{k}={v!r}")
    return {k: v for k, v in values.items() if v is not None}


def local_path(d, ref):
    path = (d / str(ref)).resolve()
    if not path.is_relative_to(d):
        raise ValueError(f"素材越出文章目录：{ref}")
    return path.relative_to(d).as_posix()


def cover_path(d, meta):
    cover = str(meta.get("cover") or "").strip()
    if not cover or (cover == "素材/cover.png" and not (d/cover).is_file()):
        cover = next((f for f in ("素材/cover.png", "素材/cover.jpg", "cover.png", "cover.jpg") if (d/f).is_file()), "")
    return local_path(d, cover) if cover else ""


def _theme(d, meta):
    local = meta.get("local_theme")
    if local:
        return dict(path=local.get("audio"), title=local.get("title"), cover=local.get("cover"))
    file = music_manifest.process_file(d, music_manifest.MUSIC_MANIFEST_FILE)
    if not file.is_file():
        return {}
    raw = json.loads(file.read_text(encoding="utf-8"))
    if "audio_file" in raw:
        return dict(path=raw["audio_file"], title=raw.get("title"), cover=raw.get("cover_file"),
                    sha256=raw.get("audio_sha256"))
    item, errors = music_manifest.validate_music_manifest(d)
    if errors or not item:
        raise ValueError("主题曲清单无效：" + "，".join(errors))
    return dict(path=item.relative_path, title=item.title, sha256=item.sha256)


def recommendations(d, meta):
    manual = meta.get("local_recommend")
    if not manual:
        return rec.select_recent(exclude=meta.get("wechat_url") or "")
    rows = []
    for item in manual:
        cover = item.get("cover") or ""
        if cover and not cover.startswith(("http://", "https://")):
            cover = str(d / local_path(d, cover))
        rows.append(dict(title=item.get("title"), link=item.get("url") or item.get("link"),
                         cover=cover, date=str(item.get("published") or "")))
    return rec.select_recent(rows, manual=True)


def visual_plan(meta):
    if meta.get("components") is False or meta.get("visual") is False:
        return {}
    source = pc.visual_config()
    profile = {k: source[k] for k in ("stylebook", "brief", "directions") if k in source}
    for name, value in (meta.get("visual") or {}).items():
        if isinstance(value, dict):
            profile[name] = {**(profile.get(name) or {}), **value}
        elif value is not None:
            profile[name] = value
    return profile


def _image_errors(d, images, cover, hero, tail):
    """已选本地文件必须能实际解码。无文件的制作待办仍由计划单独处理。"""
    refs = [("封面", cover), ("导读图", hero), ("尾图", (tail or {}).get("path"))]
    refs.extend(("正文图", i["path"]) for i in images)
    checked, errors = set(), []
    for label, ref in refs:
        if not ref or ref.startswith(("http://", "https://", "data:")):
            continue
        path = d / local_path(d, ref)
        if path in checked or not path.is_file():
            continue
        checked.add(path)
        try:
            from PIL import Image
        except ImportError:
            raise RuntimeError("检查本地图片需要 Pillow") from None
        try:
            if not path.stat().st_size:
                errors.append(f"{label}为空文件：{ref}")
                continue
            with Image.open(path) as image:
                image.verify()
            with Image.open(path) as image:
                image.load()
        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
            errors.append(f"{label}无法解码：{ref}")
    return errors


def _ends_in_image(tokens, lines, images):
    if not images:
        return False
    last = images[-1]
    # 只跳过已识别且独占最后一行的图注，后面不能还有段落、链接或别的内容。
    suffix = "\n".join(lines[last["line"]:]).strip()
    caption = last.get("caption") and re.fullmatch(r"<(section|figcaption|small|p)\b[^>]*>.*?</\1>", suffix)
    final = next((t for t in reversed(tokens) if t.map and t.type != "paragraph_open"
                  and (not caption or t.map[0] < last["line"])), None)
    return bool(final and last["line"] == final.map[0] + 1 and
                ((final.children and final.children[-1].type == "image") or
                 (final.type == "html_block" and re.search(r"<img\b[^>]*>(?:\s*</\w+>)*\s*$", final.content))))


def build(d: Path, meta: dict, text: str | None = None) -> dict:
    d = d.resolve()
    pc.bind_workspace(d)
    if text is None:
        text = (d / "定稿.md").read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError("正文为空")
    opts = options(meta)
    layout = layout_contract.settings(meta, pc.brand().get("production") or {})
    missing, review, disabled = [], [], sorted(k for k, v in opts.items() if v is False)
    def need(name, ready, note):
        if not ready and opts.get(name) in (True, "prefer"):
            (missing if opts[name] is True else review).append(note)

    files = sorted(p.relative_to(d).as_posix() for folder in (d, d/"素材", d/"视频")
                   if folder.is_dir() for p in folder.iterdir()
                   if p.is_file() and p.suffix.lower() in VIDEO | AUDIO | IMAGE)
    def find(stem, extensions):
        hits = [f for f in files if Path(f).stem == stem and Path(f).suffix.lower() in extensions]
        # 首层人工上传镜像与原件内容相同时仍绑定原件，异稿必须显式选择。
        if len(hits) == 2:
            original = next((f for f in hits if "/" in f and Path(f).name in hits), None)
            if original and sha256(d/original) == sha256(d/Path(original).name):
                return original
        return hits[0] if len(hits) == 1 else ""

    import md_render
    _, source = md_render.parse_frontmatter(text)
    tokens = md_render._markdown_it()("commonmark", {"html": True}).enable(["table", "strikethrough"]).parse(source)
    if not any(t.type in ("paragraph_open", "fence", "code_block", "table_open") or
               (t.type == "html_block" and re.sub(r"<!--.*?-->", "", t.content, flags=re.S).strip())
               for t in tokens):
        raise ValueError("缺少正文，只有标题或注释")
    headings = [tokens[i+1].content for i, t in enumerate(tokens) if t.type == "heading_open" and t.tag == "h2"]
    images = [{"path": c.attrGet("src"), "alt": c.content, "line": t.map[0]+1}
              for t in tokens if t.type == "inline" for c in t.children or [] if c.type == "image"]
    for token in tokens:
        if token.type not in ("html_block", "inline") or "<img" not in token.content:
            continue
        for match in re.finditer(r"""<img\b[^>]*?\bsrc=["']([^"']+)["'][^>]*>""", token.content, re.I):
            alt = re.search(r"""alt=["']([^"']*)""", match.group())
            images.append(dict(path=unescape(match.group(1)), alt=alt.group(1) if alt else "", line=token.map[0]+1))
    images.sort(key=lambda i: i["line"])
    for image in images:
        path = unquote(image["path"])
        if not path.startswith(("https://", "http://", "data:")):
            image["path"] = local_path(d, path)
            if not (d/image["path"]).is_file():
                missing.append("正文图缺失：" + path)
    device_groups.annotate(d, images, layout, missing, review)
    for image in images:
        if re.search(r"入口海报|二维码", image["path"] + image["alt"]) and "role" not in image:
            image["role"] = "poster"
    subheadings = [tokens[i+1].content for i, t in enumerate(tokens) if t.type == "heading_open" and t.tag == "h3"]
    emphasis = layout_contract.selections(source)
    chapters = {p["chapter"] for p in emphasis}
    if layout.get("review_emphasis") and (not chapters or
            (len(headings) > 1 and (len(chapters) == 1 or chapters <= {0, len(headings)}))):
        review.append("正文没有标重点，或重点集中在首尾或同一节，通读后由作者选取自然的词句，也可保留原样")
    lines = source.splitlines()
    for image in images:
        following = next((lines[i].strip() for i in range(image["line"], len(lines)) if lines[i].strip()), "")
        if re.match(r"<(?:section|figcaption|small|p)\b", following) and "<img" not in following:
            image["caption"] = unescape(re.sub(r"<[^>]+>", "", following)).strip()
    ids = [m.group(1) for m in MARKER.finditer(source)]
    if len(set(ids)) != len(ids) or source.count("【发布媒体:") != len(ids):
        raise ValueError("媒体标记重复或格式错误，使用唯一的英文标识")
    lead = meta.get("lead") or {}
    if not isinstance(lead, dict):
        raise ValueError("lead 需为映射")
    has_lead = any(lead.get(k) or meta.get("lead_"+k) for k in ("line1", "line2", "subtitle"))
    need("lead", has_lead, "导读待拟，请填写 lead")
    if has_lead and "lead" not in disabled:
        need("lead", lead.get("subtitle") or meta.get("lead_subtitle"), "导读副题待拟")
        need("lead", lead.get("tags") or lead.get("tag1") or meta.get("tags") or meta.get("lead_tag1"), "导读标签待选")
    if headings:
        subs = meta.get("part_subtitles") or []
        need("subtitles", isinstance(subs, list) and len(subs) == len(headings) and all(subs), "核对章节副题与章题的对应关系")
    hero = (lead.get("image") or next((f for f in files if f.startswith("素材/hero")
            and Path(f).suffix.lower() in IMAGE), "")) if "hero" not in disabled and "lead" not in disabled else ""
    if "lead" not in disabled:
        need("hero", hero, "导读配图待选")
    if hero and not (d/local_path(d, hero)).is_file():
        missing.append(f"导读图缺失：{hero}")
    cover = cover_path(d, meta)
    if cover:
        if "cover" not in disabled and not (d/cover).is_file():
            missing.append("封面缺失：" + cover)
    need("cover", cover and (d/cover).is_file(), "封面待选")
    need("images", images, "判断哪里需要插图或真实材料")
    captioned = [i for i in images if not re.search(r"尾图|入口|海报|二维码", i["alt"] + i["path"])]
    if captioned:
        need("captions", all(i.get("caption") or i.get("alt") for i in captioned), "核对图旁说明与替代文字")
    tail = meta.get("tail") if "tail" not in disabled else None
    if isinstance(tail, str):
        tail = {"path": tail}
    if tail and (not isinstance(tail, dict) or not tail.get("path")):
        raise ValueError("尾图缺少 path")
    if tail:
        tail = {**tail, "path": local_path(d, tail["path"])}
        if not (d/tail["path"]).is_file():
            missing.append("尾图缺失：" + tail["path"])
    if tail is None and "tail" not in disabled and find("tail", IMAGE) and not any(i["path"] == find("tail", IMAGE) for i in images):
        tail = {"path": local_path(d, find("tail", IMAGE))}
    ends_in_image = _ends_in_image(tokens, lines, images)
    need("tail", tail or ends_in_image, "检查收尾是否需要场景图或入口")
    image_errors = _image_errors(d, images, cover, hero, tail)
    missing.extend(image_errors)
    if not isinstance(meta.get("media") or {}, dict):
        raise ValueError("media 需为按媒体位置标识索引的映射")
    entries = dict(meta.get("media") or {})
    anchors = list(ids)
    for role in reversed(audio_cards.ROLE_ORDER):
        has_card = audio_cards.marker_count(source, role)
        if has_card > 1:
            raise ValueError("重复音频卡：" + role)
        if role in disabled:
            entries.pop(role, None)
            continue
        if role not in entries:
            row = _theme(d, meta) if role == "theme" else (
                {"path": "dist/podcast/audio.mp3"} if (d/"dist/podcast/audio.mp3").is_file() else {})
            if row:
                entries[role] = row
        if role not in ids and (has_card or role in entries):
            ids.insert(0, role)
        need(role, role in ids, ("主题曲" if role == "theme" else "播客") + "待选或制作")

    slots = []
    for key in ids:
        item = entries.pop(key, {}) or {}
        if isinstance(item, str):
            item = {"path": item}
        if not isinstance(item, dict):
            raise ValueError(f"媒体 {key} 需要路径或映射")
        kind = item.get("kind") or ("audio" if key in audio_cards.ROLE_ORDER else "video")
        role = item.get("role") or (key if key in (*audio_cards.ROLE_ORDER, "mv") else kind)
        if kind not in ("audio", "video") or (key in audio_cards.ROLE_ORDER and kind != "audio"):
            raise ValueError(f"媒体类型无效：{key}")
        if kind in disabled or role in disabled or key in disabled:
            if key in anchors:
                missing.append(f"已关闭的媒体仍有正文锚点：{key}")
            continue
        extensions = VIDEO if kind == "video" else AUDIO
        path = item.get("path") or find(key, extensions)
        path = local_path(d, path) if path else ""
        if not path or Path(path).suffix.lower() not in extensions or not (d/path).is_file() or not (d/path).stat().st_size:
            missing.append(f"媒体 {key} 缺少可用的 {kind} 文件，请填写 media.{key}.path")
        elif item.get("sha256") and sha256(d/path) != item["sha256"]:
            missing.append(f"媒体 {key} 与清单摘要不符")
        poster = item.get("cover") or find("音乐封面" if key == "theme" else "播客封面" if key == "podcast" else key, IMAGE)
        if key == "theme" and "song_cover" in disabled:
            poster = ""
        if poster:
            poster = local_path(d, poster)
            if not (d/poster).is_file() or Path(poster).suffix.lower() not in IMAGE:
                missing.append(f"媒体封面缺失：{poster}")
        if key == "theme":
            need("song_cover", poster, "主题曲歌封待选")
        slot = dict(id=key, role=role, kind=kind, path=path, cover=poster or "",
                    title=item.get("title") or "", inline=key in anchors)
        if kind == "video":
            try:
                slot["display"] = media_display.probe(d/path, item.get("display_ratio"))
            except ValueError as exc:
                missing.append(f"媒体 {key} 显示比例错误：{exc}")
            else:
                if not slot["display"]["ratio"]:
                    review.append(f"媒体 {key} 未能获取源显示比例，请核实后填 display_ratio")
                if poster:
                    size = media_display.cover_size(d/poster)
                    slot["display"]["source_poster"] = size
                    if not size or (slot["display"]["ratio"] and not media_display.matches(size,
                            float(media_display.ratio(slot["display"]["ratio"])))):
                        review.append(f"媒体 {key} 请核对封面方向和裁切")
        elif role == "theme":
            slot["presentation"] = "native" if key in anchors else layout.get("theme_card", "framed")
        if key in anchors:
            index = source.index(marker(key))
            end = index + len(marker(key))
            slot["source"] = {"line": source.count("\n", 0, index) + 1,
                              "before": source[max(index-48, 0):index], "after": source[end:end+48]}
        slots.append(slot)
    if sum("presentation" in s for s in slots) > 1:
        missing.append("主题曲只能绑定一次，其他音频请使用独立角色")
    for key in entries:
        raw = entries[key]
        kind = raw.get("kind", "video") if isinstance(raw, dict) else "video"
        if key in disabled or kind in disabled:
            continue
        missing.append(f"媒体 {key} 缺少正文锚点 {marker(key)}")
    need("video", any(s["kind"] == "video" for s in slots), "视频待选定位置")
    need("mv", any(s["role"] == "mv" for s in slots), "MV 待选定位置")
    recent = recommendations(d, meta) if "recommend" not in disabled else []
    need("recommend", recent, "暂无正式文章可推荐")
    for row in recent:
        ref = row["cover"]
        if not ref or not (ref.startswith(("https://", "http://")) or Path(ref).is_file()):
            review.append("推荐缺图，保留标题链接：" + row["title"])
    card = bool("card" not in disabled and str(pc.identity().get("platform")).lower() == "wechat" and pc.identity().get("biz_id"))
    need("card", card, "关注名片未配置")
    bound = {s["path"] for s in slots}
    candidates = [f for f in files if f not in bound and not any(Path(x).name == f for x in bound)
                  and (("video" not in disabled and Path(f).suffix.lower() in VIDEO)
                       or (not {"theme", "podcast"}.issubset(disabled) and Path(f).suffix.lower() in AUDIO))]
    if meta.get("components") is not False:
        used = {i["path"] for i in images} | {s["cover"] for s in slots} | {hero, cover, (tail or {}).get("path")}
        used.update(r.get("cover") for r in meta.get("local_recommend") or [])
        if "images" not in disabled:
            candidates.extend(f for f in files if f not in used and not any(ref and Path(ref).name == f for ref in used)
                              and Path(f).suffix.lower() in IMAGE
                              and not Path(f).stem.startswith(("logo", "cover")))
    # 只用本稿声明的事实，不能继承作者目录里存放的历史渠道状态。
    action = (meta.get("layout") or {}).get("action") if layout else None
    reading = reading_flow.build(source, images, emphasis, layout, slots, action=action,
                                 source_url=pc.resolve_source_url(meta) if action is not None else "")
    plan = dict(reading=reading,
                options=opts, missing=missing, review=review, disabled=disabled, headings=headings,
                subheadings=subheadings, emphasis=emphasis,
                subtitles=[] if "subtitles" in disabled or not headings else (meta.get("part_subtitles") or []),
                lead_content=({k: lead.get(k) or meta.get("lead_"+k) or (meta.get("tags") if k == "tags" else None)
                               for k in ("line1", "line2", "subtitle", "tags", "tag1", "tag2")}
                              if has_lead and "lead" not in disabled else {}),
                lead=has_lead and "lead" not in disabled, hero=hero, cover=cover, images=images, tail=tail,
                media=slots, candidates=candidates, recommendations=recent, card=card,
                visual=visual_plan(meta))

    if image_errors:
        plan["image_errors"] = image_errors
    gate.assess(d, meta, plan, layout, captioned, ends_in_image)
    return plan


def require_ready(plan, *, readback=False):
    if plan.get("preferred"):
        if gate.issues(plan):
            if not readback or plan["missing"]:
                raise ValueError("\n".join(gate.summary(plan)))
            print("⚠ 仅复核已入草稿箱的原稿，以下缺项仍禁止重新交付。", file=sys.stderr)
            print("\n".join(gate.summary(plan)), file=sys.stderr)
        else:
            for note in plan["notices"]:
                print("⚠ " + note, file=sys.stderr)
    if plan["missing"]:
        raise ValueError("交接缺项：\n" + "\n".join(plan["missing"]))


def audit(body, plan, markdown):
    """对源稿推导的位置与组件逐项对账。允许的媒体占位仅来自计划。"""
    visible = unescape(re.sub(r"<[^>]+>", "", body))
    if MARKER.findall(visible) != [item["id"] for item in plan["media"]]:
        raise ValueError("正文媒体位置与计划不一致")
    if any(s.get("presentation") == "native" for s in plan["media"]) and (
            'data-audio-role="theme"' in body or
            re.search(r"</span>\s*" + re.escape(audio_cards.CARD_COPY["theme"]["title"]) + r"\s*</section>", body)):
        raise ValueError("原生音乐卡旁不能保留配乐框")
    layout_contract.audit(body, plan)
    if plan["card"] and "<mp-common-profile" not in body:
        raise ValueError("缺少名片")
    if plan["lead"] and "LEAD-SECTION-START" not in body:
        raise ValueError("缺少导读")
    pos = 0
    for row in plan["recommendations"]:
        pos = unescape(body).find('href="' + row["link"] + '"', pos)
        if pos < 0:
            raise ValueError("推荐链接或顺序不一致")
        pos += 1
    # 从可编辑源稿构建普通段落、插图、图注与媒体位置的有序证据。
    # 特殊组件、引文、表格由各自渲染器重排，不拿原始语法和展示文本硬比。
    import md_render
    _, source = md_render.parse_frontmatter(audio_cards.strip_audio_cards(markdown))
    md = md_render._markdown_it()("commonmark", {"html": True}).enable(["table", "strikethrough"])
    tokens = md.parse(md_render.cjk_friendly_emphasis(source))
    def image_key(ref):
        return "〔img=" + unquote(unescape(ref)).removeprefix("./") + "〕"

    def image_tag(m):
        return image_key(m.group(1))

    def clean(html):
        html = re.sub(r"""<img\b[^>]*?\bsrc=["']([^"']+)["'][^>]*>""", image_tag, html, flags=re.I)
        return re.sub(r"\s+", "", unescape(re.sub(r"<[^>]*>", "", html)))

    plan["reading"]["rendered"] = reading_flow.rendered(md_render.parse_frontmatter(markdown)[1], body, plan)
    stream = clean(body)
    offset = 0
    def expect(text, label):
        nonlocal offset
        if not text:
            return
        start = stream.find(text, offset)
        if start == -1:
            raise ValueError(f"{label} 与源稿顺序或内容不一致，请核对排版")
        offset = start + len(text)

    for i, t in enumerate(tokens):
        if t.type == "html_block" and not t.content.strip().startswith("<!--"):
            expect(clean(t.content), f"第 {t.map[0]+1} 行的图文")
        if t.type != "inline" or tokens[i-1].type != "paragraph_open" or t.level != 1:
            continue
        if "==" in t.content or re.search(r"https?://", t.content):
            continue
        for child in t.children or []:
            if child.type == "image":
                expect(image_key(child.attrGet("src")), "插图")
            elif child.type in ("text", "code_inline"):
                expect(re.sub(r"\s+", "", child.content), f"第 {t.map[0]+1} 行的正文")
    tail = plan["tail"]
    if tail:
        expect(image_key(tail["path"]), "尾图")
        expect(re.sub(r"\s+", "", tail.get("caption", "")), "尾图说明")
