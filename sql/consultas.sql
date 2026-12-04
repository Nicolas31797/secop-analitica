-- =============================================================================
-- consultas.sql — 10 consultas de estudio sobre la contratación pública (SECOP II)
-- =============================================================================
-- Base: datos/secop.duckdb (la arma scripts/cargar.py). Motor: DuckDB, SQL estándar
-- casi idéntico al de PostgreSQL.
--
-- Modelo en estrella:
--   hechos_contrato      una fila por contrato (valor, fechas, proveedor, perfil…)
--   dim_entidad          quién contrata (nombre, NIT, departamento, orden, sector)
--   dim_fecha            calendario (año, mes, trimestre, día de la semana)
--   dim_modalidad        cómo se contrató (contratación directa, licitación…)
--   dim_tipo_contrato    qué clase de contrato (prestación de servicios, obra…)
--
-- Las llaves (*_key) unen los hechos con las dimensiones. Casi todas las consultas
-- filtran `NOT valor_atipico` para dejar por fuera los errores de digitación.
--
-- Están ordenadas de menor a mayor dificultad. Para correrlas:
--   .venv/Scripts/python scripts/correr_consultas.py        (todas)
--   .venv/Scripts/python scripts/correr_consultas.py 7      (solo la 7)
-- =============================================================================


-- -----------------------------------------------------------------------------
-- 1. ¿Cuántos contratos hay y cuánto suman, por año?          [GROUP BY + JOIN]
-- -----------------------------------------------------------------------------
-- Lo primero con cualquier base nueva: dimensionarla. Unimos los hechos con el
-- calendario para tener el año de la firma, y agrupamos.
SELECT f.anio                                  AS anio,
       count(*)                                AS contratos,
       round(sum(h.valor) / 1e12, 1)           AS billones_cop,
       round(avg(h.valor) / 1e6, 1)            AS promedio_millones
FROM hechos_contrato h
JOIN dim_fecha f ON f.fecha_key = h.fecha_firma_key   -- fecha de firma → año
WHERE NOT h.valor_atipico
GROUP BY f.anio
ORDER BY f.anio;


-- -----------------------------------------------------------------------------
-- 2. ¿Cómo contrata el Estado? Participación de cada modalidad.   [JOIN + %]
-- -----------------------------------------------------------------------------
-- `sum(...) OVER ()` sin PARTITION es el gran total de todas las filas del
-- resultado: sirve para sacar porcentajes sin una subconsulta.
SELECT m.modalidad,
       count(*)                                               AS contratos,
       round(100.0 * count(*) / sum(count(*)) OVER (), 1)     AS pct_contratos,
       round(100.0 * sum(h.valor) / sum(sum(h.valor)) OVER (), 1) AS pct_valor
FROM hechos_contrato h
JOIN dim_modalidad m ON m.modalidad_key = h.modalidad_key
WHERE NOT h.valor_atipico
GROUP BY m.modalidad
ORDER BY contratos DESC;


-- -----------------------------------------------------------------------------
-- 3. Honorarios mensuales por perfil (personas naturales).   [JOIN + mediana]
-- -----------------------------------------------------------------------------
-- Honorario mensual = valor del contrato / meses de duración. Usamos la MEDIANA
-- y no el promedio: unos pocos contratos muy altos inflan el promedio.
-- Solo prestación de servicios a personas naturales de 1 mes o más.
SELECT h.perfil,
       count(*)                                         AS contratos,
       round(median(h.valor / h.meses) / 1e6, 2)        AS mediana_mensual_millones,
       round(quantile_cont(h.valor / h.meses, 0.9) / 1e6, 2) AS p90_mensual_millones
FROM hechos_contrato h
JOIN dim_tipo_contrato t ON t.tipo_key = h.tipo_key
WHERE t.tipo = 'Prestación de servicios'
  AND h.proveedor_persona_natural
  AND h.meses >= 1
  AND NOT h.valor_atipico
GROUP BY h.perfil
ORDER BY mediana_mensual_millones DESC;


