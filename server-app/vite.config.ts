import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Build do renderer do GasFlow Server. Sai em dist/renderer e é carregado
// por arquivo local (file://), por isso `base: './'`.
export default defineConfig({
  plugins: [react()],
  base: './',
  build: {
    outDir: 'dist/renderer',
    emptyOutDir: true,
  },
  server: {
    port: 5174,
    strictPort: true,
  },
})
