#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""checks.py -- 确定性防泄底与结构硬检（只拦真事故，零文风干预）。

设计原则：
  - 绝不做文风/词频/句长/加粗数量/形副词比例等主观或 Goodhart 判罚；
  - 只拦截真正会导致线上事故、泄底或微信编辑器崩坏的确定性缺陷：
      1. 空输入 / 缺失正文；
      2. 未清理的草稿占位符与内部批注（<!-- ✏️ 编辑建议 --> / [待补充] / TODO 等）；
      3. AI 抓取与对话残留（utm_source=chatgpt / oai_citation / citeturn 等）；
      4. 中文正文全角破折号 `——`（当 profile 配置 dash_style="--" 时，跳过代码块与 `>` 引文）；
      5. H3 未闭合 `**` 等会破坏 Markdown 渲染的语法硬错；
      6. 正文引用了不存在的本地图片，或微信接口不支持的 .webp / .avif / .svg 格式；
      7. article-meta.yaml 非空 part_subtitles 与正文 H2 数量不对齐。
  - 软提示（不阻断）：正文裸 URL、微信深色模式易发脏的 linear-gradient。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote

WECHAT_UNSUPPORTED_IMG_EXTS = frozenset({".webp", ".avif", ".svg"})

# 1. AI 抓取 / 对话残留（扫全文，含 URL）
_AI_LEFTOVER_RULES: list[tuple[str, str]] = [
    (r"utm_source=(?:chatgpt|claude|perplexity|openai|gemini|copilot)\b", "AI 工具追踪参数 utm_source 残留"),
    (r"\b(?:citeturn\d+|oai_citation|turn\d+search\d+)\b", "AI 对话引用标记残留"),
]

# 2. 未填草稿占位符与内部批注（扫全文）
_PLACEHOLDER_RULES: list[tuple[str, str]] = [
    (r"(?m)^>\s*\*\*AI生图提示词\*\*", "发现内部生图提示块，请确认并移出正文"),
    (r"(?m)^\[(?:品牌头图位置|截图[：:][^\]]*)\]\s*$", "未替换的图片占位符"),
    (r"<!--\s*✏️\s*编辑建议", "未清理的「编辑建议」草稿注释"),
    (r"请主理人在此补充|\[⚠️", "未清理的人类经验插槽占位符"),
    (r"\[(?:INSERT|YOUR\s+\w+|待核实|待补充|待填|占位|插图|TODO|TK)\b[^\]]*\]", "未填写的方括号占位符"),
    (r"\b20\d{2}-XX-XX\b|20\d{2}年X+月|X+月X+日", "未填写的日期占位符"),
]

# 合法属性闭合后只会接空白、「/」或「>」；紧跟其他字符说明值里嵌了未转义的双引号。
_BROKEN_STYLE_RE = re.compile(r'\bstyle\s*=\s*"[^"<>]*"(?=[^\s/>])', re.I)
_SOURCE_STAMP_RE = re.compile(r'<meta name="sansheng-source" content="([0-9a-f]{64})">')
_LAYOUT_META_KEYS = ("lead", "lead_line1", "lead_line2", "lead_subtitle", "lead_tag1", "lead_tag2",
                     "mode", "tags", "part_subtitles", "table_widths", "media", "components", "tail",
                     "local_theme", "local_recommend", "music_enabled", "podcast_enabled", "layout")
_RENDER_STAMP_RE = re.compile(r'<meta name="sansheng-render" content="([0-9a-f]{64})">')
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_BARE_URL_RE = re.compile(r"(?<![\"'=(])https?://[^\s<>)\"']+")


def _mask_non_prose_lines(raw: str) -> list[tuple[int, str, bool]]:
    """返回 [(行号, 行文本, 是否正文行)]；代码块、frontmatter 与 HTML 注释标记为非正文。"""
    lines = raw.splitlines()
    out: list[tuple[int, str, bool]] = []
    in_fm = False
    in_code = False
    in_html_block = False
    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if idx == 1 and s == "---":
            in_fm = True
            out.append((idx, line, False))
            continue
        if in_fm:
            out.append((idx, line, False))
            if s == "---":
                in_fm = False
            continue
        if s.startswith("```"):
            in_code = not in_code
            out.append((idx, line, False))
            continue
        if in_code:
            out.append((idx, line, False))
            continue
        if s.startswith("<!-- SANSHENG-SOURCES") or s.startswith("<!-- SANSHENG-DEEP-READ"):
            in_html_block = True
        is_prose = not in_html_block and not s.startswith("<") and not s.startswith("<!--")
        out.append((idx, line, is_prose))
        if in_html_block and "</section>" in s and s.endswith("</section>"):
            in_html_block = False
    return out


_QUOTED_RE = re.compile(r'“[^”\n]+”|「[^」\n]+」|『[^』\n]+』|"[^"\n]+"|`[^`\n]+`|\]\([^)\n]*\)')


