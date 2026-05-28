import { defineConfig } from 'vite';
import { resolve } from 'node:path';

export default defineConfig({
  build: {
    // The MapLibre runtime is the dominant module by size (~280 kB gzipped).
    // Splitting it into its own chunk + a vendor chunk for pmtiles lets the
    // browser parse smaller files in parallel and improves FCP/LCP on the
    // map page. Static About/Methodology/Data pages don't import maplibre
    // at all so they get a tiny entry chunk.
    rollupOptions: {
      input: {
        main: resolve(__dirname, 'index.html'),
        about: resolve(__dirname, 'about.html'),
        methodology: resolve(__dirname, 'methodology.html'),
        data: resolve(__dirname, 'data.html'),
      },
      output: {
        manualChunks: (id) => {
          if (id.includes('node_modules/maplibre-gl')) return 'maplibre';
          if (id.includes('node_modules/pmtiles')) return 'pmtiles';
        },
      },
    },
  },
});
