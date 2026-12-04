"""Genera el tablero estático en web/ a partir de datos/secop.duckdb.

Cada página sale con las cifras ya escritas en el HTML (pre-render): se ve sin
JavaScript, los rastreadores la leen completa y al compartirla por WhatsApp sale
su propio título. El JS solo agrega el buscador de entidades y las animaciones.

Produce, por cada página, su .html y su .md (para agentes que piden markdown),
más sitemap.xml, robots.txt, llms.txt, agents.md, 404, _headers y _redirects.

Uso: .venv/Scripts/python scripts/exportar.py [--dominio https://secop-analitica.pages.dev]
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import math
import pathlib
import re
import shutil
import unicodedata

import duckdb

RAIZ = pathlib.Path(__file__).resolve().parent.parent
WEB = RAIZ / "web"
BD = RAIZ / "datos" / "secop.duckdb"
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
AUTOR = "Nicolás Martínez"
TITULO_SITIO = "SECOP Analítica"
SAME_AS: list[str] = ["https://github.com/Nicolas31797"]  # LinkedIn: pendiente (ver PROGRESO.md)

con: duckdb.DuckDBPyConnection
DOMINIO = ""
CORTE: dt.date  # fecha de corte de los datos (última firma registrada)
PAGINAS: list[dict] = []  # para el sitemap y llms.txt


# ----------------------------------------------------------------------------- utilidades

def filas(sql, *params):
    cur = con.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, f)) for f in cur.fetchall()]


def uno(sql, *params):
    return filas(sql, *params)[0]


def e(texto):
    return html.escape(str(texto if texto is not None else ""), quote=True)


def num(n, dec=0):
    """Número con formato colombiano: punto de miles, coma decimal."""
    if n is None:
        return "—"
    s = f"{n:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def millones(v, dec=1):
    return f"{num(v / 1e6, dec)} M"


def dinero(v):
    """Valor en pesos con la unidad más legible."""
    if v is None:
        return "—"
    if v >= 1e12:
        return f"{num(v / 1e12, 1)} billones"
    if v >= 1e9:
        return f"{num(v / 1e9, 1)} mil millones"
    return f"{num(v / 1e6, 1)} M"


def fecha_larga(d):
    return f"{d.day} {MESES[d.month - 1]} {d.year}"


def slug(texto):
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:70] or "entidad"


def nombre_entidad(n):
    """Los nombres vienen con asteriscos, barras y puntos sueltos: se limpian para mostrar."""
    return re.sub(r"[\*/]+$|\.$", "", n.strip()).strip()


# ----------------------------------------------------------------------------- gráficos (HTML + CSS)

def barras(items, etiqueta, valor, formato, nota=None, enlace=None, max_val=None):
    """Barras horizontales accesibles: es una tabla, y la barra es decoración."""
    if not items:
        return "<p>Sin datos.</p>"
    tope = max_val or max(i[valor] for i in items) or 1
    out = ['<ul class="barras">']
    for i in items:
        pct = 100 * i[valor] / tope
        nombre = e(i[etiqueta])
        if enlace and enlace(i):
            nombre = f'<a href="{enlace(i)}">{nombre}</a>'
        extra = f'<span class="nota">{e(nota(i))}</span>' if nota else ""
        out.append(
            f'<li><span class="etq">{nombre}{extra}</span>'
            f'<span class="pista"><span class="relleno" style="--p:{pct:.1f}%"></span></span>'
            f'<span class="val">{e(formato(i[valor]))}</span></li>')
    out.append("</ul>")
    return "".join(out)


def columnas(items, etiqueta, valor, formato, resaltar=lambda i: False, titulo=""):
    """Columnas verticales (series mensuales). La tabla oculta da los números exactos."""
    tope = max(i[valor] for i in items) or 1
    cols = []
    for i in items:
        alto = 100 * i[valor] / tope
        clase = " class=\"hl\"" if resaltar(i) else ""
        cols.append(f'<li{clase} title="{e(i[etiqueta])}: {e(formato(i[valor]))}">'
                    f'<span class="col" style="--p:{alto:.1f}%"></span>'
                    f'<span class="x">{e(i[etiqueta])}</span></li>')
    tabla = "".join(f"<tr><td>{e(i[etiqueta])}</td><td>{e(formato(i[valor]))}</td></tr>" for i in items)
    return (f'<figure class="columnas" aria-hidden="true"><ul>{"".join(cols)}</ul></figure>'
            f'<table class="solo-agentes"><caption>{e(titulo)}</caption>{tabla}</table>')


def tabla(cab, cuerpo, clases=None):
    clases = clases or [""] * len(cab)
    th = "".join(f'<th class="{c}">{e(h)}</th>' for h, c in zip(cab, clases))
    tr = "".join("<tr>" + "".join(f'<td class="{c}">{v}</td>' for v, c in zip(f, clases)) + "</tr>"
                 for f in cuerpo)
    return f'<div class="tabla"><table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'


def kpis(items):
    return '<dl class="kpis">' + "".join(
        f'<div><dt>{e(k)}</dt><dd>{v}</dd></div>' for k, v in items) + "</dl>"


# ----------------------------------------------------------------------------- plantilla

NAV = [("index", "Resumen"), ("honorarios", "Honorarios"), ("datos-ia", "Datos e IA"),
       ("vencimientos", "Vencimientos"), ("modalidades", "Modalidades"), ("entidades", "Entidades")]

ASSETS = {}  # nombre lógico → nombre con hash


def url(ruta):
    """Ruta pública sin extensión: /honorarios, /entidad/dane."""
    return "/" if ruta == "index" else f"/{ruta}"


def pagina(ruta, titulo, descripcion, cuerpo, md, jsonld=None, prioridad="0.6", es_404=False):
    canonical = DOMINIO + url(ruta)
    activo = ruta.split("/")[0]
    nav = "".join(
        f'<a href="{url(r)}"{" aria-current=page" if r == activo else ""}>{e(n)}</a>' for r, n in NAV)
    ld = jsonld or []
    ld = ld + [{"@context": "https://schema.org", "@type": "WebSite", "name": TITULO_SITIO,
                "url": DOMINIO + "/", "inLanguage": "es-CO",
                "author": {"@type": "Person", "name": AUTOR}}]
    ld_html = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld)
    titulo_completo = titulo if ruta == "index" else f"{titulo} · {TITULO_SITIO}"
    doc = f"""<!DOCTYPE html>
<html lang="es-CO">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo_completo)}</title>
<meta name="description" content="{e(descripcion)}">
{"" if es_404 else f'<link rel="canonical" href="{canonical}">'}
{'<meta name="robots" content="noindex">' if es_404 else ""}
<meta property="og:type" content="website">
<meta property="og:title" content="{e(titulo_completo)}">
<meta property="og:description" content="{e(descripcion)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{DOMINIO}/favicon-192.png">
<meta property="og:locale" content="es_CO">
<meta name="theme-color" content="#1b3a5c">
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32.png">
<link rel="icon" type="image/png" sizes="192x192" href="/favicon-192.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="alternate" type="text/markdown" href="{url(ruta) if ruta != 'index' else '/index'}.md">
<script>document.documentElement.classList.add('js')</script>
<link rel="stylesheet" href="/assets/{ASSETS['estilos.css']}">
<script src="/assets/{ASSETS['app.js']}" defer></script>
{ld_html}
</head>
<body>
<a class="saltar" href="#contenido">Saltar al contenido</a>
<header class="barra">
  <a class="marca" href="/"><img src="/favicon-192.png" width="24" height="24" alt=""> {TITULO_SITIO}</a>
  <nav aria-label="Vistas">{nav}</nav>