def replace_fullwidth_dashes(text: str) -> str:
    """把正文里的「——」换成「--」；引文行、代码与引号内的原话保持原貌。"""
    out = []
    for _, line, is_prose in _mask_non_prose_lines(text):
        if is_prose and "——" in line and not line.strip().startswith(">"):
            pos, parts = 0, []
            for m in _QUOTED_RE.finditer(line):
                parts += [_dash(line[pos:m.start()]), m.group(0)]
                pos = m.end()
            line = "".join(parts + [_dash(line[pos:])])
        out.append(line)
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


def _dash(segment: str) -> str:
    return re.sub(r"[ \t]*——[ \t]*", " -- ", segment)


def check_markdown(
    text: str,
    *,
    article_dir: Path | None = None,
    meta: dict[str, Any] | None = None,
    dash_style: str = "--",
) -> dict[str, Any]:
    """检查一篇 Markdown 文稿的确定性硬错与提示。"""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(text, str) or not text.strip():
        return {"ok": False, "errors": ["正文为空，无法通过检查"], "warnings": []}

    # 1. AI 残留与未填占位符（扫全文，不跳过 HTML 注释与 URL）
    for pattern, label in _AI_LEFTOVER_RULES + _PLACEHOLDER_RULES:
        for m in re.finditer(pattern, text, re.IGNORECASE):
            ln = text[: m.start()].count("\n") + 1
            errors.append(f"[L{ln}] {label}：「{m.group(0)[:48]}」")

    annotated = _mask_non_prose_lines(text)
    body = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    body = re.sub(r"\A\s*---\s*\n.*?\n---[ \t]*(?:\n|$)", "", body, count=1, flags=re.S)
    if not any(s.strip() and not re.match(r"^\s*(?:#{1,6}(?:\s|$)|[-*_ ]+$)", s)
               for s in body.splitlines()):
        errors.append("正文为空，标题、元数据或注释不能代替正文")
    h2_count = 0

    for ln, line, is_prose in annotated:
        s = line.strip()
        if not is_prose:
            if "linear-gradient(" in line.lower():
                warnings.append(f"[L{ln}] HTML 含 linear-gradient，公众号深色模式可能发脏或弹窗")
            continue

        # 2. H3 未闭合 **
        if s.startswith("### ") and line.count("**") % 2 != 0:
            errors.append(f"[L{ln}] H3 标题存在未闭合 **：{s[:60]}")

        # 3. 统计 H2
        if s.startswith("## "):
            h2_count += 1

        # 4. 全角破折号 —— 检查（跳过 `>` 引文行与行内代码）
        if dash_style == "--" and not s.startswith(">"):
            cleaned = _QUOTED_RE.sub("", line)
            if "——" in cleaned:
                errors.append(f"[L{ln}] 出现全角破折号「——」，请统一改为「--」（check --fix 可自动改）：{s[:50]}")

        # 5. 图片引用存在性与微信格式兼容性
        for m in _MD_IMAGE_RE.finditer(line):
            raw_ref = m.group(1).strip().strip("<>")
            if raw_ref.startswith(("http://", "https://", "data:")):
                continue
            ref_path = unquote(raw_ref)
            ext = Path(ref_path).suffix.lower()
            if ext in WECHAT_UNSUPPORTED_IMG_EXTS:
                errors.append(f"[L{ln}] 图片格式 {ext} 不被微信草稿接口支持（请转 PNG/JPG）：{ref_path}")
            if article_dir is not None:
                cand = (article_dir / ref_path).resolve()
                if not cand.is_file():
                    errors.append(f"[L{ln}] 正文引用了不存在的本地图片：{ref_path}")

        # 6. 正文裸 URL 提示（不阻断）
        no_md_links = re.sub(r"!?\[[^\]]*\]\([^)]*\)", "", line)
        no_inline_code = re.sub(r"`[^`]+`", "", no_md_links)
        if _BARE_URL_RE.search(no_inline_code):
            warnings.append(f"[L{ln}] 正文存在裸 URL，微信端可能破坏段落排版：{s[:60]}")

    # 7. part_subtitles 与 H2 数量对齐（仅当显式填写非空 part_subtitles 时检查）
    if isinstance(meta, dict) and meta.get("components") is not False and (meta.get("components") or {}).get("subtitles") is not False:
        subs = meta.get("part_subtitles") or []
        if isinstance(subs, list) and len(subs) > 0 and len(subs) != h2_count:
            errors.append(
                f"article-meta.yaml 的 part_subtitles 数量（{len(subs)}）与正文 H2 数量（{h2_count}）不一致"
            )

    return {"ok": len(errors) == 0, "errors": errors, "warnings": warnings}