-- -----------------------------------------------------------------------------
-- 4. Contratos de datos e IA por departamento.          [JOIN + filtro + HAVING]
-- -----------------------------------------------------------------------------
-- HAVING filtra DESPUÉS de agrupar (WHERE filtra antes): aquí descarta los
-- departamentos con menos de 10 contratos de datos/IA.
SELECT e.departamento,
       count(*)                          AS contratos_datos_ia,
       round(sum(h.valor) / 1e9, 1)      AS miles_de_millones
FROM hechos_contrato h
JOIN dim_entidad e ON e.entidad_key = h.entidad_key
WHERE h.es_datos_ia AND NOT h.valor_atipico
GROUP BY e.departamento
HAVING count(*) >= 10
ORDER BY contratos_datos_ia DESC;


-- -----------------------------------------------------------------------------
-- 5. Ranking de entidades por contratación de datos e IA.   [CTE + RANK()]
-- -----------------------------------------------------------------------------
-- Un CTE (WITH ...) es una tabla temporal con nombre: primero resumimos por
-- entidad y luego rankeamos. RANK() da el mismo puesto a los empates.
WITH por_entidad AS (
    SELECT e.entidad,
           e.orden,                               -- Nacional / Territorial
           count(*)            AS contratos,
           sum(h.valor)        AS valor
    FROM hechos_contrato h
    JOIN dim_entidad e ON e.entidad_key = h.entidad_key
    WHERE h.es_datos_ia AND NOT h.valor_atipico
    GROUP BY e.entidad, e.orden
)
SELECT rank() OVER (ORDER BY contratos DESC)   AS puesto,
       entidad,
       orden,
       contratos,
       round(valor / 1e9, 2)                   AS miles_de_millones
FROM por_entidad
ORDER BY puesto
LIMIT 20;


-- -----------------------------------------------------------------------------
-- 6. Contratos que vencen en los próximos 60 días.        [JOIN doble a fecha]
-- -----------------------------------------------------------------------------
-- La misma dimensión de fecha se une DOS veces con alias distintos: una para la
-- firma y otra para el fin. Es el patrón de "dimensión con varios roles".
-- Útil para saber qué entidades van a volver a contratar pronto.
SELECT e.entidad,
       h.perfil,
       ff.fecha                                AS fecha_fin,
       ff.fecha - current_date                 AS dias_para_vencer,
       round(h.valor / 1e6, 1)                 AS valor_millones,
       left(h.objeto, 90)                      AS objeto
FROM hechos_contrato h
JOIN dim_entidad e  ON e.entidad_key = h.entidad_key
JOIN dim_fecha   ff ON ff.fecha_key  = h.fecha_fin_key      -- rol: fecha de fin
WHERE ff.fecha BETWEEN current_date AND current_date + 60
  AND h.es_datos_ia
ORDER BY ff.fecha
LIMIT 25;


-- -----------------------------------------------------------------------------
-- 7. Estacionalidad: contratos firmados por mes y su variación.   [LAG()]
-- -----------------------------------------------------------------------------
-- LAG() trae el valor de la fila anterior (el mes anterior) sin un self-join.
-- Se ve el pico de enero, cuando arrancan los contratos de prestación de servicios.
-- En 2026 el efecto es extremo: 487 mil contratos en enero y caída de más del 90 %
-- de febrero a junio. Es la Ley de Garantías (Ley 996 de 2005): en año de elecciones
-- presidenciales se prohíbe la contratación directa desde cuatro meses antes de la
-- primera vuelta hasta la segunda. Las entidades contratan todo antes del corte.
WITH mensual AS (
    SELECT f.anio_mes, count(*) AS contratos
    FROM hechos_contrato h
    JOIN dim_fecha f ON f.fecha_key = h.fecha_firma_key
    GROUP BY f.anio_mes
)
SELECT anio_mes,
       contratos,
       lag(contratos) OVER (ORDER BY anio_mes)                         AS mes_anterior,
       round(100.0 * (contratos - lag(contratos) OVER (ORDER BY anio_mes))
             / lag(contratos) OVER (ORDER BY anio_mes), 1)             AS variacion_pct
FROM mensual
ORDER BY anio_mes;


