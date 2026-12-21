import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig(({ mode }) => ({
  plugins: [react()],
  base: mode === 'pages' ? '/stamp-desk/' : '/',
  server: {
    port: 5173,
    proxy: {
      '/inquiries': 'http://127.0.0.1:8010',
      '/inbox': 'http://127.0.0.1:8010',
      '/plans': 'http://127.0.0.1:8010',
      '/pipeline': 'http://127.0.0.1:8010',
      '/simulator': 'http://127.0.0.1:8010',
      '/demo': 'http://127.0.0.1:8010',
      '/metrics': 'http://127.0.0.1:8010',
      '/admin': 'http://127.0.0.1:8010',
      '/operator': 'http://127.0.0.1:8010',
      '/products': 'http://127.0.0.1:8010',
      '/recommend': 'http://127.0.0.1:8010',
      '/orders': 'http://127.0.0.1:8010',
      '/channels': 'http://127.0.0.1:8010',
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
}))
