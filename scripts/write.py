#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""write.py -- sansheng-write 统一无状态 CLI。

设计理念：
  - 无状态、幂等、可随时从任意一步重跑，不维护易标脏卡死的 .state.json；
  - 创作层保持高自由度（不设文风量化门禁）；工程层保持低自由度确定性（防泄底、排版、微信读回、归档与上官网）。

子命令：
  new              按 4 档模式（essay/share/tutorial/news）新建文章目录与极简 article-meta.yaml
  plan             本篇素材、偏好与缺项
  verify           只读复核源稿与公众号交接单
  check            防泄底与结构硬检（零文风干预）
  images           委派 sansheng-image 出图，或对现有图片做水印/压缩
  bgm              按 profile music.command 生成主题曲与方向 A 封面（或 --mp3 接入）
  podcast          NotebookLM 或 drama3 后台生成 64k 单声道播客
  render           Markdown → 微信品牌 HTML + 本地媒体预览页 preview.html
  draft            微信公众号草稿箱幂等创建 + 官方 draft/get 读回 + 首层上传件整理
  handoff          导出中立 publish-manifest.json 交给 sansheng-distribute
  archive          作品库登记 + 派生视图刷新（articles.md / 作品看板.html）
  finalize         正式发表后一键收尾（archive → 官网与 COS 音频同步 → 在线探活 → 朋友圈文案提示）
  physical-archive SHA-256 双复验实体搬运到永久归档根目录
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(SCRIPT_DIR))

import article_plan
import bgm_tools
import checks
import draft_publish
import handoff
import image_tools
import podcast_tools
import profile_config as pc
import production_gate as gate
import works_registry as wr

MODE_DEFAULTS = {
    "essay": {"category": "OBS", "outward_category": "insight"},
    "share": {"category": "AIT", "outward_category": "share"},
    "tutorial": {"category": "TUT", "outward_category": "tutorial"},
    "news": {"category": "OBS", "outward_category": "news"},
}


def _next_seq(data_dir: Path) -> int:
    max_seq = 0
    if data_dir.is_dir():
        for p in data_dir.iterdir():
            if p.is_dir():
                m = re.match(r"^(\d+)-", p.name)
                if m:
                    max_seq = max(max_seq, int(m.group(1)))
    try:
        for w in wr.load_works():
            s = w.get("seq")
            if isinstance(s, int):
                max_seq = max(max_seq, s)
    except Exception:
        pass
    return max_seq + 1


