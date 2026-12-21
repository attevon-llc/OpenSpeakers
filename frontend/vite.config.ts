import { fileURLToPath } from 'node:url';

import { sveltekit } from '@sveltejs/kit/vite';
import tailwindcss from '@tailwindcss/vite';
import adapter from '@sveltejs/adapter-static';
import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vitest/config';

const fromHere = (path: string) => fileURLToPath(new URL(path, import.meta.url));
const api = { target: 'http://backend:8080', changeOrigin: true };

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
  resolve: {
    alias: {
      $lib: fromHere('./src/lib'),
      $components: fromHere('./src/components'),
      $stores: fromHere('./src/lib/stores'),
      $api: fromHere('./src/lib/api'),
    },
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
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
