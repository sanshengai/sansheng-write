# -*- coding: utf-8 -*-
from __future__ import annotations

import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import checks  # noqa: E402


def _make_png(path: Path) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), (47, 111, 143)).save(path)


def test_clean_markdown_passes(tmp_path: Path) -> None:
    _make_png(tmp_path / "素材" / "shot.png")
    md = (
        "# 一篇干净的文章\n\n"
        "这是正文第一段 -- 用双短横线做破折号，完全没问题。\n\n"
        "## 第一章\n\n"
        "### 小节标题\n\n"
        "![截图](素材/shot.png)\n\n"
        "## 第二章\n\n"
        "收尾段落，有真实体验，没有防御性废话。\n"
    )
    meta = {"part_subtitles": ["副标题一", "副标题二"]}
    res = checks.check_markdown(md, article_dir=tmp_path, meta=meta, dash_style="--")
    assert res["ok"] is True, res
    assert res["errors"] == []


def test_empty_input_rejected(tmp_path: Path) -> None:
    res = checks.check_markdown("   \n\t\n", article_dir=tmp_path)
    assert res["ok"] is False
    assert any("为空" in e for e in res["errors"])


def test_placeholders_editor_comments_and_ai_tracking_rejected(tmp_path: Path) -> None:
    md = (
        "## 一\n\n"
        "这里还有 [TODO] 未补完。\n\n"
        "<!-- ✏️ 编辑建议：删掉这句 -->\n\n"
        "参考链接 https://example.com/a?utm_source=chatgpt.com\n"
    )
    res = checks.check_markdown(md, article_dir=tmp_path)
    assert res["ok"] is False
    joined = "\n".join(res["errors"])
    assert "占位符" in joined
    assert "编辑建议" in joined
    assert "追踪参数" in joined


def test_unclosed_h3_bold_and_fullwidth_dash_rejected(tmp_path: Path) -> None:
    md = (
        "## 章节\n\n"
        "### **没闭合的标题\n\n"
        "正文中混入了全角破折号——应该被拦下。\n\n"
        "> 引用里保留原文——不应该报错。\n\n"
        "```\n代码里——也不应该报错\n```\n"
    )
    res = checks.check_markdown(md, article_dir=tmp_path, dash_style="--")
    assert res["ok"] is False
    joined = "\n".join(res["errors"])
    assert "未闭合" in joined
    assert "全角破折号" in joined

    # 允许全角破折号时，不应报破折号错误
    res_fw = checks.check_markdown("正常句子——测试。\n", article_dir=tmp_path, dash_style="——")
    assert res_fw["ok"] is True


def test_missing_and_incompatible_images_rejected(tmp_path: Path) -> None:
    (tmp_path / "素材").mkdir()
    (tmp_path / "素材" / "bad.webp").write_bytes(b"RIFF0000WEBP")
    md = (
        "## 图测试\n\n"
        "![缺图](素材/missing.png)\n\n"
        "![不兼容](素材/bad.webp)\n"
    )
    res = checks.check_markdown(md, article_dir=tmp_path)
    assert res["ok"] is False
    joined = "\n".join(res["errors"])
    assert "不存在的本地图片" in joined
    assert ".webp" in joined


def test_part_subtitles_mismatch_rejected(tmp_path: Path) -> None:
    md = "## 一\n\n正文\n\n## 二\n\n正文\n"
    res = checks.check_markdown(md, article_dir=tmp_path, meta={"part_subtitles": ["只有一个"]})
    assert res["ok"] is False
    assert any("part_subtitles" in e for e in res["errors"])


def test_bare_url_and_linear_gradient_warn_without_blocking(tmp_path: Path) -> None:
    md = (
        "## 提示测试\n\n"
        "裸链接 https://example.org/docs 只是提示。\n\n"
        "<section style=\"background: linear-gradient(90deg, #fff, #eee);\">卡片</section>\n"
    )
    res = checks.check_markdown(md, article_dir=tmp_path)
    assert res["ok"] is True
    joined_w = "\n".join(res["warnings"])
    assert "裸 URL" in joined_w
    assert "linear-gradient" in joined_w


def test_check_article_dir_missing_draft_rejected(tmp_path: Path) -> None:
    res = checks.check_article_dir(tmp_path)
    assert res["ok"] is False
    assert any("定稿.md" in e for e in res["errors"])

def test_editorial_quotes_and_body():
    from checks import check_markdown
    for text in ("", "  ", "# 标题", "# 标题\n\n## 小标题\n<!-- 注释 -->", "---\na: b\n---\n# 标题"):
        assert not check_markdown(text)["ok"]
    assert check_markdown("他说：“那是——春天。”")["ok"]
    assert not check_markdown("“原话——在这里”正文——仍需校对。")["ok"]


def test_style_quote_check_accepts_normal_html_and_rejects_broken():
    ok = '<section style="font-family: PingFang SC, sans-serif;"><p class="a" style="color:#333" id="x">字</p><img style="width:1px"/></section>'
    assert checks.check_html(ok)["errors"] == []
    for bad in ('<section style="font-family: "PingFang SC", serif;">字</section>',
                '<section style="font-family: -apple-system, "PingFang SC";">字</section>'):
        assert checks.check_html(bad)["errors"]
    assert not checks.check_html("")["ok"]


def test_fix_dashes_keeps_quotes_code_and_paths():
    src = "正文——这里。他说“别——动”，见 `a——b`。\n\n![图](素材/甲——乙.png)\n\n> 引文——原样\n"
    out = checks.replace_fullwidth_dashes(src)
    assert out == "正文 -- 这里。他说“别——动”，见 `a——b`。\n\n![图](素材/甲——乙.png)\n\n> 引文——原样\n"
    assert checks.check_markdown(out)["ok"]
