import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/health": "http://127.0.0.1:8000",
      "/sessions": "http://127.0.0.1:8000",
      "/answers": "http://127.0.0.1:8000",
      "/dashboard": { target: "http://127.0.0.1:8000", bypass: (request) => request.headers.accept?.includes("text/html") ? "/index.html" : undefined },
      "/next-drill": "http://127.0.0.1:8000",
      "/interview": "http://127.0.0.1:8000",
      "/resume": { target: "http://127.0.0.1:8000", bypass: (request) => request.headers.accept?.includes("text/html") ? "/index.html" : undefined },
      "/demo": "http://127.0.0.1:8000",
      "/identity": "http://127.0.0.1:8000",
      "/me": "http://127.0.0.1:8000",
      "/ready": "http://127.0.0.1:8000",
    },
  },
});
