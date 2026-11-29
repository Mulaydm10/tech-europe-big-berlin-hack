import type { NextConfig } from "next";

// The engine runs behind a Tailscale funnel. Calling it cross-origin works for the open
// internet but not from a machine joined to the tailnet, where the same hostname resolves to a
// 100.64/10 address and Chrome blocks a public page from reaching a private one. Proxying it
// through our own origin removes the cross-origin hop entirely: no CORS, no private-network
// preflight, and the same code path on every network, including the one used to demo it.
const ENGINE = process.env.FIXFLOW_ENGINE_ORIGIN
  ?? process.env.NEXT_PUBLIC_FIXFLOW_API
  ?? "http://127.0.0.1:8077";

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/fx/:path*", destination: `${ENGINE.replace(/\/$/, "")}/:path*` }];
  },
  cacheComponents: true,
  partialPrefetching: true,
  serverExternalPackages: ["@electric-sql/pglite"],
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
