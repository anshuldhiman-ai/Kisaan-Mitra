import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// Vite config for the Kisan Mitra frontend.
// - React plugin for JSX / fast refresh
// - Tailwind v4 plugin (no separate tailwind.config.js needed)
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    host: true, // expose on the network so you can test from a phone on the same wifi
  },
})
