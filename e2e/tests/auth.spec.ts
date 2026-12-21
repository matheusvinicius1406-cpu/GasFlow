import { test, expect } from '@playwright/test'
import { ADMIN_PASSWORD, ADMIN_USER } from './helpers'

// Estado limpo (sem sessão) para os casos que exigem não-autenticado.
test.describe('E2E-01: Autenticação — sem sessão', () => {
  test.use({ storageState: { cookies: [], origins: [] } })

  test('credenciais inválidas mostram erro e permanece no login', async ({ page }) => {
    await page.goto('/app/login')
    await page.getByLabel('Usuário').fill(ADMIN_USER)
    await page.getByLabel('Senha').fill('senha-errada')
    await page.getByRole('button', { name: 'Entrar' }).click()

    await expect(page.getByText('Email ou senha inválidos')).toBeVisible()
    await expect(page).toHaveURL(/\/app\/login$/)
  })

  test('rota protegida redireciona para /app/login sem sessão', async ({ page }) => {
    await page.goto('/app/orders')
    await expect(page).toHaveURL(/\/app\/login/)
  })
})

test.describe('E2E-01: Autenticação — sessão ativa (storageState)', () => {
  test('sessão de admin acessa o dashboard', async ({ page }) => {
    await page.goto('/app')
    await expect(page.getByRole('link', { name: 'Dashboard' })).toBeVisible()
    // A navegação passou de links planos para grupos colapsáveis: "Pedidos &
    // Entregas" é o grupo que substituiu o antigo link "Pedidos".
    await expect(page.getByRole('button', { name: 'Pedidos & Entregas' })).toBeVisible()
  })
})
