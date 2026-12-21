import { test, expect } from '@playwright/test'
import { adminToken, uid, uidPhone } from './helpers'

const BASE_URL = process.env.BASE_URL || 'http://localhost:8080'

async function seedDriver(
  request: import('@playwright/test').APIRequestContext,
  token: string,
  prefix: string,
) {
  const suffix = `${Date.now()}_${Math.floor(Math.random() * 1000)}`
  const name = `${prefix} ${suffix}`
  const username = `e2e_${prefix.toLowerCase().replace(/[^a-z]/g, '')}_${suffix}`
  const res = await request.post('/api/admin/drivers', {
    headers: { Authorization: `Bearer ${token}` },
    data: { name, phone: uidPhone(), document: '12345678901', username },
  })
  expect(res.status(), await res.text()).toBe(201)
  const body = await res.json()
  return { driverId: body.driver_id as string, username, temporaryPassword: body.temporary_password as string, name }
}

async function seedDelivery(
  request: import('@playwright/test').APIRequestContext,
  token: string,
  customerName: string,
  overrides: Record<string, unknown> = {},
) {
  const suffix = `${Date.now()}${Math.floor(Math.random() * 10000)}`
  const res = await request.post('/api/delivery/deliveries', {
    headers: { Authorization: `Bearer ${token}` },
    data: {
      order_id: `E2E-DISP-${suffix}`,
      customer_codigo: `E2E${suffix.slice(-6)}`,
      customer_name: customerName,
      address: {
        street: 'Rua E2E',
        number: '10',
        neighborhood: 'Centro',
        city: 'Sao Paulo',
        state: 'SP',
      },
      scheduled_at: new Date(Date.now() - 30 * 60_000).toISOString(),
      notes: 'criada pelo E2E',
      priority: 'HIGH',
      ...overrides,
    },
  })
  expect(res.status(), await res.text()).toBe(200)
  return (await res.json()).delivery as { id: string; version: number }
}

