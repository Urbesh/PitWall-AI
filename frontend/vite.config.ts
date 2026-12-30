import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const proxy = {
  "/api": {
    target: "http://127.0.0.1:8000",
    rewrite: (path: string) => path.slice(4),
  },
};
export default defineConfig({
  resolve: { preserveSymlinks: true },
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
});
