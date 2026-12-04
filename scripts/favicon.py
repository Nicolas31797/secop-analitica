"""Genera favicon.ico, favicon-32.png, favicon-192.png y apple-touch-icon.png en web/.

El icono es geometría pura (un cuadro azul con tres barras), sin texto: un favicon
que dibuje letras con <text> sale vacío en Chrome. El PNG se arma a mano con zlib.

Uso: .venv/Scripts/python scripts/favicon.py
"""
import pathlib
import struct
import zlib

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"
FONDO = (0x1B, 0x3A, 0x5C)
BARRA = (0xF2, 0xF5, 0xF8)
ACENTO = (0x2A, 0xB3, 0x8F)
# Barras en un lienzo de 64x64: (x0, y0, x1, y1, color)
BARRAS = [(13, 36, 23, 52, BARRA), (27, 24, 37, 52, BARRA), (41, 12, 51, 52, ACENTO)]


def pixel(x, y):
    """Color del punto (x, y) en el lienzo de 64x64, con esquinas redondeadas."""
    r = 12
    cx = min(max(x, r), 64 - r)
    cy = min(max(y, r), 64 - r)
    if (x - cx) ** 2 + (y - cy) ** 2 > r * r:
        return None
    for x0, y0, x1, y1, color in BARRAS:
        if x0 <= x < x1 and y0 <= y < y1:
            return color
    return FONDO


def png(tam):
    filas = bytearray()
    paso = 64 / tam
    for j in range(tam):
        filas.append(0)
        for i in range(tam):
            # Sobremuestreo 4x4 para bordes suaves.
            acum, cubiertos = [0, 0, 0], 0
            for sy in range(4):
                for sx in range(4):
                    c = pixel((i + (sx + .5) / 4) * paso, (j + (sy + .5) / 4) * paso)
                    if c:
                        cubiertos += 1
                        acum = [a + b for a, b in zip(acum, c)]
            if cubiertos:
                filas += bytes(a // cubiertos for a in acum) + bytes([cubiertos * 255 // 16])
            else:
                filas += b"\0\0\0\0"

    def bloque(tipo, datos):
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos))

    return (b"\x89PNG\r\n\x1a\n" + bloque(b"IHDR", struct.pack(">IIBBBBB", tam, tam, 8, 6, 0, 0, 0))
            + bloque(b"IDAT", zlib.compress(bytes(filas), 9)) + bloque(b"IEND", b""))


def ico(imagenes):
    """ICO que contiene PNG (válido desde Windows Vista y en todos los navegadores)."""
    cab = struct.pack("<HHH", 0, 1, len(imagenes))
    desplazamiento = 6 + 16 * len(imagenes)
    entradas, datos = b"", b""
    for tam, img in imagenes:
        entradas += struct.pack("<BBBBHHII", tam % 256, tam % 256, 0, 0, 1, 32, len(img), desplazamiento)
        desplazamiento += len(img)
        datos += img
    return cab + entradas + datos


def main():
    WEB.mkdir(exist_ok=True)
    (WEB / "favicon-32.png").write_bytes(png(32))
    (WEB / "favicon-192.png").write_bytes(png(192))
    (WEB / "apple-touch-icon.png").write_bytes(png(180))
    (WEB / "favicon.ico").write_bytes(ico([(16, png(16)), (32, png(32)), (48, png(48))]))
    print("favicons listos en web/")


if __name__ == "__main__":
    main()
