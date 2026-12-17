import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'node:url';
import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
  // Read only frontend/.env files, never the backend's root .env or signing key.
  const env = loadEnv(mode, process.cwd(), 'API_');
  const proxy = {
    '/api': {
      target: env.API_PROXY_TARGET || 'http://127.0.0.1:8000',
      changeOrigin: true,
    },
  };
  return {
    plugins: [react()],
    resolve: {
      alias: {
        '@agent/chatbot': fileURLToPath(new URL('../agent/chatbot/index.ts', import.meta.url)),
        '@agent/spending': fileURLToPath(new URL('../agent/spending/index.ts', import.meta.url)),
      },
      // The shared UI uses the application's React and router instances.
      dedupe: ['react', 'react-dom', 'react-router'],
    },
    server: {
      port: 5173,
      strictPort: true,
      proxy,
      fs: {
        allow: [
          fileURLToPath(new URL('.', import.meta.url)),
          fileURLToPath(new URL('../agent/chatbot', import.meta.url)),
          fileURLToPath(new URL('../agent/spending', import.meta.url)),
        ],
      },
    },
    preview: { port: 4173, strictPort: true, proxy },
  };
});