test.describe('Central de Despacho (Fleet) — navegador real', () => {
  test('4 abas: atribui no painel, edita viagem, vê equipe e desempenho', async ({ page, request }) => {
    const pageErrors: string[] = []
    page.on('pageerror', (err) => pageErrors.push(String(err)))

    const token = await adminToken()
    const driver = await seedDriver(request, token, 'Entregador Despacho')
    const customerName = uid('Cliente Despacho')
    const delivery = await seedDelivery(request, token, customerName)

    await page.goto('/app/dispatch')
    await expect(page.getByRole('heading', { name: 'Central de Despacho' })).toBeVisible()

    // As 4 abas existem e são navegáveis por teclado.
    for (const label of ['Despacho', 'Viagens', 'Entregadores', 'Desempenho']) {
      await expect(page.getByRole('tab', { name: new RegExp(label) })).toBeVisible()
    }

    // ── Aba Despacho: entrega aguardando aparece com dados reais ──
    // O alerta também é um listitem com o nome do cliente; o cartão da fila é
    // identificado pelo seletor "Atribuir a".
    const pendingRow = page
      .getByRole('listitem')
      .filter({ hasText: customerName })
      .filter({ has: page.getByRole('combobox', { name: 'Atribuir a' }) })
      .first()
    await expect(pendingRow).toBeVisible()
    await expect(pendingRow).toContainText('Cliente Despacho')
    await pendingRow.getByLabel('Atribuir a').selectOption(driver.driverId)

    const assignResponse = page.waitForResponse(
      (r) => r.url().includes(`/delivery/deliveries/${delivery.id}/assign`) && r.request().method() === 'PATCH',
    )
    await pendingRow.getByRole('button', { name: /^Atribuir$/ }).click()
    const assigned = await assignResponse
    expect(assigned.status(), await assigned.text()).toBe(200)
    await expect(page.getByText('Entrega atribuída').first()).toBeVisible()

    // Entrega passa a aparecer em "Entregas em rota" com o entregador.
    const activeRow = page
      .getByRole('listitem')
      .filter({ hasText: customerName })
      .filter({ has: page.getByRole('combobox', { name: 'Reatribuir para' }) })
      .first()
    await expect(activeRow).toBeVisible()
    await expect(activeRow).toContainText(driver.name)

    // ── Aba Viagens: edita prioridade/observação e salva (idempotente) ──
    await page.getByRole('tab', { name: /Viagens/ }).click()
    await expect(page.getByText('Viagem em rota').first()).toBeVisible()
    // A base E2E é compartilhada entre execuções; seleciona a viagem do
    // entregador criado neste teste antes de editar a parada.
    const tripOption = page.getByRole('option').filter({ hasText: driver.name }).first()
    await expect(tripOption).toBeVisible()
    await tripOption.click()
    const stopRow = page.getByRole('listitem').filter({ hasText: customerName }).first()
    await expect(stopRow).toBeVisible()
    await stopRow.getByRole('button', { name: /Editar viagem/ }).click()
    await stopRow.getByLabel('Prioridade').selectOption('URGENT')
    await stopRow.getByLabel('Observação').fill('Cliente pediu após as 18h (E2E)')
    const tripResponse = page.waitForResponse(
      (r) => r.url().includes(`/delivery/deliveries/${delivery.id}/trip`) && r.request().method() === 'PATCH',
    )
    await stopRow.getByRole('button', { name: 'Salvar alterações' }).click()
    const tripRes = await tripResponse
    expect(tripRes.status(), await tripRes.text()).toBe(200)
    await expect(page.getByText('Viagem atualizada').first()).toBeVisible()
    await expect(page.getByRole('listitem').filter({ hasText: customerName }).first()).toContainText('Urgente')

    // ── Aba Entregadores: lista a equipe real e o entregador recém-criado ──
    await page.getByRole('tab', { name: /Entregadores/ }).click()
    await expect(page.getByRole('heading', { name: driver.name })).toBeVisible()
    await expect(page.getByText(/O sistema não registra peso \(kg\)/).first()).toBeVisible()

    // ── Aba Desempenho: comparativo de 14 dias e retrato da equipe ──
    await page.getByRole('tab', { name: /Desempenho/ }).click()
    await expect(page.getByText(/Volume diário/).first()).toBeVisible()
    await expect(page.getByText(/Disponibilidade da equipe/).first()).toBeVisible()

    expect(pageErrors).toEqual([])
  })

  test('entregador (DRIVER): vê o próprio painel, mas recebe 403 no desempenho', async ({ browser, request }) => {
    const token = await adminToken()
    const driver = await seedDriver(request, token, 'Driver Despacho')
    const customerName = uid('Cliente Driver')
    const delivery = await seedDelivery(request, token, customerName)
    const assign = await request.patch(`/api/delivery/deliveries/${delivery.id}/assign`, {
      headers: { Authorization: `Bearer ${token}` },
      data: { driver_id: driver.driverId },
    })
    expect(assign.status(), await assign.text()).toBe(200)

    // Login real do entregador com a senha temporária e troca obrigatória.
    const login = await request.post('/api/auth/login', {
      data: { username: driver.username, password: driver.temporaryPassword },
    })
    expect(login.status(), await login.text()).toBe(200)
    const tempToken = (await login.json()).token as string
    const changed = await request.post('/api/auth/change-password', {
      headers: { Authorization: `Bearer ${tempToken}` },
      data: { current_password: driver.temporaryPassword, new_password: 'NovaSenhaE2E123' },
    })
    expect(changed.status(), await changed.text()).toBe(200)
    // A troca limpa must_change_password sem revogar a sessão atual.
    const driverToken = tempToken

    const context = await browser.newContext({
      baseURL: BASE_URL,
      storageState: {
        cookies: [],
        origins: [
          {
            origin: BASE_URL,
            localStorage: [{ name: 'gasflow_token', value: driverToken }],
          },
        ],
      },
    })
    const page = await context.newPage()
    const pageErrors: string[] = []
    page.on('pageerror', (err) => pageErrors.push(String(err)))
    try {
      await page.goto('/app/dispatch')
      await expect(page.getByRole('heading', { name: 'Central de Despacho' })).toBeVisible()
      // Escopo do entregador: enxerga a própria entrega em rota.
      await expect(page.getByText(customerName).first()).toBeVisible()
      // Sem permissão no desempenho (403 vindo do backend real).
      await page.getByRole('tab', { name: /Desempenho/ }).click()
      await expect(page.getByText('Sem permissão')).toBeVisible()
      expect(pageErrors).toEqual([])
    } finally {
      await context.close()
    }
  })
})
