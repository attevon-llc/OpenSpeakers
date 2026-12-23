import { sveltekit } from '@sveltejs/kit/vite';
import tailwindcss from '@tailwindcss/vite';
import adapter from '@sveltejs/adapter-static';
import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vitest/config';

// The page's own Host goes through, so the API compares it with Origin (origin_guard.py).
const api = { target: 'http://backend:8080', changeOrigin: false };

// The same names the API's browser guard accepts (backend/app/middleware/origin_guard.py). Vite
// matches exact names and, with a leading dot, a domain and its subdomains
// (https://vite.dev/config/server-options#server-allowedhosts); it has no rule for "any name
// without a dot", so this machine's bare name comes from ALLOWED_HOSTS.
const allowedHosts = [
  '.localhost',
  '.local',
  '.lan',
  '.home',
  '.home.arpa',
  '.internal',
  ...(process.env.ALLOWED_HOSTS ?? '')
    .split(',')
    .map((name) => name.trim().toLowerCase())
    .filter(Boolean),
];

export default defineConfig({
  // SvelteKit 3 takes its options here; svelte.config.js is gone.
  // https://svelte.dev/docs/kit/migrating-to-sveltekit-3
  plugins: [
    tailwindcss(),
    sveltekit({
      preprocess: vitePreprocess(),
      adapter: adapter({ fallback: 'index.html' }),
    }),
  ],
  server: {
    host: '0.0.0.0',
    port: 5173,
    allowedHosts,
    proxy: {
      '/api': api,
      '/v1': api,
      '/health': api,
      '/ws': { ...api, ws: true },
      '/docs': api,
      '/redoc': api,
      '/openapi.json': api,
    },
  },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
});
