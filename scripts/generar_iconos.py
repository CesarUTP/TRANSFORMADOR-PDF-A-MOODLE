"""
generar_iconos.py — dibuja el ícono de Cátedra (C ámbar con renglones, fuente: assets/icono-catedra.svg) en todos los
tamaños y arma frontend/img/icono.png, assets/Icon.ico, packaging/windows/assets/Icon.ico y packaging/macos/assets/Icon.icns.

    backend/venv/bin/python scripts/generar_iconos.py

En tamaños de 48 px o menos los puntos y los renglones van un poco más gruesos para que se lean; en 24 o menos (la
barra de título y la de tareas de Windows), además, caen en píxeles enteros: sin eso los tres renglones se fundían en
una mancha gris. Hace falta macOS (iconutil) para el .icns.
"""
import io, math, struct, subprocess, tempfile
from pathlib import Path
from PIL import Image, ImageDraw

RAIZ = Path(__file__).resolve().parent.parent
NAVY, AMBAR, CIELO, BLANCO = "#1e3a5f", "#fbbf24", "#7dd3fc", "#ffffff"

def dibujar(px: int) -> Image.Image:
    """Ícono de `px` píxeles. En tamaños chicos los renglones y los puntos van un poco más gruesos para que se lean."""
    k = 8                                   # supermuestreo
    S = px * k
    u = S / 100.0
    chico = px <= 48
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=22 * u, fill=NAVY)
    # La C: arco de 29 de radio, trazo 11, abierto a la derecha (±45°)
    w = 11 * u
    r = 29 * u
    c = 50 * u
    d.arc([c - r - w / 2, c - r - w / 2, c + r + w / 2, c + r + w / 2], start=45, end=315, fill=AMBAR, width=round(w))
    for ang in (45, 315):
        x = c + r * math.cos(math.radians(ang)); y = c + r * math.sin(math.radians(ang))
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=AMBAR)
    # Viñetas y renglones
    rp = (3.4 if chico else 2.7) * u
    lw = (5.6 if chico else 4.5) * u
    filas = [(41, 64, CIELO), (50, 67, CIELO), (59, 60, BLANCO)]
    if px <= 24:                            # en píxeles enteros: grosor, separación y largo de cada renglón
        alto, paso, izq, largos = {16: (1, 2, 6, (2, 4, 2)), 20: (1, 2, 8, (4, 5, 3))}.get(px, (2, 3, 9, (4, 6, 3)))
        arriba = (px - (2 * paso + alto)) // 2
        for n, (_y, _x2, col) in enumerate(filas):
            y = arriba + n * paso
            d.rectangle([izq * k, y * k, (izq + alto) * k - 1, (y + alto) * k - 1], fill=col)
            d.rectangle([(izq + alto + 1) * k, y * k, (izq + alto + 1 + largos[n]) * k - 1, (y + alto) * k - 1], fill=BLANCO)
        return img.resize((px, px), Image.BOX)
    for y, x2, col in filas:
        d.ellipse([41 * u - rp, y * u - rp, 41 * u + rp, y * u + rp], fill=col)
        a, b = (49 if chico else 48) * u, x2 * u
        d.line([(a, y * u), (b, y * u)], fill=BLANCO, width=round(lw))
        for x in (a, b):
            d.ellipse([x - lw / 2, y * u - lw / 2, x + lw / 2, y * u + lw / 2], fill=BLANCO)
    return img.resize((px, px), Image.LANCZOS)

def png_bytes(im): 
    b = io.BytesIO(); im.save(b, "PNG", optimize=True); return b.getvalue()

def bmp_bytes(im):
    """La imagen como la guardan los íconos de Windows desde siempre (32 bits, de abajo arriba, más su máscara): hasta 64
    px, algunas partes del sistema y de .NET no leen un PNG dentro del .ico."""
    t = im.width
    r, g, b, a = im.split()
    color = Image.merge("RGBA", (b, g, r, a)).transpose(Image.FLIP_TOP_BOTTOM).tobytes()
    fila = (t + 31) // 32 * 4
    mascara = b"".join(
        int("".join("0" if a.getpixel((x, y)) else "1" for x in range(t)).ljust(fila * 8, "0"), 2).to_bytes(fila, "big")
        for y in reversed(range(t)))
    return struct.pack("<IiiHHIIiiII", 40, t, t * 2, 1, 32, 0, len(color) + len(mascara), 0, 0, 0, 0) + color + mascara

def escribir_ico(ruta: Path, tamanos):
    datos = [(t, (bmp_bytes if t <= 64 else png_bytes)(dibujar(t))) for t in tamanos]
    cab = struct.pack("<HHH", 0, 1, len(datos))
    entradas, cuerpo, desplaz = b"", b"", 6 + 16 * len(datos)
    for t, png in datos:
        entradas += struct.pack("<BBBBHHII", t % 256, t % 256, 0, 0, 1, 32, len(png), desplaz)
        cuerpo += png; desplaz += len(png)
    ruta.write_bytes(cab + entradas + cuerpo)

def escribir_icns(ruta: Path):
    with tempfile.TemporaryDirectory() as carpeta:
        tmp = Path(carpeta) / "Catedra.iconset"; tmp.mkdir()
        for base in (16, 32, 128, 256, 512):
            dibujar(base).save(tmp / f"icon_{base}x{base}.png")
            dibujar(base * 2).save(tmp / f"icon_{base}x{base}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", str(tmp), "-o", str(ruta)], check=True)

if __name__ == "__main__":
    (RAIZ / "frontend/img").mkdir(exist_ok=True)
    dibujar(256).save(RAIZ / "frontend/img/icono.png", optimize=True)
    # Los que pide Windows con la pantalla al 100, 125, 150, 175 y 200 %: si falta uno, reduce o estira otro.
    TAM = [16, 20, 24, 28, 32, 36, 40, 48, 60, 64, 72, 80, 96, 128, 256]
    for ico in (RAIZ / "assets/Icon.ico", RAIZ / "packaging/windows/assets/Icon.ico"):
        ico.parent.mkdir(exist_ok=True); escribir_ico(ico, TAM)
    escribir_icns(RAIZ / "packaging/macos/assets/Icon.icns")
    dibujar(512).save(RAIZ / "assets/icono-catedra.png", optimize=True)
    print("listo")
