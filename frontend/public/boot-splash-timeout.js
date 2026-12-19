/* global window, document */
// Rede de segurança do splash de entrada (index.html): se o bundle não
// montar (falha de rede/JS), o splash não pode ficar preso parecendo
// travamento. Se o React já montou, o nó foi removido e este timer não
// faz nada.
//
// Arquivo próprio (public/) em vez de <script> inline para a CSP poder
// usar script-src 'self' sem 'unsafe-inline' nem hash frágil. Precisa
// continuar sendo script clássico separado do bundle: é justamente a
// rede de segurança para quando o bundle falha.
window.setTimeout(function () {
  var el = document.getElementById('gasflow-boot-splash')
  if (!el) return
  el.classList.add('gf-boot--leave')
  window.setTimeout(function () {
    el.remove()
  }, 400)
}, 12000)
