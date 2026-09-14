import tailwindcss from '@tailwindcss/postcss';
import vinext from 'vinext';
import { defineConfig } from 'vite';
import { readFileSync } from 'node:fs';

const config = JSON.parse(readFileSync(new URL('./folio.json', import.meta.url), 'utf8'));

// This distributable is local-only and has no hosting or account bindings.
export default defineConfig({
  // Expose only the default project identifier, never workspace paths or settings.
  define: { __FOLIO_DEFAULT_PROJECT__: JSON.stringify(config.initial_project?.id || 'coupled-piv') },
  css: { postcss: { plugins: [tailwindcss()] } },
  server: {
    host: '127.0.0.1',
    port: Number(process.env.FOLIO_FRONTEND_PORT || 4338),
    strictPort: true,
    proxy: { '/latex-api': {
      target: `http://127.0.0.1:${process.env.FOLIO_API_PORT || 4339}`,
      changeOrigin: true,
    } },
    watch: process.env.CODEX_SANDBOX === 'seatbelt'
      ? { useFsEvents: false, usePolling: true } : undefined,
  },
  plugins: [vinext()],
});
