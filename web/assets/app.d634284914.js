// SECOP Analítica: aparición al bajar y buscador de entidades. Sin librerías.
(function () {
  'use strict';

  // 1. Aparición: el CSS oculta [data-revelar] solo si <html> tiene la clase js.
  var bloques = document.querySelectorAll('[data-revelar]');
  function revelar(el) { el.classList.add('revelado'); }
  if (!('IntersectionObserver' in window)) {
    bloques.forEach(revelar);
  } else {
    var obs = new IntersectionObserver(function (entradas) {
      entradas.forEach(function (en) {
        if (en.isIntersecting) { revelar(en.target); obs.unobserve(en.target); }
      });
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.05 });
    bloques.forEach(function (el) { obs.observe(el); });
  }
  // Al imprimir, todo visible aunque no se haya bajado.
  window.addEventListener('beforeprint', function () { bloques.forEach(revelar); });

  // 2. Buscador de entidades (solo en /entidades).
  var input = document.getElementById('buscar');
  var lista = document.getElementById('lista');
  if (!input || !lista) return;
  var items = Array.prototype.slice.call(lista.children);
  var conteo = document.getElementById('conteo');
  function normalizar(t) {
    return t.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9]+/g, ' ').trim();
  }
  function filtrar() {
    var q = normalizar(input.value);
    var visibles = 0;
    items.forEach(function (li) {
      var ok = !q || li.getAttribute('data-buscar').indexOf(q) !== -1;
      li.hidden = !ok;
      if (ok) visibles++;
    });
    conteo.textContent = q ? visibles + ' de ' + items.length + ' entidades' : '';
  }
  input.addEventListener('input', filtrar);
})();
