import {describe,expect,it} from "vitest";
import {compareDocuments,sameSavedDocument} from "./revision-comparison";
import type {EditableModelDocument} from "./types";
const doc={components:[{id:"a",name:"Pier",transform:{position:[1,2,3],rotation_deg:[0,0,0],scale:[1,1,1]},geometry:{kind:"box",size:[1,1,1]} }]} as EditableModelDocument;
describe("immutable revision comparison",()=>{
  it("reports exact changes without altering either revision",()=>{const after=structuredClone(doc);after.components[0].transform.position=[3,2,4];after.components[0].transform.rotation_deg[2]=15;after.components[0].geometry={kind:"box",size:[2,1,1]};const before=JSON.stringify(doc),current=JSON.stringify(after);expect(compareDocuments(doc,after)[0]).toMatchObject({status:"MODIFIED",position:[2,0,1],heading:15,scale:[0,0,0],geometryChanged:true});expect(JSON.stringify(doc)).toBe(before);expect(JSON.stringify(after)).toBe(current);});
  it("distinguishes added, removed and unchanged objects",()=>{expect(compareDocuments(doc,doc)[0].status).toBe("UNCHANGED");expect(compareDocuments(doc,{...doc,components:[]})[0].status).toBe("REMOVED");expect(compareDocuments({...doc,components:[]},doc)[0].status).toBe("ADDED");});
  it("exposes pitch/roll and non-geometric changes without claiming engineering adequacy",()=>{
    const after=structuredClone(doc);after.components[0].transform.rotation_deg=[10,20,0];after.components[0].name="Renamed";
    expect(compareDocuments(doc,after)[0]).toMatchObject({rotation:[10,20,0],heading:0,changes:["Name","Transform"]});
  });
  it('accepts nested property reordering but preserves array order',()=>{
    const same=structuredClone(doc);same.components[0].transform={scale:[1,1,1],rotation_deg:[0,0,0],position:[1,2,3]};expect(sameSavedDocument(doc,same)).toBe(true);same.components[0].transform.position=[3,2,1];expect(sameSavedDocument(doc,same)).toBe(false);
  });
  it.each([null,{},undefined,NaN,Infinity,'model'])('rejects malformed response %s',value=>{expect(sameSavedDocument(doc,value)).toBe(false);});
  it('does not collapse non-finite values into JSON null',()=>{
    const expected={...doc,metadata:{value:null}} as unknown as EditableModelDocument;expect(sameSavedDocument(expected,{...doc,metadata:{value:NaN}})).toBe(false);expect(sameSavedDocument(expected,{...doc,metadata:{value:Infinity}})).toBe(false);
  });
  it('rejects extra provenance, missing fields and cycles without modifying either document',()=>{
    const before=JSON.stringify(doc),cyclic:Record<string,unknown>={};cyclic.self=cyclic;expect(sameSavedDocument(doc,{...doc,extra:'not submitted'})).toBe(false);expect(sameSavedDocument(doc,{})).toBe(false);expect(sameSavedDocument(cyclic as unknown as EditableModelDocument,cyclic)).toBe(false);expect(JSON.stringify(doc)).toBe(before);
  });
  it('does not label reordered saved object keys as component, geometry or transform changes',()=>{
    const after=structuredClone(doc);
    after.components[0]={geometry:{size:[1,1,1],kind:'box'},transform:{scale:[1,1,1],rotation_deg:[0,0,0],position:[1,2,3]},name:'Pier',id:'a'} as typeof after.components[number];
    const before=JSON.stringify(doc),received=JSON.stringify(after);
    expect(sameSavedDocument(doc,after)).toBe(true);
    expect(compareDocuments(doc,after)[0]).toMatchObject({status:'UNCHANGED',changes:[],geometryChanged:false});
    expect(JSON.stringify(doc)).toBe(before);expect(JSON.stringify(after)).toBe(received);
  });
  it('ignores nested provenance key order but detects actual provenance changes',()=>{
    const before=structuredClone(doc),after=structuredClone(doc);
    before.components[0].metadata={source:'synthetic',evidence:{revision:7,units:'m'}};
    after.components[0].metadata={evidence:{units:'m',revision:7},source:'synthetic'};
    expect(compareDocuments(before,after)[0]).toMatchObject({status:'UNCHANGED',changes:[],geometryChanged:false});
    after.components[0].metadata={evidence:{units:'m',revision:8},source:'synthetic'};
    expect(compareDocuments(before,after)[0]).toMatchObject({status:'MODIFIED',changes:['Provenance'],geometryChanged:false});
  });
  it('keeps ordered geometry arrays and numeric values significant after key normalization',()=>{
    const before=structuredClone(doc),after=structuredClone(doc);
    before.components[0].geometry={kind:'box',size:[1,2,3]};
    after.components[0].geometry={size:[3,2,1],kind:'box'};
    expect(compareDocuments(before,after)[0]).toMatchObject({status:'MODIFIED',changes:['Geometry'],geometryChanged:true});
    after.components[0].geometry={kind:'box',size:[1,2,3.000001]};
    expect(compareDocuments(before,after)[0]).toMatchObject({status:'MODIFIED',changes:['Geometry'],geometryChanged:true});
  });
  it('preserves optional absent-field comparison behavior',()=>{
    expect(compareDocuments(doc,structuredClone(doc))[0].changes).toEqual([]);
    const after=structuredClone(doc);after.components[0].parent_id=null;
    expect(compareDocuments(doc,after)[0]).toMatchObject({status:'MODIFIED',changes:['Parent']});
  });
});
