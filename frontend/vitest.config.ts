import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'

const srcDir = fileURLToPath(new URL('./src', import.meta.url))

export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/test/setup.ts',
    // Host modesto: cada arquivo cria um jsdom (~4 s) e o pool de forks
    // padrão abre um worker por núcleo. Com outro processo pesado na máquina
    // o vitest abortava forks com "Timeout waiting for worker to respond"
    // (exit 1 apesar de 456 testes passarem). Limitar o pool deixa a suíte
    // previsível; os timeouts cobrem o boot lento do jsdom em disco de rede.
    pool: 'forks',
    maxWorkers: 2,
    minWorkers: 1,
    poolOptions: {
      forks: { maxForks: 2, minForks: 1 },
    },
    testTimeout: 20_000,
    hookTimeout: 30_000,
    teardownTimeout: 15_000,
  },
  resolve: {
    alias: {
      '@': srcDir,
    },
  },
})
