"""核对有来源的保存后记录。未观测、已发生偏差、已验证分开报告。"""
from __future__ import annotations

import math
from collections import Counter

import media_display as md
from reading_flow import color, compact, fingerprint

SURFACES = {"editor": "编辑器静态", "popup": "桌面播放弹窗", "web": "读者网页",
            "phone": "手机微信正文", "fullscreen": "手机微信全屏"}
BODY = {"editor", "web", "phone"}


def parts(spec):
    layout = spec.get("layout", {})
    units = layout.get("reading", {}).get("units", [])
    screens = {i["path"]: i for i in layout.get("images", []) if i.get("role") == "device_group"}
    videos = {s["id"]: s for s in spec["media_slots"] if "display" in s}
    theme = next((s["presentation"] for s in spec["media_slots"] if "presentation" in s), None)
    return units, screens, videos, theme


def blank(*fields):
    return dict.fromkeys(fields)


def intent_key(span):
    lines = f"{span['first']}-{span['last']}"
    return span["action"] + "/" + lines if "action" in span else lines


def template(spec, digest):
    units, screens, videos, theme = parts(spec)
    if "reading" not in spec.get("layout", {}):
        raise ValueError("旧单按原版复核，需逐段读回时从工作稿重新渲染和交接")
    out = dict(schema=2, spec_sha256=digest, reopened=None, views={})
    if videos:
        out["videos"] = {k: dict(upload=None, source=blank("time", "bars"),
                                 transcode=blank("time", "display", "bars")) for k in videos}
    for surface in SURFACES:
        if surface not in BODY and not videos:
            continue
        view = {"environment": None}
        if surface in BODY:
            if units:
                view["blocks"] = []
                spans = spec["layout"]["reading"].get("spans", [])
                if spans:
                    view["intent_review"] = {intent_key(s): None for s in spans}
            if "action" in spec["layout"]["reading"]:
                view["source_url"] = None
            if screens:
                view["groups"] = {k: blank("derived", "display", "identity_match", "readable",
                                          "white_margin", "rounded") for k in screens}
            if theme:
                view["theme"] = blank("native_cards", "empty_frames", "identity_match", "presentation")
        if videos:
            keys = ["frame", "identity_match"]
            if surface in BODY:
                keys += ["poster", "poster_match", "poster_fit", "poster_complete"]
            if surface != "editor":
                keys += ["time", "picture", "visible", "decoded", "bars", "playing", "full_picture"]
            view["videos"] = {k: blank(*keys) for k in videos}
        out["views"][surface] = [view]
    return out


def numbers(seq, n=2, *, zero=False):
    return isinstance(seq, list) and len(seq) == n and all(
        type(v) in (int, float) and math.isfinite(v) and (v >= 0 if zero else v > 0) for v in seq)


def mapping(item):
    return item if isinstance(item, dict) else {}


def word(x):
    return isinstance(x, str) and bool(x.strip())


class Report:
    def __init__(self):
        self.results = []

    def add(self, location, problems, missing):
        self.results.append(dict(location=location,
                                 status="未通过" if problems else ("待核" if missing else "通过"),
                                 failed=problems, pending=missing))

    def result(self):
        states = Counter(row["status"] for row in self.results)
        return dict(status="未通过" if states["未通过"] else ("待核" if states["待核"] else "通过"),
                    counts=dict(states), checks=self.results)


def flags(row, keys, bad, pending):
    for key in keys:
        if row.get(key) is not True:
            (pending if row.get(key) is None else bad).append(key)


def compare_blocks(units, actual, label, report):
    bad, pending = [], []
    if not isinstance(actual, list) or not actual:
        report.add(label, [], ["缺正文记录"])
        return
    if len(actual) != len(units):
        bad.append(f"段落数 {len(actual)}，交接 {len(units)}")
    previous = -1
    for u, sample in zip(units, actual):
        row = mapping(sample)
        anchor = f"第 {u['line']} 行"
        if "line" in row and row["line"] != u["line"]:
            bad.append(anchor + " 锚点")
        order = row.get("order", previous+1)
        if type(order) is not int:
            pending.append(anchor + " 显示次序")
        elif order <= previous:
            bad.append(anchor + " 次序颠倒或重复")
        else:
            previous = order
        if isinstance(row.get("html"), str):
            from reading_flow import _Rendered
            parsed = _Rendered()
            parsed.feed(row["html"])
            text = "".join(parsed.text)
            row = {**row, "text": text, "marks": []}
            offset = 0
            for pick in u.get("marks", []):
                needle = compact(pick["text"])
                loc = text.find(needle, offset)
                while loc >= 0 and any(c != color(pick["color"]) for c in parsed.colors[loc:loc+len(needle)]):
                    loc = text.find(needle, loc+1)
                if loc >= 0:
                    row["marks"].append(pick)
                    offset = loc+len(needle)
        if u["chars"]:
            if not isinstance(row.get("text"), str):
                pending.append(anchor + " 文字")
            elif fingerprint(row["text"]) != u["sha256"]:
                bad.append(anchor + " 原文或位置")
        if u["kind"] != "paragraph" and row.get("visual_match") is not True:
            (pending if row.get("visual_match") is None else bad).append(anchor + " " + u["kind"])
        if u.get("marks"):
            if not isinstance(row.get("marks"), list):
                pending.append(anchor + " 重点色")
                continue
            def selected(marks):
                return [(compact(str(mapping(m).get("text", ""))), color(mapping(m).get("color"))) for m in marks]
            if selected(row["marks"]) != selected(u["marks"]):
                bad.append(anchor + " 重点位置或颜色")
    report.add(label, bad, pending)


