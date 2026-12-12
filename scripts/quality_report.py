#!/usr/bin/env python3
"""Relatório de qualidade: traça fixtures, renderiza os SVGs e compara com o
raster original.

Mede RMSE, erro máximo por canal, bytes e número de comandos de path. Serve
para comparar tentativas de melhoria de curva antes de tocar nas goldens.

Uso:

    cargo build --release -p mysvg-cli
    /tmp/vtenv/bin/python scripts/quality_report.py [-k nome]
"""
import argparse
import io
import os
import re
import subprocess
import sys
import tempfile

import cairosvg
import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "target", "release", "mysvg")
WORK = os.path.join(tempfile.gettempdir(), "mysvg-quality")

SS = 4  # supersampling para anti-aliasing sintético


def mask_shape(w, h, inside):
    """Máscara booleana com 4x4 amostras por pixel."""
    yy, xx = np.mgrid[0:h, 0:w]
    acc = np.zeros((h, w), dtype=np.float64)
    for sy in range(SS):
        for sx in range(SS):
            x = xx + (sx + 0.5) / SS
            y = yy + (sy + 0.5) / SS
            acc += inside(x, y)
    return acc / (SS * SS)


def rgba(mask, color):
    h, w = mask.shape
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., 0] = color[0]
    out[..., 1] = color[1]
    out[..., 2] = color[2]
    out[..., 3] = (mask * 255.0 + 0.5).astype(np.uint8)
    return out


def ellipse(w=160, h=120):
    cx, cy = w / 2.0, h / 2.0
    rx, ry = w * 0.40, h * 0.32
    return rgba(mask_shape(w, h, lambda x, y: ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0), (30, 60, 220))


def arc_band(w=160, h=160):
    cx, cy, r0, r1 = 80.0, 90.0, 48.0, 62.0
    return rgba(
        mask_shape(
            w,
            h,
            lambda x, y: (r0 <= np.hypot(x - cx, y - cy)) & (np.hypot(x - cx, y - cy) <= r1) & (y < cy - 4),
        ),
        (220, 40, 40),
    )


def rounded_square(w=140, h=140):
    half, radius = 46.0, 34.0
    cx, cy = w / 2.0, h / 2.0

    def inside(x, y):
        dx, dy = abs(x - cx), abs(y - cy)
        qx, qy = dx - (half - radius), dy - (half - radius)
        qx, qy = np.maximum(qx, 0.0), np.maximum(qy, 0.0)
        return (np.hypot(qx, qy) <= radius) & (dx <= half) & (dy <= half)

    return rgba(mask_shape(w, h, inside), (20, 120, 60))


