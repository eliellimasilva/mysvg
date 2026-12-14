#!/usr/bin/env python3
"""Casos difíceis: formas sintéticas que costumam quebrar vetorizadores.

Cobre situações ausentes das fixtures de `quality_report.py`: traço de 1 px,
listras diagonais, anel dentro de anel, buraco que toca a borda, forma
encostada na borda da imagem, grade fina e "pinch" (contorno que volta ao
mesmo ponto).

O script falha (exit 1) quando o RMSE passa do orçamento ou quando uma forma
que precisa aparecer não gera nenhum `<path>`. Serve como checagem manual,
não roda no CI.

Uso:

    cargo build --release -p mysvg-cli
    /tmp/vtenv/bin/python scripts/stress_check.py
"""
import io
import os
import subprocess
import sys
import tempfile

import cairosvg
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "target", "release", "mysvg")
SS = 4


def raster(w, h, inside, color=(30, 60, 200)):
    """Rasteriza a forma com anti-aliasing sintético (4×4 amostras/pixel)."""
    yy, xx = np.mgrid[0:h, 0:w]
    acc = np.zeros((h, w))
    for sy in range(SS):
        for sx in range(SS):
            acc += inside(xx + (sx + 0.5) / SS, yy + (sy + 0.5) / SS)
    acc /= SS * SS
    out = np.zeros((h, w, 4), np.uint8)
    out[..., :3] = color
    out[..., 3] = (acc * 255 + 0.5).astype(np.uint8)
    return out


def flat(a):
    al = a[..., 3:4] / 255.0
    return a[..., :3] * al + 255.0 * (1 - al)


def check(name, arr, budget, need_path=True):
    h, w = arr.shape[:2]
    png = os.path.join(tempfile.gettempdir(), "stress-%s.png" % name)
    svg = png.replace(".png", ".svg")
    Image.fromarray(arr).save(png)
    subprocess.run([BIN, png, "-o", svg, "--quiet"], check=True)
    rendered = cairosvg.svg2png(url=svg, output_width=w, output_height=h)
    out = np.asarray(Image.open(io.BytesIO(rendered)).convert("RGBA"), np.float64)
    rmse = float(np.sqrt(((flat(arr.astype(np.float64)) - flat(out)) ** 2).mean()))
    paths = open(svg, encoding="utf-8").read().count("<path")
    ok = rmse <= budget and (paths > 0 or not need_path)
    print(
        "%-12s %4dx%-4d rmse=%6.2f (budget %5.1f) paths=%3d  %s"
        % (name, w, h, rmse, budget, paths, "ok" if ok else "FAIL")
    )
    return ok


def main():
    if not os.path.exists(BIN):
        sys.exit("binário ausente: %s" % BIN)
    w = h = 160
    c = 80.0

    # Linha de 1 px totalmente opaca: não pode sumir.
    line_h = raster(w, h, lambda x, y: np.abs(y - 80.5) < 0.5)
    line_v = raster(w, h, lambda x, y: np.abs(x - 80.5) < 0.5)
    line_d = raster(w, h, lambda x, y: np.abs((y - x) / np.sqrt(2)) < 0.5)

    cases = [
        # nome, raster, budget de RMSE, exige path
        ("hline", line_h, 16.0, True),
        ("vline", line_v, 16.0, True),
        ("dline", line_d, 16.0, True),
        ("nested", raster(w, h, lambda x, y: (np.hypot(x - c, y - c) > 45) & (np.hypot(x - c, y - c) < 60)), 2.0, True),
        ("hole_touch", raster(w, h, lambda x, y: (np.hypot(x - c, y - c) < 60)
                              & ~((np.abs(y - 30) < 8) & (np.abs(x - c) < 50))), 6.0, True),
        ("pinch", raster(w, h, lambda x, y: (np.abs(x - 40) < 6)
                          | (np.abs(x - 120) < 6) | (np.abs(y - 80) < 3)), 1.0, True),
        ("edge_touch", raster(w, h, lambda x, y: np.hypot(x, y) < 70), 1.5, True),
        ("dots", raster(w, h, lambda x, y: ((x - 20) ** 2 + (y - 20) ** 2 < 9)
                        | ((x - 140) ** 2 + (y - 140) ** 2 < 9)
                        | ((x - 80) ** 2 + (y - 40) ** 2 < 25)), 3.0, True),
        ("comb", raster(w, h, lambda x, y: (y > 40) & (y < 120) & (x % 12 < 6)), 1.0, True),
        ("grid", raster(w, h, lambda x, y: (x % 20 < 2) | (y % 20 < 2)), 7.0, True),
        ("blob", raster(w, h, lambda x, y: (np.hypot((x - c) / 1.4, y - c) < 50)
                        & (np.sin(np.arctan2(y - c, x - c) * 5) > -0.6)), 9.0, True),
    ]

    results = [check(*case) for case in cases]
    if not all(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