def compare_group(item, sample, label, report):
    geo = item.get("geometry", {})
    captures = geo.get("sources", [])
    row = mapping(sample)
    bad, pending = [], []
    flags(row, ("identity_match", "readable", "white_margin", "rounded"), bad, pending)
    if not captures:
        pending.append("无可核对的原屏与屏内矩形")
    for i, cap in enumerate(captures):
        if not cap["traced"]:
            pending.append(f"屏 {i+1} 缺采集记录")
    for stage in ("derived", "display"):
        observed = row.get(stage)
        if not isinstance(observed, list) or not observed:
            pending.append(stage + " 缺逐屏宽高")
            continue
        if not captures:
            continue
        if len(observed) != len(captures):
            bad.append(stage + " 屏数与源不一致")
        for i, (size, cap) in enumerate(zip(observed, captures)):
            original = cap["size"]
            if not numbers(size):
                pending.append(f"{stage} 屏 {i+1} 无有效测量")
                continue
            # 屏内两侧边界取整可能相差一像素，不能拿整个拼图的比例替代。
            x, y = original
            if abs(size[0]*y - size[1]*x) > max(x, y) + 0.001:
                bad.append(f"{stage} 屏 {i+1} 原屏 {original} 实测 {size}")
    report.add(label, bad, pending)


def video_chain(slot, entry, report):
    key = slot["id"]
    row = mapping(entry)
    bad, pending = [], []
    if not word(row.get("upload")) or row.get("upload") in ("unknown", "待核"):
        pending.append("实际上传入口")
    display = slot["display"]
    if not display.get("ratio"):
        pending.append("源片显示比例")
    if not numbers(display.get("encoded")):
        pending.append("源片编码尺寸")
    poster = display.get("source_poster")
    if "source_poster" in display:
        if not numbers(poster):
            pending.append("本地封面尺寸")
        elif display.get("ratio") and not md.matches(poster, float(md.ratio(display["ratio"]))):
            bad.append("本地封面比例偏离源片")
    for stage in ("source", "transcode"):
        part = mapping(row.get(stage))
        bars = part.get("bars")
        if not numbers(bars, 4, zero=True):
            pending.append(stage + " 片内黑边")
        elif any(bars):
            bad.append(f"{stage} 片内已有黑边 {bars}，核对同帧构图")
        if not numbers([part.get("time")], 1, zero=True):
            pending.append(stage + " 采样时刻")
    trans = mapping(row.get("transcode")).get("display")
    if not numbers(trans):
        pending.append("转码显示宽高")
    elif display.get("ratio") and not md.matches(trans, float(md.ratio(display["ratio"]))):
        bad.append(f"转码显示 {trans} 偏离源片 {display['ratio']}")
    report.add(f"上传与文件/{key}", bad, pending)
    report.results[-1]["upload"] = row.get("upload")
    report.results[-1]["source_ratio"] = display.get("ratio")
    report.results[-1]["transcode_display"] = trans


