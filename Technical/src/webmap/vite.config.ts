import { defineConfig } from 'vite';
import { resolve } from 'node:path';

export default defineConfig({
  build: {
    rollupOptions: {
      input: {
        main: resolve(__dirname, 'index.html'),
        about: resolve(__dirname, 'about.html'),
        methodology: resolve(__dirname, 'methodology.html'),
        data: resolve(__dirname, 'data.html'),
      },
    },
  },
});
