import base from '../docs/release-phase-c/master-completion/vitest.config.mjs';

// Reuse the existing offline, in-process transform and single-worker policy.
export default {...base,test:{...base.test,include:[
  'lib/api-file-security.test.ts',
  'lib/api-auth-redirect.test.ts',
  'lib/api-transport.test.ts',
  'lib/download.scope.test.tsx',
  'lib/firebase-session.test.tsx',
  'hooks/useProjectData.session.test.tsx',
  'components/auth/SessionBoundary.test.tsx',
  'components/project-results/RevisionReportExport.test.tsx',
  'app/projects/result-recovery.test.tsx',
  'lib/report-export.test.ts',
  'lib/revision-comparison.test.ts',
]}};
