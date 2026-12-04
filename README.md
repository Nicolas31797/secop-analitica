# SECOP Analítica

**English** · [Español](#español)

Analytics pipeline and static dashboard for Colombian public procurement, built on the open
SECOP II contracts dataset (datos.gov.co, resource `jbjy-vk9h`): **2,031,619 contracts signed
from January 1, 2025 to December 1, 2026**.

## The problem

Colombia publishes every public contract in SECOP II, but the raw dataset is one wide table
with 2 million rows and 80+ columns. It answers "what does this contract say", not the
questions an analyst, a supplier or a journalist actually asks:

- How much does the State pay per month for a lawyer, an engineer or a data analyst?
- Which public entities are hiring data analytics and AI?
- Which contracts expire soon, so the entity will need to hire again?
- How much goes through direct award versus competitive bidding?
- What does a given entity's procurement look like?

## Architecture

```
datos.gov.co (Socrata API)
   │  scripts/descargar.py   one CSV per month, 50k-row pages, resumable
   ▼
datos/crudo/*.csv  (1.8 GB)
   │  scripts/cargar.py      dedupe, type, derive, star schema  (14 s)
   ▼
datos/secop.duckdb
   hechos_contrato ─┬─ dim_entidad        (4,583 entities)
   (2,031,619 rows) ├─ dim_fecha          (calendar; role-playing: signed / start / end)
                    ├─ dim_modalidad      (48 modality + justification pairs)
                    └─ dim_tipo_contrato  (22 contract types)
   │  sql/consultas.sql      10 study queries: JOINs → CTEs → window functions
   │  scripts/exportar.py    pre-renders the dashboard (25 s)
   ▼
web/  499 static pages + .md twins + sitemap, llms.txt, agents.md  → Cloudflare Pages
functions/_middleware.js     serves markdown on `Accept: text/markdown`
```

DuckDB instead of PostgreSQL: one file, no server, and the SQL is almost identical.
Derived columns in the fact table: duration in months, a **profile** inferred from the contract
description (16 regex profiles), an **is data/AI** flag and an **outlier** flag (6,697 contracts,
0.3 %, such as a 944-trillion-peso typo) that every analysis excludes.

The dashboard has no framework and no client-side data fetching: numbers are written into the
HTML at build time, so pages work without JavaScript and crawlers see everything. Lighthouse mobile:
100 in performance, accessibility, best practices and SEO.

## How to run it

```bash
uv venv .venv && uv pip install --python .venv/Scripts/python.exe -r requirements.txt
.venv/Scripts/python scripts/descargar.py          # ~30 min, 1.8 GB
.venv/Scripts/python scripts/cargar.py             # builds datos/secop.duckdb
.venv/Scripts/python scripts/correr_consultas.py   # runs the 10 queries (or: ... 7)
.venv/Scripts/python scripts/exportar.py           # builds web/
npx wrangler pages dev web                         # local preview with the middleware
npm run verificar -- http://localhost:8788         # checks status codes, redirects, JSON-LD, markdown
```

(`scripts/` paths assume Windows; on macOS/Linux use `.venv/bin/python`.)

## Findings

- **Direct award dominates by count, not by value.** 77.6 % of contracts are direct awards, but
  they hold 36.3 % of the money. Public tenders (both tender modalities) are 0.3 % of contracts and 19.5 % of the value.
- **The election-law cliff.** Colombia's *Ley de Garantías* suspends direct awards in the four
  months before a presidential election. In January 2026 entities signed **487,401 contracts**,
  5.3 times February–June combined; from February to June the monthly average was 18,415, 78 % below the 2025 average.
- **Data analysts are the best-paid contractor profile.** The median monthly fee for data
  analysts / scientists is **7.15 M COP**, against 5.27 M for lawyers and 2.89 M for
  administrative support (1.56 M individual service contracts).
- **Data and AI is still niche.** 2,484 contracts (0.12 %) in 440 entities, worth 477.8 billion
  COP. Top hirers: CAR Cundinamarca, TransMilenio, ITM, the Land Restitution Unit and DANE; JEP,
  ADRES and DNP are in the top 10. Bogotá accounts for 73 % of them.
- **A renewal wave is coming.** 511,631 active contracts end between December 2, 2026 and
  March 1, 2027; 191,867 of them on December 31 alone. 886 are data/AI contracts.
- **Concentration varies wildly.** At INVIAS the 10 largest suppliers take 94 % of the value;
  at Bogotá's Social Integration Secretariat, 39 %.

## Limitations

Profiles and the data/AI flag come from text matching, so they are approximate ("Other" holds
45 % of contracts). Monthly fees assume the value is spread evenly over the contract's duration.
Values are nominal pesos. This is an independent project, not an official source.

---

## Español

Pipeline de analítica y tablero estático de la contratación pública colombiana, con los datos
abiertos de contratos de SECOP II (datos.gov.co, recurso `jbjy-vk9h`): **2.031.619 contratos
firmados entre el 1 de enero de 2025 y el 1 de diciembre de 2026**.

## El problema

Colombia publica cada contrato público en SECOP II, pero el dato crudo es una tabla de 2 millones
de filas y más de 80 columnas. Responde «qué dice este contrato», no las preguntas que se hace un
analista, un proveedor o un periodista:

- ¿Cuánto paga el Estado al mes por un abogado, un ingeniero o un analista de datos?
- ¿Qué entidades están contratando analítica de datos e inteligencia artificial?
- ¿Qué contratos vencen pronto, para saber quién va a volver a contratar?
- ¿Cuánto pasa por contratación directa y cuánto por licitación?
- ¿Cómo contrata una entidad en particular?

## Arquitectura

La del diagrama de arriba: `descargar.py` baja un CSV por mes desde la API Socrata (reanudable);
`cargar.py` deduplica, tipa y arma el modelo en estrella en DuckDB (una tabla de hechos y cuatro
dimensiones: entidad, fecha, modalidad y tipo de contrato); `sql/consultas.sql` tiene 10 consultas
de estudio comentadas, de GROUP BY a funciones de ventana con marco; `exportar.py` pre-renderiza el
tablero en `web/` para Cloudflare Pages.

Se usó DuckDB y no PostgreSQL: es un solo archivo, sin servidor, y el SQL es casi idéntico.
Columnas derivadas: duración en meses, **perfil** inferido del objeto del contrato (16 perfiles por
expresiones regulares), marca de **datos/IA** y marca de **valor atípico** (6.697 contratos, 0,3 %,
como uno de 944 billones de pesos, error de digitación evidente), que se excluye de los análisis.

El tablero no usa frameworks ni pide datos desde el navegador: las cifras quedan escritas en el HTML
al construirlo, así que funciona sin JavaScript y los rastreadores lo leen completo. Lighthouse en
móvil: 100 en rendimiento, accesibilidad, buenas prácticas y SEO.

## Cómo correrlo

Los mismos comandos de la sección en inglés. La descarga tarda unos 30 minutos y ocupa 1,8 GB;
el resto tarda menos de un minuto.

## Hallazgos

- **La contratación directa domina en número, no en plata.** Es el 77,6 % de los contratos y el
  36,3 % del valor. La licitación pública (sus dos modalidades) es el 0,3 % de los contratos y el 19,5 % del valor.
- **El efecto Ley de Garantías.** En enero de 2026 se firmaron **487.401 contratos**, 5,3 veces lo
  de febrero a junio sumados; de febrero a junio el promedio fue de 18.415 al mes, 78 % menos que el de 2025.
- **El analista de datos es el perfil mejor pagado.** Mediana mensual de **7,15 millones**, frente a
  5,27 millones de un abogado y 2,89 millones de un auxiliar o apoyo a la gestión (1,56 millones de
  contratos de prestación de servicios con personas naturales).
- **Datos e IA todavía es un nicho.** 2.484 contratos (0,12 %) en 440 entidades, por 477,8 mil
  millones. Las que más contratan: CAR Cundinamarca, TransMilenio, ITM, la Unidad de Restitución de
  Tierras y el DANE; JEP, ADRES y DNP están en el top 10. Bogotá concentra el 73 %.
- **Viene una ola de renovaciones.** 511.631 contratos vigentes terminan entre el 2 de diciembre de
  2026 y el 1 de marzo de 2027; 191.867 de ellos el 31 de diciembre. 886 son de datos o IA.
- **La concentración cambia mucho.** En el INVIAS los 10 mayores proveedores se llevan el 94 % del
  valor; en la Secretaría Distrital de Integración Social, el 39 %.

## Limitaciones

El perfil y la marca de datos/IA salen de buscar texto, así que son aproximados («Otro» agrupa el
45 % de los contratos). El honorario mensual supone que el valor se reparte parejo en la duración.
Los valores son pesos corrientes. Es un proyecto independiente, no una fuente oficial.

Datos: SECOP II, Agencia Nacional de Contratación Pública – Colombia Compra Eficiente, publicados en
datos.gov.co.
