import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // The backend's CORS_ORIGINS allows exactly this port, so do not fall back to another.
  server: { port: 5173, strictPort: true },
  test: { environment: 'jsdom' },
})
