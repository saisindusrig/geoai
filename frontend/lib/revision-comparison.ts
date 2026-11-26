import type { EditableModelDocument } from "./types";

/** Full finite JSON equality for Save acknowledgments; object key order is irrelevant.
 * Array order and all model/provenance fields remain significant. No calculations.
 */
export function sameSavedDocument(expected: EditableModelDocument, received: unknown): boolean {
  const equal=(a:unknown,b:unknown):boolean=>{
    if(a===null||b===null)return a===null&&b===null;
    if(typeof a!==typeof b)return false;
    if(typeof a==='number')return Number.isFinite(a)&&Number.isFinite(b)&&a===b;
    if(typeof a==='string'||typeof a==='boolean')return a===b;
    if(typeof a!=='object'||typeof b!=='object')return false;
    if(Array.isArray(a)||Array.isArray(b))return Array.isArray(a)&&Array.isArray(b)&&a.length===b.length&&a.every((v,i)=>equal(v,b[i]));
    const x=a as Record<string,unknown>,y=b as Record<string,unknown>,keys=Object.keys(x);
    return keys.length===Object.keys(y).length&&keys.every(k=>Object.hasOwn(y,k)&&equal(x[k],y[k]));
  };
  try{return equal(expected,received);}catch{return false;}
}
/** Display comparison follows JSON value semantics, not object insertion order.
 * Preserve array order and the existing optional-field serialization behavior.
 * This is not the Save verifier or the report's cryptographic digest format.
 */
function comparisonJson(value:unknown){
  return JSON.stringify(value,(_key,nested:unknown)=>{
    if(nested&&typeof nested==='object'&&!Array.isArray(nested)){
      const object=nested as Record<string,unknown>;
      return Object.fromEntries(Object.keys(object).sort().map(key=>[key,object[key]]));
    }
    return nested;
  });
}
export function compareDocuments(previous:EditableModelDocument,current:EditableModelDocument){
  const before=new Map(previous.components.map(item=>[item.id,item])),after=new Map(current.components.map(item=>[item.id,item]));
  return [...new Set([...before.keys(),...after.keys()])].map(id=>{
    const a=before.get(id),b=after.get(id);
    const status=!a?"ADDED":!b?"REMOVED":comparisonJson(a)===comparisonJson(b)?"UNCHANGED":"MODIFIED";
    return {id,name:b?.name ?? a!.name,status,
      position:a&&b?b.transform.position.map((value,index)=>value-a.transform.position[index]):null,
      heading:a&&b?b.transform.rotation_deg[2]-a.transform.rotation_deg[2]:null,
      scale:a&&b?b.transform.scale.map((value,index)=>value-a.transform.scale[index]):null,
      rotation:a&&b?b.transform.rotation_deg.map((value,index)=>value-a.transform.rotation_deg[index]):null,
      changes:a&&b?([['name','Name'],['visible','Visibility'],['locked','Lock state'],['parent_id','Parent'],['geometry','Geometry'],['transform','Transform'],['material','Appearance'],['quantity','Quantity inclusion'],['metadata','Provenance']] as const).filter(([key])=>comparisonJson(a[key])!==comparisonJson(b[key])).map(([,label])=>label):[],
      geometryChanged:!!a&&!!b&&comparisonJson(a.geometry)!==comparisonJson(b.geometry)};
  });
}
