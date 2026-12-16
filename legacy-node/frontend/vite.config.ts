import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// The dev server forwards /api/* to the Express backend, so the browser talks to one origin (no CORS needed).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://localhost:3000', changeOrigin: true },
    },
  },
});
