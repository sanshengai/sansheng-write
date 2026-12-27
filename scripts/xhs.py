"""Local note plan and contract v1 export. Never edits a source article."""
from __future__ import annotations

import json
import re
from pathlib import Path

from handoff import _sha256, producer_version

OUTBOUND = re.compile(r"https?://|www\.|二维码|扫码|点击阅读原文|关注公众号|公众号名片|"
                      r"(?:应用|软件)(?:商店|市场).{0,10}(?:搜索|下载)|(?:私信|加微信).{0,8}(?:领|获取)|"
                      r"(?:点击|立即|前往|搜索|扫码).{0,6}下载|保证提分", re.I)


def text(obj, key):
    value = obj.get(key) if isinstance(obj, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"缺少文字 {key}")
    return value.strip()


def strings(obj, key):
    values = obj.get(key)
    if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError(f"{key} 需为文字列表")
    return values


def check_note(note):
    if not isinstance(note, dict) or type(note.get("number")) is not int or note["number"] < 1:
        raise ValueError("需要稳定的正整数 number")
    for key in ("topic", "question", "method", "title", "cover", "text"):
        text(note, key)
    if (re.search(r'[\\/:*?"<>|\x00-\x1f]', note["topic"]) or re.search(r"[\r\n]", note["title"])
            or note["topic"] != note["topic"].strip(" .")):
        raise ValueError("短选题不可含路径字符，标题只写一行")
    visible = [note["title"], note["cover"], note["text"], *strings(note, "tags")]
    if any(not t.strip("# ") or "\n" in t for t in note["tags"]):
        raise ValueError("话题应为单行且非空")
    strings(note, "omit")
    if "series" in note:
        text(note, "series")
    sources = note.get("sources")
    if not isinstance(sources, dict) or not sources:
        raise ValueError("需要 sources，每条依据写明能证明的范围")
    for src in sources.values():
        text(src, "ref")
        text(src, "fact")
        if text(src, "type") not in ("exam", "screen", "example", "reference", "original"):
            raise ValueError("来源类型不明")
        if src["type"] == "screen":
            for key in ("device", "version", "date"):
                text(src, key)
        if src["type"] == "exam":
            for key in ("region", "year", "name"):
                if text(src, key) not in src["fact"]:
                    raise ValueError("真题地区、年份、题名须与依据逐项相符")
            if not re.fullmatch(r"[12]\d{3}", src["year"]):
                raise ValueError("年份需为四位数字")
    if "product" in note:
        product = note["product"]
        for key in ("relationship", "scope", "source"):
            text(product, key)
        if (product["source"] not in sources or sources[product["source"]]["type"] == "example"
                or product["relationship"] not in note["text"]):
            raise ValueError("产品须引用已有证据，并在正文自然说明实际关系")
    pages = note.get("pages", [])
    if not isinstance(pages, list) or bool(pages) == ("video" in note):
        raise ValueError("每篇选择非空 pages 或一个 video")
    if pages and text(pages[0], "heading") != note["cover"]:
        raise ValueError("第一页标题应与封面短句一致")
    for page in pages:
        text(page, "purpose")
        heading, copy = text(page, "heading"), text(page, "copy")
        src = sources.get(text(page, "source"))
        if not src:
            raise ValueError("页面来源不存在")
        kind = page.get("layout", "plain")
        if kind not in ("plain", "exam", "screen", "before_after", "diagram", "review"):
            raise ValueError("未知图卡版式")
        if kind in ("diagram", "review"):
            if not strings(page, "items"):
                raise ValueError("图解与复习清单要有条目")
            visible.extend(page["items"])
        if kind == "screen" and "caption" in src:
            visible.append(text(src, "caption"))
        if kind in ("screen", "exam") and kind != src["type"]:
            raise ValueError("练习、目录与转述不能当真题或真实界面")
        if kind == "before_after":
            before, after = text(page, "before"), text(page, "after")
            if before not in src["fact"] or (text(page, "after_label") == "原文" and after not in src["fact"]):
                raise ValueError("改写请注明补写，原文须能逐字对应依据")
            visible.extend([before, after, page["after_label"]])
        if ("真题" in heading + copy or "原题" in heading + copy) and src["type"] == "example":
            raise ValueError("自拟例子不能标成原题")
        if src["type"] == "exam":
            visible.extend([src["region"], src["year"], src["name"]])
            if set(re.findall(r"(?<!\d)[12]\d{3}(?!\d)", heading + copy)) - {src["year"]}:
                raise ValueError("单道真题页年份与所引来源不一致")
        visible.extend([heading, copy])
    if not pages:
        clip = note["video"]
        for key in ("file", "source", "segment", "purpose"):
            text(clip, key)
        if clip["source"] not in sources:
            raise ValueError("选段须有来源")
    if (("真题" in note["title"] or "原题" in note["title"])
            and not any(src["type"] == "exam" for src in sources.values())):
        raise ValueError("声称使用原题时，请提供逐题依据")
    if OUTBOUND.search("\n".join(visible)):
        raise ValueError("逐条核对并移除旧入口、站外引导或效果承诺")
    if "ai" in note and type(note["ai"]) is not bool:
        raise ValueError("ai 应按实际填写布尔值")


