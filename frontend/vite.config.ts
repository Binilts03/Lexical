import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Proxy all /api/* and /auth/* requests to the backend running on port 8000.
// This keeps frontend and backend on the same origin (localhost:5173), which is
// required for HttpOnly cookies (refresh token) and JS-readable cookies (CSRF
// token) to round-trip correctly between the browser and the backend.
//
// Without this proxy, the CSRF cookie set by the backend on 127.0.0.1:8000 is
// never visible to document.cookie on the frontend origin, so csrfTokenFromCookie()
// returns "" and the session-restore useEffect skips calling /auth/refresh —
// causing a forced redirect to /login on every page reload.
export default defineConfig(() => ({
  plugins: [react()],
  server: {
    proxy: {
      // Auth endpoints
      "/auth": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        secure: false,
        configure: (proxy) => {
          // Rewrite Set-Cookie domain to localhost so the browser stores them
          // against the frontend origin and document.cookie reads them back.
          proxy.on("proxyRes", (proxyRes) => {
            const setCookies = proxyRes.headers["set-cookie"];
            if (setCookies) {
              proxyRes.headers["set-cookie"] = setCookies.map((cookie) =>
                cookie
                  .replace(/;\s*domain=[^;]+/gi, "")
                  .replace(/;\s*secure/gi, ""),
              );
            }
          });
        },
      },
      // Engine / billing / health endpoints
      "/engine": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        secure: false,
      },
      "/billing": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        secure: false,
      },
      "/health": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        secure: false,
      },
    },
  },
}));