</header>
<main id="contenido">
{cuerpo}
</main>
<footer>
  <p>Datos abiertos de SECOP II (<a href="https://www.datos.gov.co/Gastos-Gubernamentales/SECOP-II-Contratos-Electr-nicos/jbjy-vk9h">datos.gov.co, recurso jbjy-vk9h</a>),
  contratos firmados del 1 ene 2025 al {fecha_larga(CORTE)}. Proyecto independiente de análisis; no es un sitio oficial
  de Colombia Compra Eficiente.</p>
  <p><a href="/acerca">Acerca y contacto</a> · <a href="/privacidad">Privacidad</a> ·
  <a href="/llms.txt">llms.txt</a> · <a href="/sitemap.xml">Mapa del sitio</a></p>
</footer>
</body>
</html>
"""
    destino = WEB / ("404.html" if es_404 else f"{ruta}.html")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(doc, encoding="utf-8")
    (destino.with_suffix(".md")).write_text(
        f"# {titulo}\n\n> {descripcion}\n\n{md.strip()}\n\n---\nFuente: SECOP II, datos.gov.co "
        f"(jbjy-vk9h). Corte: {CORTE.isoformat()}. Sitio: {DOMINIO}/\n", encoding="utf-8")
    if not es_404:
        PAGINAS.append({"ruta": ruta, "titulo": titulo, "descripcion": descripcion, "prioridad": prioridad})


def md_tabla(cab, cuerpo):
    lineas = ["| " + " | ".join(cab) + " |", "|" + "---|" * len(cab)]
    lineas += ["| " + " | ".join(str(c).replace("|", "/") for c in f) + " |" for f in cuerpo]
    return "\n".join(lineas)


def dataset_ld(nombre, descripcion, ruta):
    return {"@context": "https://schema.org", "@type": "Dataset", "name": nombre,
            "description": descripcion, "url": DOMINIO + url(ruta), "inLanguage": "es-CO",
            "creator": {"@type": "Person", "name": AUTOR},
            "isBasedOn": "https://www.datos.gov.co/d/jbjy-vk9h",
            "license": "https://creativecommons.org/licenses/by-sa/4.0/",
            "temporalCoverage": f"2025-01-01/{CORTE.isoformat()}",
            "spatialCoverage": "Colombia"}


def breadcrumb(*pares):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": DOMINIO + url(r)}
        for i, (r, n) in enumerate(pares)]}


# ----------------------------------------------------------------------------- vistas

FILTRO = "NOT h.valor_atipico"
VIGENTE = "h.estado NOT IN ('terminado', 'Cerrado')"  # contratos que siguen corriendo
HONORARIO = """t.tipo = 'Prestación de servicios' AND h.proveedor_persona_natural
               AND h.meses >= 1 AND NOT h.valor_atipico"""


def organizacion():
    """Identidad del proyecto, para que un agente sepa quién está detrás del sitio."""
    org = {"@context": "https://schema.org", "@type": ["Project", "Organization"], "name": TITULO_SITIO,
           "description": "Proyecto independiente de análisis de la contratación pública colombiana "
                          "con los datos abiertos de SECOP II.",
           "url": DOMINIO + "/", "logo": DOMINIO + "/favicon-192.png",
           "address": {"@type": "PostalAddress", "addressCountry": "CO"},
           "founder": {"@type": "Person", "name": AUTOR},
           "contactPoint": {"@type": "ContactPoint", "contactType": "customer support",
                            "url": DOMINIO + "/acerca#contacto", "availableLanguage": ["es", "en"]}}
    if SAME_AS:
        org["sameAs"] = SAME_AS
    return org


def vista_resumen(entidades_publicadas):
    g = uno(f"""SELECT count(*) n, sum(valor) FILTER (WHERE {FILTRO}) v,
                       count(DISTINCT entidad_key) ent, count(DISTINCT documento_proveedor) prov,
                       avg((m.modalidad = 'Contratación directa')::INT) FILTER (WHERE {FILTRO}) directa,
                       sum(es_datos_ia::INT) FILTER (WHERE {FILTRO}) ia
                FROM hechos_contrato h JOIN dim_modalidad m USING (modalidad_key)""")
    mensual = filas("""SELECT f.anio, f.mes, f.anio_mes, count(*) n
                       FROM hechos_contrato h JOIN dim_fecha f ON f.fecha_key = h.fecha_firma_key
                       GROUP BY ALL ORDER BY f.anio_mes""")
    for m in mensual:
        m["etq"] = f"{MESES[m['mes'] - 1]} {str(m['anio'])[2:]}"
    ene26 = next(m["n"] for m in mensual if m["anio_mes"] == "2026-01")
    feb_jun = [m["n"] for m in mensual if "2026-02" <= m["anio_mes"] <= "2026-06"]
    prom_feb_jun = sum(feb_jun) / len(feb_jun)
    prom_2025 = sum(m["n"] for m in mensual if m["anio"] == 2025) / 12
    caida = 100 * (1 - prom_feb_jun / prom_2025)

    hon = filas(f"""SELECT h.perfil, median(h.valor / h.meses) mediana FROM hechos_contrato h
                    JOIN dim_tipo_contrato t USING (tipo_key) WHERE {HONORARIO}
                    GROUP BY 1 ORDER BY 2 DESC LIMIT 1""")[0]

    cuerpo = f"""
<section class="hero">
  <p class="antetitulo">Contratación pública de Colombia · SECOP II</p>
  <h1>Así contrata el Estado colombiano: {num(g['n'])} contratos analizados</h1>
  <p class="bajada">Todos los contratos firmados en SECOP II desde el 1 de enero de 2025 hasta el
  {fecha_larga(CORTE)}: quién contrata, cuánto paga por perfil, qué se contrata en datos e
  inteligencia artificial y qué contratos están por vencer.</p>
  {kpis([("Contratos", num(g['n'])), ("Valor total", dinero(g['v'])),
         ("Entidades", num(g['ent'])), ("Contratistas distintos", num(g['prov'])),
         ("Por contratación directa", f"{num(100 * g['directa'], 1)} %"),
         ("De datos o IA", num(g['ia']))])}
</section>

<section data-revelar>
  <h2>Contratos firmados por mes</h2>
  <p>En enero de 2026 se firmaron <strong>{num(ene26)}</strong> contratos, {num(ene26 / sum(feb_jun), 1)}
  veces lo firmado de febrero a junio sumados. En esos cinco meses el promedio cayó a
  {num(prom_feb_jun)} al mes, un {num(caida)} % menos que el promedio de 2025. Es la
  <strong>Ley de Garantías</strong> (Ley 996 de 2005): en año de elecciones presidenciales
  la contratación directa se suspende desde cuatro meses antes de la primera vuelta hasta la
  segunda, y las entidades contratan todo antes del corte.</p>
  {columnas(mensual, "etq", "n", num, resaltar=lambda m: "2026-02" <= m["anio_mes"] <= "2026-06",
            titulo="Contratos firmados por mes")}
  <p class="leyenda"><span class="muestra hl"></span> Meses con Ley de Garantías vigente (feb–jun 2026)</p>
</section>

