import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'
import { approvedViewer } from './src/commissioning'

export default defineConfig(({command}) => {
  let release = null
  if (command === 'build' && process.env.FIREGUARD_VIEWER_JSON) {
    try {
      release = approvedViewer(JSON.parse(process.env.FIREGUARD_VIEWER_JSON),process.env.FIREGUARD_VIEWER_ORIGIN ?? '')
    } catch {
      throw new Error('Invalid FireGuard viewer settings')
    }
    if (!release) throw new Error('Operational viewer approval required')
  }
  return {
  define: { __FIREGUARD_RELEASE__: JSON.stringify(release) },
  plugins: [react(), tailwindcss()],
  server: { host: '127.0.0.1', port: 8443 },
  preview: { host: '127.0.0.1', port: 8443 },
  }
})
