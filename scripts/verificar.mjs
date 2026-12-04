// Comprueba, contra el sitio publicado, lo que el repo promete.
//
//   npm run verificar
//   node scripts/verificar-endpoints.mjs http://localhost:8787
//
// Devuelve 1 si algo falla, para poder encadenarlo tras un despliegue. No
// sustituye a unos tests unitarios: verifica el contrato publico, que es donde
// aparecen los problemas reales de un sitio estatico (un 200 donde tenia que
// haber un 404, una cabecera que no llega, un crawler bloqueado).

const BASE = (process.argv[2] || 'https://secop-analitica.pages.dev').replace(/\/$/, '')

let fallos = 0
const linea = (ok, titulo, detalle) => {
  if (!ok) fallos++
  console.log(`  ${ok ? 'ok  ' : 'FALLA'} ${titulo}${detalle ? `  — ${detalle}` : ''}`)
}

async function pedir(ruta, opciones = {}) {
  try {
    return await fetch(BASE + ruta, { redirect: 'manual', ...opciones })
  } catch (e) {
    return { status: 0, headers: new Headers(), text: async () => '', error: e.message }
  }
}

console.log(`\nVerificando ${BASE}\n`)

// ── 404 reales ────────────────────────────────────────────────────
console.log('404 reales')
for (const ruta of ['/ruta-que-no-existe-12345', '/entidad/no-existe']) {
  const r = await pedir(ruta)
  linea(r.status === 404, `${ruta} devuelve 404`, `HTTP ${r.status}`)
}

// ── Rutas publicadas ──────────────────────────────────────────────
console.log('\nRutas publicadas')
for (const ruta of ['/', '/honorarios', '/datos-ia', '/vencimientos', '/modalidades',
                    '/entidades', '/acerca', '/privacidad',
                    '/entidad/institucion-universitaria-itm']) {
  const r = await pedir(ruta)
  linea(r.status === 200, `${ruta} responde 200`, `HTTP ${r.status}`)
}

// ── Alias que sondean los agentes ─────────────────────────────────
console.log('\nAlias que sondean los agentes')
for (const [alias, destino] of [['/about', '/acerca'], ['/contact', '/acerca#contacto'], ['/privacy', '/privacidad']]) {
  const r = await pedir(alias)
  const loc = r.headers.get('location') || ''
  linea(r.status === 301 && loc.endsWith(destino), `${alias} redirige a ${destino}`,
    `HTTP ${r.status} -> ${loc || 'sin Location'}`)
}

// ── Paginas de confianza ──────────────────────────────────────────
console.log('\nPaginas de confianza')
for (const ruta of ['/acerca', '/privacidad']) {
  const r = await pedir(ruta)
  const html = r.status === 200 ? await r.text() : ''
  const limpio = html
    .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, '')
    .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, '')
  const visible = limpio.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim()
  linea(visible.length >= 500, `${ruta} tiene 500+ caracteres de texto`, `${visible.length} caracteres`)
}

// ── Ficheros para maquinas ────────────────────────────────────────
console.log('\nFicheros machine-readable')
{
  const r = await pedir('/sitemap.xml')
  const xml = r.status === 200 ? await r.text() : ''
  linea(r.status === 200 && xml.includes('<loc>'), `sitemap.xml con ${(xml.match(/<loc>/g) || []).length} URLs`)

  const l = await pedir('/llms.txt')
  const txt = l.status === 200 ? await l.text() : ''
  linea(l.status === 200, 'llms.txt responde 200', `HTTP ${l.status}`)
  linea(/##\s*When to use this/i.test(txt), 'llms.txt tiene "When to use this"')
  linea(/##\s*How to use this/i.test(txt), 'llms.txt tiene "How to use this"')

  const ag = await pedir('/agents.md')
  const agt = ag.status === 200 ? await ag.text() : ''
  linea(ag.status === 200, 'agents.md responde 200', `HTTP ${ag.status}`)
  linea(/##\s*When to use this/i.test(agt), 'agents.md tiene "When to use this"')

  const rb = await pedir('/robots.txt')
  const rt = rb.status === 200 ? await rb.text() : ''
  linea(rt.includes('Sitemap:'), 'robots.txt declara el sitemap')
}

// ── Negociacion de markdown (acceptmarkdown.com) ──────────────────
console.log('\nNegociacion por Accept')
for (const ruta of ['/', '/honorarios', '/entidad/institucion-universitaria-itm']) {
  const r = await pedir(ruta, { headers: { Accept: 'text/markdown' } })
  const tipo = r.headers.get('content-type') || ''
  const vary = r.headers.get('vary') || ''
  linea(tipo.includes('text/markdown'), `${ruta} devuelve markdown`, tipo || 'sin content-type')
  linea(/accept(,|$|\s)/i.test(vary), `${ruta} declara Vary: Accept`, vary || 'sin vary')
}
{
  const r = await pedir('/no-existe-12345', { headers: { Accept: 'text/markdown' } })
  const tipo = r.headers.get('content-type') || ''
  const cuerpo = r.status ? await r.text() : ''
  linea(r.status === 404 && tipo.includes('text/markdown'),
    'un 404 pedido en markdown responde 404 + markdown', `HTTP ${r.status} ${tipo}`)
  linea(cuerpo.includes('/sitemap.xml') && cuerpo.includes('/llms.txt'),
    'ese 404 apunta a sitemap.xml y llms.txt')
}
{
  const r = await pedir('/', { headers: { Accept: 'text/html,application/xhtml+xml,*/*;q=0.8' } })
  linea((r.headers.get('content-type') || '').includes('text/html'),
    'un navegador normal sigue recibiendo HTML')
}

// ── JSON-LD ───────────────────────────────────────────────────────
console.log('\nJSON-LD de la portada')
{
  const r = await pedir('/')
  const html = r.status === 200 ? await r.text() : ''
  const bloques = [...html.matchAll(/<script[^>]*application\/ld\+json[^>]*>([\s\S]*?)<\/script>/g)]
    .flatMap(m => { try { const j = JSON.parse(m[1]); return Array.isArray(j) ? j : [j] } catch { return [] } })
  const negocio = bloques.find(o => [].concat(o['@type']).includes('Organization'))
  linea(!!negocio, 'existe un bloque con @type Organization')
  for (const campo of ['name', 'description', 'url', 'address', 'contactPoint', 'sameAs']) {
    linea(!!negocio?.[campo], `Organization tiene ${campo}`)
  }
}

// ── Crawlers de IA ────────────────────────────────────────────────
// Ojo: Cloudflare verifica los bots por firma e IP, no solo por User-Agent, asi
// que un 200 aqui no prueba que el bot real pase. El panel de AI Crawl Control
// es la fuente de verdad; esto solo detecta bloqueos por texto del User-Agent.
console.log('\nCrawlers de IA (indicativo, ver AI Crawl Control)')
for (const bot of ['GPTBot', 'ChatGPT-User', 'OAI-SearchBot', 'ClaudeBot', 'PerplexityBot', 'Googlebot']) {
  const r = await pedir('/', { headers: { 'User-Agent': `Mozilla/5.0 (compatible; ${bot}/1.0; +http://example.com/bot)` } })
  linea(r.status === 200, `${bot} alcanza la portada`, `HTTP ${r.status}`)
}

console.log(`\n${fallos ? `${fallos} comprobaciones fallidas` : 'Todo correcto'}\n`)
process.exit(fallos ? 1 : 0)