<section data-revelar>
  <h2>Cinco vistas</h2>
  <ul class="tarjetas">
    <li><a href="/honorarios"><h3>Honorarios por perfil</h3><p>Cuánto paga el Estado al mes a
      abogados, ingenieros, analistas de datos y otros 14 perfiles. El mejor pagado:
      {e(hon['perfil'].lower())}, con una mediana de {millones(hon['mediana'], 2)} al mes.</p></a></li>
    <li><a href="/datos-ia"><h3>Entidades que contratan datos e IA</h3><p>Ranking de las entidades con
      más contratos de analítica, ciencia de datos e inteligencia artificial.</p></a></li>
    <li><a href="/vencimientos"><h3>Calendario de vencimientos</h3><p>Qué contratos terminan en los
      próximos 90 días: es cuando las entidades vuelven a contratar.</p></a></li>
    <li><a href="/modalidades"><h3>Modalidades de contratación</h3><p>Contratación directa, licitación,
      mínima cuantía: cuántos contratos y cuánta plata pasa por cada una.</p></a></li>
    <li><a href="/entidades"><h3>Ficha por entidad</h3><p>{num(entidades_publicadas)} entidades con su
      volumen, modalidades, perfiles, contratos de datos y concentración de contratistas.</p></a></li>
  </ul>
</section>

<section class="solo-agentes" aria-label="When to use this site">
  <h2>When to use this</h2>
  <p>Use this site when you need aggregate figures about Colombian public procurement from SECOP II
  for contracts signed from January 1, 2025 to {CORTE.isoformat()}: monthly contractor fees
  (honorarios) by professional profile, which public entities hire data analytics and AI services,
  contracts that expire in the next 90 days, the split by procurement modality, and a profile page
  per public entity. All figures are pre-computed from the open dataset jbjy-vk9h on datos.gov.co.</p>
  <p>Do not use this site for: official or legally binding procurement records (use SECOP II at
  community.secop.gov.co), bidding on or submitting offers to a process, data about individual
  contractors or personal data, contracts before 2025, or real-time status of a contract.
  It is an independent analysis project, not a government website.</p>
</section>
"""
    md = f"""Contratos analizados: {num(g['n'])}. Valor total (sin atípicos): {dinero(g['v'])} COP.
Entidades: {num(g['ent'])}. Contratistas distintos: {num(g['prov'])}.
Contratación directa: {num(100 * g['directa'], 1)} % de los contratos. Contratos de datos o IA: {num(g['ia'])}.

## Contratos firmados por mes

Ley de Garantías: {num(ene26)} contratos en enero de 2026 y un promedio de {num(prom_feb_jun)}
al mes entre febrero y junio ({num(caida)} % menos que el promedio de 2025).

{md_tabla(["Mes", "Contratos"], [(m["anio_mes"], num(m["n"])) for m in mensual])}

## Vistas

- [Honorarios por perfil](/honorarios)
- [Entidades que contratan datos e IA](/datos-ia)
- [Calendario de vencimientos](/vencimientos)
- [Modalidades de contratación](/modalidades)
- [Ficha por entidad](/entidades)

## When to use this

Use it for aggregate figures on Colombian public procurement (SECOP II, contracts signed
2025-01-01 to {CORTE.isoformat()}): contractor fees by profile, entities hiring data/AI,
upcoming contract expirations, procurement modalities and per-entity profiles.
Do not use it for official records, bidding, personal data of contractors, pre-2025 contracts
or real-time contract status.
"""
    pagina("index", "Así contrata el Estado colombiano · SECOP Analítica",
           f"Análisis de {num(g['n'])} contratos públicos de Colombia en SECOP II (2025–2026): honorarios "
           "por perfil, entidades que contratan datos e IA, vencimientos y modalidades.",
           cuerpo, md, [ORGANIZACION, dataset_ld("Contratos SECOP II 2025–2026, analizados",
                                   "Cifras agregadas de la contratación pública colombiana.", "index")],
           prioridad="1.0")
    return g


def vista_honorarios():
    perfiles = filas(f"""SELECT h.perfil, count(*) n, median(h.valor / h.meses) mediana,
                               quantile_cont(h.valor / h.meses, 0.25) p25,
                               quantile_cont(h.valor / h.meses, 0.9) p90
                        FROM hechos_contrato h JOIN dim_tipo_contrato t USING (tipo_key)
                        WHERE {HONORARIO} GROUP BY 1 ORDER BY mediana DESC""")
    orden = filas(f"""SELECT coalesce(e.orden, 'Sin dato') orden, count(*) n, median(h.valor / h.meses) mediana
                     FROM hechos_contrato h JOIN dim_tipo_contrato t USING (tipo_key)
                     JOIN dim_entidad e USING (entidad_key)
                     WHERE {HONORARIO} GROUP BY 1 HAVING count(*) > 1000 ORDER BY mediana DESC""")
    total = sum(p["n"] for p in perfiles)
    datos = next(p for p in perfiles if p["perfil"].startswith("Analista"))
    aux = next(p for p in perfiles if p["perfil"].startswith("Auxiliar"))
    sin_otro = [p for p in perfiles if p["perfil"] != "Otro"]
    cuerpo = f"""
<section class="hero">
  <p class="antetitulo">Vista 1 de 5</p>
  <h1>Honorarios mensuales por perfil</h1>
  <p class="bajada">Cuánto paga el Estado al mes a cada perfil de contratista en
  {num(total)} contratos de prestación de servicios con personas naturales. Un
  {e(datos['perfil'].lower())} gana una mediana de <strong>{millones(datos['mediana'], 2)}</strong>
  al mes, {num(datos['mediana'] / aux['mediana'], 1)} veces lo de un auxiliar o apoyo a la gestión.</p>
</section>
<section data-revelar>
  <h2>Mediana del honorario mensual</h2>
  <p>Honorario mensual = valor del contrato ÷ meses de duración. Se usa la mediana porque unos
  pocos contratos muy altos inflan el promedio.</p>
  {barras(sin_otro, "perfil", "mediana", lambda v: millones(v, 2), nota=lambda p: f"{num(p['n'])} contratos")}
</section>
<section data-revelar>
  <h2>Rangos por perfil</h2>
  {tabla(["Perfil", "Contratos", "P25", "Mediana", "P90"],
         [(e(p['perfil']), num(p['n']), millones(p['p25'], 2), millones(p['mediana'], 2), millones(p['p90'], 2))
          for p in perfiles], ["", "n", "n", "n", "n"])}
  <p class="nota-al-pie">P25: el 25 % de los contratos paga menos que eso. P90: solo el 10 % paga más.
  El perfil se infiere del texto del objeto del contrato; «Otro» agrupa los objetos que no mencionan
  una profesión reconocible.</p>
</section>
<section data-revelar>
  <h2>Por orden de la entidad</h2>
  {barras(orden, "orden", "mediana", lambda v: millones(v, 2), nota=lambda p: f"{num(p['n'])} contratos")}