def compare_video(surface, slot, sample, chain, label, report):
    entry = mapping(sample)
    ratio = slot["display"]["ratio"]
    bad, pending = [], []
    if not ratio:
        pending.append("源片宽高比")
    size_keys = ["frame"]
    flags(entry, ("identity_match",), bad, pending)
    if surface in BODY:
        size_keys.append("poster")
        flags(entry, ("poster_match", "poster_complete"), bad, pending)
        if not word(entry.get("poster_fit")):
            pending.append("静帧适配方式")
    if surface != "editor":
        flags(entry, ("playing", "full_picture"), bad, pending)
        size_keys.extend(("picture", "visible"))
        if not numbers(entry.get("decoded")):
            pending.append("实际解码尺寸")
        bars = entry.get("bars")
        if not numbers(bars, 4, zero=True):
            pending.append("播放区黑边")
        else:
            if any(bars):
                bad.append(f"播放区实测黑边 {bars}")
            if numbers(entry.get("visible")) and numbers(entry.get("picture")):
                for j in range(2):
                    if abs(entry["picture"][j] - entry["visible"][j] - sum(bars[2*j:2*j+2])) > 1:
                        bad.append("可见内容与播放区、边距记录冲突")
                        break
        t = entry.get("time")
        if not numbers([t], 1, zero=True):
            pending.append("播放采样时刻")
        else:
            for stage in ("source", "transcode"):
                sample_time = mapping(mapping(chain).get(stage)).get("time")
                if not numbers([sample_time], 1, zero=True) or abs(sample_time-t) > 0.15:
                    pending.append(stage + " 缺同帧对照，无法归因")
    for key in size_keys:
        size = entry.get(key)
        if not numbers(size):
            pending.append(key + " 宽高")
        elif ratio and not md.matches(size, float(md.ratio(ratio))):
            bad.append(f"{key} {size} 偏离 {ratio}")
    report.add(label, bad, pending)
    report.results[-1]["measured"] = {k:entry[k] for k in (*size_keys, "decoded", "bars", "time", "poster_fit") if k in entry}


def evaluate(spec, digest, record):
    if (not isinstance(record, dict) or record.get("schema") != 2 or not digest
            or record.get("spec_sha256") != digest):
        raise ValueError("读回记录为空、版本不符或与本次交接不匹配")
    units, screens, videos, theme = parts(spec)
    if "reading" not in spec.get("layout", {}) or not (units or screens or videos or theme):
        raise ValueError("没有可核对的新版交接内容")
    report = Report()
    pending = spec["layout"]["reading"].get("rendered", {}).get("pending")
    if pending is None or pending:
        report.add("本地渲染", [], ["未核对" if pending is None else f"待核行 {pending}"])
    if record.get("reopened") is not True:
        report.add("存稿", [], ["缺保存后重开证据"])
    chains = mapping(record.get("videos"))
    if set(chains)-set(videos):
        report.add("上传与文件", ["额外视频位置"], [])
    for key, slot in videos.items():
        video_chain(slot, chains.get(key), report)
    views = mapping(record.get("views"))
    for surface, title in SURFACES.items():
        if surface not in BODY and not videos:
            continue
        samples = views.get(surface)
        if not isinstance(samples, list) or not samples:
            report.add(title, [], ["未测"])
            continue
        for index, view in enumerate(samples):
            view = mapping(view)
            env = view.get("environment")
            if not word(env):
                report.add(f"{title}/{index+1}", [], ["未记录环境"])
                if all(value is None for value in view.values()):
                    continue
            prefix = title + "/" + (env if word(env) else str(index+1))
            if surface in BODY:
                if units:
                    compare_blocks(units, view.get("blocks"), prefix + "/正文", report)
                    spans = spec["layout"]["reading"].get("spans", [])
                    if spans:
                        roles = mapping(view.get("intent_review"))
                        for span in spans:
                            key = intent_key(span)
                            decision = roles.get(key)
                            report.add(prefix + "/意图/" + key, [span["purpose"]] if decision is False else [],
                                       [] if type(decision) is bool else [span["purpose"]])
                            if "action" in span:
                                row = report.results[-1]
                                row["action"] = span["action"]
                                observed = view.get("source_url")
                                expected = spec["layout"]["reading"]["action"]["source_url"]
                                row["source_url_matches"] = observed == expected if isinstance(observed, str) else None
                for name, item in screens.items():
                    compare_group(item, mapping(view.get("groups")).get(name), prefix + "/" + name, report)
                if theme:
                    song = mapping(view.get("theme"))
                    bad, pending = [], []
                    flags(song, ("identity_match",), bad, pending)
                    for key, expected in (("native_cards", 1), ("empty_frames", 0), ("presentation", theme)):
                        if type(song.get(key)) != type(expected) or song.get(key) != expected:
                            (pending if song.get(key) is None else bad).append(key)
                    report.add(prefix + "/主题曲", bad, pending)
            rows = mapping(view.get("videos"))
            if set(rows)-set(videos):
                report.add(prefix, ["额外视频位置"], [])
            for key, slot in videos.items():
                compare_video(surface, slot, rows.get(key), chains.get(key), prefix + "/" + key, report)
    result = report.result()
    reading = spec["layout"]["reading"]
    if "action" in reading:
        result["action"] = dict(expected=reading["action"], review=reading.get("review", []),
                                scope="分段结论取自人工读回。地址字段相同不证明落地功能或渠道现状。")
    return result
