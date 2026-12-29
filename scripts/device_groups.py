"""并排展示已有屏幕。保留屏内比例和原色，外底与外轮廓属于整张图。"""
from __future__ import annotations

import re
from html import unescape
from urllib.parse import unquote


def _pillow():
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise RuntimeError("制作或检查并排图需要 Pillow") from None
    return Image, ImageDraw


def proportional(size, original):
    """允许一次按像素取整。比较屏内内容，不把手机外壳算在内。"""
    w, h = size
    x, y = original
    return abs(w*y-h*x) <= max(x, y) * 0.51


def _capture(d, ref, config):
    from article_plan import local_path, sha256
    Image, _ = _pillow()
    from PIL import ImageOps
    meta = config.get("device_sources", {}).get(ref, {})
    candidate = d / local_path(d, ref)
    original = d / local_path(d, meta.get("origin", ref))
    with Image.open(original) as src:
        screen = ImageOps.exif_transpose(src).convert("RGBA")
    with Image.open(candidate) as supplied:
        supplied_size = ImageOps.exif_transpose(supplied).size
    size = list(screen.size)
    digest = sha256(original)
    if "size" in meta and size != meta["size"]:
        raise ValueError(f"原屏尺寸与采集记录冲突：{ref}")
    if "sha256" in meta and digest != meta["sha256"]:
        raise ValueError(f"原屏与采集摘要冲突：{ref}")
    if not proportional(supplied_size, size):
        raise ValueError(f"中间图与原屏比例不同，核查拉伸或裁剪：{ref}")
    kind = meta.get("kind", "unknown")
    if kind not in ("device", "emulator", "browser", "unknown"):
        raise ValueError(f"未知的采集方式：{ref}")
    if candidate != original:
        # 只用上游文件排版。不能让同尺寸重画或另一屏冒充采集文件。
        if supplied_size == screen.size and sha256(candidate) != digest:
            with Image.open(candidate) as supplied:
                if ImageOps.exif_transpose(supplied).convert("RGBA").tobytes() != screen.tobytes():
                    raise ValueError(f"同尺寸中间图与原屏内容不同：{ref}")
    record = meta.get("record")
    traced = (kind != "unknown" and "size" in meta and "sha256" in meta
              and isinstance(record, str) and bool(record.strip()))
    return screen, dict(kind=kind, size=size, sha256=digest, input_size=list(supplied_size),
                        traced=traced, record=record if traced else None)


def prepared(item, path):
    """核对上传前交接副本，保存逐屏投影以便和真实读回分开比较。"""
    if not item.get("geometry"):
        return
    Image, _ = _pillow()
    with Image.open(path) as image:
        width, height = image.size
        if "A" not in image.getbands() or image.getpixel((0, 0))[-1] != 0:
            raise ValueError("并排图交接副本丢失透明角")
    geo = item["geometry"]
    w, h = geo["canvas"]
    if not proportional([width, height], [w, h]):
        raise ValueError("交接缩图改变画布比例")
    sx, sy = width/w, height/h
    geo["upload"] = dict(canvas=[width, height], projected=[
        [round(x*sx, 3), round(y*sy, 3), round(i*sx, 3), round(j*sy, 3)]
        for x, y, i, j in item["screens"]])


def _legacy(screens, config):
    """只复核既有直角拼图，沿用旧画布、屏幕位置和逐像素结果。"""
    Image, ImageDraw = _pillow()
    unit = max(1, round(max(im.height for im in screens) / 320))
    pad, bezel, gap = unit * 10, unit * 4, unit * 7
    if config.get("device_fit") == "equal_height" and config.get("device_sources"):
        # 增大独立边框之间的白色间隔。窄屏、宽屏只改变所占宽度。
        gap = unit * 28
    width = sum(im.width + 2 * bezel for im in screens) + 2 * pad + gap * (len(screens)-1)
    height = max(im.height for im in screens) + 2 * (pad + bezel)
    out = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(out)
    draw.rounded_rectangle((0, 0, width-1, height-1), unit*11, fill="white",
                           outline="#cad0d6", width=unit)
    x = pad + bezel
    positions = []
    for screen in screens:
        y = (height - screen.height)//2
        draw.rounded_rectangle((x-bezel, y-bezel, x+screen.width+bezel-1, y+screen.height+bezel-1),
                               bezel, fill="#24282b")
        out.paste(screen, (x, y))
        positions.append([x, y, screen.width, screen.height])
        x += screen.width + 2*bezel + gap
    return out, positions


