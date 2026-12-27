"""本地显示比例和独立的保存后画面核验。只读文件，不访问平台。"""
from __future__ import annotations

from fractions import Fraction
import json
import math
import shutil
import subprocess


def ratio(value):
    x, y = str(value).split(":")
    if not (x.isdecimal() and y.isdecimal() and int(x) > 0 and int(y) > 0):
        raise ValueError("显示比例应为正整数 宽:高")
    return Fraction(int(x), int(y))


def describe(stream):
    """先换算非方形像素，再按显示矩阵旋转。"""
    width, height = int(stream["width"]), int(stream["height"])
    if min(width, height) <= 0:
        raise ValueError("视频没有有效尺寸")
    angle = next((row["rotation"] for row in stream.get("side_data_list", []) if "rotation" in row),
                 stream.get("tags", {}).get("rotate", 0))
    rotation = float(angle) % 360
    if rotation not in (0, 90, 180, 270):
        raise ValueError("需人工核对非直角旋转")
    sar = stream.get("sample_aspect_ratio")
    dar = stream.get("display_aspect_ratio")
    if sar not in (None, "N/A", "0:1"):
        aspect = Fraction(width, height) * ratio(sar)
        basis = "sar"
    elif dar not in (None, "N/A", "0:1"):
        aspect = ratio(dar)
        basis = "dar"
    else:
        aspect = Fraction(width, height)
        basis = "square_pixels_assumed"
    if rotation in (90, 270):
        aspect = 1 / aspect
    return dict(encoded=[width, height], rotation=int(rotation), basis=basis,
                ratio=f"{aspect.numerator}:{aspect.denominator}")


def probe(path, declared=None):
    requested = ratio(declared) if declared is not None else None
    display = {"basis": "unknown", "ratio": None}
    binary = shutil.which("ffprobe")
    if binary and path.is_file():
        try:
            data = subprocess.run([
                binary, "-v", "error", "-protocol_whitelist", "file", "-select_streams", "V:0",
                "-show_entries", "stream=width,height,sample_aspect_ratio,display_aspect_ratio:"
                "stream_side_data=rotation:stream_tags=rotate", "-of", "json", str(path)
            ], capture_output=True, timeout=12, check=True)
            display = describe(json.loads(data.stdout)["streams"][0])
        except (OSError, subprocess.SubprocessError, IndexError, KeyError, ValueError, TypeError):
            pass
    if requested and not display["ratio"]:
        return dict(basis="declared", ratio=f"{requested.numerator}:{requested.denominator}")
    if requested and requested != ratio(display["ratio"]):
        raise ValueError(f"声明比例与源文件不符，实测 {display['ratio']}")
    return display


def cover_size(path):
    try:
        from PIL import Image, ImageOps
        with Image.open(path) as src:
            return list(ImageOps.exif_transpose(src).size)
    except (ImportError, OSError, ValueError):
        return None


def matches(size, aspect):
    if not (isinstance(size, list) and len(size) == 2 and
            all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in size)):
        return False
    # 容纳播放器整像素取整。量实际画面区域，排除独立控制条。
    w, h = size
    return abs(w / h / aspect - 1) <= 0.01


def check_readback(spec, digest, record):
    """复核人工或外部工具记录的重开尺寸，不能替代采集、平台授权或真机验收。"""
    if not isinstance(record, dict) or record.get("spec_sha256") != digest or record.get("reopened") is not True:
        raise ValueError("缺少本次交接单对应的保存重开证据")
    videos = {s["id"]: s["display"] for s in spec["media_slots"] if "display" in s}
    themes = [s for s in spec["media_slots"] if "presentation" in s]
    if not videos and not themes:
        raise ValueError("交接单没有待核视频或主题曲")
    issues = []
    for side in ("editor", "reader"):
        rows = record.get(side)
        if not isinstance(rows, list) or not rows:
            issues.append(f"{side} 缺少画面记录")
            continue
        for view in rows:
            if not isinstance(view, dict) or not str(view.get("surface") or "").strip():
                issues.append(f"{side} 未说明实测环境")
                continue
            if themes:
                song = view.get("theme")
                if (not isinstance(song, dict) or song.get("identity_match") is not True or
                        type(song.get("native_cards")) is not int or song["native_cards"] != 1 or
                        type(song.get("empty_frames")) is not int or song["empty_frames"] != 0 or
                        song.get("presentation") != themes[0]["presentation"]):
                    issues.append(f"{side}/{view['surface']} 主题曲空框、重复或缺少单卡证据")
            samples = view.get("videos", {})
            if not isinstance(samples, dict) or set(samples) != set(videos):
                issues.append(f"{side} 视频位置不一致")
                continue
            for key, display in videos.items():
                label = f"{side}/{view['surface']}/{key}"
                item = samples[key]
                if not display["ratio"] or not isinstance(item, dict):
                    issues.append(label + " 缺少源比例或画面证据")
                    continue
                aspect = float(ratio(display["ratio"]))
                for field in ("frame", "poster", "picture"):
                    if not matches(item.get(field), aspect):
                        issues.append(f"{label} {field} 缺失或偏离 {display['ratio']}")
                for field in ("identity_match", "poster_match", "playing", "full_picture", "no_added_bars"):
                    if item.get(field) is not True:
                        issues.append(f"{label} {field} 未通过")
    if issues:
        raise ValueError("媒体版式未验收：\n" + "\n".join(issues))
