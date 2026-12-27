"""Genera recursos/logo.ico y recursos/logo.png a partir de recursos/logo.svg.

Uso:  uv run --with pillow python herramientas/make_icon.py
El SVG solo contiene polígonos con trazo redondeado; se rasterizan con Pillow
(sobremuestreo 8x) para no depender de cairo.
"""

import re
from pathlib import Path

from PIL import Image, ImageDraw

RECURSOS = Path(__file__).resolve().parent.parent / "recursos"
SS = 8  # sobremuestreo


def parse_svg(svg: str):
    vb = [float(x) for x in re.search(r'viewBox="([^"]+)"', svg).group(1).split()]
    shapes = []
    for m in re.finditer(r"<polygon([^>]*)/>", svg):
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
        pts = [tuple(map(float, p.split(","))) for p in attrs["points"].split()]
        shapes.append((pts, attrs.get("fill", "#000"), float(attrs.get("stroke-width", 0))))
    return vb, shapes


def render(size: int, vb, shapes, pad_ratio: float = 0.06) -> Image.Image:
    _, _, w, h = vb
    big = size * SS
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    avail = big * (1 - 2 * pad_ratio)
    scale = avail / w  # el logo es más ancho que alto
    ox = (big - w * scale) / 2
    oy = (big - h * scale) / 2
    halo = max(HALO_SVG * scale, 1.2 * big / size)  # al menos ~1,2 px en el tamaño final
    for pts, color, sw in shapes:
        P = [(ox + x * scale, oy + y * scale) for x, y in pts]
        r = sw * scale / 2
        if color.lower() in ("#000000", "#000", "black"):
            # borde blanco para que la franja negra se vea sobre fondos oscuros
            stroke(d, P, r + halo, "#FFFFFF")
        stroke(d, P, r, color)
    return img.resize((size, size), Image.LANCZOS)


HALO_SVG = 6  # grosor del borde blanco, en unidades del SVG


def stroke(d: ImageDraw.ImageDraw, P, r: float, color: str) -> None:
    d.polygon(P, fill=color)
    for i in range(len(P)):  # trazo con unión redondeada
        a, b = P[i], P[(i + 1) % len(P)]
        d.line([a, b], fill=color, width=max(1, round(2 * r)))
        d.ellipse([a[0] - r, a[1] - r, a[0] + r, a[1] + r], fill=color)


def main():
    vb, shapes = parse_svg((RECURSOS / "logo.svg").read_text(encoding="utf-8"))
    render(256, vb, shapes).save(RECURSOS / "logo.png")
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    frames = [render(s, vb, shapes, pad_ratio=0.02 if s <= 24 else 0.06) for s in sizes]
    frames[-1].save(RECURSOS / "logo.ico", sizes=[(s, s) for s in sizes], append_images=frames[:-1])
    print("ok:", RECURSOS / "logo.ico")


if __name__ == "__main__":
    main()
