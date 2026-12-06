import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = process.env.LT_BACKEND_URL ?? 'http://127.0.0.1:8765'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Mermaid and Shiki grammars are large but load lazily, only when a note needs them;
  // the main bundle stays well under this limit.
  build: { chunkSizeWarningLimit: 1600 },
  server: {
    port: 5173,
    proxy: { '/api': backend, '/mcp': backend },
  },
})
