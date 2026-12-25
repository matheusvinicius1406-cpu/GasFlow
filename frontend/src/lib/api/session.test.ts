/**
 * Sessão em memória + flag do modo cookie (Onda 1, frente C).
 * A flag nasce desligada: estes testes protegem o resolvedor e o
 * armazenamento em memória sem depender do backend de cookie.
 */
import { afterEach, describe, expect, it } from 'vitest'
import {
  ACCESS_TOKEN_KEY,
  REFRESH_TOKEN_KEY,
  SESSION_COOKIE_MODE,
  clearSessionTokens,
  getAccessToken,
  isDesktopSecureSession,
  resolveSessionCookieMode,
  setAccessToken,
} from './session'

afterEach(() => {
  clearSessionTokens()
  localStorage.clear()
})

describe('resolveSessionCookieMode', () => {
  it('só liga com valor explícito', () => {
    expect(resolveSessionCookieMode('1')).toBe(true)
    expect(resolveSessionCookieMode('true')).toBe(true)
    expect(resolveSessionCookieMode(undefined)).toBe(false)
    expect(resolveSessionCookieMode('')).toBe(false)
    expect(resolveSessionCookieMode('0')).toBe(false)
    expect(resolveSessionCookieMode('yes')).toBe(false)
  })

  it('flag desligada por padrão no build de teste', () => {
    expect(SESSION_COOKIE_MODE).toBe(false)
  })
})

describe('access token em memória', () => {
  it('guarda, lê e limpa sem tocar no localStorage', () => {
    setAccessToken('access-1')
    expect(getAccessToken()).toBe('access-1')
    expect(localStorage.getItem(ACCESS_TOKEN_KEY)).toBeNull()
    clearSessionTokens()
    expect(getAccessToken()).toBeNull()
  })

  it('detecta sessão segura do Desktop somente com flag explícita da ponte', () => {
    expect(isDesktopSecureSession()).toBe(false)
    ;(window as unknown as { gasflow?: { desktopSession?: boolean } }).gasflow = { desktopSession: true }
    expect(isDesktopSecureSession()).toBe(true)
    delete (window as unknown as { gasflow?: unknown }).gasflow
  })

  it('clearSessionTokens apaga também as chaves legadas', () => {
    localStorage.setItem(ACCESS_TOKEN_KEY, 'legado')
    localStorage.setItem(REFRESH_TOKEN_KEY, 'legado')
    setAccessToken('access-1')
    clearSessionTokens()
    expect(localStorage.getItem(ACCESS_TOKEN_KEY)).toBeNull()
    expect(localStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull()
    expect(getAccessToken()).toBeNull()
  })
})
