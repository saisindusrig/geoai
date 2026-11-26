import base from './vitest.workspace.config.mjs';
const config={...base,test:{...base.test,include:[...base.test.include,'components/project-results/RevisionReportExport.test.tsx','lib/report-export.test.ts']}};
export default config;
