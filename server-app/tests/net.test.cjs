const test = require('node:test')
const assert = require('node:assert/strict')
const { normalizeBaseUrl } = require('../dist/main/net.js')

test('aceita https remoto e remove barra final', () => {
  assert.equal(normalizeBaseUrl('https://gasflow.exemplo.com/'), 'https://gasflow.exemplo.com')
})

test('aceita http em loopback', () => {
  assert.equal(normalizeBaseUrl('http://127.0.0.1:8000'), 'http://127.0.0.1:8000')
  assert.equal(normalizeBaseUrl('http://localhost:5174/'), 'http://localhost:5174')
})

test('recusa http em host remoto', () => {
  assert.throws(() => normalizeBaseUrl('http://gasflow.exemplo.com'), /HTTPS/)
})

test('recusa protocolos não http', () => {
  assert.throws(() => normalizeBaseUrl('file:///etc/passwd'), /http/)
  assert.throws(() => normalizeBaseUrl('javascript:alert(1)'), /http/)
})

test('recusa credenciais embutidas', () => {
  assert.throws(() => normalizeBaseUrl('https://user:senha@host.local'), /credenciais/)
})

test('recusa query e fragmento', () => {
  assert.throws(() => normalizeBaseUrl('https://host.local/?a=1'), /query/)
  assert.throws(() => normalizeBaseUrl('https://host.local/#x'), /query/)
})

test('recusa vazio e lixo', () => {
  assert.throws(() => normalizeBaseUrl('   '), /vazia/)
  assert.throws(() => normalizeBaseUrl('nao-e-url'), /inválida/)
  assert.throws(() => normalizeBaseUrl(42), /vazia/)
})
