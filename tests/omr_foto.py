"""
omr_foto.py — fotos SIMULADAS de la hoja corregible, para medir el lector del celular sin un celular.

Toma el PDF de la hoja, rellena burbujas conocidas (con tinta de distinto tono y forma irregular), la pone en una
«mesa» con perspectiva, giro, sombra, desenfoque y ruido, y la guarda en grises (raw) para `omr_leer.mjs`.
Solo Pillow y pypdfium2 (no hay numpy en el proyecto).
"""

import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import omr  # noqa: E402


def pagina_en_grises(pdf_bytes: bytes, pagina: int, px_por_mm: float) -> Image.Image:
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        return doc[pagina].render(scale=px_por_mm * 25.4 / 72).to_pil().convert("L")
    finally:
        doc.close()


def rellenar(img: Image.Image, filas: List[dict], hoja: int, marcas: Dict[Tuple[int, int], float],
             px_por_mm: float, azar: random.Random, tonos: Tuple[int, int] = (15, 95),
             sueltas: List[Tuple[float, float, float]] = ()) -> Image.Image:
    """`filas` = las filas del enlace ({letras, pos}); `marcas` = {(fila, j): cobertura 0-1}: la burbuja se rellena con
    tinta (cobertura = qué parte del disco queda negra)."""
    img = img.copy()
    dib = ImageDraw.Draw(img)
    lugares = [(*omr.centro_de_burbuja(filas[fila]["pos"], j), cobertura)
               for (fila, j), cobertura in marcas.items() if filas[fila]["pos"][0] == hoja]
    for x, y, cobertura in [*lugares, *sueltas]:                      # `sueltas` = (x, y, cobertura) en mm de esta hoja
        tono = azar.randint(*tonos)                                   # lápiz o bolígrafo
        r = omr.RADIO_BURBUJA * px_por_mm
        cx, cy = x * px_por_mm, y * px_por_mm
        n = max(6, int(80 * cobertura))
        for _ in range(n):                                            # trazos al azar dentro de la burbuja
            a = azar.uniform(0, 2 * math.pi)
            d = r * math.sqrt(azar.random()) * 0.95
            rr = r * (0.28 + 0.2 * cobertura)
            px, py = cx + d * math.cos(a), cy + d * math.sin(a)
            dib.ellipse([px - rr, py - rr, px + rr, py + rr], fill=tono)
    return img


def poner_en_mesa(hoja: Image.Image, marco: Tuple[int, int], azar: random.Random, dificultad: float = 1.0,
                  ocupa: float = 0.92) -> Image.Image:
    """La hoja sobre una mesa, vista con giro y perspectiva. `dificultad` 0 = de frente y limpia; 1 = normal; 2 = mala foto."""
    W, H = marco
    wh, hh = hoja.size
    escala = min(W * ocupa / wh, H * ocupa / hh)
    giro = math.radians(azar.uniform(-8, 8) * dificultad)
    cx, cy = W / 2 + azar.uniform(-0.02, 0.02) * W * dificultad, H / 2 + azar.uniform(-0.02, 0.02) * H * dificultad
    esquinas_src = [(0, 0), (wh, 0), (wh, hh), (0, hh)]
    destino = []
    for (x, y) in esquinas_src:
        dx, dy = (x - wh / 2) * escala, (y - hh / 2) * escala
        rx, ry = dx * math.cos(giro) - dy * math.sin(giro), dx * math.sin(giro) + dy * math.cos(giro)
        destino.append((cx + rx + azar.uniform(-0.025, 0.025) * W * dificultad, cy + ry + azar.uniform(-0.025, 0.025) * H * dificultad))
    # el que toma la foto encuadra la hoja entera: si el giro o la perspectiva la sacan del cuadro, se aleja
    fuera = max([abs(x - cx) / (W * 0.49) for x, _y in destino] + [abs(y - cy) / (H * 0.49) for _x, y in destino])
    if fuera > 1:
        destino = [(cx + (x - cx) / fuera, cy + (y - cy) / fuera) for x, y in destino]
    coef = _coeficientes(destino, esquinas_src)                      # salida → entrada
    papel = hoja.transform((W, H), Image.PERSPECTIVE, coef, Image.BICUBIC, fillcolor=0)
    mascara = Image.new("L", (wh, hh), 255).transform((W, H), Image.PERSPECTIVE, coef, Image.BILINEAR, fillcolor=0)
    mesa = Image.new("L", (W, H), azar.randint(70, 150))
    # un poco de ruido de «madera» y objetos oscuros en la mesa
    d = ImageDraw.Draw(mesa)
    for _ in range(6):
        x, y = azar.randint(0, W), azar.randint(0, H)
        d.rectangle([x, y, x + azar.randint(20, 90), y + azar.randint(10, 60)], fill=azar.randint(20, 60))
    foto = Image.composite(papel, mesa, mascara)
    # luz despareja: una rampa y una viñeta suaves
    lado = int(math.hypot(W, H)) + 4
    rampa = Image.linear_gradient("L").resize((lado, lado)).rotate(azar.uniform(0, 360), resample=Image.BILINEAR)
    rampa = rampa.crop(((lado - W) // 2, (lado - H) // 2, (lado - W) // 2 + W, (lado - H) // 2 + H))
    luz = ImageChops.multiply(foto, Image.eval(rampa, lambda v: int(255 * (1 - 0.28 * dificultad) + v * 0.28 * dificultad)))
    foto = luz
    foto = foto.filter(ImageFilter.GaussianBlur(0.5 + 0.7 * dificultad))
    ruido = Image.effect_noise((W, H), 4 + 4 * dificultad)
    foto = ImageChops.add(foto, ruido, 1, -128)
    return foto


def _coeficientes(destino: List[Tuple[float, float]], origen: List[Tuple[float, float]]) -> List[float]:
    """Coeficientes de Image.PERSPECTIVE: para cada punto de la SALIDA (x, y), de dónde sale en la ENTRADA."""
    A, b = [], []
    for (x, y), (X, Y) in zip(destino, origen):
        A.append([x, y, 1, 0, 0, 0, -x * X, -y * X]); b.append(X)
        A.append([0, 0, 0, x, y, 1, -x * Y, -y * Y]); b.append(Y)
    n = 8
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(A[r][c]))
        A[c], A[p] = A[p], A[c]
        b[c], b[p] = b[p], b[c]
        for r in range(n):
            if r != c:
                f = A[r][c] / A[c][c]
                A[r] = [a - f * k for a, k in zip(A[r], A[c])]
                b[r] -= f * b[c]
    return [b[i] / A[i][i] for i in range(n)]
