// Separately specified relationship assertions, not a solver or application test.
// Does not import the factories or any application module.
import assert from 'node:assert/strict';
const close=(a,b,epsilon=1e-8)=>assert.ok(Number.isFinite(a)&&Math.abs(a-b)<=epsilon,`${a} != ${b}`);
function finiteTree(value){if(typeof value==='number')assert.ok(Number.isFinite(value));else if(value&&typeof value==='object')for(const v of Object.values(value))finiteTree(v);}
function unique(values){assert.equal(new Set(values).size,values.length);}
function vectors(nodes){for(const n of nodes){assert.equal(n.position.length,3);assert.equal(n.displacement.length,3);assert.equal(n.reaction.length,6);}}
function caseGraph(c){
  unique(c.nodes.map(n=>n.id));unique(c.members.map(m=>m.id));vectors(c.nodes);
  const nodes=new Map(c.nodes.map(n=>[n.id,n]));
  for(const m of c.members){assert.equal(m.nodes.length,2);for(const id of m.nodes)assert.ok(nodes.has(id));assert.equal(m.samples.length,17);assert.ok(m.length_m>0);assert.equal(m.axes.length,3);for(const axis of m.axes)close(Math.hypot(...axis),1);for(const s of m.samples){assert.equal(s.position.length,3);assert.equal(s.displacement.length,3);}assert.deepEqual(m.samples[0].position,nodes.get(m.nodes[0]).position);assert.deepEqual(m.samples.at(-1).position,nodes.get(m.nodes[1]).position);}
  for(const m of c.members){const [a,b]=m.nodes.map(id=>nodes.get(id));close(Math.hypot(...b.position.map((v,i)=>v-a.position[i])),m.length_m);for(let i=0;i<3;i++)for(let j=i+1;j<3;j++)close(m.axes[i].reduce((sum,v,k)=>sum+v*m.axes[j][k],0),0);}
  for(const slab of c.slabs)for(const id of slab.beams)assert.ok(c.members.some(m=>m.id===id&&m.kind==='beam'));
}
function reachableBases(c, startNodes){
  const fixed=new Set(c.nodes.filter(n=>n.fixed).map(n=>n.id)),seen=new Set(startNodes),queue=[...startNodes],reached=new Set();
  for(const id of queue){if(fixed.has(id)){reached.add(id);continue;}for(const m of c.members.filter(m=>m.nodes.includes(id)))for(const next of m.nodes)if(!seen.has(next)){seen.add(next);queue.push(next);}}
  return reached;
}
export function assertFixtures(f){
  assert.equal(Object.keys(f).length,9);finiteTree(f);
  const one=f['docs/structural-visual/project-793.json'],two=f['docs/structural-visual/project-794.json'];
  assert.equal(one.rows[0].model_revision_id,103);assert.equal(two.rows[0].model_revision_id,105);
  const frame=one.rows[0].result;assert.deepEqual([frame.case_name,...frame.load_case_results.map(c=>c.case_name)],['Linear sum','Horizontal','Gravity','Self weight']);
  assert.equal(frame.elements.length,3);assert.equal(frame.physical_to_analytical_graph.connection_offsets.length,2);for(const e of frame.elements)assert.ok(e.samples.length>=4);
  assert.equal(two.rows[0].result.frames.length,2);const frames=two.rows[0].result.frames.map(x=>x.result);unique(frames.flatMap(x=>x.physical_to_analytical_graph.component_ids));assert.equal(new Set(frames.map(x=>x.physical_to_analytical_graph.origin_enu_m[1])).size,2);
  close(two.rows[0].result.transfer.strips.reduce((v,s)=>v+s.transferred_kn,0),two.rows[0].result.transfer.applied_kn);
  const guided=f['docs/analysis-workflow/frame-input-fixture.json'];assert.deepEqual(guided,one.rows[0]);assert.equal(guided.result.inputs.units,'SI');
  const foundation=f['docs/foundation-system/api-results.json'],data=foundation.reviewed_result.result.computed,q=foundation.reviewed_result.result.inputs.inputs;
  assert.deepEqual(data.geometry.footing_size_m,[1.2,1.2,.45]);assert.equal(q.cover_mm,75);close(data.actions.service_column_kn+data.actions.service_footing_weight_kn,data.actions.service_gross_soil_kn);
  assert.equal(data.rc.layers.reduce((n,l)=>n+l.bar_count,0),16);for(const [i,l] of data.rc.layers.entries()){assert.equal(l.bar_diameter_mm,20);close(-l.effective_depth_mm/1000,i?-.345:-.365);close(1.2-2*q.cover_mm/1000,1.05);close(l.spacing_mm,1030/(l.bar_count-1));assert.equal(l.one_way.status,'DISABLED');assert.equal(l.development.required_mm,971);assert.equal(l.development.available_mm,375);}
  assert.equal(foundation.alternatives.scenarios[5].layers.reduce((n,l)=>n+l.bar_count,0),20);close(data.contact.delta_down_m*1000,5.563);
  // Alternative rendering uses the declared width, not the base footing's span.
  for(const alternative of foundation.alternatives.scenarios){
    close(alternative.quantities.concrete_gross_m3,alternative.width_m**2*alternative.thickness_m);
    for(const l of alternative.layers){close(l.spacing_mm*(l.bar_count-1),alternative.width_m*1000-2*q.cover_mm-l.bar_diameter_mm);close(l.clear_spacing_mm,l.spacing_mm-l.bar_diameter_mm);assert.ok(l.clear_spacing_mm>0);}
  }
  const spatial=f['docs/spatial-frame/demo.json'],record=spatial[1].analysis,floor=f['docs/floor-system/floor-evidence.json'];assert.equal(record.id,floor.analysis_id);assert.equal(record.result.model_document_sha256,floor.model_document_sha256);assert.equal(record.result.cases.length,3);
  for(const [i,c] of record.result.cases.entries()){
    caseGraph(c);assert.equal(c.nodes.length,18);assert.equal(c.members.filter(m=>m.floor===2).length,13);assert.equal(c.slabs.length,4);assert.equal(c.slabs.filter(s=>s.floor===2).length,2);assert.equal(floor.cases[i].run_id,c.run_id);assert.equal(floor.cases[i].case_name,c.case.name);assert.equal(floor.cases[i].status,'VERIFIED');
    const slab=c.slabs[2],supportNodes=slab.beams.flatMap(id=>c.members.find(m=>m.id===id).nodes);assert.equal(reachableBases(c,supportNodes).size,6);
    for(const s of floor.cases[i].slabs){assert.ok(c.slabs.some(x=>x.id===s.id));close(s.strips.reduce((sum,x)=>sum+x.downward_force_n,0),s.applied_downward_n);close(s.pressure_pa*s.area_m2,s.applied_downward_n);}
  }
  assert.equal(record.result.cases[1].case.slab_factor,0);assert.ok(record.result.cases[2].case.nodal[13]);
  const coupled=f['docs/coupled-floor/validated-result.json'];caseGraph(coupled);assert.equal(coupled.shells.length,256);assert.equal(coupled.nodes.filter(n=>n.fixed).length,4);unique(coupled.shells.map(s=>s.id));for(const shell of coupled.shells){assert.equal(shell.nodes.length,4);for(const id of shell.nodes)assert.ok(coupled.nodes.some(n=>n.id===id));}close(coupled.nodes.reduce((sum,n)=>sum+n.applied[2],0),-80000,1e-6);assert.equal(coupled.validation.status,'SYNTHETIC_NOT_SOLVED');
  const beam=f['docs/release-phase-c/gate-2v/disposable/numerical-evidence.json'],demand=f['docs/release-phase-c/gate-2w/demand-disposable/evidence.json'];assert.equal(beam.binding.project_id,90001);assert.equal(beam.binding.model_revision_id,70001);assert.equal(beam.binding.component.component_id,'synthetic-beam');assert.equal(beam.minimum_steel_mm2,276.506);assert.equal(beam.maximum_steel_mm2,6000);assert.equal(demand.independent.signed_min_knm,-40);assert.equal(demand.independent.signed_max_knm,80);assert.equal(demand.independent.verified_saved_design_demand,false);assert.equal(demand.manual.moment_knm,100);
  return {status:'SYNTHETIC_RELATIONSHIPS_ONLY',scope:'Finite values, IDs, geometry/topology and declared display arithmetic; no mechanics or application regression proof',engineeringVerified:false};
}
