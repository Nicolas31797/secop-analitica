"""Carga los CSV de datos/crudo en datos/secop.duckdb con un modelo en estrella.

    hechos_contrato  ─┬─ dim_entidad      (quién contrata)
                      ├─ dim_fecha        (cuándo se firmó; también inicio y fin)
                      ├─ dim_modalidad    (cómo se contrató)
                      └─ dim_tipo_contrato (qué clase de contrato es)

El proveedor queda como atributo del hecho (documento y nombre): sirve para medir
concentración sin una dimensión más. También se derivan dos columnas útiles:
  - perfil: rol del contratista inferido del objeto (abogado, ingeniero de sistemas…).
  - es_datos_ia: el objeto habla de datos, analítica o inteligencia artificial.

Uso: .venv/Scripts/python scripts/cargar.py
"""
import pathlib

import duckdb

RAIZ = pathlib.Path(__file__).resolve().parent.parent
CRUDO = (RAIZ / "datos" / "crudo").as_posix()
BD = RAIZ / "datos" / "secop.duckdb"

# Perfiles: el primero que coincide gana, así que van de más a menos específico.
PERFILES = [
    ("Analista / científico de datos", r"cient[ií]fic[oa] de datos|analista de datos|anal[ií]tica de datos|ingenier[oa] de datos|ciencia de datos|inteligencia de negocios|business intelligence|power bi"),
    ("Ingeniero de sistemas / software", r"ingenier[oa] de sistemas|ingenier[oa] de software|desarrollador|desarrollo de software|ingenier[oa] inform[aá]tic"),
    ("Abogado", r"abogad[oa]|jur[ií]dic"),
    ("Contador", r"contador|contable|contadur[ií]a"),
    ("Economista / financiero", r"economista|financier[oa]"),
    ("Psicólogo", r"psic[oó]log"),
    ("Trabajador social", r"trabajador[a]? social"),
    ("Comunicador", r"comunicador|periodista|comunicaci[oó]n social"),
    ("Médico / salud", r"m[eé]dic[oa]|enfermer|odont[oó]log|fisioterap|bacteri[oó]log"),
    ("Docente / instructor", r"docente|instructor|tutor[a]? |formador"),
    ("Arquitecto", r"arquitect[oa]"),
    ("Ingeniero civil / ambiental", r"ingenier[oa] (civil|ambiental|forestal|sanitari)"),
    ("Administrador", r"administrador[a]? (de empresas|p[uú]blic)"),
    ("Técnico / tecnólogo", r"t[eé]cnico|tecn[oó]logo"),
    ("Auxiliar / apoyo a la gestión", r"auxiliar|apoyo a la gesti[oó]n|asistencial|operativ"),
    ("Conductor", r"conductor|conducci[oó]n"),
]

DATOS_IA = (
    r"inteligencia artificial|anal[ií]tica de datos|ciencia de datos|cient[ií]fic[oa] de datos|"
    r"big data|business intelligence|inteligencia de negocios|power bi|machine learning|"
    r"aprendizaje autom[aá]tico|analista de datos|miner[ií]a de datos|gobierno de datos|"
    r"ingenier[oa] de datos|anal[ií]tica avanzada|tableros? de control|bodega de datos|data ?warehouse"
)