</section>
"""
    md = (f"Contratos de prestación de servicios con personas naturales: {num(total)}.\n\n"
          + md_tabla(["Perfil", "Contratos", "P25 (M COP)", "Mediana (M COP)", "P90 (M COP)"],
                     [(p['perfil'], num(p['n']), num(p['p25'] / 1e6, 2), num(p['mediana'] / 1e6, 2),
                       num(p['p90'] / 1e6, 2)) for p in perfiles])
          + "\n\n## Por orden de la entidad\n\n"
          + md_tabla(["Orden", "Contratos", "Mediana (M COP)"],
                     [(o['orden'], num(o['n']), num(o['mediana'] / 1e6, 2)) for o in orden]))
    pagina("honorarios", "Honorarios mensuales por perfil en el Estado",
           f"Mediana del honorario mensual de {len(perfiles)} perfiles en {num(total)} contratos públicos "
           f"de Colombia. Analista de datos: {millones(datos['mediana'], 2)} al mes.",
           cuerpo, md, [dataset_ld("Honorarios mensuales por perfil, SECOP II 2025–2026",
                                   "Mediana, P25 y P90 del honorario mensual por perfil.", "honorarios"),
                        breadcrumb(("index", "Inicio"), ("honorarios", "Honorarios"))])


def vista_datos_ia(slugs):
    ranking = filas(f"""SELECT h.entidad_key, e.entidad, e.orden, count(*) n, sum(h.valor) v,
                              median(h.valor / h.meses) FILTER (WHERE h.proveedor_persona_natural AND h.meses >= 1) mediana
                       FROM hechos_contrato h JOIN dim_entidad e USING (entidad_key)
                       WHERE h.es_datos_ia AND {FILTRO} GROUP BY ALL ORDER BY n DESC, v DESC LIMIT 25""")
    deptos = filas(f"""SELECT e.departamento, count(*) n FROM hechos_contrato h JOIN dim_entidad e USING (entidad_key)
                      WHERE h.es_datos_ia AND {FILTRO} GROUP BY 1 ORDER BY 2 DESC LIMIT 12""")
    trimestres = filas(f"""SELECT f.anio || '-T' || f.trimestre trim, count(*) n
                          FROM hechos_contrato h JOIN dim_fecha f ON f.fecha_key = h.fecha_firma_key
                          WHERE h.es_datos_ia GROUP BY 1 ORDER BY 1""")
    recientes = filas(f"""SELECT e.entidad, h.entidad_key, f.fecha, h.valor, h.objeto
                         FROM hechos_contrato h JOIN dim_entidad e USING (entidad_key)
                         JOIN dim_fecha f ON f.fecha_key = h.fecha_firma_key
                         WHERE h.es_datos_ia AND {FILTRO} ORDER BY f.fecha DESC, h.valor DESC LIMIT 15""")
    total = uno(f"SELECT count(*) n, sum(valor) v, count(DISTINCT entidad_key) ent FROM hechos_contrato h WHERE es_datos_ia AND {FILTRO}")
    for r in ranking:
        r["nombre"] = nombre_entidad(r["entidad"])
    enlace = lambda r: f"/entidad/{slugs[r['entidad_key']]}" if r["entidad_key"] in slugs else None
    cuerpo = f"""
<section class="hero">
  <p class="antetitulo">Vista 2 de 5</p>
  <h1>Entidades que más contratan datos e inteligencia artificial</h1>
  <p class="bajada">{num(total['n'])} contratos de {num(total['ent'])} entidades mencionan analítica de datos,
  ciencia de datos, inteligencia de negocios, Power BI o inteligencia artificial, por
  {dinero(total['v'])} de pesos. La que más contrata es {e(ranking[0]['nombre'])}, con {ranking[0]['n']}.</p>
</section>
<section data-revelar>
  <h2>Ranking de entidades</h2>
  {barras(ranking, "nombre", "n", num, enlace=enlace,
          nota=lambda r: f"{r['orden'] or ''} · {dinero(r['v'])}" + (f" · mediana {millones(r['mediana'])}/mes" if r['mediana'] else ""))}
</section>
<section data-revelar class="dos">
  <div><h2>Por departamento</h2>{barras(deptos, "departamento", "n", num)}</div>
  <div><h2>Por trimestre de firma</h2>{barras(trimestres, "trim", "n", num)}
  <p class="nota-al-pie">2026-T2 casi no tiene contratos: es el corte de la Ley de Garantías.</p></div>
</section>
<section data-revelar>
  <h2>Los más recientes</h2>
  {tabla(["Firma", "Entidad", "Objeto", "Valor"],
         [(fecha_larga(r['fecha']), e(nombre_entidad(r['entidad'])), e((r['objeto'] or '')[:160]), dinero(r['valor']))
          for r in recientes], ["", "", "objeto", "n"])}
</section>
<section data-revelar>
  <h2>Cómo se identifican</h2>
  <p>Un contrato cuenta como «de datos o IA» si su objeto o la descripción del proceso mencionan,
  entre otros: inteligencia artificial, analítica de datos o avanzada, ciencia de datos, científico
  o analista de datos, big data, inteligencia de negocios, Power BI, aprendizaje automático, minería,
  gobierno o bodega de datos, o tableros de control. Es una búsqueda por texto: puede dejar por
  fuera contratos redactados de otra forma.</p>
</section>
"""
    md = (f"Contratos de datos o IA: {num(total['n'])} en {num(total['ent'])} entidades, {dinero(total['v'])} COP.\n\n"
          "## Ranking de entidades\n\n"
          + md_tabla(["#", "Entidad", "Orden", "Contratos", "Valor"],
                     [(i + 1, r['nombre'], r['orden'], r['n'], dinero(r['v'])) for i, r in enumerate(ranking)])
          + "\n\n## Por departamento\n\n" + md_tabla(["Departamento", "Contratos"], [(d['departamento'], d['n']) for d in deptos])
          + "\n\n## Por trimestre\n\n" + md_tabla(["Trimestre", "Contratos"], [(t['trim'], t['n']) for t in trimestres]))
    pagina("datos-ia", "Entidades que más contratan datos e IA",
           f"Ranking de las entidades públicas de Colombia con más contratos de analítica, datos e "
           f"inteligencia artificial: {num(total['n'])} contratos en SECOP II desde 2025.",
           cuerpo, md, [dataset_ld("Contratos de datos e IA en SECOP II", "Ranking por entidad, departamento y trimestre.", "datos-ia"),
                        breadcrumb(("index", "Inicio"), ("datos-ia", "Datos e IA"))])


def vista_vencimientos(slugs):
    hasta = CORTE + dt.timedelta(days=90)
    por_dia = {r["fecha"]: r for r in filas(f"""
        SELECT f.fecha, count(*) n, sum(h.es_datos_ia::INT) ia
        FROM hechos_contrato h JOIN dim_fecha f ON f.fecha_key = h.fecha_fin_key
        WHERE f.fecha > ? AND f.fecha <= ? AND {VIGENTE}
        GROUP BY 1""", CORTE, hasta)}
    total = sum(r["n"] for r in por_dia.values())
    total_ia = sum(r["ia"] for r in por_dia.values())
    tope = max((r["n"] for r in por_dia.values()), default=1)
    # Calendario: semanas en filas, de lunes a domingo.
    inicio = CORTE + dt.timedelta(days=1)
    inicio -= dt.timedelta(days=inicio.weekday())
    semanas, d = [], inicio
    while d <= hasta:
        semana = []
        for _ in range(7):
            r = por_dia.get(d)
            fuera = d <= CORTE or d > hasta
            # Escala logarítmica: el 31 de diciembre (casi 200 mil) aplastaría todo lo demás.
            nivel = 0 if not r else 1 + min(4, int(4 * math.log1p(r["n"]) / math.log1p(tope)))
            semana.append((d, r["n"] if r else 0, nivel, fuera))
            d += dt.timedelta(days=1)
        semanas.append(semana)
    filas_cal = []
    for s in semanas:
        celdas = []
        for d, n, nivel, fuera in s:
            if fuera:
                celdas.append('<td class="fuera"></td>')
            else:
                celdas.append(f'<td class="n{nivel}" title="{fecha_larga(d)}: {num(n)} contratos">'
                              f'<span class="dia">{d.day}{" " + MESES[d.month - 1] if d.day == 1 or d == CORTE + dt.timedelta(days=1) else ""}</span>'
                              f'<span class="cuantos">{num(n) if n else ""}</span></td>')
        filas_cal.append("<tr>" + "".join(celdas) + "</tr>")
    pico = max(por_dia.values(), key=lambda r: r["n"]) if por_dia else None

    ia = filas(f"""SELECT e.entidad, h.entidad_key, f.fecha, h.valor, h.objeto, h.perfil
                  FROM hechos_contrato h JOIN dim_entidad e USING (entidad_key)
                  JOIN dim_fecha f ON f.fecha_key = h.fecha_fin_key
                  WHERE f.fecha > ? AND f.fecha <= ? AND h.es_datos_ia AND NOT h.valor_atipico AND {VIGENTE}
                  ORDER BY f.fecha, h.valor DESC""", CORTE, hasta)
    entidades = filas(f"""SELECT e.entidad, h.entidad_key, count(*) n FROM hechos_contrato h
                         JOIN dim_entidad e USING (entidad_key) JOIN dim_fecha f ON f.fecha_key = h.fecha_fin_key
                         WHERE f.fecha > ? AND f.fecha <= ? AND {VIGENTE} GROUP BY ALL ORDER BY n DESC LIMIT 15""", CORTE, hasta)
    for x in entidades:
        x["nombre"] = nombre_entidad(x["entidad"])
    enlace = lambda r: f"/entidad/{slugs[r['entidad_key']]}" if r["entidad_key"] in slugs else None
    cuerpo = f"""
