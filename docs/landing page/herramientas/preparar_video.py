"""
preparar_video.py — del video de presentación terminado a lo que sirve la landing (carpeta video/):
presentacion.mp4 (computadora), presentacion-telefono.mp4, los subtítulos en .vtt, la portada en img/ y el texto en index.html.

    <venv con pillow>/bin/python "docs/landing page/herramientas/preparar_video.py" <video.mp4> <carpeta del video> <segundo de la portada>

La carpeta del video es la que lleva tiempos_voz.json (cada palabra con su tiempo): de ahí salen los subtítulos y el texto.
Necesita ffmpeg. El video no dice el número de versión a propósito: así sirve aunque salga otra.
"""

import html
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image

VIDEO, CARPETA, PORTADA = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
PAGINA = Path(__file__).resolve().parents[1]
SALIDA = PAGINA / "video"
SALIDA.mkdir(exist_ok=True)


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


# Los dos tamaños a la vez. faststart: el índice va delante y el video empieza sin bajarse entero. Un cuadro clave donde empieza cada
# parte (las de index.html): saltar a ella es inmediato. Con -crf 29 la letra se lee igual que con 25 y pesa casi la mitad.
procesos = []
for nombre, ancho, crf, audio in (("presentacion", 1920, 29, "96k"), ("presentacion-telefono", 960, 29, "80k")):
    procesos.append(subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-i", str(VIDEO), "-map", "0:v:0", "-map", "0:a:0", "-map_metadata", "-1", "-vf", f"scale={ancho}:-2:flags=lanczos,format=yuv420p",
           "-c:v", "libx264", "-preset", "slow", "-tune", "animation", "-crf", str(crf), "-g", "240", "-force_key_frames", "64,157,234,271", "-profile:v", "high",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
           "-c:a", "aac", "-b:a", audio, "-movflags", "+faststart", str(SALIDA / f"{nombre}.mp4")]))

png = SALIDA / "portada.png"
ffmpeg("-ss", PORTADA, "-i", VIDEO, "-frames:v", 1, png)
Image.open(png).convert("RGB").resize((1600, 1000), Image.LANCZOS).save(PAGINA / "img" / "video-portada.webp", quality=84, method=6)
png.unlink()

escenas = json.loads((CARPETA / "tiempos_voz.json").read_text(encoding="utf-8"))["escenas"]
marca = lambda s: f"{int(s // 3600):02}:{int(s // 60 % 60):02}:{s % 60:06.3f}"
frases = []
for e in escenas.values():
    actual = []
    for a, b, palabra in e["pal"]:
        actual.append((e["ini"] + a, e["ini"] + b, palabra))
        texto = " ".join(p for *_, p in actual)
        if re.search(r"[.?!]$", palabra) or (len(texto) > 38 and re.search(r"[,:;]$", palabra)) or len(texto) > 72:
            frases.append((actual[0][0], actual[-1][1], texto))
            actual = []
    if actual:
        frases.append((actual[0][0], actual[-1][1], " ".join(p for *_, p in actual)))
bloques = []
for i, (a, b, texto) in enumerate(frases):
    fin = min(b + 0.5, frases[i + 1][0] if i + 1 < len(frases) else b + 0.5)
    bloques.append(f"{marca(a)} --> {marca(fin)}\n{texto}\n")
(SALIDA / "presentacion.es.vtt").write_text("WEBVTT\n\n" + "\n".join(bloques), encoding="utf-8")

# El texto completo, para quien no puede ver o escuchar el video.
PARTES = (("Introducción", "noche"), ("Crear", "convertir"), ("Revisar", "editor"), ("Entregar", "moodle"), ("Calificar", "qr"), ("Cada semestre", "materias"))
ids = list(escenas)
cortes = [ids.index(i) for _, i in PARTES] + [len(ids)]
sangria = " " * 12
texto = "".join(f"\n{sangria}<p><strong>{n}.</strong> {html.escape(' '.join(escenas[i]['texto'] for i in ids[cortes[k]:cortes[k + 1]]), quote=False)}</p>" for k, (n, _) in enumerate(PARTES))
pagina = PAGINA / "index.html"
doc, n = re.subn(r"(<!-- texto del video -->).*?(\s*<!-- /texto del video -->)", lambda m: m[1] + texto + m[2], pagina.read_text(encoding="utf-8"), flags=re.S)
assert n == 1, "index.html no tiene las marcas del texto del video"
pagina.write_text(doc, encoding="utf-8")
assert all(p.wait() == 0 for p in procesos), "ffmpeg falló"
for p in sorted(SALIDA.iterdir()):
    print(p.name, f"{p.stat().st_size / 1e6:.2f} MB")
print("Partes:", {n: round(escenas[i]["ini"]) for n, i in PARTES})
