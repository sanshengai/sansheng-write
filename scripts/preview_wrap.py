#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""preview_wrap.py -- 将排版后的微信 HTML 包裹成带「一键复制到公众号」按钮的本地预览页。

按钮与预览脚本只存在于外层壳中，不污染被复制的微信正文片段。
用法：python3 preview_wrap.py <定稿.html> [-o preview.html]
"""
from __future__ import annotations

import argparse
import html as _html
import re
from pathlib import Path

TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "templates" / "preview-wrapper.html"


def extract_wechat_fragment(raw_html: str) -> str:
    """从完整 HTML 文档中抽出 <div id="output">...</div> 内部片段；若已是片段则原样返回。"""
    m = re.search(r'<div\s+id="output"[^>]*>([\s\S]*?)</div>\s*</body>', raw_html, re.I)
    if m:
        return m.group(1).strip()
    m_body = re.search(r"<body[^>]*>([\s\S]*?)</body>", raw_html, re.I)
    if m_body:
        return m_body.group(1).strip()
    return raw_html.strip()


def build_preview_html(src_html: Path, title: str = "", out_path: Path | None = None) -> Path:
    if not src_html.is_file():
        raise FileNotFoundError(f"找不到排版 HTML：{src_html}")
    raw = src_html.read_text(encoding="utf-8")
    fragment = extract_wechat_fragment(raw)
    if not title:
        m = re.search(r"<title>([^<]+)</title>", raw, re.I)
        title = m.group(1).strip() if m else src_html.parent.name
    tpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    rendered = tpl.replace("{{TITLE}}", _html.escape(title, quote=True)).replace("<!--WECHAT_CONTENT-->", fragment)
    target = out_path or (src_html.parent / "preview.html")
    target.write_text(rendered, encoding="utf-8")
    return target


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("html_file", help="排版后的 定稿.html 路径")
    ap.add_argument("-o", "--out", default="", help="输出预览页路径（默认同目录 preview.html）")
    ap.add_argument("--title", default="", help="预览页标题")
    args = ap.parse_args(argv)
    out = build_preview_html(Path(args.html_file), title=args.title, out_path=Path(args.out) if args.out else None)
    print(f"✅ 已生成一键复制预览页：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