def plan(data, history=()):
    notes = data.get("notes") if isinstance(data, dict) else None
    if not isinstance(notes, list) or not notes:
        raise ValueError("notes 不能为空")
    numbers, angles = set(), set()
    for n in [*history, *notes]:
        check_note(n)
        angle = re.sub(r"[\W_]+", "", n["question"]).casefold()
        if not angle or n["number"] in numbers or angle in angles:
            raise ValueError("篇号或问题重复，核实是否同一稿")
        numbers.add(n["number"])
        angles.add(angle)
    return notes


def spec(note, media):
    check_note(note)
    root = Path(media).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("素材根须为目录")
    assets = []

    def add(ident, kind, rel):
        path = (root / rel).resolve()
        if Path(rel).is_absolute() or not path.is_relative_to(root) or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"素材缺失、空白或越界 {rel}")
        assets.append(dict(id=ident, kind=kind, path=rel, sha256=_sha256(path)))

    video = note.get("video")
    if video:
        add("clip", "video", video["file"])
        if "cover_file" in video:
            add("cover", "image", text(video, "cover_file"))
        if "subtitle" in video:
            add("subtitle", "subtitle", text(video, "subtitle"))
    else:
        for i, page in enumerate(note["pages"], 1):
            add(f"page-{i}", "image", f"{i:02d}.png")
        report = root / "review.json"
        if report.exists():
            record = json.loads(report.read_text(encoding="utf-8"))
            if (not isinstance(record, dict) or record.get("note") != note
                    or record.get("hashes") != [a["sha256"] for a in assets]):
                raise ValueError("图序、图稿或文案与排版记录不一致，请重新核对")
    target = dict(id="note", platform="xiaohongshu", endpoint="offline",
                  content_type="video" if video else "images", title=note["title"],
                  text=note["text"], tags=note["tags"], asset_ids=[a["id"] for a in assets],
                  platform_metadata={"note": note})
    if not video or "cover_file" in video:
        target["cover_asset_id"] = "cover" if video else "page-1"
    return dict(schema_version=1, job_id=f"note-{note['number']}", producer="sansheng-write",
                producer_version=producer_version(), content_status="final", source_root=str(root),
                assets=assets, documents=[], media_slots=[], targets=[target])


def command(args):
    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))

    history = [n for p in args.history for n in plan(read(p))]
    notes = plan(read(args.plan), history)
    if args.spec or args.media or args.note is not None:
        if not (args.spec and args.media and args.note):
            raise ValueError("交接同时指定 --note 篇号 --media 素材目录 --spec 新文件")
        n = next((n for n in notes if n["number"] == args.note), None)
        if not n:
            raise ValueError("找不到选定篇号")
        contract = spec(n, args.media)
        with Path(args.spec).open("x", encoding="utf-8") as out:
            json.dump(contract, out, ensure_ascii=False, indent=2)
    print(json.dumps([{k: n.get(k) for k in ("number", "series", "question", "method", "omit")}
                      for n in notes], ensure_ascii=False, indent=2))
    return 0


def output_root(args):
    import profile_config as pc
    pc.bind_workspace(Path.cwd())
    folder = pc.distribute_channel("xhs").get("offline_subdir")
    if not isinstance(folder, str) or not folder.strip() or Path(folder).name != folder or folder in (".", ".."):
        raise ValueError("请在作者配置指定单层 offline_subdir，或在分发端明确给出取稿目录")
    root = (pc.physical_archive_dir() or pc.data_dir()).resolve()
    dest = root / folder
    if dest.is_symlink() or not dest.is_dir():
        raise ValueError("请核对已存在的取稿子目录")
    print(dest)
    return 0
