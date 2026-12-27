"""同一份正文索引供构思、排版和实测使用。语义由作者决定。"""
from __future__ import annotations

import hashlib
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import unquote

import md_render


def compact(text):
    return re.sub(r"\s+|[\u200b\ufeff]", "", text)


def fingerprint(text):
    return hashlib.sha256(compact(text).encode()).hexdigest()


def color(value):
    value = str(value).strip().lower()
    rgb = re.fullmatch(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", value)
    if rgb and max(map(int, rgb.groups())) <= 255:
        return "#" + "".join(f"{int(i):02x}" for i in rgb.groups())
    if re.fullmatch("#[0-9a-f]{3}", value):
        return "#" + "".join(x*2 for x in value[1:])
    return value


def units(source, images):
    from article_plan import MARKER
    import audio_cards
    for role in audio_cards.ROLE_ORDER:
        source = audio_cards.block_pattern(role).sub(lambda m: "\n" * m[0].count("\n"), source)
    parser = md_render._markdown_it()("commonmark", {"html": True}).enable(["table", "strikethrough"])
    tokens = parser.parse(md_render.cjk_friendly_emphasis(source))
    stack = []
    for i, item in enumerate(tokens):
        if item.nesting == 1:
            stack.append(item.tag)
        elif item.nesting == -1:
            stack.pop()
        if item.type == "table_open":
            yield item.map[0]+1, "table", "", []
        if item.type == "hr":
            yield item.map[0]+1, "break", "", []
        if item.type in ("fence", "code_block"):
            yield item.map[0]+1, "code", item.content, []
        if item.type == "html_block" and not item.content.lstrip().startswith("<!--"):
            line = item.map[0]+1
            refs = [x["path"] for x in images if x["line"] == line]
            yield line, "image" if refs else "html", unescape(re.sub("<[^>]*>", "", item.content)), refs
        if item.type != "inline" or not item.map or "table" in stack:
            continue
        if tokens[i-1].tag == "h1":
            continue
        line = item.map[0]+1
        text = "".join(t.content for t in item.children or [] if t.type in ("text", "code_inline"))
        refs = [x["path"] for x in images if x["line"] == line]
        slots = MARKER.findall(text)
        kind = "paragraph"
        if tokens[i-1].type == "heading_open":
            kind = tokens[i-1].tag
        elif slots:
            kind, refs = "media", slots
            text = MARKER.sub("", text)
        elif refs:
            kind = "image"
        elif "blockquote" in stack:
            kind = "quote"
        elif "li" in stack:
            kind = "list"
        elif not compact(text):
            continue
        yield line, kind, text, refs


def _action(raw, source_url, review):
    """只展开作者选择的操作说明。位置沿用文段意图，事实与语义由作者对照。"""
    from datetime import date

    if raw is None or raw is False:
        return None, []
    if not isinstance(raw, dict):
        raise ValueError("layout.action 应为本稿的操作说明或 false")
    facts = {"source_url": source_url}
    for key in ("product", "primary", "search", "exceptions", "entries", "evidence"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            facts[key] = value.strip()
    try:
        facts["as_of"] = date.fromisoformat(str(raw.get("as_of"))).isoformat()
    except ValueError:
        review.append("操作说明缺有效核实日期，回查当前适用范围")
    missing = [k for k in ("product", "primary", "exceptions", "evidence") if k not in facts]
    if source_url and "entries" not in facts:
        missing.append("entries")
    if missing:
        review.append("操作依据待核：" + "、".join(missing))
    intents = []
    for role, name in (("opening", "开头"), ("closing", "文末")):
        part = raw.get(role)
        if not isinstance(part, dict) or not part.get("at"):
            review.append(f"未标明{name}操作说明的位置，单独阅读复核")
            continue
        intents.append(dict(part, action=role, purpose=f"只看{name}，能按自己的设备和条件找到首选操作，辅助入口不误导"))
    review.append(f"按 {facts.get('as_of', '待核日期')} 的依据重新核实渠道、设备和版本，检查入口实际用途")
    return facts, intents


def build(source, images, marks, cfg, slots=(), *, action=None, source_url=""):
    indexed, contents, opening, gaps = [], [], [], []
    start = None
    def close():
        nonlocal start
        if start is not None:
            gaps.append(start)
            start = None

    for line, kind, text, refs in units(source, images):
        picked = [m for m in marks if m["line"] == line]
        cues = [kind] if kind != "paragraph" else []
        if picked:
            cues.append("color")
        if kind == "paragraph" and len(opening) < 2:
            opening.append(line)
        plain = compact(text)
        row = dict(line=line, kind=kind, excerpt=text.strip()[:34], chars=len(plain),
                   sha256=fingerprint(text), cues=cues)
        if refs:
            row["refs"] = refs
            if kind == "image":
                row["descriptions"] = [x.get("caption") or x["alt"] for x in images if x["line"] == line]
            elif kind == "media":
                row["descriptions"] = [s["title"] or s["role"] for s in slots if s["id"] in refs]
        if picked:
            row["marks"] = [dict(text=m["text"], color=m["color"]) for m in picked]
        indexed.append(row)
        contents.append(text.strip())
        if kind != "paragraph":
            close()
            continue
        # 局部着色没有消除段首、段尾的大段连读。按实际词句边界分开累计。
        tail = plain
        for pick in [*picked, None]:
            fragment, _, tail = tail.partition(compact(pick["text"])) if pick else (tail, "", "")
            if fragment:
                start = start or dict(first=line, last=line, paragraphs=0, chars=0)
                start["last"] = line
                start["paragraphs"] += 1
                start["chars"] += len(fragment)
            if pick:
                close()
    close()
    spans, review = [], []
    def locate(key):
        if type(key) is int:
            hits = [i for i, unit in enumerate(indexed) if unit["line"] == key]
        elif isinstance(key, str) and compact(key):
            needle = compact(key)
            hits = [i for i, s in enumerate(contents) if needle in compact(s) or key in indexed[i].get("refs", [])]
        else:
            raise ValueError("意图锚点需用原文片段、素材位置或行号")
        if len(hits) == 1:
            return hits[0]
        review.append(f"意图锚点缺失或有重名，重选原文片段或行号：{key}")
    intents = cfg.get("intents", [])
    if not isinstance(intents, list):
        raise ValueError("layout.intents 应为列表")
    facts, actions = _action(action, source_url, review)
    for i, intent in enumerate(intents + actions):
        if not isinstance(intent, dict) or not isinstance(intent.get("purpose"), str) or not intent["purpose"].strip():
            raise ValueError("请说明这个单元想让读者明白什么")
        a = locate(intent.get("at"))
        b = locate(intent["through"]) if "through" in intent else a
        if a is None or b is None:
            continue
        if b < a:
            raise ValueError("意图的结束位置早于开始位置")
        span = indexed[a:b+1]
        if "choice" in intent and not isinstance(intent["choice"], str):
            raise ValueError("意图的 choice 应说明表达方式")
        spans.append(dict(first=span[0]["line"], last=span[-1]["line"], purpose=intent["purpose"],
                          choice=intent.get("choice", ""), cues=list(dict.fromkeys(c for u in span for c in u["cues"]))))
        if i >= len(intents):
            # 单独呈现每处读者能看到的文字。图片说明、链接目标不能充当可见操作。
            lines = [t for t, u in zip(contents[a:b+1], span) if t and u["kind"] not in ("image", "media", "code")]
            side, rest = ("前", a) if intent["action"] == "opening" else ("后", len(indexed)-b-1)
            spans[-1].update(action=intent["action"], text=lines, outside=rest)
            review.append(f"{intent['purpose']}（第 {span[0]['line']}–{span[-1]['line']} 行，{side}面另有 {rest} 个正文单元）")
            if not lines:
                review.append(f"第 {span[0]['line']} 行起缺少可单独阅读的操作文字")
            if facts.get("search") and not any(facts["search"] in t for t in lines):
                review.append(f"第 {span[0]['line']} 行起未找到指定搜索名，核对原样拼写与可见位置")
    if cfg.get("reading_review"):
        if opening and not actions:
            review.append("开篇行 " + "、".join(map(str, opening)) + "，核对读者能否把握主意和下一步，叙事可先入场")
        if gaps:
            g = max(gaps, key=lambda x: x["chars"])
            review.append(f"连续正文最长处在第 {g['first']}–{g['last']} 行，按意思检查节奏、停顿和可用证据，也可保留连读")
    pending_sources, other_sources = [], []
    for image in images:
        if image.get("role") != "device_group":
            continue
        captures = image.get("geometry", {}).get("sources", [])
        if not captures or not all(row["traced"] for row in captures):
            pending_sources.append(image["line"])
        elif any(row["kind"] != "device" for row in captures):
            other_sources.append(image["line"])
    if pending_sources:
        review.append(f"第 {pending_sources} 行原屏来源待核，不能只从中间图确认比例")
    if other_sources:
        review.append(f"第 {other_sources} 行含非实体设备截图，说明真实采集环境")
    result = dict(opening=opening, units=indexed, spans=spans, plain_runs=gaps, review=review)
    if facts:
        result["action"] = facts
    return result


class _Rendered(HTMLParser):
    """从实际 HTML 收集按顺序出现的正文、颜色、图片与可观察结构。"""
    def __init__(self):
        super().__init__()
        self.text, self.colors, self.images, self.elements = [], [], [], []
        self.stack = []
        self.pos = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "img":
            self.images.append((self.pos, unquote(attrs.get("src") or attrs.get("data-local-path") or "").removeprefix("./")))
        if tag in ("p", "section", "span", "strong", "em", "a", "b", "li", "blockquote", "h2", "h3", "code"):
            match = re.search(r"(?:^|;)\s*color\s*:\s*([^;]+)", attrs.get("style") or "", re.I)
            self.stack.append((tag, color(match[1]) if match else (self.stack[-1][1] if self.stack else None)))
        if tag in ("hr", "table"):
            self.elements.append((self.pos, tag))

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_data(self, data):
        s = compact(data)
        self.text.append(s)
        self.colors.extend([self.stack[-1][1] if self.stack else None] * len(s))
        self.pos += len(s)


def rendered(source, body, plan):
    """允许定制组件改写。无法精确定位时保留待核，不凭行号推断已显示。"""
    from article_plan import marker
    parser = _Rendered()
    parser.feed(body)
    stream = "".join(parser.text)
    cursor, found, pending = 0, [], []
    images = iter(parser.images)
    image = next(images, None)
    elements = iter(parser.elements)
    element = next(elements, None)
    for line, kind, text, refs in units(source, plan["images"]):
        matched = False
        if kind == "image":
            for ref in refs:
                while image and (image[0] < cursor or image[1] != ref):
                    image = next(images, None)
                if not image:
                    break
                cursor = image[0]
                image = next(images, None)
            else:
                matched = True
        elif kind in ("table", "break"):
            while element and element[0] < cursor:
                element = next(elements, None)
            if element and element[1] == ("hr" if kind == "break" else "table"):
                cursor = element[0]
                element = next(elements, None)
                matched = True
        else:
            value = compact(marker(refs[0]) if kind == "media" else text)
            pos = stream.find(value, cursor) if value else -1
            if pos >= 0:
                matched = True
                cursor = pos + len(value)
                offset = pos
                for m in (m for m in plan["emphasis"] if m["line"] == line):
                    exact = compact(m["text"])
                    loc = stream.find(exact, offset, cursor)
                    while loc >= 0 and any(c != color(m["color"]) for c in parser.colors[loc:loc+len(exact)]):
                        loc = stream.find(exact, loc+1, cursor)
                    if loc < 0:
                        raise ValueError(f"第 {line} 行重点文字未在对应段落保留主题色")
                    offset = loc+len(exact)
        (found if matched else pending).append(line)
    sections = [dict(first=span["first"], last=span["last"],
                     pending=[line for line in pending if span["first"] <= line <= span["last"]])
                for span in plan["reading"]["spans"]]
    return {"matched": found, "pending": pending, "spans": sections}
