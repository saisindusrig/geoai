import base from '../docs/release-phase-c/master-completion/vitest.config.mjs';
export default {...base,test:{...base.test,include:[
  'components/model-editor/StructuralVisualPanel.test.tsx',
  'components/model-editor/EngineeringResultsPanel.binding.test.tsx',
  'components/model-editor/ElasticFramePanel.binding.test.tsx',
  'components/model-editor/BeamFlexurePanel.test.tsx',
  'hooks/useEditableModelEditor.workflow.test.tsx',
  'components/project-results/RevisionReportExport.test.tsx',
  'lib/revision-comparison.test.ts',
]}};