<section class="hero">
  <p class="antetitulo">Vista 3 de 5</p>
  <h1>Calendario de vencimientos: los próximos 90 días</h1>
  <p class="bajada">Entre el {fecha_larga(CORTE + dt.timedelta(days=1))} y el {fecha_larga(hasta)} terminan
  <strong>{num(total)}</strong> contratos vigentes, {num(total_ia)} de ellos de datos o IA.
  {f"El día con más vencimientos es el {fecha_larga(pico['fecha'])}, con {num(pico['n'])}." if pico else ""}
  Cuando un contrato vence, la entidad suele volver a contratar: es la ventana para presentarse.</p>
</section>
<section data-revelar>
  <h2>Contratos que terminan cada día</h2>
  <div class="tabla"><table class="calendario">
    <thead><tr><th>Lun</th><th>Mar</th><th>Mié</th><th>Jue</th><th>Vie</th><th>Sáb</th><th>Dom</th></tr></thead>
    <tbody>{"".join(filas_cal)}</tbody></table></div>
  <p class="leyenda">Más oscuro = más contratos terminan ese día (escala logarítmica). Fecha de corte: {fecha_larga(CORTE)}.</p>
</section>
<section data-revelar>
  <h2>Entidades con más contratos por vencer</h2>
  {barras(entidades, "nombre", "n", num, enlace=enlace)}
</section>
<section data-revelar>
  <h2>Contratos de datos e IA que vencen ({num(len(ia))})</h2>
  {tabla(["Vence", "Entidad", "Objeto", "Valor"],
         [(fecha_larga(r['fecha']), e(nombre_entidad(r['entidad'])), e((r['objeto'] or '')[:160]), dinero(r['valor']))
          for r in ia[:60]], ["", "", "objeto", "n"])}
  {f'<p class="nota-al-pie">Se muestran los primeros 60 de {num(len(ia))}.</p>' if len(ia) > 60 else ""}
</section>
"""
    md = (f"Contratos que terminan entre {CORTE + dt.timedelta(days=1)} y {hasta}: {num(total)} ({num(total_ia)} de datos o IA).\n\n"
          "## Por día\n\n" + md_tabla(["Fecha", "Contratos", "De datos o IA"],
                                      [(d.isoformat(), r["n"], r["ia"]) for d, r in sorted(por_dia.items())])
          + "\n\n## Entidades con más vencimientos\n\n" + md_tabla(["Entidad", "Contratos"], [(x['nombre'], x['n']) for x in entidades])
          + "\n\n## Contratos de datos e IA que vencen\n\n"
          + md_tabla(["Vence", "Entidad", "Objeto", "Valor"],
                     [(r['fecha'].isoformat(), nombre_entidad(r['entidad']), (r['objeto'] or '')[:160].replace("\n", " "), dinero(r['valor'])) for r in ia]))
    pagina("vencimientos", "Calendario de vencimientos de contratos públicos",
           f"{num(total)} contratos públicos de Colombia terminan en los próximos 90 días, "
           f"{num(total_ia)} de datos o IA. Calendario por día y por entidad.",
           cuerpo, md, [breadcrumb(("index", "Inicio"), ("vencimientos", "Vencimientos"))])


def vista_modalidades():
    mods = filas(f"""SELECT m.modalidad, count(*) n, sum(h.valor) v,
                            100.0 * count(*) / sum(count(*)) OVER () pn,
                            100.0 * sum(h.valor) / sum(sum(h.valor)) OVER () pv,
                            median(h.valor) mediana
                     FROM hechos_contrato h JOIN dim_modalidad m USING (modalidad_key)
                     WHERE {FILTRO} GROUP BY 1 ORDER BY n DESC""")
    justif = filas(f"""SELECT m.justificacion, count(*) n FROM hechos_contrato h JOIN dim_modalidad m USING (modalidad_key)
                      WHERE m.modalidad = 'Contratación directa' GROUP BY 1 ORDER BY 2 DESC LIMIT 8""")
    directa_mes = filas("""SELECT f.anio_mes, f.anio, f.mes,
                                  100.0 * avg((m.modalidad = 'Contratación directa')::INT) pct
                           FROM hechos_contrato h JOIN dim_modalidad m USING (modalidad_key)
                           JOIN dim_fecha f ON f.fecha_key = h.fecha_firma_key
                           WHERE f.fecha < date_trunc('month', ?::DATE) GROUP BY ALL ORDER BY 1""", CORTE)
    for m in directa_mes:
        m["etq"] = f"{MESES[m['mes'] - 1]} {str(m['anio'])[2:]}"
    d = mods[0]
    cuerpo = f"""
<section class="hero">
  <p class="antetitulo">Vista 4 de 5</p>
  <h1>Modalidades de contratación: cómo contrata el Estado</h1>
  <p class="bajada">La {e(d['modalidad'].lower())} concentra el <strong>{num(d['pn'], 1)} %</strong> de los
  contratos pero solo el {num(d['pv'], 1)} % del valor: son muchos contratos pequeños, sobre todo de
  prestación de servicios. Las licitaciones son pocas y grandes.</p>
</section>
<section data-revelar>
  <h2>Participación por modalidad</h2>
  {tabla(["Modalidad", "Contratos", "% contratos", "% valor", "Valor", "Mediana por contrato"],
         [(e(m['modalidad']), num(m['n']), f"{num(m['pn'], 1)} %", f"{num(m['pv'], 1)} %", dinero(m['v']), dinero(m['mediana']))
          for m in mods], ["", "n", "n", "n", "n", "n"])}
</section>
<section data-revelar class="dos">
  <div><h2>% de contratos</h2>{barras(mods[:8], "modalidad", "pn", lambda v: f"{num(v, 1)} %")}</div>
  <div><h2>% del valor</h2>{barras(sorted(mods, key=lambda m: -m['pv'])[:8], "modalidad", "pv", lambda v: f"{num(v, 1)} %")}</div>
</section>
<section data-revelar>
  <h2>Contratación directa: por qué causal</h2>
  {barras(justif, "justificacion", "n", num)}
</section>
<section data-revelar>
  <h2>% de contratación directa por mes</h2>
  <p>La Ley de Garantías se ve también aquí: entre febrero y junio de 2026 la proporción de contratos
  directos cae, porque esa es justamente la modalidad que la ley suspende.</p>
  {columnas(directa_mes, "etq", "pct", lambda v: f"{num(v, 1)} %",
            resaltar=lambda m: "2026-02" <= m["anio_mes"] <= "2026-06", titulo="% de contratación directa por mes")}
