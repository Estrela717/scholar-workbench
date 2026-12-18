import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
  plugins: [react()],
  // Keep the browser's Host and Origin paired for the API's same-origin policy.
  server: {
    proxy: {
      "/api": {
        target: process.env.SCHOLAR_DEV_API || "http://127.0.0.1:8775",
        changeOrigin: false,
      },
    },
  },
  build: { outDir: "dist" },
});
