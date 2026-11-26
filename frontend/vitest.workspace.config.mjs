import base from './vitest.workflow.config.mjs';
const config={...base,test:{...base.test,include:[
  ...base.test.include,
  'components/model-editor/RevisionsPanel.test.tsx',
  'components/model-editor/EditorEmptyState.test.tsx',
  'components/model-editor/SceneLayersPanel.test.tsx',
  'lib/revision-comparison.test.ts',
  'lib/download.test.ts',
  'lib/download.scope.test.tsx',
  'app/projects/[[]id]/report/page.test.tsx',
]}};
export default config;