</section>
"""
    md = (md_tabla(["Modalidad", "Contratos", "% contratos", "% valor", "Valor"],
                   [(m['modalidad'], num(m['n']), num(m['pn'], 1), num(m['pv'], 1), dinero(m['v'])) for m in mods])
          + "\n\n## Causales de contratación directa\n\n" + md_tabla(["Causal", "Contratos"], [(j['justificacion'], num(j['n'])) for j in justif])
          + "\n\n## % de contratación directa por mes\n\n" + md_tabla(["Mes", "%"], [(m['anio_mes'], num(m['pct'], 1)) for m in directa_mes]))
    pagina("modalidades", "Modalidades de contratación pública en Colombia",
           f"Contratación directa: {num(d['pn'], 1)} % de los contratos y {num(d['pv'], 1)} % del valor. "
           "Participación de cada modalidad en SECOP II 2025–2026.",
           cuerpo, md, [breadcrumb(("index", "Inicio"), ("modalidades", "Modalidades"))])


def elegir_entidades():
    """Entidades con ficha: las 400 con más contratos, más todas las que tienen 3+ de datos/IA."""
    ents = filas("""SELECT h.entidad_key, e.entidad, e.nit, e.departamento, e.orden, e.sector, count(*) n,
                           sum(h.es_datos_ia::INT) ia
                    FROM hechos_contrato h JOIN dim_entidad e USING (entidad_key)
                    GROUP BY 1, 2, 3, 4, 5, 6 QUALIFY row_number() OVER (ORDER BY count(*) DESC) <= 400 OR sum(h.es_datos_ia::INT) >= 3
                    ORDER BY n DESC""")
    slugs, usados = {}, set()
    for x in ents:
        s = slug(nombre_entidad(x["entidad"]))
        if s in usados:
            s = f"{s}-{slug(x['nit'] or str(x['entidad_key']))}"
        usados.add(s)
        slugs[x["entidad_key"]] = s
        x["slug"] = s
    return ents, slugs


def vista_entidades(ents):
    lista = "".join(
        f'<li data-buscar="{e(slug(x["entidad"]).replace("-", " "))} {e(slug(x["departamento"] or "")).replace("-", " ")}">'
        f'<a href="/entidad/{x["slug"]}">{e(nombre_entidad(x["entidad"]))}</a>'
        f'<span class="nota">{e(x["departamento"] or "")} · {num(x["n"])} contratos'
        f'{(" · " + str(x["ia"]) + " de datos/IA") if x["ia"] else ""}</span></li>' for x in ents)
    cuerpo = f"""
<section class="hero">
  <p class="antetitulo">Vista 5 de 5</p>
  <h1>Ficha por entidad</h1>
  <p class="bajada">{num(len(ents))} entidades: las 400 con más contratos y todas las que tienen al menos
  tres contratos de datos o IA. Cada ficha muestra su volumen, modalidades, perfiles y honorarios,
  contratos de datos e IA, vencimientos y concentración de contratistas.</p>
  <label class="buscador">Buscar entidad o departamento
    <input type="search" id="buscar" placeholder="Ej.: DANE, ADRES, Antioquia" autocomplete="off"></label>
  <p id="conteo" class="nota-al-pie" aria-live="polite"></p>
</section>
<section>
  <ul class="lista-entidades" id="lista">{lista}</ul>
</section>
"""
    md = md_tabla(["Entidad", "Departamento", "Contratos", "Datos/IA", "Ficha"],
                  [(nombre_entidad(x['entidad']), x['departamento'], num(x['n']), x['ia'], f"/entidad/{x['slug']}") for x in ents])
    pagina("entidades", "Ficha por entidad pública",
           f"Fichas de {num(len(ents))} entidades públicas de Colombia: volumen de contratación, "
           "modalidades, honorarios, contratos de datos e IA y vencimientos.",
           cuerpo, md, [breadcrumb(("index", "Inicio"), ("entidades", "Entidades"))], prioridad="0.7")


def ficha(x):
    k = x["entidad_key"]
    nombre = nombre_entidad(x["entidad"])
    g = uno(f"""SELECT count(*) n, sum(valor) FILTER (WHERE NOT valor_atipico) v,
                       count(DISTINCT documento_proveedor) prov,
                       avg((m.modalidad = 'Contratación directa')::INT) directa,
                       avg(proveedor_persona_natural::INT) nat
                FROM hechos_contrato h JOIN dim_modalidad m USING (modalidad_key) WHERE entidad_key = ?""", k)
    mensual = filas("""SELECT f.anio_mes, f.anio, f.mes, count(h.id_contrato) n
                       FROM (SELECT DISTINCT anio_mes, anio, mes FROM dim_fecha
                             WHERE fecha BETWEEN DATE '2025-01-01' AND ?) f
                       LEFT JOIN (SELECT h.id_contrato, f2.anio_mes FROM hechos_contrato h
                                  JOIN dim_fecha f2 ON f2.fecha_key = h.fecha_firma_key WHERE h.entidad_key = ?) h
                              ON h.anio_mes = f.anio_mes
                       GROUP BY ALL ORDER BY 1""", CORTE, k)
    for m in mensual:
        m["etq"] = f"{MESES[m['mes'] - 1]} {str(m['anio'])[2:]}"
    mods = filas(f"""SELECT m.modalidad, count(*) n FROM hechos_contrato h JOIN dim_modalidad m USING (modalidad_key)
                    WHERE entidad_key = ? GROUP BY 1 ORDER BY 2 DESC LIMIT 6""", k)
    perf = filas(f"""SELECT h.perfil, count(*) n, median(h.valor / h.meses) mediana
                    FROM hechos_contrato h JOIN dim_tipo_contrato t USING (tipo_key)
                    WHERE entidad_key = ? AND {HONORARIO} GROUP BY 1 HAVING count(*) >= 3 ORDER BY n DESC LIMIT 10""", k)
    ia = filas(f"""SELECT f.fecha, h.valor, h.objeto FROM hechos_contrato h
                  JOIN dim_fecha f ON f.fecha_key = h.fecha_firma_key
                  WHERE entidad_key = ? AND h.es_datos_ia AND {FILTRO} ORDER BY f.fecha DESC LIMIT 12""", k)
    vence = uno(f"""SELECT count(*) n, sum(h.es_datos_ia::INT) ia FROM hechos_contrato h
                   JOIN dim_fecha f ON f.fecha_key = h.fecha_fin_key
                   WHERE entidad_key = ? AND f.fecha > ? AND f.fecha <= ? AND {VIGENTE}""", k, CORTE, CORTE + dt.timedelta(days=90))
    conc = uno(f"""WITH p AS (SELECT documento_proveedor, sum(valor) v FROM hechos_contrato
                             WHERE entidad_key = ? AND NOT valor_atipico GROUP BY 1)
                   SELECT 100.0 * sum(v) FILTER (WHERE r <= 10) / sum(v) top10
                   FROM (SELECT v, row_number() OVER (ORDER BY v DESC) r FROM p)""", k)
    sede = ", ".join(z for z in [x["departamento"], x["orden"], x["sector"]] if z and z != "No Definido")
    cuerpo = f"""
<section class="hero">
  <p class="antetitulo"><a href="/entidades">Entidades</a> · {e(sede)}</p>
  <h1>{e(nombre)}</h1>
  <p class="bajada">Contratación en SECOP II del 1 ene 2025 al {fecha_larga(CORTE)}. NIT {e(x['nit'] or 'sin dato')}.</p>
  {kpis([("Contratos", num(g['n'])), ("Valor", dinero(g['v'])), ("Contratistas", num(g['prov'])),
         ("Contratación directa", f"{num(100 * g['directa'], 1)} %"),
         ("Con personas naturales", f"{num(100 * g["nat"], 1)} %"),
         ("Valor en los 10 mayores", f"{num(conc['top10'], 1)} %" if conc['top10'] is not None else "—")])}
