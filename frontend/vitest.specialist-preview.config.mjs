import base from './vitest.ai-workflow.config.mjs';
export default {
  ...base,
  test: {
    ...base.test,
    include: [
      ...base.test.include,
      'hooks/useEditableModelEditor.specialist.test.tsx',
      'lib/specialist-preview.test.ts',
      'components/workspace/PersistentAssistant.test.tsx',
    ],
  },
};
