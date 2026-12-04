// Negociacion de contenido por Accept, segun acceptmarkdown.com.
//
// Un agente que manda "Accept: text/markdown" recibe el .md que genera
// scripts/generar-markdown.mjs; un navegador recibe el HTML de siempre.
//
// Por que aqui y no en un Worker con "main" en wrangler.jsonc: el sitio se
// despliega como proyecto de **Cloudflare Pages**, no de Workers. Pages ignora
// wrangler.jsonc por completo —de ahi que el .assetsignore tampoco tuviera
// efecto— y su forma de ejecutar codigo es esta carpeta functions/.
//
// La cabecera Vary: Accept es obligatoria y no es un detalle: sin ella la cache
// guarda la primera variante que pase —HTML o markdown— y se la sirve a todo el
// mundo. Un agente acabaria recibiendo HTML, o peor, un navegador markdown
// crudo.

const TIPO_MD = 'text/markdown; charset=utf-8'

// Solo se negocian documentos. Una imagen o un .css no tienen version markdown,
// y pedirsela al almacen de assets seria una peticion perdida por recurso.
export function esDocumento(pathname) {
  if (pathname.startsWith('/assets/')) return false
  const ultimo = pathname.split('/').pop() || ''
  return !ultimo.includes('.')
}

// El agente tiene que pedir markdown de forma explicita. Un navegador manda
// "text/html,application/xhtml+xml,...,*/*;q=0.8": el comodin no cuenta como
// peticion de markdown, o le serviriamos texto plano a todo el mundo.
export function quiereMarkdown(accept) {
  if (!accept) return false
  const tipos = accept.split(',').map(t => {
    const [nombre, ...params] = t.trim().split(';')
    const q = params.map(p => p.trim()).find(p => p.startsWith('q='))
    return { nombre: nombre.trim().toLowerCase(), q: q ? parseFloat(q.slice(2)) : 1 }
  })
  const md = tipos.find(t => t.nombre === 'text/markdown')
  if (!md || md.q === 0) return false
  const html = tipos.find(t => t.nombre === 'text/html')
  return !html || md.q >= html.q
}

// "/" es index.md; "/nosotros" es nosotros.md. El sitio se sirve sin extension,
// asi que la ruta ya viene limpia.
export const rutaMd = pathname => {
  const limpio = pathname.replace(/\/$/, '')
  return limpio === '' ? '/index.md' : `${limpio}.md`
}

const cabecerasMd = () => ({
  'Content-Type': TIPO_MD,
  'Vary': 'Accept, Accept-Encoding',
  'X-Content-Type-Options': 'nosniff',
  'Cache-Control': 'public, max-age=0, must-revalidate',
})

export async function onRequest(context) {
  const { request, next, env } = context
  const url = new URL(request.url)
  // Verificación de Google Search Console: Google pide /googleXXXX.html exacto, y Pages
  // respondería 308 hacia la ruta sin .html. Se sirve el archivo directamente con 200.
  if (/^\/google[0-9a-z]+\.html$/.test(url.pathname)) {
    const sinExt = new URL(url.pathname.replace(/\.html$/, ''), url.origin)
    const archivo = await env.ASSETS.fetch(new Request(sinExt))
    if (archivo.ok) {
      return new Response(archivo.body, {
        status: 200,
        headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'public, max-age=0, must-revalidate' },
      })
    }
    return next()
  }

  const pideMd = quiereMarkdown(request.headers.get('Accept'))

  if (pideMd && esDocumento(url.pathname)) {
    const destino = new URL(rutaMd(url.pathname), url.origin)
    const md = await env.ASSETS.fetch(new Request(destino, { headers: request.headers }))
    if (md.ok) return new Response(md.body, { status: 200, headers: cabecerasMd() })
    // Sin .md se sigue al HTML: mejor responder algo que un 406.
  }

  const respuesta = await next()

  // Un 404 tambien se negocia. La ruta pedida no tiene .md —no existe—, asi que
  // se sirve el de la pagina 404, que lleva la lista de por donde seguir.
  if (respuesta.status === 404 && pideMd) {
    const md = await env.ASSETS.fetch(new Request(new URL('/404.md', url.origin)))
    if (md.ok) return new Response(md.body, { status: 404, headers: cabecerasMd() })
  }

  // Vary tambien en la respuesta HTML: la negociacion tiene dos lados, y sin
  // esto la variante HTML cacheada se le serviria a quien pidio markdown.
  if (esDocumento(url.pathname) || respuesta.status === 404) {
    const r = new Response(respuesta.body, respuesta)
    r.headers.set('Vary', 'Accept, Accept-Encoding')
    return r
  }
  return respuesta
}
