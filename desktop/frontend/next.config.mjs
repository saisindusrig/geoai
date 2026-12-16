import { fileURLToPath } from 'node:url';

export default {
  output: 'standalone',
  outputFileTracingRoot: fileURLToPath(new URL('.', import.meta.url)),
  poweredByHeader: false,
  compress: false,
  productionBrowserSourceMaps: false,
  images: { unoptimized: true },
  experimental: { cpus: 3 },
  env: {
    NEXT_PUBLIC_STRUVOCIVIL_DESKTOP: 'true',
    NEXT_PUBLIC_API_URL: '/local-api',
    NEXT_PUBLIC_AUTH_REQUIRE_JWT: 'false',
    NEXT_PUBLIC_FIREBASE_AUTH_ENABLED: 'false',
  },
};
