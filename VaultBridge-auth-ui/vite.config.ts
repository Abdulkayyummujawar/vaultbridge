import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// Two build targets from one codebase:
//  - Local / single-app deploys: assets are emitted into the FastAPI
//    `app/static/spa` folder and served from the `/static/spa/` mount, so the
//    frontend and backend ship as one app.
//  - Vercel (services mode): the UI runs as its own service and is exposed at
//    `/`, so it must build to `./dist` with root-relative asset URLs.
// Vercel sets VERCEL=1 during builds, which is what we branch on.
const onVercel = Boolean(process.env.VERCEL);

export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: onVercel ? '/' : '/static/spa/',
  build: {
    outDir: onVercel ? 'dist' : '../app/static/spa',
    emptyOutDir: true,
  },
});
