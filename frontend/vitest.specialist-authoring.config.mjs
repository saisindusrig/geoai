import base from './vitest.specialist-preview.config.mjs';
export default {...base,test:{...base.test,include:[...base.test.include,'hooks/useEditableModelEditor.authoring.test.tsx','components/workspace/SpecialistProposalAuthor.test.tsx','components/model-editor/ManualComponentControls.test.tsx']}};
