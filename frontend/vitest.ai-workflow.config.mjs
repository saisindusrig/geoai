import base from './vitest.report-export.config.mjs';
export default {...base,test:{...base.test,include:[...base.test.include,'hooks/useAssistantPositionPreview.test.tsx','components/model-editor/AiEditReview.test.tsx','components/model-editor/SupervisedPrimitiveControls.workflow.test.tsx','components/workspace/ProposalReview.test.tsx','components/ai/SiteAssistant.test.tsx']}};
