import { defineConfig } from "vite";

// base "./" keeps every URL relative, so the build works at a domain root
// (Cloudflare Pages) or under a sub-path (GitHub Pages project site).
export default defineConfig({
  base: "./",
  build: {
    target: "es2022",
    rollupOptions: { input: {
      main: "index.html", compare: "compare.html", guide: "guide.html",
      patterns: "patterns.html", vendors: "vendors.html", projects: "projects.html", watchlist: "watchlist.html", trail: "trail.html",
      investigate: "investigate.html", payments: "payment-search.html", sources: "sources.html",
      notfound: "404.html",
    } },
  },
});
