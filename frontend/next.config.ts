import type { NextConfig } from "next";
import bundleAnalyzer from "@next/bundle-analyzer";

const withBundleAnalyzer = bundleAnalyzer({
  enabled: process.env.ANALYZE === "true",
});
const localProductionBuild = !!process.env.LOCAL_SYNTHETIC_DATA_ROOT && process.env.STRUVOCIVIL_LOCAL_PRODUCTION_BUILD === "true";
const localRestored = /synthetic_[a-f0-9]{16}_restore_[0-9]{14}_[a-f0-9]{6}$/.test(process.env.LOCAL_SYNTHETIC_DATA_ROOT ?? "");

const localPort = process.env.GEOAI_LOCAL_API_PORT ?? "8001";
if (!/^\d{1,5}$/.test(localPort) || Number(localPort) < 1024 || Number(localPort) > 65535) {
  throw new Error("GEOAI_LOCAL_API_PORT must be a local unprivileged TCP port");
}

const nextConfig: NextConfig = {
  distDir: localRestored ? ".next-local-restored" : localProductionBuild ? ".next-local-production" : process.env.LOCAL_SYNTHETIC_DATA_ROOT ? ".next-local-synthetic" : process.env.STRUVOCIVIL_FRESH_PREVIEW === "true" ? ".next-fresh-preview" : process.env.GEOAI_BETA_VALIDATION === "true" ? ".next-beta" : process.env.GEOAI_LOCAL_REVIEW === "true" ? ".next-phase1" : ".next",
  ...(process.env.LOCAL_SYNTHETIC_DATA_ROOT ? { typescript: { tsconfigPath: localProductionBuild ? "tsconfig.local-production.json" : "tsconfig.local-synthetic.json" } } : {}),
  ...(process.env.STRUVOCIVIL_FRESH_PREVIEW === "true" ? { typescript: { tsconfigPath: "tsconfig.fresh-preview.json" } } : {}),
  poweredByHeader: false,
  devIndicators: false,
  async headers() {
    return [{ source: "/:path*", headers: [
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "X-Frame-Options", value: "DENY" },
      { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
      // Narrow compatible policy. Full nonce/script/connect CSP needs deployment qualification.
      { key: "Content-Security-Policy", value: "frame-ancestors 'none'; base-uri 'self'; object-src 'self' blob:" },
    ] }];
  },
  env: {
    ...(process.env.GEOAI_LOCAL_REVIEW === "true" ? {NEXT_PUBLIC_API_URL:"/local-api"} : {}),
    ...(process.env.LOCAL_SYNTHETIC_DATA_ROOT ? {NEXT_PUBLIC_LOCAL_SYNTHETIC:"true"} : {}),
  },
  // Local review keeps browser traffic on one origin. Backend authentication and
  // authorization still run unchanged; no user-supplied proxy destination.
  async rewrites() {
    const apiPort = process.env.GEOAI_LOCAL_API_PORT ?? "8001";
    return process.env.GEOAI_LOCAL_REVIEW === "true"
      ? [{ source: "/local-api/:path*", destination: `http://127.0.0.1:${apiPort}/:path*` }]
      : [];
  },
  compress: true,
  images: {
    formats: ["image/avif", "image/webp"],
    minimumCacheTTL: 60 * 60 * 24 * 30,
  },
  experimental: {
    // Keep local development disk use bounded; hot reload still uses memory.
    // Cold restarts recompile instead of retaining gigabytes of compiler cache.
    turbopackFileSystemCacheForDev: false,
    optimizePackageImports: ["lucide-react", "framer-motion", "recharts"],
    agentUpgrade: "security",
  },
};

export default withBundleAnalyzer(nextConfig);
