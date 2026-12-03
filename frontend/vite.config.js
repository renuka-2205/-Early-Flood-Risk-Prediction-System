import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  server: {
    // During development the API is served by `python run.py`.
    proxy: { '/api': 'http://127.0.0.1:5000' },
  },
  build: { chunkSizeWarningLimit: 900 },
});
