"""Descarga los contratos de SECOP II firmados desde 2025 (datos.gov.co, recurso jbjy-vk9h).

Baja un CSV por mes en datos/crudo/AAAA-MM.csv, paginando de 50.000 en 50.000 filas.
Es reanudable: si el CSV del mes ya existe y está completo (marca .ok), lo salta.
El mes en curso se vuelve a bajar siempre, porque sigue creciendo.

Uso: .venv/Scripts/python scripts/descargar.py [--desde 2025-01] [--hasta 2026-12]
"""
import argparse
import csv
import datetime as dt
import io
import pathlib
import time

import requests

URL = "https://www.datos.gov.co/resource/jbjy-vk9h.csv"
PAGINA = 50_000
COLUMNAS = [
    "id_contrato", "proceso_de_compra", "nombre_entidad", "nit_entidad", "departamento",
    "ciudad", "orden", "sector", "rama", "entidad_centralizada", "estado_contrato",
    "codigo_de_categoria_principal", "objeto_del_contrato", "descripcion_del_proceso",
    "tipo_de_contrato", "modalidad_de_contratacion", "justificacion_modalidad_de",
    "fecha_de_firma", "fecha_de_inicio_del_contrato", "fecha_de_fin_del_contrato",
    "duraci_n_del_contrato", "tipodocproveedor", "documento_proveedor", "proveedor_adjudicado",
    "es_pyme", "valor_del_contrato", "valor_pagado", "dias_adicionados",
]
CRUDO = pathlib.Path(__file__).resolve().parent.parent / "datos" / "crudo"


def meses(desde: str, hasta: str):
    a, m = map(int, desde.split("-"))
    fa, fm = map(int, hasta.split("-"))
    while (a, m) <= (fa, fm):
        yield a, m
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)


def pedir(params, intentos=6):
    for i in range(intentos):
        try:
            r = requests.get(URL, params=params, timeout=300)
            if r.status_code == 200:
                return r.text
            print(f"   HTTP {r.status_code}, reintento")
        except requests.RequestException as e:
            print(f"   {e.__class__.__name__}, reintento")
        time.sleep(5 * (i + 1))
    raise RuntimeError("Socrata no respondió tras varios intentos")


def bajar_mes(a, m):
    nombre = f"{a}-{m:02d}"
    destino, marca = CRUDO / f"{nombre}.csv", CRUDO / f"{nombre}.ok"
    hoy = dt.date.today()
    mes_en_curso = (a, m) == (hoy.year, hoy.month)
    if marca.exists() and not mes_en_curso:
        print(f"{nombre}: ya descargado")
        return
    inicio = f"{a}-{m:02d}-01T00:00:00"
    fin = f"{a + 1}-01-01T00:00:00" if m == 12 else f"{a}-{m + 1:02d}-01T00:00:00"
    filas, desplazamiento = 0, 0
    with open(destino, "w", encoding="utf-8", newline="") as f:
        escritor = csv.writer(f)
        escritor.writerow(COLUMNAS)
        while True:
            texto = pedir({
                "$select": ",".join(COLUMNAS),
                "$where": f"fecha_de_firma >= '{inicio}' AND fecha_de_firma < '{fin}'",
                "$order": "id_contrato",
                "$limit": PAGINA,
                "$offset": desplazamiento,
            })
            lector = csv.reader(io.StringIO(texto))
            next(lector)  # encabezado
            lote = list(lector)
            escritor.writerows(lote)
            filas += len(lote)
            desplazamiento += PAGINA
            print(f"{nombre}: {filas:,} filas", flush=True)
            if len(lote) < PAGINA:
                break
    marca.write_text(str(filas))


def main():
    p = argparse.ArgumentParser()
    hoy = dt.date.today()
    p.add_argument("--desde", default="2025-01")
    p.add_argument("--hasta", default=f"{hoy.year}-{hoy.month:02d}")
    args = p.parse_args()
    CRUDO.mkdir(parents=True, exist_ok=True)
    for a, m in meses(args.desde, args.hasta):
        bajar_mes(a, m)


if __name__ == "__main__":
    main()
