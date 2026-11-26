// Scoped synthetic-only run. Reuse the reviewed in-process transform; never
// invoke esbuild/native children, env loading, private fixtures or a server.
import base from '../docs/release-phase-c/master-completion/vitest.config.mjs';
const config = {
  ...base,
  test: { ...base.test, include: [
    'components/landing/HomePage.test.tsx',
    'components/landing/EngineeringTerrain.test.tsx',
    'components/landing/sceneVisibility.test.ts',
    'components/landing/engineeringSite.test.ts',
  ] },
};
export default config;