def check_html(html: str) -> dict[str, Any]:
    """检查微信 HTML 的结构完整性与深色模式安全。"""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(html, str) or not html.strip():
        return {"ok": False, "errors": ["HTML 内容为空"], "warnings": []}

    if '<div id="output">' not in html and "<section" not in html:
        errors.append('HTML 缺少正文容器（<div id="output"> 或 <section>）')
    if "<!-- ✏️" in html:
        errors.append("HTML 残留「编辑建议」草稿注释")
    if _BROKEN_STYLE_RE.search(html):
        errors.append("style 属性内存在嵌套双引号（微信编辑器会破坏组件）")
    if "linear-gradient(" in html.lower():
        warnings.append("HTML 含 linear-gradient 渐变背景，微信深色模式可能触发兼容告警或发脏")

    return {"ok": len(errors) == 0, "errors": errors, "warnings": warnings}


def _load_meta(article_dir: Path) -> dict[str, Any]:
    meta_path = article_dir / "article-meta.yaml"
    if not meta_path.is_file():
        return {}
    import yaml
    return yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {}


def layout_fingerprint(article_dir: Path) -> str:
    """定稿正文与会进入排版的元数据的指纹；标题、摘要等不影响 HTML 的字段不计入。"""
    d = Path(article_dir)
    meta = _load_meta(d)
    relevant = {k: meta[k] for k in _LAYOUT_META_KEYS if k in meta}
    h = hashlib.sha256((d / "定稿.md").read_bytes())
    h.update(json.dumps(relevant, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8"))
    return h.hexdigest()


def stamp_html(article_dir: Path) -> None:
    """排版完成后把来源指纹写进 <head>（不进入微信正文），供交付前判断 HTML 是否过期。"""
    p = Path(article_dir) / "定稿.html"
    html = _SOURCE_STAMP_RE.sub("", _RENDER_STAMP_RE.sub("", p.read_text(encoding="utf-8")))
    tag = f'<meta name="sansheng-source" content="{layout_fingerprint(article_dir)}">'
    tag += f'<meta name="sansheng-render" content="{hashlib.sha256(html.encode()).hexdigest()}">'
    p.write_text(html.replace("</head>", f"{tag}</head>", 1), encoding="utf-8")


def html_is_stale(article_dir: Path) -> bool | None:
    """True=定稿改过但没重新排版；None=旧版产物没有指纹，无法判断。"""
    html = (Path(article_dir) / "定稿.html").read_text(encoding="utf-8")
    render = _RENDER_STAMP_RE.search(html)
    m = _SOURCE_STAMP_RE.search(html)
    if render:
        raw = _SOURCE_STAMP_RE.sub("", _RENDER_STAMP_RE.sub("", html))
        if not m or render.group(1) != hashlib.sha256(raw.encode()).hexdigest():
            return True
    return None if m is None else m.group(1) != layout_fingerprint(article_dir)


def check_article_dir(article_dir: Path, *, dash_style: str = "--", for_delivery: bool = False) -> dict[str, Any]:
    """检查整个文章目录（定稿.md + article-meta.yaml + 可选 定稿.html）。

    for_delivery=True 用于交草稿与交接：过期的 定稿.html 直接拦下。写作途中只提示，
    因为旧 HTML 的问题会随重新排版消失，不该挡住正文检查。
    """
    d = Path(article_dir).resolve()
    if not d.is_dir():
        return {"ok": False, "errors": [f"文章目录不存在：{d}"], "warnings": []}

    md_path = d / "定稿.md"
    if not md_path.is_file():
        return {"ok": False, "errors": [f"缺少定稿文件：{md_path}"], "warnings": []}

    meta = _load_meta(d)
    md_res = check_markdown(
        md_path.read_text(encoding="utf-8"),
        article_dir=d,
        meta=meta,
        dash_style=dash_style,
    )
    errors = list(md_res["errors"])
    warnings = list(md_res["warnings"])

    html_path = d / "定稿.html"
    if html_path.is_file():
        stale = html_is_stale(d)
        if stale:
            msg = "定稿或排版元数据在上次排版后改过，或排版成品已改变，请重新运行 write.py render"
            (errors if for_delivery else warnings).append(f"[HTML] {msg}")
        else:
            if stale is None and for_delivery:
                warnings.append("[HTML] 旧版排版产物没有来源指纹，无法确认是否与定稿同步")
            h_res = check_html(html_path.read_text(encoding="utf-8"))
            errors.extend(f"[HTML] {e}" for e in h_res["errors"])
            warnings.extend(f"[HTML] {w}" for w in h_res["warnings"])

    # 交付路径通过基础检查后会复用完整计划，并区分已建稿读回。
    # 如果这里就得停止，也要随结构错误列出本篇尚缺的约定。
    if for_delivery and errors:
        import production_gate as gate
        if gate.preferred(meta):
            import article_plan
            try:
                plan = article_plan.build(d, meta)
            except (ValueError, OSError, RuntimeError) as exc:
                errors.append(str(exc))
            else:
                errors.extend(gate.summary(plan))

    return {"ok": len(errors) == 0, "errors": errors, "warnings": warnings}
