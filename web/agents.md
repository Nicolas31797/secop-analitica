# SECOP Analítica: instrucciones para agentes

## When to use this

Use this site for aggregate figures on Colombian public procurement from SECOP II, for contracts
signed from 2025-01-01 to 2026-12-01 (2.031.619 contracts): monthly contractor fees by professional
profile, public entities that hire data analytics and AI, contracts expiring in the next 90 days,
the split by procurement modality, and a profile page per public entity.

Do not use it for: official or legally binding records (use community.secop.gov.co), bidding or
submitting offers, personal data about individual contractors, contracts before 2025, or the
real-time status of a contract. It is an independent analysis project, not a government website.

## How to use this

Every page has a markdown version: request it with `Accept: text/markdown` or append `.md`
to the path (`/honorarios.md`). Figures are in Colombian pesos (COP); "M" means millions.
Start at `/` for the overview, or go straight to a view below. Entity profiles live at
`/entidad/<slug>`; the full list with slugs is in `/entidades.md`.

## Dónde está cada cosa

- `/`: Análisis de 2.031.619 contratos públicos de Colombia en SECOP II (2025–2026): honorarios por perfil, entidades que contratan datos e IA, vencimientos y modalidades.
- `/honorarios`: Mediana del honorario mensual de 17 perfiles en 1.559.435 contratos públicos de Colombia. Analista de datos: 7,15 M al mes.
- `/datos-ia`: Ranking de las entidades públicas de Colombia con más contratos de analítica, datos e inteligencia artificial: 2.484 contratos en SECOP II desde 2025.
- `/vencimientos`: 511.631 contratos públicos de Colombia terminan en los próximos 90 días, 886 de datos o IA. Calendario por día y por entidad.
- `/modalidades`: Contratación directa: 77,6 % de los contratos y 36,3 % del valor. Participación de cada modalidad en SECOP II 2025–2026.
- `/entidades`: Fichas de 491 entidades públicas de Colombia: volumen de contratación, modalidades, honorarios, contratos de datos e IA y vencimientos.
- `/acerca`: Quién hace SECOP Analítica, qué datos usa, su metodología, sus limitaciones y cómo contactar al autor.
- `/privacidad`: SECOP Analítica no recoge datos de sus visitantes ni publica datos personales de contratistas.
- `/entidad/<nombre>`: ficha de una entidad (índice en `/entidades`).
- `/llms.txt`, `/sitemap.xml`.
