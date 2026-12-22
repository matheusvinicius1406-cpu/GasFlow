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
    // Host modesto (2 núcleos físicos / 4 lógicos). O pool de forks em
    // `isolate: true` cria um processo por arquivo; no Windows os forks
    // morriam na inicialização (0xC0000142) e a suíte estourava o timeout.
    // `threads` mantém o isolamento por arquivo sem criar 95 processos.
    pool: 'threads',
    isolate: true,
    maxWorkers: 2,
    minWorkers: 1,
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
