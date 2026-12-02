"""Genera app/recursos/logo-lente.png, el logo que va en la exportación a Excel (Fase 5).

Dibuja con Pillow la misma figura de `lente-frontend/public/lente.svg` (cuadro cobalto con
esquinas redondeadas y una lupa), así no hace falta una librería para leer SVG. Se dibuja
4 veces más grande y se reduce, para que los bordes queden suaves.

    python -m scripts.generar_logo            # 300 px
    python -m scripts.generar_logo --px 512
"""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw

SALIDA = Path(__file__).resolve().parent.parent / "app" / "recursos" / "logo-lente.png"
COBALTO, BLANCO, CELESTE = "#2F5BEA", "#FFFFFF", "#9CC3FF"


def dibujar(px: int = 300) -> Image.Image:
    escala = px * 4 / 64                     # el SVG mide 64 × 64
    s = lambda v: v * escala                 # noqa: E731
    lienzo = Image.new("RGBA", (px * 4, px * 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(lienzo)
    # <rect width="64" height="64" rx="16" fill="#2F5BEA"/>
    d.rounded_rectangle((0, 0, s(64) - 1, s(64) - 1), radius=s(16), fill=COBALTO)
    # <circle cx="28" cy="28" r="14" stroke="#fff" stroke-width="6"/> (el trazo va centrado en el radio)
    externo, ancho = 14 + 3, 6
    d.ellipse((s(28 - externo), s(28 - externo), s(28 + externo), s(28 + externo)),
              outline=BLANCO, width=round(s(ancho)))
    # <path d="M38 38l12 12" stroke="#9CC3FF" stroke-width="7" stroke-linecap="round"/>
    d.line((s(38), s(38), s(50), s(50)), fill=CELESTE, width=round(s(7)))
    for x in (38, 50):                       # puntas redondeadas
        r = s(3.5)
        d.ellipse((s(x) - r, s(x) - r, s(x) + r, s(x) + r), fill=CELESTE)
    return lienzo.resize((px, px), Image.LANCZOS)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--px", type=int, default=300)
    args = p.parse_args()
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    dibujar(args.px).save(SALIDA, optimize=True)
    print(f"Logo guardado en {SALIDA} ({args.px} × {args.px} px)")


if __name__ == "__main__":
    main()
