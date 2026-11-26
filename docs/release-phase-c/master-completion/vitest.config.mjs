import path from 'node:path';
import {fileURLToPath} from 'node:url';
import ts from '../../../frontend/node_modules/typescript/lib/typescript.js';
const here=path.dirname(fileURLToPath(import.meta.url));
const frontend=path.resolve(here,'../../../frontend');
export default {root:frontend,envDir:false,esbuild:false,optimizeDeps:{noDiscovery:true,include:[]},
  // In-process TypeScript avoids esbuild's unguarded native child. This is a
  // synthetic regression transform, not a Next production-build qualification.
  plugins:[{name:'offline-in-process-typescript',enforce:'pre',transform(code,id){
    if(!/\.[cm]?tsx?(?:\?|$)/.test(id))return;
    const output=ts.transpileModule(code,{fileName:id,compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext,jsx:ts.JsxEmit.ReactJSX,sourceMap:true,removeComments:true},
      transformers:{before:[context=>node=>{
        const visit=n=>ts.isPropertyAccessExpression(n) && n.getText()==='process.env.NODE_ENV'
          ? ts.factory.createStringLiteral('test') : ts.visitEachChild(n,visit,context);
        return ts.visitNode(node,visit);
      }]}});
    return {code:output.outputText,map:output.sourceMapText?JSON.parse(output.sourceMapText):null};
  }}],cacheDir:path.join(here,'disposable/vite-cache'),resolve:{alias:[
    {find:/^.*gate-2v\/disposable\/numerical-evidence\.json$/,replacement:path.join(here,'disposable/beam.json')},
    {find:/^.*gate-2w\/demand-disposable\/evidence\.json$/,replacement:path.join(here,'disposable/demand.json')},
    {find:'@',replacement:frontend}]},
  test:{environment:'jsdom',setupFiles:[path.join(frontend,'vitest.setup.ts')],
    include:['components/model-editor/BeamFlexurePanel.test.tsx','components/model-editor/ISFlexureEvidence.test.tsx',
      'lib/firebase-auth.test.ts','lib/firebase-session.test.tsx','lib/firebase-staging-config.test.ts',
      'lib/api-auth-redirect.test.ts','lib/api-file-security.test.ts','lib/api-transport.test.ts',
      'hooks/useProjectData.session.test.tsx','app/login/LoginPageInner.test.tsx'],
    pool:'threads',maxWorkers:1,minWorkers:1,cache:false}};
