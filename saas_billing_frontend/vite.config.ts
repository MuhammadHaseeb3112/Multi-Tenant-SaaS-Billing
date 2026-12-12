import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    rolldownOptions: {
      output: {
        // Long-lived vendor chunks: they change only when a dependency is
        // upgraded, so browsers keep them cached across app deploys.
        // Charts get their own chunk and load only with the Analytics page.
        // React has the highest priority so it is never pulled into the
        // charts chunk (recharts depends on it).
        codeSplitting: {
          groups: [
            {
              name: 'vendor-react',
              test: /node_modules[\\/](react|react-dom|scheduler|react-router|react-router-dom|cookie|set-cookie-parser)[\\/]/,
              priority: 30,
            },
            {
              name: 'vendor-charts',
              test: /node_modules[\\/](recharts|d3-[^\\/]+|victory-vendor|@reduxjs|redux|react-redux|immer|reselect|decimal\.js-light|es-toolkit|eventemitter3|tiny-invariant|use-sync-external-store)[\\/]/,
              priority: 20,
            },
            {
              name: 'vendor',
              test: /node_modules[\\/]/,
              priority: 1,
              // Only code shared by several pages (axios, icons).
              minShareCount: 2,
            },
          ],
        },
      },
    },
  },
  server: {
    // Same-origin API in development: the browser talks to Vite only and
    // Vite forwards /api to Django, so the httpOnly refresh cookie is a
    // first-party cookie (same setup as nginx in production).
    proxy: {
      '/api': {
        target: process.env.VITE_PROXY_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: false,
      },
    },
  },
})
