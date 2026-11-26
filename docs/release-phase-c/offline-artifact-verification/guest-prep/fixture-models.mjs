// Pure deterministic factories: NO file/API/database access. Values are manufactured.
import {canonical, digest, DISCLAIMER} from './guest-guard.mjs';
const copy = value => structuredClone(value);
const hash = label => digest('STRUVO-SYNTHETIC-V1:'+label);
const warning = [DISCLAIMER, 'Mock VERIFIED labels select legacy display branches only.'];
const source = 'Explicit manufactured offline display fixture; no original records or mechanical solution.';
export const IDS = Object.freeze({frameProject:793,frameRevision:103,slabProject:794,slabRevision:105,spatialProject:990021,spatialRevision:990031,spatialResult:990041,beamProject:90001,beamRevision:70001});
function component(id, category, position, size=[.3,.3,3]) {
  return {id,parent_id:null,name:id,category,visible:true,locked:false,geometry:{kind:'box',size},transform:{position,rotation_deg:[0,0,0],scale:[1,1,1]},material:{name:'SYNTHETIC',color:'#60a5fa',roughness:.7,metalness:0},quantity:{included:false},metadata:{source:'offline_synthetic_display'}};
}
function frame(prefix, north=0) {
  const ids=['left','beam','right'].map(n=>prefix+'-'+n), xy=[[0,0],[0,3],[4,3],[4,0],[0,3.1],[4,3.1]];
  const pairs=[[1,2],[5,6],[4,3]], members=pairs.map((nodes,i)=>({component_id:ids[i],name:ids[i],node_ids:nodes,length_m:i===1?4:3,axis:i===1?'East':'Up',size_m:i===1?[4,.3,.3]:[.3,.3,3],solid_rectangle_area_m2:.09,solid_rectangle_inertia_m4:.000675}));
  const joints=[{column_id:ids[0],beam_id:ids[1],column_endpoint:'top',beam_endpoint:'left'},{column_id:ids[2],beam_id:ids[1],column_endpoint:'top',beam_endpoint:'right'}];
  const offsets=joints.map((j,i)=>({...j,retained_node_id:i?3:2,offset_m:[0,.1],offset_length_m:.1,column_top_m:xy[i?2:1],beam_end_m:[i?4:0,3.1]}));
  const graph={origin_enu_m:[0,north,0],length_m:4,height_m:3,coordinate_mapping:'local East/Up to ENU metres',component_ids:ids,node_positions_m:xy,candidate_joints:joints,members,connection_offsets:offsets,beam_offsets_m:[[0,.1],[0,.1]]};
  const inputs={component_ids:ids,sections:ids.map(id=>({component_id:id,shape:'solid_rectangle',elastic_modulus_pa:30000000000,area_m2:.09,inertia_m4:.000675,material_name:'MANUFACTURED',material_source:source,section_source:source})),connections:joints.map(j=>({...j,behavior:'rigid_offset',offset_m:[0,.1],idealization_approved:true,source})),supports:'both_column_bases_fixed',support_source:source,load_n:1000,load_pattern:'equal_horizontal_column_head_loads',load_source:source,purpose:'VERIFICATION_ONLY',elements_per_member:2,units:'SI'};
  const elements=members.map((m,i)=>({component_id:m.component_id,local_end_forces_si:[0,0,0,0,0,0],samples:Array.from({length:17},(_,k)=>{const t=k/16,a=xy[m.node_ids[0]-1],b=xy[m.node_ids[1]-1];return {position_m:a.map((v,j)=>v+t*(b[j]-v)),displacement_m:[.0002*Math.sin(Math.PI*t),-.0001*t],moment_nm:(i+1)*1000*(2*t-1),shear_n:100*(i+1),axial_n:-200*(i+1)};})}));
  const base={case_name:'Linear sum',case_kind:'MANUFACTURED',solver_version:'SYNTHETIC-NOT-A-SOLVER',run_id:'synthetic-'+prefix,inputs,physical_to_analytical_graph:graph,elements,nodes:xy.map((_,i)=>({id:i+1,displacement_m:[.0001*i,-.00005*i]})),reactions:[{node:1,fx_n:-500,fy_n:1000,moment_nm:200},{node:4,fx_n:-500,fy_n:1000,moment_nm:-200}],applied_loads:{name:'Manufactured',source,nodal_loads_si:{2:[500,-1000,0],3:[500,-1000,0]},uniform_global_by_component_n_per_m:{[ids[1]]:[0,-100]}},rigid_offset_transfers:offsets.map((o,i)=>({element_id:i+1,component_id:ids[1],node:o.retained_node_id,offset_m:o.offset_m,physical_end_global_force_si:[0,0,0],offset_moment_nm:0,retained_node_global_force_si:[0,0,0],physical_end_displacement_si:[.0002,-.0001]})),model_document_sha256:hash(prefix),limitations:warning};
  base.load_case_results=['Horizontal','Gravity','Self weight'].map(name=>({...copy(base),case_name:name}));
  return base;
}
function frameFixtures() {
  const a=frame('synthetic-frame'), b=frame('synthetic-frame-b',4);
  const components=[...a.physical_to_analytical_graph.members,...b.physical_to_analytical_graph.members].map((m,i)=>component(m.component_id,i%3===1?'beam':'column',[i%3*2,i<3?0:4,i%3===1?3.1:1.5],m.size_m));
  const row={id:990001,model_revision_id:103,status:'VERIFIED',result:a};
  const transfer={slab_id:'synthetic-slab',applied_kn:16,transferred_kn:16,conservation_error_kn:0,strips:[a,b].map((f,i)=>({beam_id:f.physical_to_analytical_graph.component_ids[1],beam_name:'Synthetic support '+i,line_load_kn_m:2,transferred_kn:8,polygon_enu_m:[[0,i*2,3.1],[4,i*2,3.1],[4,i*2+2,3.1],[0,i*2+2,3.1]]}))};
  return {one:{components:components.slice(0,3),rows:[row]},two:{components:[...components,component(transfer.slab_id,'slab',[2,2,3.1],[4,4,.15])],rows:[{id:990002,model_revision_id:105,status:'VERIFIED',result:{frames:[{beam_id:a.physical_to_analytical_graph.component_ids[1],result:a},{beam_id:b.physical_to_analytical_graph.component_ids[1],result:b}],transfer,limitations:warning}}]},guided:row};
}
function foundationFixture() {
  const layer=(direction,i,count=8,width=1.2)=>({direction,effective_depth_mm:i?.345*1000:.365*1000,steel_area_mm2:count*100*Math.PI,bar_diameter_mm:20,bar_count:count,spacing_mm:(width*1000-170)/(count-1),clear_spacing_mm:(width*1000-170)/(count-1)-20,one_way_section_from_center_mm:200,one_way_demand_kn:i?18.9:15.3,flexure:{status:'DISABLED',reason:DISCLAIMER},one_way:{status:'DISABLED',reason:DISCLAIMER},development:{status:'EXCEEDS_IMPLEMENTED_CHECK',required_mm:971,available_mm:375,reason:'Manufactured label branch'},nominal:{status:'DISPLAY_ONLY',nominal_moment_knm:10}});
  const computed={geometry:{footing_id:'synthetic-footing',column_id:'synthetic-column',center_east_north_m:[0,0],footing_size_m:[1.2,1.2,.45],column_size_m:[.3,.3,.3],column_face_up_m:0,bearing_up_m:-.45},actions:{service_column_kn:100,service_footing_weight_kn:16.2,service_gross_soil_kn:116.2,factored_column_kn:150,factored_net_pressure_kpa:100},contact:{pmin_pa:80000,pmax_pa:80000,delta_down_m:.005563},factored_bending:{faces:['E','W','N','S'].map(face=>({face,projection_m:.45,full_cut_moment_knm:12,diagram:[{distance_from_face_m:0,moment_knm_per_m:10},{distance_from_face_m:.45,moment_knm_per_m:0}]}))},rc:{layers:[layer('EW',0),layer('NS',1)],punching:{status:'DISABLED',reason:DISCLAIMER,effective_depth_mm:355,perimeter_mm:2620,demand_kn:40},quantities:{concrete_gross_m3:.648,steel_mass_kg:20}},limitations:warning};
  const inputs={classification:'SYNTHETIC_VERIFICATION',profile:'DISPLAY_ONLY',jurisdiction:'UNQUALIFIED',load_standard:'MANUALLY_DECLARED_NO_AUTOMATIC_COMBINATIONS',factored_column_kn:150,factored_action_source:source,concrete_cylinder_mpa:25,concrete_cube_mpa:30,steel_yield_mpa:415,steel_modulus_mpa:200000,concrete_unit_weight_kn_m3:25,steel_density_kg_m3:7850,cover_mm:75,aggregate_mm:20,east_west:{diameter_mm:20,count:8},north_south:{diameter_mm:20,count:8},stiffness_kn_m3:10000,undrained_strength_kpa:100,soil_global_factor:3,material_source:source,soil_source:source,detailing_source:source,reviewed_synthetic_patch:false};
  const reviewed_result={id:990003,model_revision_id:990033,type:'FOUNDATION_SYSTEM_RESULT',status:'VERIFIED',result:{proposal_sha256:hash('foundation'),inputs:{inputs,reaction_link:null},computed}};
  return {fixture:inputs,source_service_column_kn:100,records:[reviewed_result],reviewed_result,alternatives:{scenarios:Array.from({length:6},(_,i)=>({width_m:1.2+i*.1,thickness_m:.45,status:'WITHIN_IMPLEMENTED_CHECK',reason:DISCLAIMER,factored_moment_knm:12,settlement_mm:5.563,layers:[layer('EW',0,i===5?10:8,1.2+i*.1),layer('NS',1,i===5?10:8,1.2+i*.1)],quantities:{concrete_gross_m3:(1.2+i*.1)**2*.45,steel_mass_kg:20}}))}};
}
const lerp=(a,b,t)=>a.map((v,i)=>v+(b[i]-v)*t);
function member(id,a,b,nodes,floor,kind) {
  const A=nodes.find(n=>n.id===a),B=nodes.find(n=>n.id===b),delta=B.position.map((v,i)=>v-A.position[i]),L=Math.hypot(...delta),x=delta.map(v=>v/L),ref=Math.abs(x[2])>.9?[0,1,0]:[0,0,1],cross=(u,v)=>[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]],zz=cross(x,ref),zzL=Math.hypot(...zz),z=zz.map(v=>v/zzL),y=cross(z,x);
  return {id,nodes:[a,b],floor,kind,axes:[x,y,z],length_m:L,end_forces:Array(12).fill(0),uniform_global_n_m:kind==='beam'?[0,0,-100]:[0,0,0],samples:Array.from({length:17},(_,i)=>({position:lerp(A.position,B.position,i/16),displacement:lerp(A.displacement,B.displacement,i/16),N:-100,Vy:20,Vz:-30,My:100*(i/16-.5),Mz:200*(i/16-.5),T:10}))};
}
function spatialFixture() {
  const nodes=Array.from({length:18},(_,i)=>{const level=Math.floor(i/6),j=i%6;return {id:i+1,position:[(j%3)*2,Math.floor(j/3)*4,level*3],fixed:level===0,displacement:level?[.0001*level,.00005*(j+1),-.00008*level]:[0,0,0],reaction:level?[0,0,0,0,0,0]:[0,0,1000,0,0,0]};});
  const members=[],slabs=[];
  for(let floor=1;floor<=2;floor++){
    const lower=(floor-1)*6,upper=floor*6;
    for(let j=0;j<6;j++)members.push(member('column-'+floor+'-'+j,lower+j+1,upper+j+1,nodes,floor,'column'));
    const beamIds=[];
    for(let row=0;row<2;row++)for(let col=0;col<2;col++){const id='beam-'+floor+'-'+row+'-'+col;members.push(member(id,upper+row*3+col+1,upper+row*3+col+2,nodes,floor,'beam'));beamIds.push(id);}
    for(let col=0;col<3;col++)members.push(member('beam-cross-'+floor+'-'+col,upper+col+1,upper+col+4,nodes,floor,'beam'));
    for(let col=0;col<2;col++)slabs.push({id:'slab-'+floor+'-'+col,floor,beams:['beam-'+floor+'-0-'+col,'beam-'+floor+'-1-'+col],width_m:4,pressure_pa:2500});
  }
  const cases=['Linear sum','Horizontal','Gravity'].map((name,i)=>({status:'VERIFIED',run_id:'synthetic-spatial-'+i,case:{name,nodal:{13:[1000,0,i===1?0:-1000,0,0,0]},slab_factor:i===1?0:1},nodes:copy(nodes),members:copy(members),slabs:copy(slabs),comparisons:{manufactured_display_only:1},limitations:warning}));
  const input={units:'SI',nodes:copy(nodes),members:copy(members),slabs:copy(slabs)};
  const entry={fixture:{project_id:IDS.spatialProject,model_revision_id:IDS.spatialRevision,inputs:input},analysis:{id:IDS.spatialResult,status:'VERIFIED',model_revision_id:IDS.spatialRevision,result:{cases,model_document_sha256:hash('spatial-doc'),input_sha256:hash('spatial-input'),limitations:warning,benchmark_gate:{status:'SYNTHETIC_NOT_RUN'}}}};
  return [copy(entry),entry];
}
function floorEvidence(spatial) {
  const record=spatial[1].analysis;
  return {analysis_id:record.id,model_document_sha256:record.result.model_document_sha256,cases:record.result.cases.map(c=>({
    status:'VERIFIED',case_name:c.case.name,run_id:c.run_id,
    slabs:c.slabs.map(s=>{
      const applied=s.pressure_pa*c.case.slab_factor*8,x0=Number(s.id.split('-').at(-1))*2;
      return {id:s.id,floor:s.floor,status:'DISPLAY_ONLY',pressure_pa:s.pressure_pa*c.case.slab_factor,area_m2:8,applied_downward_n:applied,allocation_residual_n:0,
        strips:s.beams.map((id,i)=>({beam_id:id,area_m2:4,line_load_n_m:applied/4,downward_force_n:applied/2,polygon:[[x0,i*2,s.floor*3],[x0+2,i*2,s.floor*3],[x0+2,i*2+2,s.floor*3],[x0,i*2+2,s.floor*3]]}))};
    }),
    node_balances:c.nodes.map(n=>({node_id:n.id,fixed:n.fixed,member_end_action_sum_enu:Array(6).fill(0),applied_nodal_enu:c.case.nodal[n.id]??Array(6).fill(0),support_reaction_enu:n.reaction,residual_enu:[0,0,1,0,0,0]})),
    comparisons:{manufactured_not_equilibrium_verification:1},capabilities:{load_only:true,diaphragm:false,plate:false},limitations:warning
  }))};
}
function coupledFixture() {
  const nodes=[];for(let y=0;y<=16;y++)for(let x=0;x<=16;x++){const boundary=x===0||y===0||x===16||y===16;nodes.push({id:1+y*17+x,position:[x/4,y/4,3],fixed:false,displacement:[0,0,-.000938*(.2+.8*Math.sin(Math.PI*x/16)*Math.sin(Math.PI*y/16))],reaction:Array(6).fill(0),applied:[0,0,-80000/289,0,0,0]});}
  const shells=[];for(let y=0;y<16;y++)for(let x=0;x<16;x++){const a=1+y*17+x;shells.push({id:1000+y*16+x,nodes:[a,a+1,a+18,a+17]});}
  const corners=[1,17,289,273],members=[];
  for(let i=0;i<4;i++){
    const top=nodes.find(n=>n.id===corners[i]),id=290+i;
    nodes.push({id,position:[top.position[0],top.position[1],0],fixed:true,displacement:[0,0,0],reaction:[0,0,20000,0,0,0],applied:Array(6).fill(0)});
    members.push(member('column-'+i,id,top.id,nodes,1,'column'));
  }
  for(let i=0;i<16;i++){
    for(const [edge,a,b] of [['south',1+i,2+i],['north',273+i,274+i],['west',1+17*i,18+17*i],['east',17+17*i,34+17*i]])members.push(member('edge-'+edge+'-'+i,a,b,nodes,1,'beam'));
  }
  // Grid shares nodes with subdivided edge beams; manufactured actions are not equilibrium evidence.
  for(const m of members)m.uniform_global_n_m=[0,0,0];
  return {status:'VERIFIED',run_id:'synthetic-coupled',case:{name:'Synthetic shell gravity',nodal:{},slab_factor:0},nodes,members,slabs:[],comparisons:{manufactured_display_only:1},limitations:warning,shells,center_uz_m:-.000938,mesh:16,validation:{status:'SYNTHETIC_NOT_SOLVED',checks:{display_shells:256}},formulation:{thickness_m:.16,pressure_pa:5000,offset_m:0,diaphragm:false},evidence_sha256:hash('coupled'),interface_actions:{}};
}
function beamFixtures() {
  const reference={result_id:80001,result_sha256:'a'.repeat(64),status:'REFERENCE_ONLY',action_basis:'UNQUALIFIED_FACTORED_STATUS_NOT_IDENTIFIED',freshness:'CURRENT_SYNTHETIC',case_name:'D',load_identity:{kind:'INDEPENDENT_CASE',name:'D'},signed_min_knm:-40,signed_max_knm:80,sample_count:17,design_moment_knm:null,verified_saved_design_demand:false};
  const provenance={status:'MANUAL_DECLARED_UNVERIFIED',factored_status:'UNQUALIFIED_FACTORED_STATUS_NOT_IDENTIFIED',verified_saved_design_demand:false};
  return {beam:{method:'IS456_2000_RECTANGULAR_BEAM_FLEXURE_LIMITED_V1',status:'SYNTHETIC_DISPLAY_ONLY',minimum_steel_mm2:276.506,maximum_steel_mm2:6000,provided_steel_mm2:1000,required_steel_mm2:900,provided_moment_knm:110,limiting_moment_knm:150,trial_neutral_axis_mm:100,neutral_axis_limit_mm:216,minimum_check:'SYNTHETIC_NOT_VERIFIED',maximum_check:'SYNTHETIC_NOT_VERIFIED',inverse_moment_residual_knm:1,demand_provenance:provenance,binding:{project_id:IDS.beamProject,model_revision_id:IDS.beamRevision,model_document_sha256:hash('beam-doc'),component:{component_id:'synthetic-beam'},method_manifest:{sha256:hash('beam-method')}}},demand:{independent:reference,manual:{moment_knm:100,demand_provenance:provenance}}};
}
export function makeFixtures() {
  const frames=frameFixtures(),spatial=spatialFixture(),beam=beamFixtures();
  return {
    'docs/analysis-workflow/frame-input-fixture.json':frames.guided,
    'docs/structural-visual/project-793.json':frames.one,
    'docs/structural-visual/project-794.json':frames.two,
    'docs/foundation-system/api-results.json':foundationFixture(),
    'docs/spatial-frame/demo.json':spatial,
    'docs/floor-system/floor-evidence.json':floorEvidence(spatial),
    'docs/coupled-floor/validated-result.json':coupledFixture(),
    'docs/release-phase-c/gate-2v/disposable/numerical-evidence.json':beam.beam,
    'docs/release-phase-c/gate-2w/demand-disposable/evidence.json':beam.demand
  };
}
export function fixtureHash(value) { return digest(canonical(value)+'\n'); }
