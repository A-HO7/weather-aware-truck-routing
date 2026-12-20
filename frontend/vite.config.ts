import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // In development, send API calls to the local Django server, so the app calls
    // `/api/v1/...` on its own address exactly as it does on Vercel.
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
})