def _phones(screens):
    Image, ImageDraw = _pillow()
    tallest = max(im.height for im in screens)
    scale = tallest / 1920
    pad, top, bezel, gap, corner = [max(1, round(v*scale)) for v in (65, 61, 29, 168, 136)]
    pad, top, gap = max(5, pad), max(5, top), max(5, gap)
    width = sum(im.width+2*bezel for im in screens) + 2*pad + gap*(len(screens)-1)
    height = tallest + 2*(top+bezel)
    out = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(out)
    draw.rounded_rectangle((0, 0, width-1, height-1), corner, fill="white")
    x = pad + bezel
    positions = []
    for screen in screens:
        w, h = screen.size
        y = (height-h)//2
        radius = min(max(2, round(76*scale)), w//2, h//2)
        left, right, edge = x-bezel, x+w+bezel-1, y-bezel
        depth = max(1, round(5*scale))
        for start, length, side in ((380, 110, left-depth), (530, 110, left-depth), (465, 152, right)):
            button = edge + round(start*h/1920)
            draw.rounded_rectangle((side, button, side+depth, button+round(length*h/1920)),
                                   depth, fill="#484d4f")
        for step, color in ((0, "#393d40"), (3, "#9c9c9b"), (6, "#121619")):
            inset = round(step*scale)
            draw.rounded_rectangle((left+inset, edge+inset, right-inset, y+h+bezel-1-inset),
                                   radius+bezel-inset, fill=color)
        mask = Image.new("L", (w, h))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w-1, h-1), radius, fill=255)
        out.paste(screen, (x, y), mask)
        positions.append([x, y, w, h])
        x += w + 2*bezel + gap
    return out, positions


