"""并排展示已有屏幕。保留每一屏原像素，外底与外轮廓属于整张图。"""
from __future__ import annotations

from io import BytesIO
import re
from html import unescape
from urllib.parse import unquote


def _pillow():
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        raise RuntimeError("制作或检查并排图需要 Pillow") from None
    return Image, ImageDraw


def compose(d, groups, *, dry_run=False):
    """按稿内声明逐组生成。禁止越界或覆盖异稿。"""
    from article_plan import local_path
    if not groups:
        raise ValueError("请在 layout.device_groups 指定并排图和原屏")
    Image, ImageDraw = _pillow()
    results = []
    for name, refs in groups.items():
        if not refs:
            continue
        dest = d / local_path(d, name)
        if dest.suffix.lower() != ".png" or (d/name).is_symlink():
            raise ValueError("并排图请使用新的 PNG 文件名")
        screens = []
        for ref in refs:
            with Image.open(d / local_path(d, ref)) as src:
                screens.append(src.convert("RGBA"))
        unit = max(1, round(max(im.height for im in screens) / 320))
        pad, bezel, gap = unit * 10, unit * 4, unit * 7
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
        buf = BytesIO()
        out.save(buf, format="PNG")
        if dest.exists():
            if dest.read_bytes() != buf.getvalue():
                raise ValueError(f"并排图目标已有不同内容，请另选文件名：{name}")
        elif not dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as f:
                f.write(buf.getvalue())
        results.append({"path": name, "screens": positions})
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
                item["screens"] = compose(d, {name: groups[name]}, dry_run=True)[0]["screens"]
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
        css = re.sub(r"(?:^|;)\s*(?:border-radius|background(?:-color)?|border|box-sizing)\s*:[^;]*", "",
                     old[2] if old else "", flags=re.I)
        attrs = (f' style="{css.strip(" ;")};box-sizing:border-box;background:#fff;'
                 f'border:1px solid #cad0d6;border-radius:{radius};"')
        return tag.replace(old[0], attrs) if old else tag.replace("<img", "<img" + attrs, 1)
    return re.sub(r"<img\b[^>]*>", style, body, flags=re.I)
