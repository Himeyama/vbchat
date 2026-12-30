"""assets/logos の SVG から、看板に貼る1枚の絵と、その中の位置の表を作る。

uv run --no-project --with numpy --with pillow --with resvg_py python -I -X utf8 scripts/pack_logos.py
"""

import io
import json
import re
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
LOGOS = ROOT / "assets" / "logos"
ATLAS = 2048
MARGIN = 8


def content(path: Path) -> Image.Image:
    """地を除いた図柄だけを、透明な背景で大きく描いて切り出す。"""
    s = path.read_text(encoding="utf-8")
    s = re.sub(r'<rect [^>]*/>', "", s)
    w, h = map(int, re.search(r'viewBox="0 0 (\d+) (\d+)"', s).groups())
    s = s.replace(f'width="{w}" height="{h}"', f'width="{w * 4}" height="{h * 4}"', 1)
    image = Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=s)))).convert("RGBA")
    return image.crop(image.getchannel("A").getbbox())


def main() -> None:
    atlas = Image.new("RGB", (ATLAS, ATLAS))
    table = []
    for n in range(1, 15):
        # 店の地の色は、横書きのものにそろえる
        yoko = (LOGOS / f"{n:02}_yoko.svg").read_text(encoding="utf-8")
        bg = re.search(r'<rect [^>]*fill="(#\w+)"', yoko).group(1)
        entry = {"bg": bg}
        cells = {
            "yoko": ((n - 1) % 2 * 1024, (n - 1) // 2 * 144, 1024, 144),
            "tate": ((n - 1) * 144, 1008, 144, 1024),
        }
        for kind, (x, y, w, h) in cells.items():
            art = content(LOGOS / f"{n:02}_{kind}.svg")
            k = min((w - MARGIN * 2) / art.width, (h - MARGIN * 2) / art.height)
            art = art.resize((round(art.width * k), round(art.height * k)), Image.Resampling.LANCZOS)
            left, top = x + (w - art.width) // 2, y + (h - art.height) // 2
            atlas.paste(bg, (x, y, x + w, y + h))
            atlas.paste(art, (left, top), art)
            # UV は左下が原点。rect は図柄の範囲、blank は地だけの点
            entry[kind] = {
                "rect": [left / ATLAS, 1 - (top + art.height) / ATLAS, (left + art.width) / ATLAS, 1 - top / ATLAS],
                "blank": [(x + 3) / ATLAS, 1 - (y + 3) / ATLAS],
                "aspect": art.width / art.height,
            }
        table.append(entry)
    (ROOT / "public" / "textures").mkdir(exist_ok=True)
    atlas.save(ROOT / "public" / "textures" / "logos.webp", quality=94)
    (LOGOS / "atlas.json").write_text(json.dumps(table), encoding="utf-8")
    print(np.asarray(atlas).shape, len(table))


if __name__ == "__main__":
    main()
