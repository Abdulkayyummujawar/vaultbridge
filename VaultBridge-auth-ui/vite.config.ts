import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// Built assets are emitted into the FastAPI `app/static/spa` folder and served
// from the `/static/spa/` mount, so the frontend and backend ship as one app.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: '/static/spa/',
  build: {
    outDir: '../app/static/spa',
    emptyOutDir: true,
  },
});