def cmd_new(args: argparse.Namespace) -> int:
    import yaml

    topic = str(args.topic or "").strip()
    if not topic:
        print("❌ 文章主题不能为空", file=sys.stderr)
        return 2

    pc.bind_workspace(Path(args.dir).resolve() if args.dir else Path.cwd())
    base_dir = Path(args.base_dir).resolve() if args.base_dir else pc.data_dir()
    base_dir.mkdir(parents=True, exist_ok=True)
    seq = _next_seq(base_dir)
    slug = re.sub(r'[\\/:*?"<>|\s]+', "-", topic).strip("-") or "untitled"
    art_dir = base_dir / f"{seq}-{slug}"
    art_dir.mkdir(parents=True, exist_ok=True)
    (art_dir / "素材").mkdir(exist_ok=True)
    (art_dir / "过程记录").mkdir(exist_ok=True)

    meta = yaml.safe_load((SCRIPT_DIR.parent / "templates/article-meta.template.yaml").read_text(encoding="utf-8"))
    meta.update(title=topic, mode=args.mode, **MODE_DEFAULTS[args.mode])
    (art_dir / "article-meta.yaml").write_text(
        yaml.dump(meta, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    md_file = art_dir / "定稿.md"
    if not md_file.exists():
        md_file.write_text(f"# {topic}\n\n", encoding="utf-8")
    print(f"✅ 已新建文章目录（mode={args.mode}）：{art_dir}")
    print(f"   品牌上下文：{pc.profile_dir() / 'context.md'}")
    print(f"   原声锚点：{pc.voice_anchors_file()}")
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    d = _resolve_dir_arg(args)
    plan = article_plan.build(d, checks._load_meta(d))
    result = dict(plan["reading"]) if args.reading else dict(plan)
    result["missing"] = gate.issues(plan)
    if args.reading and plan.get("preferred"):
        result["notices"] = plan["notices"]
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 2 if result["missing"] else 0


def cmd_verify(args: argparse.Namespace) -> int:
    d = _resolve_dir_arg(args)
    record = json.loads(Path(args.readback).read_text(encoding="utf-8")) if args.readback else None
    path = handoff.export_wechat_spec(d, account=args.wechat_account, verify=True, readback=record)
    if args.readback_template or args.readback:
        import readback
        spec = json.loads(path.read_text(encoding="utf-8"))
        digest = article_plan.sha256(path)
        if args.readback_template:
            print(json.dumps(readback.template(spec, digest), ensure_ascii=False, indent=2))
            return 0
        if isinstance(record, dict) and ("schema" in record or "views" in record):
            report = readback.evaluate(spec, digest, record)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["status"] == "通过" else 2
        import media_display
        media_display.check_readback(spec, digest, record)
        print("旧式媒体记录符合所列画面要求。正文、逐屏、上传链路与其他端待核")
    else:
        print(f"本地稿、素材与交接一致，平台待核：{path}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    d = _resolve_dir_arg(args)
    pc.bind_workspace(d)
    if args.fix:
        _fix_punctuation(d / "定稿.md")
    res = checks.check_article_dir(d, dash_style=pc.dash_style())
    report = None
    meta = checks._load_meta(d)
    if (d / "定稿.md").is_file():
        try:
            plan = article_plan.build(d, meta)
        except (ValueError, OSError, RuntimeError) as exc:
            res["errors"].append(str(exc))
        else:
            if plan.get("preferred"):
                report = plan
                if args.json:
                    res["warnings"].extend(plan["notices"])
                    res["errors"].extend(gate.issues(plan))
            else:
                res["errors"].extend(plan.get("image_errors", []))
        res["ok"] = not res["errors"] and not (report and gate.issues(report))
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        for w in res["warnings"]:
            print(f"⚠️  {w}")
        for e in res["errors"]:
            print(f"❌ {e}")
        if res["ok"]:
            count = len(res["warnings"]) + (len(report["notices"]) if report else 0)
            print(f"✅ 防泄底与结构检查通过（{count} 条提示）")
        for line in gate.summary(report):
            print(line)
    return 0 if res["ok"] else 2


def _fix_punctuation(md_path: Path) -> None:
    """只做机械标点归一（代码、引文与引号内原话由归一器和这里保护）。"""
    import normalize_cjk_punctuation as ncp

    before = md_path.read_text(encoding="utf-8")
    after = ncp.normalize(before)
    if pc.dash_style() == "--":
        after = checks.replace_fullwidth_dashes(after)
    if after != before:
        md_path.write_text(after, encoding="utf-8")
        print("🔧 已归一正文标点")


def cmd_images(args: argparse.Namespace) -> int:
    d = _resolve_dir_arg(args)
    pc.bind_workspace(d)
    out: dict[str, Any] = {}
    if args.devices:
        import layout_contract, device_groups
        cfg = layout_contract.settings(checks._load_meta(d), pc.brand().get("production") or {})
        out["devices"] = device_groups.compose(d, cfg.get("device_groups"), config=cfg, dry_run=args.dry_run)
    if args.plan:
        visual = article_plan.visual_plan(checks._load_meta(d))
        out["generate"] = image_tools.dispatch_image_plan(
            Path(args.plan).resolve(),
            article_dir=d,
            batch_threshold=args.batch_threshold,
            directions=visual.get("directions") or {},
            dry_run=args.dry_run,
        )
    if not args.dry_run and (args.brand_only or args.plan):
        out["process"] = image_tools.process_article_images(
            d,
            profile_dir=pc.profile_dir(),
            watermark=not args.no_watermark,
        )
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_bgm(args: argparse.Namespace) -> int:
    d = _resolve_dir_arg(args)
    res = bgm_tools.generate_or_attach_bgm(
        d,
        brief_path=Path(args.brief).resolve() if args.brief else None,
        mp3_path=Path(args.mp3).resolve() if args.mp3 else None,
        motif_override=args.motif,
        palette_override=args.palette,
        duration=args.duration,
        seed=args.seed,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_podcast(args: argparse.Namespace) -> int:
    d = _resolve_dir_arg(args)
    res = podcast_tools.build_podcast(
        d,
        engine=args.engine,
        audio_path=Path(args.audio).resolve() if args.audio else None,
        cover_motif=args.cover_motif,
        cover_palette=args.cover_palette,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    d = _resolve_dir_arg(args)
    pc.bind_workspace(d)
    md_path = d / "定稿.md"
    if not md_path.is_file():
        raise FileNotFoundError(f"缺少定稿：{md_path}")
    html_path = d / "定稿.html"
    primary = str(pc.colors().get("primary") or "#2F6F8F")

    subprocess.run(
        [sys.executable, str(SCRIPT_DIR / "md_render.py"), str(md_path), "--color", primary, "-o", str(html_path)],
        cwd=d,
        check=True,
    )
    fmt_cmd = [sys.executable, str(SCRIPT_DIR / "format_layout.py"), str(html_path), "--all", "--check"]
    if not args.no_preview:
        fmt_cmd.append("--preview")
    if args.skip_preflight:
        fmt_cmd.append("--skip-preflight")
    subprocess.run(fmt_cmd, cwd=d, check=True)
    checks.stamp_html(d)
    return 0


def cmd_draft(args: argparse.Namespace) -> int:
    d = _resolve_dir_arg(args)
    res = draft_publish.publish_draft(d, dry_run=args.dry_run, confirm_not_created=args.confirm_not_created)
    if not args.dry_run:
        import yaml
        meta_p = d / "article-meta.yaml"
        meta = yaml.safe_load(meta_p.read_text(encoding="utf-8")) or {} if meta_p.is_file() else {}
        res["staged_assets"] = handoff.stage_shallow_assets(d, meta)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_handoff(args: argparse.Namespace) -> int:
    d = _resolve_dir_arg(args)
    out = handoff.export_publish_manifest(d, skip_check=args.skip_check)
    print(f"✅ 已导出中立交接包：{out}")
    if args.wechat_account:
        spec = handoff.export_wechat_spec(d, account=args.wechat_account)
        print(f"✅ 已导出公众号草稿交接单（交给 sansheng-distribute 的 publish.py seal 封存）：{spec}")
    return 0


def _do_archive(article_dir: Path, wechat_url: str) -> dict[str, Any]:
    import yaml

    d = Path(article_dir).resolve()
    pc.bind_workspace(d)
    meta_p = d / "article-meta.yaml"
    meta = yaml.safe_load(meta_p.read_text(encoding="utf-8")) or {} if meta_p.is_file() else {}
    md_p = d / "定稿.md"
    md_text = md_p.read_text(encoding="utf-8") if md_p.is_file() else ""

    works = wr.load_works()
    cat = str(meta.get("category") or "OBS").upper()
    if cat not in wr.CATEGORY_CODES:
        cat = "OBS"

    existing = next((w for w in works if str(w.get("folder") or "") == d.name or (wechat_url and w.get("wechat_url") == wechat_url)), None)
    code = str(existing["code"]) if existing and existing.get("code") else wr.next_code(cat, works)
    seq_m = re.match(r"^(\d+)-", d.name)
    seq = int(seq_m.group(1)) if seq_m else (existing.get("seq") if existing else _next_seq(d.parent))
    today = datetime.now().strftime("%Y-%m-%d")

    record = {
        **(existing or {}),
        "seq": seq,
        "code": code,
        "title": str(meta.get("title") or (existing or {}).get("title") or d.name),
        "category": cat,
        "outward_category": str(meta.get("outward_category") or (existing or {}).get("outward_category") or "insight"),
        "tags": list(meta.get("tags") or (existing or {}).get("tags") or []),
        "date": str((existing or {}).get("date") or today),
        "status": "published" if wechat_url else str((existing or {}).get("status") or "draft"),
        "wechat_url": wechat_url or str((existing or {}).get("wechat_url") or ""),
        "folder": d.name,
        "word_count": len(re.findall(r"[\u4e00-\u9fff]", md_text)),
    }
    updated_works, full_rec = wr.build_upserted_works(works, record)
    wr.save_works(updated_works)

    # 刷新派生视图（若脚本可用）
    for view_script in ("render_articles_md.py", "render_works_dashboard.py"):
        sp = SCRIPT_DIR / view_script
        if sp.is_file():
            subprocess.run([sys.executable, str(sp)], cwd=d, check=False)

    return full_rec


def cmd_archive(args: argparse.Namespace) -> int:
    rec = _do_archive(Path(args.dir), args.wechat_url or "")
    print(json.dumps(rec, ensure_ascii=False, indent=2))
    return 0


def _head_ok(url: str, timeout: float = 10.0) -> bool:
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "sansheng-write/4.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 400
    except Exception:
        return False


def cmd_finalize(args: argparse.Namespace) -> int:
    d = Path(args.dir).resolve()
    pc.bind_workspace(d)
    url = args.wechat_url.strip()
    if not url.startswith("https://mp.weixin.qq.com/"):
        raise ValueError(f"finalize 需要正式微信永久链接（https://mp.weixin.qq.com/...），收到：{url!r}")

    rec = _do_archive(d, url) if not args.dry_run else {"code": "DRY-RUN", "title": d.name, "wechat_url": url}
    code = str(rec["code"])
    result: dict[str, Any] = {"archived": rec, "website": {"action": "skipped"}}

    pub_cfg = pc.brand().get("publish") or {}
    web_cmd_tpl = str(pub_cfg.get("website_command") or "").strip()
    web_cwd = str(pub_cfg.get("website_cwd") or "").strip() or str(d)
    if web_cmd_tpl and not args.no_website:
        cmd = [t.format(code=code) for t in shlex.split(web_cmd_tpl)]
        if args.dry_run:
            result["website"] = {"action": "dry-run", "command": cmd, "cwd": web_cwd}
        else:
            proc = subprocess.run(cmd, cwd=web_cwd, text=True, stdout=subprocess.PIPE, check=True)
            parsed_out: Any = proc.stdout.strip()
            try:
                parsed_out = json.loads(parsed_out)
            except Exception:
                pass
            result["website"] = {"action": "published", "output": parsed_out}
            site = str(pc.identity().get("site") or "").rstrip("/")
            if site and code != "DRY-RUN":
                live_url = f"{site}/articles/{code.lower()}/"
                result["website"]["live_url"] = live_url
                result["website"]["live_ok"] = _head_ok(live_url)

    cta = str((pc.brand().get("writing") or {}).get("moments_cta") or "").strip()
    if cta:
        result["moments_cta"] = cta
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_physical_archive(args: argparse.Namespace) -> int:
    d = _resolve_dir_arg(args)
    pc.bind_workspace(d)
    dest_root = pc.physical_archive_dir()
    if dest_root is None:
        raise RuntimeError("未配置永久归档目录环境变量 SANSHENG_WRITE_ARCHIVE_DIR")
    cmd = [sys.executable, str(SCRIPT_DIR / "physical_archive.py"), "--dir", str(d), "--archive-root", str(dest_root)]
    if args.delete_source:
        cmd.append("--delete-source")
    subprocess.run(cmd, check=True)
    return 0


def _resolve_dir_arg(args: argparse.Namespace) -> Path:
    pos = str(getattr(args, "article_dir", "") or "").strip()
    opt = str(getattr(args, "dir", "") or "").strip()
    raw = opt if (opt and opt != ".") else (pos or opt or ".")
    return Path(raw).resolve()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="sansheng-write 统一无状态 CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    import xhs
    px = sub.add_parser("xhs", help="核对单篇或一文多题的小红书计划，可另出离线交接单")
    px.add_argument("plan")
    px.add_argument("--history", action="append", default=[])
    px.add_argument("--note", type=int)
    px.add_argument("--media")
    px.add_argument("--spec")
    px.set_defaults(func=xhs.command)
    sub.add_parser("xhs-root", help="只读解析作者已配置的取稿目录").set_defaults(func=xhs.output_root)

    p_new = sub.add_parser("new", help="按 4 档模式新建文章目录")
    p_new.add_argument("topic", help="选题名称")
    p_new.add_argument("--mode", default="essay", choices=sorted(MODE_DEFAULTS), help="文章模式")
    p_new.add_argument("--base-dir", default="", help="文章根目录（默认由 profile_config.data_dir 解析）")
    p_new.add_argument("--dir", default="", help="工作区锚点目录")
    p_new.set_defaults(func=cmd_new)

    for command, action, help_text in (("plan", cmd_plan, "读取本稿意图、素材与待选项"),
                                       ("verify", cmd_verify, "只读复核源稿与微信交接包")):
        parser = sub.add_parser(command, help=help_text)
        parser.add_argument("article_dir", nargs="?", default="")
        parser.add_argument("--dir", default=".")
        if command == "plan":
            parser.add_argument("--reading", action="store_true", help="仅看开篇、段落、意图、连续正文及待核位置")
        if command == "verify":
            parser.add_argument("--wechat-account", required=True)
            evidence = parser.add_mutually_exclusive_group()
            evidence.add_argument("--readback", help="核对保存重开后的环境和画面记录 JSON")
            evidence.add_argument("--readback-template", action="store_true", help="按本次交接单输出空白读回记录")
        parser.set_defaults(func=action)

    p_chk = sub.add_parser("check", help="确定性防泄底与结构硬检（零文风干预）")
    p_chk.add_argument("article_dir", nargs="?", default="", help="文章目录（也可传 --dir）")
    p_chk.add_argument("--dir", default=".", help="文章目录")
    p_chk.add_argument("--json", action="store_true")
    p_chk.add_argument("--fix", action="store_true", help="先机械归一正文标点（含全角破折号），再检查")
    p_chk.set_defaults(func=cmd_check)

    p_img = sub.add_parser("images", help="委派 sansheng-image 出图或纯 Python 水印压缩")
    p_img.add_argument("article_dir", nargs="?", default="", help="文章目录（也可传 --dir）")
    p_img.add_argument("--dir", default=".", help="文章目录")
    p_img.add_argument("--devices", action="store_true", help="按 layout.device_groups 合成并排屏幕图")
    p_img.add_argument("--plan", default="", help="配图计划 JSON，交 sansheng-image 的 raw-batch")
    p_img.add_argument("--brand-only", "--compress", dest="brand_only", action="store_true", help="只对现有 素材/ 做格式转换、水印与压缩")
    p_img.add_argument("--no-watermark", action="store_true", help="不叠加品牌水印")
    p_img.add_argument("--batch-threshold", type=int, default=None, help="覆盖 sansheng-image 的批量阈值")
    p_img.add_argument("--dry-run", action="store_true")
    p_img.set_defaults(func=cmd_images)

    p_bgm = sub.add_parser("bgm", help="生成或接入文章主题曲与方向 A 封面")
    p_bgm.add_argument("article_dir", nargs="?", default="", help="文章目录（也可传 --dir）")
    p_bgm.add_argument("--dir", default=".", help="文章目录")
    p_bgm.add_argument("--brief", default="", help="主题曲生成单路径（默认 MiniMax-主题曲生成单.md）")
    p_bgm.add_argument("--mp3", default="", help="直接接入已有 MP3 音频")
    p_bgm.add_argument("--motif", default="", help="覆盖封面单一意象")
    p_bgm.add_argument("--palette", default="", help="覆盖封面色域")
    p_bgm.add_argument("--duration", type=int, default=None)
    p_bgm.add_argument("--seed", type=int, default=42)
    p_bgm.add_argument("--dry-run", action="store_true")
    p_bgm.set_defaults(func=cmd_bgm)

    p_pod = sub.add_parser("podcast", help="生成或接入 64k 单声道文章播客")
    p_pod.add_argument("article_dir", nargs="?", default="", help="文章目录（也可传 --dir）")
    p_pod.add_argument("--dir", default=".", help="文章目录")
    p_pod.add_argument("--engine", default="", choices=["", "notebooklm", "drama3"])
    p_pod.add_argument("--audio", default="", help="直接接入已有播客音频并转码")
    p_pod.add_argument("--cover-motif", default="", help="可选方向 A 播客封面意象")
    p_pod.add_argument("--cover-palette", default="zh_folk_warm")
    p_pod.add_argument("--dry-run", action="store_true")
    p_pod.set_defaults(func=cmd_podcast)

    p_ren = sub.add_parser("render", help="排版微信 HTML 并生成本地媒体预览页 preview.html")
    p_ren.add_argument("article_dir", nargs="?", default="", help="文章目录（也可传 --dir）")
    p_ren.add_argument("--dir", default=".", help="文章目录")
    p_ren.add_argument("--no-preview", action="store_true")
    p_ren.add_argument("--skip-preflight", action="store_true")
    p_ren.set_defaults(func=cmd_render)

    p_drf = sub.add_parser("draft", help="幂等创建微信草稿并执行官方 draft/get 读回")
    p_drf.add_argument("article_dir", nargs="?", default="", help="文章目录（也可传 --dir）")
    p_drf.add_argument("--dir", default=".", help="文章目录")
    p_drf.add_argument("--dry-run", action="store_true")
    p_drf.add_argument("--confirm-not-created", action="store_true", help="上次提交结果不明，已在后台确认草稿箱里没有这一篇")
    p_drf.set_defaults(func=cmd_draft)

    p_ho = sub.add_parser("handoff", help="导出中立 publish-manifest.json 给 sansheng-distribute")
    p_ho.add_argument("article_dir", nargs="?", default="", help="文章目录（也可传 --dir）")
    p_ho.add_argument("--dir", default=".", help="文章目录")
    p_ho.add_argument("--skip-check", action="store_true")
    p_ho.add_argument("--wechat-account", default="", help="同时导出公众号草稿交接单（分发配置里的账号别名）")
    p_ho.set_defaults(func=cmd_handoff)

    p_arc = sub.add_parser("archive", help="登记作品库并刷新派生视图")
    p_arc.add_argument("wechat_url", nargs="?", default="")
    p_arc.add_argument("--dir", default=".", help="文章目录")
    p_arc.set_defaults(func=cmd_archive)

    p_fin = sub.add_parser("finalize", help="正式发表后一键收尾（作品库 + 官网/COS音频 + 探活）")
    p_fin.add_argument("wechat_url", help="正式发表后的微信永久链接")
    p_fin.add_argument("--dir", default=".", help="文章目录")
    p_fin.add_argument("--no-website", action="store_true")
    p_fin.add_argument("--dry-run", action="store_true")
    p_fin.set_defaults(func=cmd_finalize)

    p_pa = sub.add_parser("physical-archive", help="SHA-256 复验搬运至永久归档根目录")
    p_pa.add_argument("article_dir", nargs="?", default="", help="文章目录（也可传 --dir）")
    p_pa.add_argument("--dir", default=".", help="文章目录")
    p_pa.add_argument("--delete-source", action="store_true")
    p_pa.set_defaults(func=cmd_physical_archive)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except subprocess.CalledProcessError as exc:
        print(f"❌ 子步骤失败（退出码 {exc.returncode}）：{Path(str(exc.cmd[1] if len(exc.cmd) > 1 else exc.cmd[0])).name}", file=sys.stderr)
        return 2
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
