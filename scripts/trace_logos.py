"""ロゴシート2枚をトレースして、SVG にする。

uv run --no-project --with numpy --with pillow --with scipy --with potracer --with resvg_py python -I -X utf8 scripts/trace_logos.py [確認用PNGのフォルダー]
"""

import sys
from pathlib import Path

import numpy as np
import potrace
from PIL import Image
from scipy import ndimage

LOGOS = Path(__file__).resolve().parent.parent / "assets" / "logos"
SCALE = 8  # 拡大してから輪郭を取り、画素の段差を消す


def runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """True が続く区間の [開始, 終了) の一覧。"""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], mask.astype(np.int8), [0]))))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def find_bars(rgb: np.ndarray) -> list[tuple[int, int, int, int]]:
    """白地の上の帯を、上から(横書き)または左から(縦書き)の順に返す。"""
    colored = np.abs(rgb - 255.0).sum(axis=2) > 30
    labels, _ = ndimage.label(colored)
    boxes = []
    for ys, xs in ndimage.find_objects(labels):
        h, w = ys.stop - ys.start, xs.stop - xs.start
        if h > 60 and w > 60 and max(h, w) > 500:
            boxes.append((xs.start, ys.start, xs.stop, ys.stop))
    return sorted(boxes, key=lambda b: b[0] if b[3] - b[1] > b[2] - b[0] else b[1])


def hex_color(c: np.ndarray) -> str:
    return "#%02x%02x%02x" % tuple(int(round(float(v))) for v in c)


def coverage(crop: np.ndarray) -> tuple[np.ndarray, str, str]:
    """地の色と図の色を推定し、各画素の図の割合(0〜1)を返す。"""
    bg = np.median(crop.reshape(-1, 3), axis=0)
    dist = np.linalg.norm(crop - bg, axis=2)
    top = np.percentile(dist, 99.5)
    fg = np.median(crop[dist > top * 0.8], axis=0)
    d = fg - bg
    return np.clip((crop - bg) @ d / (d @ d), 0, 1), hex_color(bg), hex_color(fg)


def point(p, ox: float, oy: float) -> str:
    return f"{p.x / SCALE + ox:.2f} {p.y / SCALE + oy:.2f}"


def trace(cover: np.ndarray, ox: int, oy: int) -> str:
    """図の割合の配列を、SVG のパス(穴は evenodd で抜く)にする。"""
    pad = 4
    big = Image.fromarray(np.pad(cover, pad).astype(np.float32), "F")
    big = big.resize((big.width * SCALE, big.height * SCALE), Image.Resampling.BICUBIC)
    mask = ndimage.gaussian_filter(np.asarray(big), SCALE * 0.4) > 0.5
    ox, oy = ox - pad, oy - pad
    parts: list[str] = []
    # かたまりごとに輪郭を取る(全体をまとめて渡すと遅い)
    labels, _ = ndimage.label(mask, structure=np.ones((3, 3)))
    for i, (ys, xs) in enumerate(ndimage.find_objects(labels), 1):
        piece = np.pad(labels[ys, xs] == i, 2)
        if piece.sum() < SCALE * SCALE:  # 元の1画素より小さい点は捨てる
            continue
        x0 = ox + (xs.start - 2) / SCALE
        y0 = oy + (ys.start - 2) / SCALE
        path = potrace.Bitmap(Image.fromarray(np.where(piece, 0, 255).astype(np.uint8))).trace(
            turdsize=SCALE * 2, alphamax=1.0, opticurve=True, opttolerance=0.4
        )
        for curve in path:
            d = [f"M{point(curve.start_point, x0, y0)}"]
            for s in curve.segments:
                if s.is_corner:
                    d.append(f"L{point(s.c, x0, y0)}L{point(s.end_point, x0, y0)}")
                else:
                    d.append(f"C{point(s.c1, x0, y0)} {point(s.c2, x0, y0)} {point(s.end_point, x0, y0)}")
            parts.append("".join(d) + "Z")
    return "".join(parts)


def svg(w: int, h: int, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'width="{w}" height="{h}">\n{body}</svg>\n'
    )


def main() -> None:
    check = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    for kind in ("yoko", "tate"):
        rgb = np.asarray(Image.open(LOGOS / f"sheet_{kind}.jpg").convert("RGB"), dtype=np.float64)
        height, width = rgb.shape[:2]
        bars = find_bars(rgb)
        if len(bars) != 14:
            raise SystemExit(f"{kind}: 帯が {len(bars)} 本。14 本のはず")
        sheet = [f'<rect width="{width}" height="{height}" fill="#ffffff"/>\n']
        # 縁のぼけで数画素ばらつくので、中心を保ったまま大きさをそろえる
        bw = int(np.median([b[2] - b[0] for b in bars]))
        bh = int(np.median([b[3] - b[1] for b in bars]))
        bars = [
            (x0, y0, x0 + bw, y0 + bh)
            for x0, y0 in (((b[0] + b[2] - bw) // 2, (b[1] + b[3] - bh) // 2) for b in bars)
        ]

        # 番号(横書きは帯の左、縦書きは帯の上)
        area = rgb[:, : bars[0][0] - 8] if kind == "yoko" else rgb[: bars[0][1] - 8]
        ink = np.clip((255 - area.mean(axis=2)) / 235, 0, 1)
        sheet.append(f'<path id="numbers" fill="#111111" fill-rule="evenodd" d="{trace(ink, 0, 0)}"/>\n')

        for n, (x0, y0, x1, y1) in enumerate(bars, 1):
            # 帯の縁の混色は使わない
            crop = rgb[y0 + 4 : y1 - 4, x0 + 4 : x1 - 4]
            cover, bg, fg = coverage(crop)
            w, h = x1 - x0, y1 - y0
            d = trace(cover, 4, 4)
            body = (
                f'<rect width="{w}" height="{h}" fill="{bg}"/>\n'
                f'<path fill="{fg}" fill-rule="evenodd" d="{d}"/>\n'
            )
            (LOGOS / f"{n:02}_{kind}.svg").write_text(svg(w, h, body), encoding="utf-8")
            sheet.append(f'<g id="shop{n:02}" transform="translate({x0} {y0})">\n{body}</g>\n')
            print(kind, n, (x0, y0, w, h), bg, fg, flush=True)

        text = svg(width, height, "".join(sheet))
        (LOGOS / f"sheet_{kind}.svg").write_text(text, encoding="utf-8")
        if check:
            import resvg_py

            check.mkdir(parents=True, exist_ok=True)
            (check / f"sheet_{kind}.png").write_bytes(bytes(resvg_py.svg_to_bytes(svg_string=text)))


if __name__ == "__main__":
    main()
