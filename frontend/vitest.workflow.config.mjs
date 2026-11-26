import base from '../docs/release-phase-c/master-completion/vitest.config.mjs';
const config={...base,test:{...base.test,include:[
  'hooks/useEditableModelEditor.workflow.test.tsx',
  'hooks/useProjectData.workflow.test.tsx',
  'hooks/useProjectData.session.test.tsx',
  'hooks/useUnsavedChanges.test.tsx',
  'hooks/useWorkspaceAssistant.test.tsx',
  'components/model-editor/EditorSaveStatus.test.tsx',
  'components/model-editor/PropertiesPanel.test.tsx',
  'components/model-editor/EditorWorkflow.test.tsx',
  'components/model-editor/NumberField.test.tsx',
  'components/dashboard/NewProjectDialog.test.tsx',
  'stores/projectStore.drawing.test.ts',
]}};
export default config;