def star(w=160, h=160):
    cx, cy = w / 2.0, h / 2.0
    points = []
    for i in range(10):
        angle = -np.pi / 2 + i * np.pi / 5
        rad = 60.0 if i % 2 == 0 else 26.0
        points.append((cx + rad * np.cos(angle), cy + rad * np.sin(angle)))

    def inside(x, y):
        result = np.zeros(x.shape, dtype=bool)
        for i in range(len(points)):
            x1, y1 = points[i]
            x2, y2 = points[(i + 1) % len(points)]
            cond = (y1 > y) != (y2 > y)
            cross = (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1
            result ^= cond & (x < cross)
        return result

    return rgba(mask_shape(w, h, inside), (200, 150, 20))


def wave_band(w=180, h=110):
    amp, thickness = 24.0, 9.0

    def inside(x, y):
        t = (x - 20.0) / 140.0 * 2.0 * np.pi
        return np.abs(y - (h / 2.0 + amp * np.sin(t))) <= thickness / 2.0

    return rgba(mask_shape(w, h, inside), (120, 30, 160))


def spiral_wedge(w=160, h=160):
    """Caso de estresse: braços separados por cortes radiais que afinam até
    menos de 1 px. A segmentação não preserva essas pontas."""
    cx, cy = w / 2.0, h / 2.0

    def inside(x, y):
        dx, dy = x - cx, y - cy
        r = np.hypot(dx, dy)
        angle = np.arctan2(dy, dx)
        t = (r - 12.0) / 7.0
        phase = np.mod(t * 2.0 * np.pi + angle, 2.0 * np.pi)
        return (r >= 12.0) & (r <= 66.0) & (phase <= np.pi * 1.15)

    return rgba(mask_shape(w, h, inside), (10, 140, 150))


def spiral_stroke(w=160, h=160):
    """Traço fino realista: espiral de 4 voltas com 6 px de espessura."""
    scale = 4
    canvas = Image.new("L", (w * scale, h * scale), 0)
    draw = ImageDraw.Draw(canvas)
    points = []
    for index in range(1200):
        theta = index / 1199 * 8.0 * np.pi
        radius = 8.0 + 58.0 * theta / (8.0 * np.pi)
        x = (w / 2.0 + radius * np.cos(theta)) * scale
        y = (h / 2.0 + radius * np.sin(theta)) * scale
        points.append((x, y))
    draw.line(points, fill=255, width=6 * scale, joint="curve")
    canvas = canvas.resize((w, h), Image.LANCZOS)
    mask = np.asarray(canvas, dtype=np.float64) / 255.0
    return rgba(mask, (10, 140, 150))


def two_discs(w=160, h=100):
    def inside_a(x, y):
        return np.hypot(x - 55.0, y - 50.0) <= 32.0

    def inside_b(x, y):
        return np.hypot(x - 105.0, y - 50.0) <= 32.0

    a = rgba(mask_shape(w, h, inside_a), (210, 60, 40))
    b = rgba(mask_shape(w, h, inside_b), (40, 90, 210))
    out = np.zeros((h, w, 4), dtype=np.uint8)
    for layer in (a, b):
        alpha = layer[..., 3:4] / 255.0
        out[..., :3] = (layer[..., :3] * alpha + out[..., :3] * (1 - alpha)).astype(np.uint8)
        out[..., 3] = np.maximum(out[..., 3], layer[..., 3])
    return out


FIXTURES = {
    "ellipse": ellipse,
    "arc-band": arc_band,
    "rounded-square": rounded_square,
    "star": star,
    "wave": wave_band,
    "spiral-wedge": spiral_wedge,
    "spiral-stroke": spiral_stroke,
    "two-discs": two_discs,
}

DOC_FIXTURES = {
    "oip": os.path.join(ROOT, "docs", "OIP.png"),
    "nodejs": os.path.join(ROOT, "docs", "nodejs.png"),
}


def flat(array):
    alpha = array[..., 3:4] / 255.0
    return array[..., :3] * alpha + 255.0 * (1.0 - alpha)


def measure(png, svg_bytes):
    original = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"), dtype=np.float64)
    h, w = original.shape[:2]
    rendered = cairosvg.svg2png(bytestring=svg_bytes, output_width=w, output_height=h)
    result = np.asarray(Image.open(io.BytesIO(rendered)).convert("RGBA"), dtype=np.float64)
    difference = np.abs(flat(original) - flat(result))
    rmse = float(np.sqrt((difference ** 2).mean()))
    nodes = len(re.findall(rb"[MLCAZmlcaz]", svg_bytes))
    return rmse, float(difference.max()), len(svg_bytes), nodes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-k", "--key", help="filtra fixtures pelo nome")
    parser.add_argument("--save", help="diretório para copiar os SVGs gerados")
    args = parser.parse_args()

    os.makedirs(WORK, exist_ok=True)
    cases = []
    for name, make in FIXTURES.items():
        path = os.path.join(WORK, name + ".png")
        image = make()
        Image.fromarray(image, "RGBA").save(path)
        cases.append((name, path))
    for name, path in DOC_FIXTURES.items():
        if os.path.exists(path):
            cases.append((name, path))

    if args.key:
        cases = [case for case in cases if args.key in case[0]]

    print(f"{'fixture':16} {'rmse':>7} {'max':>6} {'bytes':>7} {'nodes':>6}  status")
    for name, path in cases:
        svg_path = os.path.join(WORK, name + ".svg")
        subprocess.run([BIN, "-o", svg_path, "--quiet", path], check=True)
        with open(svg_path, "rb") as handle:
            data = handle.read()
        with open(path, "rb") as handle:
            png = handle.read()
        rmse, peak, size, nodes = measure(png, data)
        status = "ok" if rmse <= 17.0 else "REVER"
        print(f"{name:16} {rmse:7.3f} {peak:6.1f} {size:7} {nodes:6}  {status}")
        if args.save:
            os.makedirs(args.save, exist_ok=True)
            with open(os.path.join(args.save, name + ".svg"), "wb") as handle:
                handle.write(data)


if __name__ == "__main__":
    sys.exit(main())
