"""Corre las consultas de sql/consultas.sql y muestra cada resultado.

Uso: .venv/Scripts/python scripts/correr_consultas.py [número]
"""
import pathlib
import re
import sys

import duckdb

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")

texto = (RAIZ / "sql" / "consultas.sql").read_text(encoding="utf-8")
# Cada consulta empieza en una línea "-- N. Título"; la separamos por ahí.
bloques = re.split(r"\n(?=-- -+\n-- \d+\.)", texto)[1:]
con = duckdb.connect(str(RAIZ / "datos" / "secop.duckdb"), read_only=True)
elegida = int(sys.argv[1]) if len(sys.argv) > 1 else None

for bloque in bloques:
    numero = int(re.search(r"-- (\d+)\.", bloque).group(1))
    if elegida and numero != elegida:
        continue
    titulo = re.search(r"-- (\d+\..*)", bloque).group(1)
    print(f"\n=== {titulo}")
    con.sql(bloque.strip().rstrip(";")).show(max_rows=25, max_width=160)