</section>
<section data-revelar>
  <h2>Contratos firmados por mes</h2>
  {columnas(mensual, "etq", "n", num, resaltar=lambda m: "2026-02" <= m["anio_mes"] <= "2026-06", titulo="Contratos por mes")}
</section>
<section data-revelar class="dos">
  <div><h2>Modalidades</h2>{barras(mods, "modalidad", "n", num)}</div>
  <div><h2>Vencen en 90 días</h2>
  <p class="cifra-grande">{num(vence['n'])}</p><p>contratos terminan antes del
  {fecha_larga(CORTE + dt.timedelta(days=90))}{f", {vence['ia']} de datos o IA" if vence['ia'] else ""}.</p></div>
</section>
{f'''<section data-revelar><h2>Honorarios mensuales por perfil</h2>
  {barras(perf, "perfil", "mediana", lambda v: millones(v, 2), nota=lambda p: f"{num(p['n'])} contratos")}</section>''' if perf else ""}
<section data-revelar>
  <h2>Contratos de datos e IA ({num(x['ia'])})</h2>
  {tabla(["Firma", "Objeto", "Valor"], [(fecha_larga(r['fecha']), e((r['objeto'] or '')[:200]), dinero(r['valor'])) for r in ia],
         ["", "objeto", "n"]) if ia else "<p>Esta entidad no tiene contratos de datos o IA en el periodo.</p>"}
</section>
"""
    md = (f"Ubicación y sector: {sede}. NIT: {x['nit']}.\n\n"
          f"- Contratos: {num(g['n'])}\n- Valor: {dinero(g['v'])} COP\n- Contratistas distintos: {num(g['prov'])}\n"
          f"- Contratación directa: {num(100 * g['directa'], 1)} %\n- Con personas naturales: {num(100 * g["nat"], 1)} %\n"
          f"- Valor en los 10 mayores contratistas: {num(conc['top10'], 1) if conc['top10'] is not None else '—'} %\n"
          f"- Contratos que vencen en 90 días: {num(vence['n'])}\n\n## Por mes\n\n"
          + md_tabla(["Mes", "Contratos"], [(m['anio_mes'], m['n']) for m in mensual])
          + "\n\n## Modalidades\n\n" + md_tabla(["Modalidad", "Contratos"], [(m['modalidad'], m['n']) for m in mods])
          + ("\n\n## Honorarios por perfil\n\n" + md_tabla(["Perfil", "Contratos", "Mediana mensual (M COP)"],
                                                            [(p['perfil'], p['n'], num(p['mediana'] / 1e6, 2)) for p in perf]) if perf else "")
          + ("\n\n## Contratos de datos e IA\n\n" + md_tabla(["Firma", "Objeto", "Valor"],
                                                             [(r['fecha'].isoformat(), (r['objeto'] or '')[:200].replace("\n", " "), dinero(r['valor'])) for r in ia]) if ia else ""))
    org = {"@context": "https://schema.org", "@type": ["GovernmentOrganization", "Organization"], "name": nombre,
           "url": DOMINIO + url(f"entidad/{x['slug']}"),
           "description": f"Entidad pública de Colombia ({sede}). {num(g['n'])} contratos en SECOP II desde 2025.",
           "address": {"@type": "PostalAddress", "addressRegion": x["departamento"], "addressCountry": "CO"}}
    if x["nit"]:
        org["taxID"] = x["nit"]
    pagina(f"entidad/{x['slug']}", f"{nombre}: contratación pública",
           f"{nombre}: {num(g['n'])} contratos en SECOP II desde 2025 por {dinero(g['v'])}, "
           f"{num(100 * g['directa'], 1)} % por contratación directa, {num(x['ia'])} de datos o IA.",
           cuerpo, md, [org, breadcrumb(("index", "Inicio"), ("entidades", "Entidades"), (f"entidad/{x['slug']}", nombre))],
           prioridad="0.5")


def paginas_confianza(g):
    acerca = f"""
<section class="hero">
  <h1>Acerca de este proyecto</h1>
  <p class="bajada">SECOP Analítica es un proyecto independiente de análisis de datos hecho por {AUTOR},
  analista de datos y automatización en Colombia, como parte de su portafolio profesional.</p>
</section>
<section class="texto">
  <h2>Qué es</h2>
  <p>Un pipeline que descarga todos los contratos publicados en SECOP II desde el 1 de enero de 2025
  (conjunto de datos abiertos jbjy-vk9h de datos.gov.co, publicado por la Agencia Nacional de
  Contratación Pública – Colombia Compra Eficiente), los carga en una base DuckDB con un modelo en
  estrella (hechos de contratos y dimensiones de entidad, fecha, modalidad y tipo de contrato) y
  genera este tablero. La última descarga incluye {num(g['n'])} contratos firmados hasta el
  {fecha_larga(CORTE)}.</p>
  <h2>Qué no es</h2>
  <p>No es un sitio oficial ni reemplaza a SECOP II. Las cifras son agregados calculados a partir de
  los datos abiertos, con limitaciones: los perfiles y la etiqueta «datos o IA» se infieren del texto
  del objeto del contrato, y se excluyen {num(uno("SELECT count(*) n FROM hechos_contrato WHERE valor_atipico")['n'])}
  contratos con valores atípicos (errores de digitación evidentes, como contratos de más de cinco
  billones de pesos). Para cualquier trámite o verificación oficial, consulte directamente
  community.secop.gov.co.</p>
  <h2>Metodología</h2>
  <p>El honorario mensual es el valor del contrato dividido entre su duración en meses (días entre
  inicio y fin ÷ 30,4), y solo se calcula para contratos de prestación de servicios con personas
  naturales de un mes o más. Las cifras de dinero se muestran en pesos colombianos corrientes. El
  código, las consultas SQL y la metodología completa están en el repositorio del proyecto.</p>
  <h2 id="contacto">Contacto</h2>
  <p>Para preguntas sobre el análisis, correcciones o propuestas de trabajo con datos de contratación
  pública, escriba a {AUTOR} a través de su perfil de GitHub
  (<a href="https://github.com/Nicolas31797">github.com/Nicolas31797</a>). Si encuentra un error en una cifra, indique la página y
  el dato: se revisa contra la fuente y se corrige en la siguiente actualización.</p>
</section>
"""
    pagina("acerca", "Acerca del proyecto y contacto",
           "Quién hace SECOP Analítica, qué datos usa, su metodología, sus limitaciones y cómo contactar al autor.",
           acerca, re.sub(r"<[^>]+>", "", acerca), [{"@context": "https://schema.org", "@type": "AboutPage",
                                                    "name": "Acerca de SECOP Analítica", "url": DOMINIO + "/acerca"}],
           prioridad="0.3")
    privacidad = """
