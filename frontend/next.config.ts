import type { NextConfig } from "next";

const API = process.env.SEINFRA_API ?? "http://localhost:8000";

const config: NextConfig = {
  reactStrictMode: true,
  output: "standalone", // imagem de produção enxuta (deploy/)
  poweredByHeader: false,
  // Mesma origem da API: o cookie de sessão (httpOnly) é a única credencial.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
};

export default config;