def main():
    BD.parent.mkdir(exist_ok=True)
    if BD.exists():
        BD.unlink()
    con = duckdb.connect(str(BD))

    con.execute(f"""
        CREATE TABLE crudo AS
        SELECT * FROM read_csv('{CRUDO}/*.csv', header = true, all_varchar = true)
        -- Un contrato puede venir repetido entre descargas: nos quedamos con una fila.
        QUALIFY row_number() OVER (PARTITION BY id_contrato ORDER BY fecha_de_firma DESC) = 1
    """)

    con.execute("""
        CREATE TABLE dim_entidad AS
        SELECT row_number() OVER (ORDER BY nit, entidad) AS entidad_key, *
        FROM (
            SELECT nit_entidad AS nit,
                   any_value(nombre_entidad) AS entidad,
                   any_value(departamento)   AS departamento,
                   any_value(ciudad)         AS ciudad,
                   any_value(orden)          AS orden,
                   any_value(sector)         AS sector,
                   any_value(rama)           AS rama,
                   any_value(entidad_centralizada) AS centralizada,
                   nombre_entidad
            FROM crudo GROUP BY nit_entidad, nombre_entidad
        )
    """)
    con.execute("ALTER TABLE dim_entidad DROP COLUMN nombre_entidad")

    con.execute("""
        CREATE TABLE dim_modalidad AS
        SELECT row_number() OVER (ORDER BY modalidad, justificacion) AS modalidad_key, *
        FROM (SELECT DISTINCT coalesce(modalidad_de_contratacion, 'Sin dato') AS modalidad,
                              coalesce(justificacion_modalidad_de, 'Sin dato') AS justificacion
              FROM crudo)
    """)

    con.execute("""
        CREATE TABLE dim_tipo_contrato AS
        SELECT row_number() OVER (ORDER BY tipo) AS tipo_key, tipo
        FROM (SELECT DISTINCT coalesce(tipo_de_contrato, 'Sin dato') AS tipo FROM crudo)
    """)

    # Calendario completo: cubre firma, inicio y fin de todos los contratos razonables.
    con.execute("""
        CREATE TABLE dim_fecha AS
        SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER) AS fecha_key,
               CAST(d AS DATE)           AS fecha,
               year(d)                   AS anio,
               month(d)                  AS mes,
               quarter(d)                AS trimestre,
               strftime(d, '%Y-%m')      AS anio_mes,
               isodow(d)                 AS dia_semana,   -- 1 = lunes
               isodow(d) >= 6            AS es_fin_de_semana
        FROM range(DATE '2015-01-01', DATE '2036-01-01', INTERVAL 1 DAY) t(d)
    """)

    caso_perfil = "CASE " + " ".join(
        f"WHEN regexp_matches(objeto, '{rx}') THEN '{nombre}'" for nombre, rx in PERFILES
    ) + " ELSE 'Otro' END"

    con.execute(f"""
        CREATE TABLE hechos_contrato AS
        WITH base AS (
            SELECT c.*,
                   lower(coalesce(c.objeto_del_contrato, '') || ' ' || coalesce(c.descripcion_del_proceso, '')) AS objeto,
                   TRY_CAST(c.fecha_de_firma AS TIMESTAMP)::DATE              AS f_firma,
                   TRY_CAST(c.fecha_de_inicio_del_contrato AS TIMESTAMP)::DATE AS f_inicio,
                   TRY_CAST(c.fecha_de_fin_del_contrato AS TIMESTAMP)::DATE    AS f_fin,
                   TRY_CAST(c.valor_del_contrato AS DOUBLE) AS valor,
                   TRY_CAST(c.valor_pagado AS DOUBLE)       AS pagado
            FROM crudo c
        )
        SELECT b.id_contrato,
               b.proceso_de_compra,
               e.entidad_key,
               CAST(strftime(b.f_firma, '%Y%m%d') AS INTEGER) AS fecha_firma_key,
               CASE WHEN b.f_inicio BETWEEN DATE '2015-01-01' AND DATE '2035-12-31'
                    THEN CAST(strftime(b.f_inicio, '%Y%m%d') AS INTEGER) END AS fecha_inicio_key,
               CASE WHEN b.f_fin BETWEEN DATE '2015-01-01' AND DATE '2035-12-31'
                    THEN CAST(strftime(b.f_fin, '%Y%m%d') AS INTEGER) END AS fecha_fin_key,
               m.modalidad_key,
               t.tipo_key,
               b.tipodocproveedor  AS tipo_doc_proveedor,
               b.documento_proveedor,
               b.proveedor_adjudicado AS proveedor,
               b.tipodocproveedor ILIKE 'C%dula%' AS proveedor_persona_natural,
               b.es_pyme = 'Si' AS es_pyme,
               b.estado_contrato AS estado,
               b.codigo_de_categoria_principal AS categoria_unspsc,
               b.objeto_del_contrato AS objeto,
               b.valor,
               b.pagado,
               -- Duración en meses (30,4 días por mes); nula si las fechas no tienen sentido.
               CASE WHEN b.f_fin > b.f_inicio THEN round(date_diff('day', b.f_inicio, b.f_fin) / 30.4, 2) END AS meses,
               {caso_perfil} AS perfil,
               regexp_matches(b.objeto, '{DATOS_IA}') AS es_datos_ia,
               -- Valor atípico: errores de digitación evidentes (más de 5 billones, o una persona
               -- natural con honorarios de más de 100 millones al mes). Se excluyen de los análisis.
               (b.valor > 5e12 OR (b.tipodocproveedor ILIKE 'C%dula%' AND b.f_fin > b.f_inicio
                 AND b.valor / (date_diff('day', b.f_inicio, b.f_fin) / 30.4) > 1e8)) AS valor_atipico
        FROM base b
        JOIN dim_entidad e ON e.nit IS NOT DISTINCT FROM b.nit_entidad
                          AND e.entidad IS NOT DISTINCT FROM b.nombre_entidad
        JOIN dim_modalidad m ON m.modalidad = coalesce(b.modalidad_de_contratacion, 'Sin dato')
                            AND m.justificacion = coalesce(b.justificacion_modalidad_de, 'Sin dato')
        JOIN dim_tipo_contrato t ON t.tipo = coalesce(b.tipo_de_contrato, 'Sin dato')
        WHERE b.f_firma IS NOT NULL
    """)
    con.execute("DROP TABLE crudo")

    for tabla in ["hechos_contrato", "dim_entidad", "dim_fecha", "dim_modalidad", "dim_tipo_contrato"]:
        n = con.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0]
        print(f"{tabla:20s} {n:>12,}")
    con.close()


if __name__ == "__main__":
    main()
