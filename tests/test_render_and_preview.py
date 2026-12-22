# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
EXAMPLE_PROFILE = SKILL_DIR / "profile.example"


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env["SANSHENG_WRITE_PROFILE_DIR"] = str(EXAMPLE_PROFILE)
    return env


def _write_sample_article(article_dir: Path, *, with_hero: bool = False) -> Path:
    from PIL import Image

    assets = article_dir / "素材"
    assets.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (400, 300), (47, 111, 143)).save(assets / "demo.png")
    if with_hero:
        Image.new("RGB", (200, 200), (47, 111, 143)).save(assets / "hero.png")

    (article_dir / "article-meta.yaml").write_text(
        "title: 测试文章标题\n"
        "mode: essay\n"
        "digest: 一句干净摘要\n"
        "lead:\n"
        "  line1: 第一行钩子\n"
        "  line2: 第二行重点\n"
        "  subtitle: 副标题说明\n"
        "  tags:\n"
        "    - AI\n"
        "    - 写作\n"
        "part_subtitles:\n"
        "  - 第一部分副标\n"
        "  - 第二部分副标\n",
        encoding="utf-8",
    )
    md_path = article_dir / "定稿.md"
    md_path.write_text(
        "# 测试文章标题\n\n"
        "开头直接说结论 -- 没有虚头巴脑的垫话。\n\n"
        "## 第一章\n\n"
        "### 小节一\n\n"
        "这是一段包含 ==重点文字== 的正文。\n\n"
        "![示意](素材/demo.png)\n\n"
        "> **划重点**\n"
        "> 确定性交给代码，声音还给作者。\n\n"
        "## 第二章\n\n"
        "| 维度 | 做法 |\n"
        "| --- | --- |\n"
        "| 写作 | 薄规则高自由度 |\n"
        "| 排版 | 纯 Python 零 Node |\n",
        encoding="utf-8",
    )
    return md_path


def test_render_without_hero_produces_fullwidth_lead_and_preview(tmp_path: Path) -> None:
    md_path = _write_sample_article(tmp_path, with_hero=False)
    html_path = tmp_path / "定稿.html"

    r1 = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "md_render.py"), str(md_path), "-o", str(html_path)],
        env=_env(),
        capture_output=True,
        text=True,
    )
    assert r1.returncode == 0, r1.stderr + r1.stdout

    r2 = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "format_layout.py"), str(html_path), "--all", "--check", "--preview"],
        env=_env(),
        capture_output=True,
        text=True,
    )
    assert r2.returncode == 0, r2.stderr + r2.stdout

    rendered = html_path.read_text(encoding="utf-8")
    assert "PART_H2_STYLE" in rendered
    assert "第一部分副标" in rendered
    assert "第二部分副标" in rendered
    assert "素材/hero.png" not in rendered
    assert "width: 100%" in rendered

    preview = tmp_path / "preview.html"
    assert preview.is_file()
    preview_text = preview.read_text(encoding="utf-8")
    assert "复制到公众号" in preview_text
    assert "测试文章标题" in preview_text


def test_render_with_hero_includes_hero_image(tmp_path: Path) -> None:
    md_path = _write_sample_article(tmp_path, with_hero=True)
    html_path = tmp_path / "定稿.html"

    subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "md_render.py"), str(md_path), "-o", str(html_path)],
        env=_env(),
        check=True,
    )
    subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "format_layout.py"), str(html_path), "--all", "--check"],
        env=_env(),
        check=True,
    )
    rendered = html_path.read_text(encoding="utf-8")
    assert "素材/hero.png" in rendered


def test_lint_templates_passes() -> None:
    res = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "lint_templates.py")],
        env=_env(),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_short_news_renders_without_lead_h2_or_placeholder_copy(tmp_path: Path) -> None:
    (tmp_path / "article-meta.yaml").write_text("title: 一条短讯\nmode: news\n", encoding="utf-8")
    (tmp_path / "定稿.md").write_text("# 一条短讯\n\n官方今天发布了新版本，一段话说完。\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS_DIR / "write.py"), "render", str(tmp_path)], env=_env(), capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    html = (tmp_path / "定稿.html").read_text(encoding="utf-8")
    assert "LEAD-SECTION-START" not in html
    for filler in ("深度拆解", "硬核干货", "底层逻辑", "技术评测"):
        assert filler not in html


def test_footer_works_with_few_or_no_past_articles(tmp_path: Path) -> None:
    import generate_recommend_html as rec

    cover = tmp_path / "cover.png"
    cover.write_bytes(b"x")
    art = lambda n: {"title": f"第{n}篇", "date": "", "digest": "", "link": f"https://mp.weixin.qq.com/s/{n}", "cover": str(cover)}
    empty, picked = rec.generate_recommend_html([])
    assert picked == [] and "推荐阅读" not in empty and "mp-common-profile" in empty
    assert [a["title"] for a in rec.generate_recommend_html([art(1), art(2)])[1]] == ["第1篇", "第2篇"]
    assert [a["title"] for a in rec.generate_recommend_html([art(n) for n in range(1, 7)])[1]] == ["第1篇", "第3篇", "第5篇"]


def test_partially_filled_lead_keeps_accent_bar_without_empty_text(tmp_path: Path) -> None:
    import re

    (tmp_path / "article-meta.yaml").write_text("title: 标题\nlead:\n  line1: 只有一行\n", encoding="utf-8")
    (tmp_path / "定稿.md").write_text("# 标题\n\n正文一段。\n", encoding="utf-8")
    subprocess.run([sys.executable, str(SCRIPTS_DIR / "write.py"), "render", str(tmp_path)], env=_env(), capture_output=True, check=True)
    lead = (tmp_path / "定稿.html").read_text(encoding="utf-8").split("LEAD-SECTION-START")[1].split("LEAD-SECTION-END")[0]
    assert "只有一行" in lead and "height: 3px" in lead
    assert not re.search(r'<(span|section) style="[^"]*font-size[^"]*"></', lead)
