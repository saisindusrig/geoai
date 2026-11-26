import path from 'node:path';
import {fileURLToPath} from 'node:url';
const here=path.dirname(fileURLToPath(import.meta.url));
const frontend=path.resolve(here,'../../../frontend');
export default {root:frontend,envDir:false,cacheDir:path.join(here,'demand-disposable/vite-cache'),resolve:{alias:{'@':frontend}},
  test:{environment:'jsdom',setupFiles:[path.join(frontend,'vitest.setup.ts')],include:['components/model-editor/BeamFlexurePanel.test.tsx','components/model-editor/ISFlexureEvidence.test.tsx'],pool:'threads',maxWorkers:1,minWorkers:1,cache:false}};
