"""把作者指定的正文位置和组件意图带进手工交接。"""
from __future__ import annotations

import re
from html import unescape
from html.parser import HTMLParser

import profile_config as pc


def settings(meta, production):
    defaults = production.get("layout") or {}
    override = meta.get("layout")
    if override is False or meta.get("components") is False:
        return {}
    if override is not None and not isinstance(override, dict):
        raise ValueError("layout 需为映射或 false")
    config = {**defaults, **(override or {})}
    if config.get("theme_card", "framed") not in ("framed", "native"):
        raise ValueError("theme_card 需为 native 或 framed")
    prefixes = config.get("device_alt_prefixes", [])
    if not isinstance(prefixes, list) or not all(isinstance(x, str) and x.strip() for x in prefixes):
        raise ValueError("device_alt_prefixes 需为非空文字的列表")
    if type(config.get("review_emphasis", False)) is not bool:
        raise ValueError("review_emphasis 需为布尔值")
    groups = config.get("device_groups", {})
    if not isinstance(groups, dict):
        raise ValueError("device_groups 需为文件与原屏列表的映射")
    for target, screens in groups.items():
        if not isinstance(target, str) or not target.strip() or not isinstance(screens, list) or len(screens) == 1 or not all(
                isinstance(x, str) and x.strip() for x in screens):
            raise ValueError("每组须提供至少两张原屏，已有成图可填空列表")
    if type(config.get("reading_review", False)) is not bool:
        raise ValueError("reading_review 需为布尔值")
    if config.get("device_fit", "original") not in ("original", "equal_height"):
        raise ValueError("device_fit 需为 original 或 equal_height")
    sources = config.get("device_sources", {})
    if not isinstance(sources, dict) or not all(isinstance(k, str) and k.strip() and isinstance(v, dict)
                                                and isinstance(v.get("origin", k), str) for k, v in sources.items()):
        raise ValueError("device_sources 须按屏幕文件提供来源")
    return config


def selections(source):
    """只取正文段落，排除标题、示例代码和模板。普通加粗也是作者选择。"""
    import md_render
    md = md_render._markdown_it()("commonmark", {"html": True}).enable(["table", "strikethrough"])
    tokens = md.parse(md_render.cjk_friendly_emphasis(source))
    palette = pc.colors()
    picks, chapter = [], 0
    for i, token in enumerate(tokens):
        if token.type == "heading_open" and token.tag == "h2":
            chapter += 1
        if token.type != "inline" or token.level != 1 or tokens[i-1].type != "paragraph_open":
            continue
        stack = []
        for part in token.children or []:
            if part.type in ("text", "code_inline"):
                for row in stack:
                    row["text"] += part.content
            if part.type == "strong_open" or part.type == "html_inline" and re.match(r"<(?:mark\b|strong>)", part.content, re.I):
                secondary = re.search(r"""\bclass=["'][^"']*(?:2|sub)""", part.content)
                color = ((palette.get("secondary") or "#7FB0C4") if secondary
                         else (palette.get("primary") or "#2F6F8F"))
                stack.append(dict(line=token.map[0]+1, chapter=chapter, text="", color=color))
            if stack and (part.type == "strong_close" or
                          part.type == "html_inline" and part.content.lower() in ("</mark>", "</strong>")):
                row = stack.pop()
                if row["text"].strip():
                    picks.append(row)
    return picks


class _ColoredText(HTMLParser):
    """读取正文段落中明确带色的文字，忽略标题、代码示例和外围组件。"""
    def __init__(self):
        super().__init__()
        self.parts = []
        self.stack = []
        self.chapter = 0

    def handle_comment(self, data):
        if data.strip().startswith("PART_H2_STYLE:"):
            self.chapter += 1

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.stack = [None]
            self.parts.append((self.chapter, []))
        elif self.stack and tag in ("strong", "span", "em", "b"):
            color = re.search(r"(?:^|;)\s*color\s*:\s*([^;]+)", dict(attrs).get("style") or "", re.I)
            self.stack.append(color[1].strip().lower() if color else self.stack[-1])

    def handle_data(self, data):
        if self.stack and self.stack[-1] and data.strip():
            self.parts[-1][1].append((self.stack[-1], re.sub(r"\s+", "", data)))
        elif self.stack and data.strip():
            self.parts[-1][1].append((None, data))

    def handle_endtag(self, tag):
        if tag == "p":
            self.stack = []
        elif len(self.stack) > 1 and tag in ("strong", "span", "em", "b"):
            self.stack.pop()


def audit(body, plan):
    if body.count("<!-- PART_H2_STYLE:") != len(plan["headings"]) or (
            body.count("<!-- TIMELINE_H3_STYLE -->") != len(plan["subheadings"])):
        raise ValueError("章节或分项与源稿不一致")
    for subtitle in plan["subtitles"]:
        if subtitle and str(subtitle) not in unescape(re.sub("<[^>]+>", "", body)):
            raise ValueError("章节副题缺失")
    if plan["emphasis"]:
        parser = _ColoredText()
        parser.feed(body)
        runs = []
        for chapter, parts in parser.parts:
            for color, text in parts:
                if runs and runs[-1][:2] == (chapter, color):
                    runs[-1] = (chapter, color, runs[-1][2] + text)
                else:
                    runs.append((chapter, color, text))
            runs.append((chapter, None, ""))
        cursor = 0
        for pick in plan["emphasis"]:
            key = (pick["chapter"], pick["color"].lower())
            needle = re.sub(r"\s+", "", pick["text"])
            while cursor < len(runs):
                chapter, color, text = runs[cursor]
                if (chapter, color) == key and needle in text:
                    runs[cursor] = (chapter, color, text.partition(needle)[2])
                    break
                cursor += 1
            else:
                raise ValueError(f"正文第 {pick['line']} 行重点文字或主题色丢失")
    for image in plan["images"]:
        if image.get("role") == "device_group":
            from urllib.parse import unquote
            tags = [m[0] for m in re.finditer(r"""<img\b[^>]*?\bsrc=["']([^"']+)["'][^>]*>""", body, re.I)
                    if unquote(unescape(m[1])).removeprefix("./") == image["path"]]
            # 旧稿保留白色外底，新稿用透明背景露出 PNG 外角。
            if not tags or any("border-radius:" not in t or not (
                    "background:#fff" in t or "background:transparent;border:0;box-shadow:none" in t)
                    for t in tags):
                raise ValueError("并排图外框样式缺失：" + image["path"])


def brief(plan):
    """随包保留交接者须对照的项目，平台证据另收。"""
    return {key: plan[key] for key in ("reading", "headings", "subheadings", "subtitles", "lead", "lead_content",
                                        "hero", "cover", "emphasis", "card", "review", "tail")} | {
        "directions": plan["visual"].get("directions", {}),
        "images": [i for i in plan["images"] if i.get("role")],
        "recommendations": [r["link"] for r in plan["recommendations"]],
    }
