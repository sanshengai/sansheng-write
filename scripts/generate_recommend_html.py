#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成推荐文章 HTML 模块
从作品库按实际发表顺序选择最近三篇，图缺失时仍保留文章链接。
（articles.md 解析器 parse_articles_from_markdown 仅留作新旧一致性校验，不再是主数据源。）

使用方式:
  python generate_recommend_html.py [html|copy|stdout]
  python generate_recommend_html.py --help

输出:
  - html: 保存到文件 recommend_articles.html
  - copy: 复制到剪贴板，可直接粘贴到定稿.html
"""

import argparse
from html import escape, unescape
from urllib.parse import urlsplit
import os
import sys
import re
from pathlib import Path

# Windows GBK 控制台 / 被 subprocess 调用时 stdout 默认 GBK 编码，强制 UTF-8。
# 否则父进程(format_layout)按 encoding="utf-8" 读本脚本输出会 UnicodeDecodeError(0xd5)，
# 被误判 returncode!=0、静默跳过文末「推荐阅读+关注卡片」。
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

sys.path.insert(0, os.path.dirname(__file__))
from works_registry import load_works
import profile_config as pc

def articles_db_path() -> Path:
    """旧一致性校验视图路径；调用时按当前 workspace 解析。"""
    return pc.data_dir() / "articles.md"


# 旧数据源（保留用于新旧产出一致性校验；推荐卡已切换为读 works_file()
# 解析出的作品库）。代理保留旧公开名字但不在 import 时锁死路径。
ARTICLES_DB_PATH = pc.dynamic_path(articles_db_path)


def resolve_cover(cv: str) -> str:
    """把作品库 / articles.md 里的 cover 值还原为绝对路径。

    兼容三种历史形态：`<数据目录>/` 占位符（archive 现行写法）、
    相对数据目录、相对数据目录父目录（旧库存量条目的基准）。
    """
    if not cv or cv.startswith(("http://", "https://")):
        return cv
    if cv.startswith("<数据目录>/"):
        return str(pc.data_dir() / cv[len("<数据目录>/"):])
    if Path(cv).is_absolute():
        return cv
    primary = pc.data_dir() / cv
    if primary.exists():
        return str(primary)
    legacy = pc.data_dir().parent / cv
    if legacy.exists():
        return str(legacy)
    return str(primary)


def parse_articles_from_markdown():
    """从 articles.md 提取文章信息"""
    if not ARTICLES_DB_PATH.exists():
        print(f"❌ 找不到文件: {ARTICLES_DB_PATH}")
        return []

    with open(ARTICLES_DB_PATH, "r", encoding="utf-8") as f:
        content = f.read()

    articles = []

    # 匹配每个以 ### N. 开头的区块
    parts = re.split(r"### \d+\.\s+", content)[1:]
    for part in parts:
        lines = part.strip().split("\n")
        title = lines[0].strip()
        
        article = {
            "title": title,
            "date": "",
            "cover": "",
            "digest": "",
            "link": ""
        }
        
        for line in lines:
            line = line.strip()
            if "| **发布日期** |" in line:
                article["date"] = line.split("|")[2].strip()
            elif "| **封面** |" in line:
                # ![cover](C:\...)
                cover_match = re.search(r"!\[.*?\]\((.+?)\)", line)
                if cover_match:
                    article["cover"] = cover_match.group(1).strip()
            elif "| **摘要** |" in line:
                article["digest"] = line.split("|")[2].strip()
            elif "| **微信链接** |" in line:
                link_match = re.search(r"\[.*?\]\((.+?)\)", line)
                if link_match:
                    article["link"] = link_match.group(1).strip()
                    
        # 封面路径统一走 resolve_cover（占位符 / 相对 / 旧基准三兼容）
        article["cover"] = resolve_cover(article["cover"])

        if article["title"] and article["link"]:
            articles.append(article)

    return articles


def articles_from_works(works):
    """只采用正式记录。旧单账号作品库没有账号字段。"""
    account = pc.identity().get("biz_id")
    covers = pc.brand().get("production", {}).get("covers") or {}
    rows = []
    for work in works:
        link = work.get("wechat_url") or ""
        if work.get("status") != "published" or not link or work.get("merged_into"):
            continue
        if account and work.get("biz_id") and account != work["biz_id"]:
            continue
        cover = resolve_cover(work.get("cover") or "")
        if link in covers and (pc.profile_dir() / covers[link]).is_file():
            cover = str(pc.profile_dir() / covers[link])
        rows.append(dict(title=work.get("title", ""), link=link, cover=cover,
                         date=str(work.get("published_at") or work.get("date") or ""),
                         seq=work.get("seq") or 0, digest=work.get("digest", "")))
    return sorted(rows, key=lambda a: (a["date"], a["seq"]), reverse=True)


def parse_articles_from_works():
    return articles_from_works(load_works())


def select_recent(articles=None, *, exclude="", manual=False):
    if articles is None:
        articles = parse_articles_from_works()
    prefixes = tuple(pc.brand().get("writing", {}).get("daily_title_prefixes") or [])
    seen, result = {exclude}, []
    for article in articles:
        url = article.get("link") or ""
        title = (article.get("title") or "").strip()
        parsed = urlsplit(url)
        if not title or parsed.scheme not in {"http", "https"} or not parsed.hostname:
            if manual:
                raise ValueError("推荐需要标题和有效的文章链接")
            continue
        if not manual and (parsed.hostname != "mp.weixin.qq.com" or
                           not (re.fullmatch(r"/s/[\w-]+", parsed.path) or (parsed.path == "/s" and "__biz=" in parsed.query)) or title.startswith(prefixes)):
            continue
        if url in seen:
            continue
        seen.add(url)
        result.append(article)
        if not manual and len(result) == 3:
            break
    return result


def generate_single_card_html(article, index):
    title = escape(article["title"])
    link = escape(article["link"])
    cover = article.get("cover") or ""
    if cover.startswith(("https://", "http://")):
        cover_src, cover_local_attr = escape(cover), ""
    elif cover and Path(cover).is_file():
        cover_src = escape(cover)
        cover_local_attr = f' data-local-path="{cover_src}"'
    else:
        return f'  <section style="margin: 0 0 12px;"><a href="{link}">{title}</a></section>'

    # 纯封面图版（2026-05-30）：取消右侧文字，整卡 = 一张全宽封面长条（可点击跳转）。
    # 微信兼容性规则：
    #   1. <a> 绝不能包裹块级元素 → 用 <section> 包 <a> 包 <img>（块包行内）
    #   2. box-shadow 等微信不支持的属性已禁用
    #   3. title 仅作 alt（无障碍/图丢时占位），不再渲染文字
    html = f'''  <section style="margin: 0 0 12px; line-height: 0;">
    <a href="{link}"><img src="{cover_src}"{cover_local_attr} alt="{title}" style="display:block; width:100%; height:auto; border-radius:8px;" /></a>
  </section>'''
    return html


def generate_recommend_html(articles=None, *, card=True, selected=False):
    top_articles = articles if selected else select_recent(articles)
    html_parts = [] if not top_articles else [
        '<!-- 推荐阅读 -->',
        '<section style="margin: 48px 8px 0;">',
        '  <section style="text-align: center; margin-bottom: 24px;">',
        '    <section style="display: inline-block; font-size: 17px; font-weight: bold; color: #333333; letter-spacing: 2px;">推荐阅读</section>',
        '    <section style="width: 56px; height: 4px; background: #2F6F8F; border-radius: 2px; margin: 8px auto 0;"></section>',
        '  </section>'
    ]

    # 添加三篇推荐卡片（纯封面长条，靠卡片自身 margin 间隔，不再加分割线）
    for idx, article in enumerate(top_articles):
        card_html = generate_single_card_html(article, idx)
        html_parts.append(card_html)

    if top_articles:
        html_parts.append('</section>')

    # 关注卡片（微信官方组件）—— 身份卡字段全部来自 profile/brand.yaml 的 identity 节。
    # identity.platform != "wechat" 时整块不渲染（比如你不发公众号）。
    # ⚠️ 三个必须条件（排查确认，勿改结构）：
    #   1. data-id 必须完整 Base64 padding（双等号 ==）
    #   2. 外层 section 必须带 class="mp_profile_iframe_wrp custom_select_card_wrp"
    #   3. mp-common-profile 必须带 class 和 data-pluginname
    ident = pc.identity()
    if card and (ident.get("platform") or "").lower() == "wechat" and ident.get("biz_id"):
        ident = {k: escape(unescape(str(v))) for k, v in ident.items()}
        html_parts.append(f'''
<!-- 关注卡片（微信官方组件） -->
<section class="mp_profile_iframe_wrp custom_select_card_wrp">
  <mp-common-profile
    class="mpprofile js_uneditable custom_select_card mp_profile_iframe"
    data-pluginname="mpprofile"
    data-nickname="{ident.get('nickname', '')}"
    data-alias="{ident.get('alias', '')}"
    data-headimg="{ident.get('headimg', '')}"
    data-signature="{ident.get('signature', '')}"
    data-id="{ident.get('biz_id', '')}"
    data-service_type="1">
  </mp-common-profile>
</section>
''')
    html_parts.append('')

    full_html = '\n'.join(html_parts)
    return full_html, top_articles


def copy_to_clipboard(text):
    """复制到剪贴板"""
    try:
        import subprocess
        # Windows 使用 clip
        process = subprocess.Popen(['clip'], stdin=subprocess.PIPE)
        process.communicate(text.encode('utf-8'))
        return True
    except:
        try:
            # macOS 使用 pbcopy
            import subprocess
            process = subprocess.Popen(['pbcopy'], stdin=subprocess.PIPE)
            process.communicate(text.encode('utf-8'))
            return True
        except:
            return False


def main(argv=None):
    """主流程。argparse 负责 --help，帮助查询绝不生成文件或改剪贴板。"""
    parser = argparse.ArgumentParser(description="从作品库生成微信公众号推荐阅读 HTML")
    parser.add_argument(
        "output_format", nargs="?", choices=["html", "copy", "stdout"], default="copy",
        help="html=写入数据目录；copy=复制到剪贴板（默认）；stdout=输出 HTML",
    )
    parser.add_argument("--output", type=Path, help="自定义 HTML 输出路径（隐含 html 模式）")
    parser.add_argument("--dir", default=".", help="文章目录，用于绑定当前 worktree（默认当前目录）")
    args = parser.parse_args(argv)
    article_dir = Path(args.dir).expanduser().resolve()
    if not article_dir.is_dir():
        parser.error(f"文章目录不存在：{article_dir}")
    try:
        pc.bind_workspace(article_dir)
    except pc.WorkspaceBindingError as exc:
        parser.error(str(exc))
    output_format = "html" if args.output else args.output_format

    print("🔄 正在生成推荐文章 HTML...")

    html, articles = generate_recommend_html()

    print("\n" + "=" * 60)
    print("📋 推荐文章信息")
    print("=" * 60)
    for idx, article in enumerate(articles, 1):
        print(f"\n{idx}. {article['title']}")
        print(f"   日期: {article['date']}")
        print(f"   摘要: {article['digest'][:40]}...")
        print(f"   链接: {article['link']}")

    print("\n" + "=" * 60)
    print("✅ 已生成 HTML")
    print("=" * 60)

    if output_format == "copy":
        # 复制到剪贴板
        if copy_to_clipboard(html):
            print("✅ HTML 已复制到剪贴板！")
            print("   现在可以直接粘贴到 定稿.html 中")
            print("\n📌 替换位置:")
            print("   找到: <!-- 推荐阅读 -->")
            print("   替换: 从这里到 </section>")
        else:
            print("⚠️  无法复制到剪贴板，改为显示 HTML:")
            print("\n" + html)

    elif output_format == "stdout":
        print("\n" + html)
    else:
        # 保存到数据目录（SEP-10：产物含你的真实身份卡，属个人数据，不落公开仓工作树）
        output_path = args.output or (pc.data_dir() / "recommend_articles.html")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"✅ HTML 已保存到: {output_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