def _registered(image, screens, positions):
    """接受同尺寸的独立渲染。壳体允许不同的光影，逐屏核对圆角内全部像素。"""
    from math import isqrt
    from PIL import Image, ImageChops, ImageDraw
    scale = max(im.height for im in screens) / 1920
    width, height = image.size
    # 低分辨率下侧键不足两个像素，独立渲染无法可靠采样，只接受原合成结果。
    if scale < 0.4 or any(image.getpixel(p)[3] for p in (
            (0, 0), (width-1, 0), (0, height-1), (width-1, height-1))):
        return False
    if any(image.getpixel(p) != (255, 255, 255, 255) for p in (
            (width//2, 5), (width//2, height-6), (5, height//2), (width-6, height//2))):
        return False
    bezel = round(29*scale)
    for screen, (x, y, w, h) in zip(screens, positions):
        # 大圆角、细黑边、左右侧键。检查按屏高投影的位置，拒绝裸贴的直角屏。
        if min(w, h) < 2*round(76*scale):
            return False
        left, right, top = x-bezel, x+w+bezel-1, y-bezel
        depth = max(1, round(2*scale))
        dark = [(x-depth, y+h//2), (x+w+depth, y+h//2),
                (left-depth, top+round(435*h/1920)), (left-depth, top+round(585*h/1920)),
                (right+depth, top+round(541*h/1920))]
        arc = round(14*scale)
        dark.extend((i, j) for i in (x+arc, x+w-1-arc) for j in (y+arc, y+h-1-arc))
        if any(max(image.getpixel(p)[:3]) > 130 or image.getpixel(p)[3] != 255 for p in dark):
            return False
        if any(min(image.getpixel(p)[:3]) < 210 for p in ((left, top), (right, top), (x, y))):
            return False
        # 浏览器与 Pillow 在圆弧抗锯齿的边缘可相差一个像素。
        r = min(round(76*scale), w//2, h//2)
        mask = Image.new("L", (w, h), 255)
        draw = ImageDraw.Draw(mask)
        for i in range(r):
            margin = r - isqrt(max(0, r*r - (r+1-i)**2))
            for j in (i, h-1-i):
                draw.line((0, j, margin, j), fill=0)
                draw.line((w-1-margin, j, w-1, j), fill=0)
        diff = ImageChops.difference(image.crop((x, y, x+w, y+h)), screen)
        if any(ImageChops.multiply(channel, mask).getbbox() for channel in diff.split()):
            return False
    return True


def compose(d, groups, *, config=None, dry_run=False):
    """按稿内声明逐组生成。禁止越界或覆盖异稿。"""
    from article_plan import local_path
    if not groups:
        raise ValueError("请在 layout.device_groups 指定并排图和原屏")
    Image, ImageDraw = _pillow()
    config = config or {}
    results = []
    for name, refs in groups.items():
        if not refs:
            continue
        dest = d / local_path(d, name)
        if dest.suffix.lower() != ".png" or (d/name).is_symlink():
            raise ValueError("并排图请使用新的 PNG 文件名")
        if len(refs) < 2:
            raise ValueError("并排图需要至少两张原屏")
        targets = {local_path(d, p) for p in config.get("device_groups", groups)}
        for ref in refs:
            origin = config.get("device_sources", {}).get(ref, {}).get("origin", ref)
            if any(local_path(d, value) in targets for value in (origin, ref)):
                raise ValueError("不能用已声明的拼图代替原屏")
        sources = [_capture(d, ref, config) for ref in refs]
        screens = [x[0] for x in sources]
        if config.get("device_fit") == "equal_height":
            common = min(im.height for im in screens)
            screens = [im if im.height == common else im.resize(
                (max(1, round(common*im.width/im.height)), common), Image.Resampling.LANCZOS)
                       for im in screens]
        for screen, (_, capture) in zip(screens, sources):
            if not proportional(screen.size, capture["size"]):
                raise ValueError("原屏过小，等高缩放丢失比例")
        out, positions = _phones(screens)
        if dest.exists():
            with Image.open(dest) as src:
                actual = src.convert("RGBA")
            if actual.size == out.size:
                matches = actual.tobytes() == out.tobytes() or (
                    all(record["traced"] for _, record in sources)
                    and _registered(actual, screens, positions))
            else:
                out, positions = _legacy(screens, config)
                matches = actual.size == out.size and actual.tobytes() == out.tobytes()
            if not matches:
                raise ValueError(f"并排图目标已有不同内容，请另选文件名：{name}")
        elif not dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as f:
                out.save(f, format="PNG")
        width, height = out.size
        results.append(dict(path=name, screens=positions,
                            geometry=dict(canvas=[width, height], sources=[x[1] for x in sources])))
    if not results:
        raise ValueError("没有待合成的原屏组")
    return results


def annotate(d, images, config, missing, review):
    groups = config.get("device_groups", {})
    prefixes = tuple(config.get("device_alt_prefixes", []))
    for item in images:
        name = item["path"]
        explicit = name in groups
        if not explicit and not item["alt"].startswith(prefixes):
            continue
        item["role"] = "device_group"
        if name.startswith(("https://", "http://", "data:")):
            review.append("核对远程并排图的外底与圆角：" + item["alt"])
            continue
        if not (d/name).is_file():
            continue
        if explicit and groups[name]:
            try:
                result = compose(d, {name: groups[name]}, config=config, dry_run=True)[0]
                item.update(screens=result["screens"], geometry=result["geometry"])
            except (ValueError, OSError, RuntimeError) as exc:
                missing.append(f"并排图与原屏不一致：{exc}")
        # 不按色值替换成图，避免误改屏幕里的同色区域。
        try:
            Image, _ = _pillow()
            with Image.open(d/name) as src:
                w, h = src.size
                samples = src.convert("RGBA")
                inset = max(1, 2 * round(h / 348))
                white = all(samples.getpixel(pt) == (255, 255, 255, 255) for pt in
                            ((w//2, inset), (w//2, h-1-inset), (inset, h//2), (w-1-inset, h//2)))
                rounded = all(samples.getpixel(pt)[3] == 0 for pt in ((0,0),(0,h-1),(w-1,0),(w-1,h-1)))
        except (OSError, RuntimeError, IndexError):
            review.append(f"未能检查并排图，请核对白底、整图圆角和屏幕原色：{name}")
            continue
        item.update(white_margin=white, transparent_corners=rounded)
        if not (white and rounded):
            review.append(f"并排图需复核纯白外底和透明圆角，建议用原屏重新合成：{name}")
    for name in groups.keys() - {i["path"] for i in images}:
        missing.append("并排图未绑定正文：" + name)


def style_groups(body, images, radius):
    names = {i["path"] for i in images if i.get("role") == "device_group"}
    if not names:
        return body
    def style(match):
        tag = match.group()
        src = re.search(r"""\bsrc=["']([^"']+)["']""", tag)
        if not src or unquote(unescape(src[1])).removeprefix("./") not in names:
            return tag
        old = re.search(r"""\sstyle=(["'])(.*?)\1""", tag)
        css = re.sub(r"(?:^|;)\s*(?:border(?:-[a-z-]+)?|background(?:-color)?|box-sizing|box-shadow|outline)\s*:[^;]*", "",
                     old[2] if old else "", flags=re.I)
        attrs = (f' style="{css.strip(" ;")};box-sizing:border-box;background:transparent;'
                 f'border:0;box-shadow:none;border-radius:{radius};"')
        return tag.replace(old[0], attrs) if old else tag.replace("<img", "<img" + attrs, 1)
    return re.sub(r"<img\b[^>]*>", style, body, flags=re.I)
