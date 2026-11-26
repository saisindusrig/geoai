// Reuse the previously admitted offline in-process transform. No native build.
import base from '../../docs/release-phase-c/master-completion/vitest.config.mjs';
export default { ...base, test: { ...base.test,
  include: ['components/landing/EngineeringTerrain.test.tsx'] } };