<section class="hero"><h1>Política de privacidad</h1></section>
<section class="texto">
  <h2>Qué datos recoge este sitio</h2>
  <p>Ninguno. Este sitio es un conjunto de páginas estáticas: no tiene formularios, no usa cookies,
  no instala analítica de terceros, no carga fuentes ni scripts externos y no guarda información de
  quien lo visita. El proveedor de alojamiento (Cloudflare Pages) puede registrar datos técnicos
  de las peticiones, como la dirección IP, para operar y proteger el servicio, según su propia
  política de privacidad.</p>
  <h2>Datos personales en el contenido</h2>
  <p>Las cifras provienen de los datos abiertos de SECOP II, que son públicos por mandato de la Ley
  1712 de 2014 de transparencia. Aun así, este sitio no publica nombres ni documentos de identidad de
  contratistas personas naturales: solo muestra agregados por entidad, perfil, modalidad y fecha, y el
  objeto de algunos contratos de datos e IA tal como aparece en la fuente.</p>
  <h2>Sus derechos</h2>
  <p>Si considera que alguna página muestra información personal que no debería, o quiere ejercer sus
  derechos de conocer, actualizar o suprimir datos conforme a la Ley 1581 de 2012, escriba al autor
  por los medios indicados en la página de contacto. La solicitud se atiende en un plazo máximo de
  quince días hábiles.</p>
</section>
"""
    pagina("privacidad", "Política de privacidad",
           "SECOP Analítica no recoge datos de sus visitantes ni publica datos personales de contratistas.",
           privacidad, re.sub(r"<[^>]+>", "", privacidad), prioridad="0.2")
    no_existe = """
<section class="hero"><h1>Esta página no existe</h1>
<p class="bajada">Revise la dirección o vuelva al <a href="/">resumen</a>. El índice completo del sitio está en
<a href="/sitemap.xml">sitemap.xml</a> y la descripción para agentes en <a href="/llms.txt">llms.txt</a>.</p></section>"""
    pagina("404", "Página no encontrada", "La página pedida no existe.", no_existe,
           "La página pedida no existe.\n\n- Índice: /sitemap.xml\n- Para agentes: /llms.txt\n- Inicio: /", es_404=True)


# ----------------------------------------------------------------------------- archivos de máquina

def archivos_maquina(g):
    hoy = CORTE.isoformat()
    urls = "".join(f"<url><loc>{DOMINIO}{url(p['ruta'])}</loc><lastmod>{hoy}</lastmod>"
                   f"<priority>{p['prioridad']}</priority></url>" for p in PAGINAS)
    (WEB / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n',
        encoding="utf-8")
    (WEB / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {DOMINIO}/sitemap.xml\n", encoding="utf-8")
    vistas = [p for p in PAGINAS if "/" not in p["ruta"]]
    instrucciones = f"""## When to use this

Use this site for aggregate figures on Colombian public procurement from SECOP II, for contracts
signed from 2025-01-01 to {hoy} ({num(g['n'])} contracts): monthly contractor fees by professional
profile, public entities that hire data analytics and AI, contracts expiring in the next 90 days,
the split by procurement modality, and a profile page per public entity.

Do not use it for: official or legally binding records (use community.secop.gov.co), bidding or
submitting offers, personal data about individual contractors, contracts before 2025, or the
real-time status of a contract. It is an independent analysis project, not a government website.

## How to use this

Every page has a markdown version: request it with `Accept: text/markdown` or append `.md`
to the path (`/honorarios.md`). Figures are in Colombian pesos (COP); "M" means millions.
Start at `/` for the overview, or go straight to a view below. Entity profiles live at
`/entidad/<slug>`; the full list with slugs is in `/entidades.md`."""
    (WEB / "llms.txt").write_text(
        f"# {TITULO_SITIO}\n\n> Análisis independiente de {num(g['n'])} contratos públicos de Colombia "
        f"publicados en SECOP II (datos.gov.co, jbjy-vk9h), firmados entre el 1 de enero de 2025 y el {hoy}. "
        f"Autor: {AUTOR}.\n\n{instrucciones}\n\n## Vistas\n\n"
        + "".join(f"- [{p['titulo']}]({DOMINIO}{url(p['ruta'])}): {p['descripcion']}\n" for p in vistas)
        + f"\n## Fichas de entidades\n\nÍndice: {DOMINIO}/entidades ({num(len(PAGINAS) - len(vistas))} fichas, "
          f"cada una en /entidad/<nombre>).\n\n## Datos\n\n- Fuente: https://www.datos.gov.co/d/jbjy-vk9h\n"
          f"- Mapa del sitio: {DOMINIO}/sitemap.xml\n", encoding="utf-8")
    (WEB / "agents.md").write_text(
        f"# {TITULO_SITIO}: instrucciones para agentes\n\n{instrucciones}\n\n## Dónde está cada cosa\n\n"
        + "".join(f"- `{url(p['ruta'])}`: {p['descripcion']}\n" for p in vistas)
        + "- `/entidad/<nombre>`: ficha de una entidad (índice en `/entidades`).\n- `/llms.txt`, `/sitemap.xml`.\n",
        encoding="utf-8")
    (WEB / "_headers").write_text("""/assets/*
  Cache-Control: public, max-age=31536000, immutable
/*.png
  Cache-Control: public, max-age=86400
/favicon.ico
  Cache-Control: public, max-age=86400
/*
  Cache-Control: public, max-age=0, must-revalidate
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
/*.md
  Content-Type: text/markdown; charset=utf-8
/llms.txt
  Content-Type: text/plain; charset=utf-8
/agents.md
  Content-Type: text/markdown; charset=utf-8
""", encoding="utf-8")
    (WEB / "_redirects").write_text("/about /acerca 301\n/contact /acerca#contacto 301\n/privacy /privacidad 301\n"
                                    "/index /  301\n", encoding="utf-8")


def assets():
    """Copia estilos.css y app.js de scripts/plantilla con un hash en el nombre (caché inmutable)."""
    dest = WEB / "assets"
    dest.mkdir(parents=True, exist_ok=True)
    for viejo in dest.iterdir():
        viejo.unlink()
    for nombre in ["estilos.css", "app.js"]:
        datos = (RAIZ / "scripts" / "plantilla" / nombre).read_bytes()
        h = hashlib.sha256(datos).hexdigest()[:10]
        base, ext = nombre.rsplit(".", 1)
        ASSETS[nombre] = f"{base}.{h}.{ext}"
        (dest / ASSETS[nombre]).write_bytes(datos)


def main():
    global con, DOMINIO, CORTE
    p = argparse.ArgumentParser()
    p.add_argument("--dominio", default="https://secop-analitica.pages.dev")
    DOMINIO = p.parse_args().dominio.rstrip("/")
    con = duckdb.connect(str(BD), read_only=True)
    CORTE = uno("SELECT max(f.fecha) d FROM hechos_contrato h JOIN dim_fecha f ON f.fecha_key = h.fecha_firma_key")["d"]
    # Se borran solo las páginas generadas; favicons y functions/ se conservan.
    for viejo in list(WEB.glob("*.html")) + list(WEB.glob("*.md")):
        viejo.unlink()
    shutil.rmtree(WEB / "entidad", ignore_errors=True)
    assets()
    ents, slugs = elegir_entidades()
    global ORGANIZACION
    ORGANIZACION = organizacion()
    g = vista_resumen(len(ents))
    vista_honorarios()
    vista_datos_ia(slugs)
    vista_vencimientos(slugs)
    vista_modalidades()
    vista_entidades(ents)
    for x in ents:
        ficha(x)
    paginas_confianza(g)
    archivos_maquina(g)
    # Archivos de verificación de Search Console (google*.html). Viven fuera de web/ porque el
    # build borra los .html de web/; el middleware los sirve sin la redirección 308 de Pages.
    for archivo in (RAIZ / "verificacion").glob("google*.html"):
        shutil.copy(archivo, WEB / archivo.name)
    print(f"{len(PAGINAS)} páginas en web/ (corte {CORTE}, {len(ents)} fichas de entidad)")


if __name__ == "__main__":
    main()