-- -----------------------------------------------------------------------------
-- 8. Concentración de contratistas: ¿qué parte del valor se llevan los 10
--    mayores proveedores de cada entidad?              [CTE + ROW_NUMBER + PARTITION]
-- -----------------------------------------------------------------------------
-- PARTITION BY reinicia el conteo por entidad: ROW_NUMBER numera a los
-- proveedores de cada entidad, del que más recibió al que menos.
WITH por_proveedor AS (
    SELECT h.entidad_key, h.documento_proveedor, sum(h.valor) AS valor
    FROM hechos_contrato h
    WHERE NOT h.valor_atipico
    GROUP BY h.entidad_key, h.documento_proveedor
),
numerados AS (
    SELECT *,
           row_number() OVER (PARTITION BY entidad_key ORDER BY valor DESC) AS puesto,
           sum(valor)   OVER (PARTITION BY entidad_key)                     AS valor_entidad,
           count(*)     OVER (PARTITION BY entidad_key)                     AS proveedores
    FROM por_proveedor
)
SELECT e.entidad,
       any_value(n.proveedores)                                   AS proveedores,
       round(any_value(n.valor_entidad) / 1e9, 1)                 AS miles_de_millones,
       round(100.0 * sum(n.valor) / any_value(n.valor_entidad), 1) AS pct_top10
FROM numerados n
JOIN dim_entidad e ON e.entidad_key = n.entidad_key
WHERE n.puesto <= 10
GROUP BY e.entidad
HAVING any_value(n.proveedores) >= 50            -- entidades con volumen suficiente
ORDER BY miles_de_millones DESC
LIMIT 20;


-- -----------------------------------------------------------------------------
-- 9. Contratación directa por entidad frente al promedio de su sector.
--                                                  [CTE + AVG() OVER (PARTITION)]
-- -----------------------------------------------------------------------------
-- La contratación directa no es ilegal, pero un porcentaje muy superior al de
-- entidades parecidas es una alerta para revisar. Comparamos cada entidad con
-- el promedio de su sector usando una ventana, sin agrupar dos veces a mano.
WITH por_entidad AS (
    SELECT e.entidad, e.sector,
           count(*) AS contratos,
           avg(CASE WHEN m.modalidad = 'Contratación directa' THEN 1.0 ELSE 0 END) AS pct_directa
    FROM hechos_contrato h
    JOIN dim_entidad   e ON e.entidad_key   = h.entidad_key
    JOIN dim_modalidad m ON m.modalidad_key = h.modalidad_key
    GROUP BY e.entidad, e.sector
    HAVING count(*) >= 500
)
SELECT entidad,
       sector,
       contratos,
       round(100 * pct_directa, 1)                                    AS pct_directa,
       round(100 * avg(pct_directa) OVER (PARTITION BY sector), 1)    AS pct_promedio_sector,
       round(100 * (pct_directa - avg(pct_directa) OVER (PARTITION BY sector)), 1) AS diferencia_pp
FROM por_entidad
ORDER BY diferencia_pp DESC
LIMIT 20;


-- -----------------------------------------------------------------------------
-- 10. Crecimiento de los honorarios de datos/IA: mediana mensual por trimestre,
--     acumulado y media móvil.          [CTE + ventanas con marco ROWS BETWEEN]
-- -----------------------------------------------------------------------------
-- La parte más avanzada: una ventana con MARCO. `ROWS BETWEEN 2 PRECEDING AND
-- CURRENT ROW` promedia el trimestre actual con los dos anteriores (media
-- móvil), y `ROWS UNBOUNDED PRECEDING` acumula desde el inicio.
WITH trimestral AS (
    SELECT f.anio || '-T' || f.trimestre      AS trimestre,
           count(*)                           AS contratos,
           median(h.valor / h.meses)          AS mediana_mensual
    FROM hechos_contrato h
    JOIN dim_fecha f ON f.fecha_key = h.fecha_firma_key
    WHERE h.es_datos_ia
      AND h.proveedor_persona_natural
      AND h.meses >= 1
      AND NOT h.valor_atipico
    GROUP BY 1
)
SELECT trimestre,
       contratos,
       sum(contratos) OVER (ORDER BY trimestre ROWS UNBOUNDED PRECEDING)          AS contratos_acumulados,
       round(mediana_mensual / 1e6, 2)                                            AS mediana_mensual_millones,
       round(avg(mediana_mensual) OVER (ORDER BY trimestre
             ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) / 1e6, 2)                  AS media_movil_3t_millones
FROM trimestral
ORDER BY trimestre;
