# Acerca del proyecto y contacto

> Quién hace SECOP Analítica, qué datos usa, su metodología, sus limitaciones y cómo contactar al autor.

Acerca de este proyecto
  SECOP Analítica es un proyecto independiente de análisis de datos hecho por Nicolás Martínez,
  analista de datos y automatización en Colombia, como parte de su portafolio profesional.


  Qué es
  Un pipeline que descarga todos los contratos publicados en SECOP II desde el 1 de enero de 2025
  (conjunto de datos abiertos jbjy-vk9h de datos.gov.co, publicado por la Agencia Nacional de
  Contratación Pública – Colombia Compra Eficiente), los carga en una base DuckDB con un modelo en
  estrella (hechos de contratos y dimensiones de entidad, fecha, modalidad y tipo de contrato) y
  genera este tablero. La última descarga incluye 2.031.619 contratos firmados hasta el
  1 dic 2026.
  Qué no es
  No es un sitio oficial ni reemplaza a SECOP II. Las cifras son agregados calculados a partir de
  los datos abiertos, con limitaciones: los perfiles y la etiqueta «datos o IA» se infieren del texto
  del objeto del contrato, y se excluyen 6.697
  contratos con valores atípicos (errores de digitación evidentes, como contratos de más de cinco
  billones de pesos). Para cualquier trámite o verificación oficial, consulte directamente
  community.secop.gov.co.
  Metodología
  El honorario mensual es el valor del contrato dividido entre su duración en meses (días entre
  inicio y fin ÷ 30,4), y solo se calcula para contratos de prestación de servicios con personas
  naturales de un mes o más. Las cifras de dinero se muestran en pesos colombianos corrientes. El
  código, las consultas SQL y la metodología completa están en el repositorio del proyecto.
  Contacto
  Para preguntas sobre el análisis, correcciones o propuestas de trabajo con datos de contratación
  pública, escriba a Nicolás Martínez a través de su perfil de GitHub
  (github.com/Nicolas31797). Si encuentra un error en una cifra, indique la página y
  el dato: se revisa contra la fuente y se corrige en la siguiente actualización.

---
Fuente: SECOP II, datos.gov.co (jbjy-vk9h). Corte: 2026-12-01. Sitio: https://secop-analitica.pages.dev/
