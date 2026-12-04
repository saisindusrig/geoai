"use client";

import { BridgeStructure, RoadStructure, PipelineStructure, DamStructure } from "./StructuralDetails";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Component, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { observeSceneContext } from "./sceneContext";
import { sceneOverlayVisibility } from "./sceneVisibility";
import * as THREE from "three";
import { SCENE, TERRAIN_PALETTES, STRUCTURE_FINISHES, type TerrainPalette, type StructureFinish } from "./scene-theme";
import { terrainHeight as height, alignmentZ as route, bridgeGrade as deck, roadGrade, roadZ, smooth01 } from "./engineeringSite";

export type TerrainState = {
  stage: number;
  progress: number;
  system: number;
  topDown: boolean;
  terrain: boolean;
  contours?: boolean;
  structure: boolean;
  alignment: boolean;
  hydrology: boolean;
  paused: boolean;
  reduced: boolean;
  storytelling: boolean;
  structuralView: boolean;
  palette?: TerrainPalette;
  finish?: StructureFinish;
};

function BridgeDetails() {
  return <group>
    {[-8,-4,0,4,8].map(x => <group key={x} position={[x,deck(x),route(x)]} rotation={[0,-Math.atan(.005*x),Math.atan(.02)]}>
      <mesh position={[0,-.105,0]} castShadow receiveShadow><boxGeometry args={[3.985,.15,1.05]}/><meshStandardMaterial color={SCENE.concrete} roughness={.82}/></mesh>
      {[-.36,0,.36].map(z=><mesh key={z} position={[0,-.23,z]} castShadow receiveShadow><boxGeometry args={[3.98,.22,.085]}/><meshStandardMaterial color={SCENE.steel} metalness={.7} roughness={.38}/></mesh>)}
      {[-.51,.51].map(z=><mesh key={z} position={[0,.075,z]} castShadow receiveShadow><boxGeometry args={[3.99,.15,.055]}/><meshStandardMaterial color={SCENE.concreteEdge} roughness={.72}/></mesh>)}
    </group>)}
    {Array.from({length:67},(_,i)=>-16.5+i*.5).map(x=><group key={x} position={[x,deck(x)+.012,route(x)]} rotation={[0,-Math.atan(.005*x),Math.atan(.02)]}>
      <mesh><boxGeometry args={[.25,.008,.014]}/><meshBasicMaterial color={SCENE.tealBright}/></mesh>
      {[-.45,.45].map(z=><mesh key={z} position={[0,0,z]}><boxGeometry args={[.5,.008,.012]}/><meshBasicMaterial color={SCENE.concreteEdge}/></mesh>)}
      {Math.abs(x)>10&&[-.52,.52].map(z=><mesh key={z} position={[0,.07,z]} castShadow><boxGeometry args={[.035,.16,.035]}/><meshStandardMaterial color={SCENE.concrete}/></mesh>)}
    </group>)}
    {[-10,10].map(x=><group key={x} position={[x,0,route(x)]}>
      <mesh position={[0,(height(x,route(x))+deck(x)-.15)/2,0]} castShadow receiveShadow><boxGeometry args={[.4,Math.max(.3,deck(x)-height(x,route(x))-.15),1.3]}/><meshStandardMaterial color={SCENE.footing} roughness={.85}/></mesh>
      {[-.58,.58].map(z=><mesh key={z} position={[x<0?-.45:.45,deck(x)-.3,z]} rotation={[0,x<0?-.18:.18,0]} castShadow receiveShadow><boxGeometry args={[1.1,.65,.12]}/><meshStandardMaterial color={SCENE.footing} roughness={.85}/></mesh>)}
      <mesh position={[0,deck(x)+.017,0]}><boxGeometry args={[.025,.014,1]}/><meshBasicMaterial color={SCENE.ink}/></mesh>
    </group>)}
  </group>;
}
function ribbon(points: THREE.Vector3[], width: number) {
  const vertices: number[] = [], indices: number[] = [];
  points.forEach((p, i) => {
    const tangent = points[Math.min(i + 1, points.length - 1)].clone().sub(points[Math.max(0, i - 1)]).normalize();
    const normal = new THREE.Vector3(-tangent.z, 0, tangent.x).multiplyScalar(width / 2);
    vertices.push(p.x + normal.x, p.y, p.z + normal.z, p.x - normal.x, p.y, p.z - normal.z);
    if (i < points.length - 1) { const a = i * 2; indices.push(a, a + 2, a + 1, a + 1, a + 2, a + 3); }
  });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(vertices, 3));
  geometry.setIndex(indices); geometry.computeVertexNormals();
  return geometry;
}

function Landscape({ state, pointer }: { state: TerrainState; pointer: React.RefObject<{ x: number; y: number }> }) {
  const { invalidate } = useThree();
  const ground = useRef<THREE.Mesh>(null);
  const finishMaterials = useRef<{ material: THREE.MeshStandardMaterial; part: "concrete" | "footing" | "steel" | "asphalt" }[]>([]);
  const bridge = useRef<THREE.Group>(null);
  const bridgeDeck = useRef<THREE.Group>(null);
  const bridgePiers = useRef<THREE.Group>(null);
  const bridgeDetail = useRef<THREE.Group>(null);
  const riverMesh = useRef<THREE.Mesh>(null);
  const road = useRef<THREE.Group>(null);
  const pipe = useRef<THREE.Group>(null);
  const dam = useRef<THREE.Group>(null);
  const alignment = useRef<THREE.Mesh>(null);
  const alternatives = useRef<THREE.Group>(null);
  const boundary = useRef<THREE.Group>(null);
  const nodes = useRef<THREE.Group>(null);
  const settleUntil = useRef(0);
  const assemblyProgress = useRef(1);
  const ambientTime = useRef(0);
  const introStart = useRef<number | null>(null);
  const finalStart = useRef<number | null>(null);
  const lookAt = useRef(new THREE.Vector3(-3, 0, 0));
  const targetCamera = useMemo(() => new THREE.Vector3(), []);
  const targetLook = useMemo(() => new THREE.Vector3(), []);
  const resources = useMemo(() => {
    const geo = new THREE.PlaneGeometry(44, 36, 220, 180);
    geo.rotateX(-Math.PI / 2);
    const pos = geo.attributes.position;
    const bridgeHeights = new Float32Array(pos.count), roadHeights = new Float32Array(pos.count);
    for (let i = 0; i < pos.count; i++) {
      const x=pos.getX(i), z=pos.getZ(i);
      const original=height(x,z);
      const blend=Math.abs(x)>10 && Math.abs(x)<17.5 ? (1-smooth01((Math.abs(z-route(x))-.56)/1.64))*(1-smooth01(Math.abs(x)-16.5)) : 0;
      const roadDistance=Math.abs(z-roadZ(x));
      const earthworkWidth=.72+Math.abs(roadGrade(x)-original)*1.6;
      const roadBlend=(1-smooth01((roadDistance-.64)/Math.max(.18,earthworkWidth-.64)))*(1-smooth01(Math.abs(x)-16.5));
      pos.setY(i,original);
      bridgeHeights[i]=THREE.MathUtils.lerp(original,deck(x)-.1,blend);
      roadHeights[i]=THREE.MathUtils.lerp(original,roadGrade(x)-.12,roadBlend);
    }
    geo.setAttribute("aBridgeY",new THREE.BufferAttribute(bridgeHeights,1));
    geo.setAttribute("aRoadY",new THREE.BufferAttribute(roadHeights,1));
    geo.computeVertexNormals();
    const points = (kind: string, offset = 0) => Array.from({ length: 180 }, (_, i) => {
      const x = -17 + i * 34 / 179, z = kind==="road"?roadZ(x):route(x, offset);
      return new THREE.Vector3(x, kind === "bridge" ? deck(x) : kind==="road"?roadGrade(x):height(x, z) + .16, z);
    });
    const river = ribbon(Array.from({ length: 180 }, (_, i) => { const z = -18 + i * 36 / 179; return new THREE.Vector3(Math.sin(z * .24) * 1.5, .18, z); }), .9);
    const bridgeRoad = ribbon(points("bridge"), .96);
    const groundRoad = ribbon(points("road").map(p=>p.clone().add(new THREE.Vector3(0,.04,0))), .78);
    const roadShoulder = ribbon(points("road").map(p=>p.clone().add(new THREE.Vector3(0,.02,0))),1.02);
    const roadLine = ribbon(points("road").map(p => p.add(new THREE.Vector3(0,.05,0))), .018);
    const roadEdges=[-.37,.37].map(z=>ribbon(points("road").map(p=>p.add(new THREE.Vector3(0,.05,z))),.014));
    const bridgeEdges=[-.44,.44].map(z=>ribbon(points("bridge").map(p=>p.add(new THREE.Vector3(0,.009,z))),.012));
    const line = ribbon(points("bridge"), .012);
    const railA = ribbon(points("bridge").map(p => p.clone().add(new THREE.Vector3(0, .16, .52))), .028);
    const railB = ribbon(points("bridge").map(p => p.clone().add(new THREE.Vector3(0, .16, -.52))), .028);
    const pipeGeo = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points("pipe")), 180, .085, 10, false);
    const alt = [ribbon(points("pipe", 2.5), .027), ribbon(points("pipe", -2.7), .027)];
    // Trapezoidal gravity-dam section: narrow crest, broad downstream toe.
    const damSection=new THREE.Shape();damSection.moveTo(-.2,0);damSection.lineTo(-.2,2.4);damSection.lineTo(.22,2.4);damSection.lineTo(1.8,0);damSection.closePath();
    const damBody=new THREE.ExtrudeGeometry(damSection,{depth:16,bevelEnabled:false,steps:1});
    damBody.rotateY(Math.PI/2);damBody.translate(-8,0,0);
    const shores=[-1,1].map(direction=>Array.from({length:140},(_,i)=>{const z=.21+i*16/139;let x=Math.sin(z*.24)*1.5;for(let step=0;step<220&&height(x,z)<1.95;step++)x+=direction*.04;return new THREE.Vector3(x,1.96,z);}));
    const waterVertices:number[]=[],waterIndices:number[]=[];
    shores[0].forEach((p,i)=>{waterVertices.push(p.x,1.95,p.z,shores[1][i].x,1.95,p.z);if(i<139){const k=i*2;waterIndices.push(k,k+2,k+1,k+1,k+2,k+3);}});
    const reservoir=new THREE.BufferGeometry();reservoir.setAttribute('position',new THREE.Float32BufferAttribute(waterVertices,3));reservoir.setIndex(waterIndices);reservoir.computeVertexNormals();
    const waterBoundary=shores.map(points=>ribbon(points,.018));
    const edgePoints: THREE.Vector3[] = [];
    const corners = [[-11, -8], [11, -8], [11, 8], [-11, 8], [-11, -8]];
    for (let c = 0; c < 4; c++) for (let n = 0; n < 40; n++) { const x = THREE.MathUtils.lerp(corners[c][0], corners[c+1][0], n/40); const z = THREE.MathUtils.lerp(corners[c][1], corners[c+1][1], n/40); edgePoints.push(new THREE.Vector3(x, height(x, z) + .045, z)); }
    edgePoints.push(edgePoints[0]);
    const edge = ribbon(edgePoints, .035);
    const mat = new THREE.ShaderMaterial({
      uniforms: { uTopo: { value: .45 }, uContours: { value: 1 }, uTopDown: { value: 0 }, uReveal: { value: 1 },uMap:{value:0},uRoad:{value:0},uBridge:{value:0},uData:{value:0},
        uPaper:{value:new THREE.Color(SCENE.paper)},uStone:{value:new THREE.Color(SCENE.limestone)},
        uChalk:{value:new THREE.Color(SCENE.chalk)},uContour:{value:new THREE.Color(SCENE.contour)} },
      vertexShader: `attribute float aBridgeY;attribute float aRoadY;uniform float uRoad;uniform float uBridge; varying vec3 vP; varying vec3 vN; varying float vDistance;void main(){vP=position;vP.y=mix(position.y,aBridgeY,uBridge);vP.y=mix(vP.y,aRoadY,uRoad);vN=normal;vec4 eye=modelViewMatrix*vec4(vP,1.);vDistance=length(eye.xyz);gl_Position=projectionMatrix*eye;}`,
      fragmentShader: `varying vec3 vP; varying vec3 vN; varying float vDistance;uniform float uTopo; uniform float uContours; uniform float uTopDown; uniform float uReveal; uniform float uMap;uniform float uData;
        uniform vec3 uPaper;uniform vec3 uStone;uniform vec3 uChalk;uniform vec3 uContour;
        float hash(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
        float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+vec2(1,1)),f.x),f.y);}
        void main(){
          vec3 N=normalize(vN);
          float n=noise(vP.xz*2.2)*.5+noise(vP.xz*8.5)*.28+noise(vP.xz*26.)*.14;
          float slope=1.-clamp(dot(N,vec3(0.,1.,0.)),0.,1.);
          float elev=smoothstep(.2,4.1,vP.y);
          vec3 base=mix(uStone,uChalk,elev);
          base=mix(base,uStone*.78,smoothstep(.15,.72,slope)*.55);
          base*=.90+n*.14;
          vec2 parcels=floor(vP.xz*1.1);float fields=hash(parcels);
          vec3 mapColor=mix(uStone,uChalk,fields)*(.92+n*.1);
          base=mix(base,mapColor,uMap*.4);
          float valleyAO=.86+.14*smoothstep(.05,1.65,vP.y);
          float keyLight=.68+max(0.,dot(N,normalize(vec3(-.55,1.,.5))))*.32;
          float planLight=mix(keyLight,.92+max(0.,N.y)*.08,uTopDown);
          base*=valleyAO*planLight;
          float minorC=abs(fract(vP.y*3.)-.5); float minorW=fwidth(vP.y*3.)*1.2;
          float minorLine=1.-smoothstep(.012,.012+minorW,minorC);
          float majorC=abs(fract(vP.y*1.)-.5); float majorW=fwidth(vP.y*1.)*1.35;
          float majorLine=1.-smoothstep(.015,.015+majorW,majorC);
          float contourBoost=1.+uTopDown*.45;
          base=mix(base,uContour,minorLine*(.14+uTopo*.2)*uContours*contourBoost);
          base=mix(base,uContour*.82,majorLine*(.28+uTopo*.24)*uContours*contourBoost);
          vec2 grid=abs(fract(vP.xz*.5-.5)-.5)/max(fwidth(vP.xz*.5),vec2(.001));
          float g=1.-min(min(grid.x,grid.y),1.);
          base=mix(base,uContour,g*(.06+uTopo*.1+uTopDown*.08));
          float edgeFog=smoothstep(14.5,22.2,length(vP.xz*vec2(.84,1.)));
          float distFog=smoothstep(26.,56.,vDistance)*.32*(1.-uTopDown);
          float fog=clamp(max(edgeFog,distFog),0.,1.);
          base=mix(base,uPaper,uData*.18);
          gl_FragColor=vec4(mix(uPaper,mix(base,uPaper,fog),uReveal),1.);
          #include <colorspace_fragment>
        }`, side: THREE.DoubleSide,
    });
    const waterMat = new THREE.ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uDeep: { value: new THREE.Color(SCENE.water) },
        uShallow: { value: new THREE.Color("#5bb5c9") },
        uHighlight: { value: new THREE.Color("#e0f2fe") },
        uFog: { value: new THREE.Color(SCENE.paper) },
        uOpacity: { value: .92 },
      },
      vertexShader: `varying vec3 vP; void main(){ vP=position; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }`,
      fragmentShader: `varying vec3 vP; uniform float uTime; uniform vec3 uDeep; uniform vec3 uShallow; uniform vec3 uHighlight; uniform vec3 uFog; uniform float uOpacity;
        void main(){
          float flow=sin(vP.z*.55-uTime*.85+sin(vP.x*.4)*.6)*.5+.5;
          float sheen=smoothstep(.76,.98,sin(vP.z*.9-uTime*1.1+vP.x*.35)*.5+.5);
          vec3 col=mix(uDeep,uShallow,.35+flow*.35);
          col=mix(col,uHighlight,sheen*.24);
          float edgeFog=smoothstep(14.5,22.,length(vP.xz*vec2(.84,1.)));
          col=mix(col,uFog,edgeFog);
          gl_FragColor=vec4(col,uOpacity*(1.-edgeFog*.75));
          #include <colorspace_fragment>
        }`,
      transparent: true,
      side: THREE.DoubleSide,
    });
    return { geo, river, bridgeRoad, groundRoad, roadShoulder, roadEdges, bridgeEdges, roadLine, line, railA, railB, pipeGeo, alt, edge, damBody, reservoir, waterBoundary, mat, waterMat };
  }, []);
  useEffect(() => { settleUntil.current = performance.now() + 4200; invalidate(); }, [state, invalidate]);
  useEffect(() => {
    const parts = Object.fromEntries((['concrete','footing','steel','asphalt'] as const).map(part => [new THREE.Color(SCENE[part]).getHex(), part]));
    const found: typeof finishMaterials.current = [];
    for (const group of [road.current,bridge.current,pipe.current,dam.current]) group?.traverse(object => {
      if (!(object instanceof THREE.Mesh)) return;
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      for (const material of materials) if (material instanceof THREE.MeshStandardMaterial) {
        const part = parts[material.color.getHex()] as typeof found[number]['part'] | undefined;
        if (part) found.push({material,part});
      }
    });
    finishMaterials.current = found;
  }, []);
  useEffect(() => () => { Object.values(resources).forEach(item => { if (Array.isArray(item)) item.forEach(g => g.dispose()); else item.dispose(); }); }, [resources]);

  useFrame(({ camera, clock }, delta) => {
    if (introStart.current === null) introStart.current = clock.elapsedTime;
    const elapsed = clock.elapsedTime - introStart.current;
    const intro = state.stage === 5 || state.reduced ? 1 : smooth01(Math.min(1, elapsed / 2));
    const frameDelta = Math.min(delta, .1);
    const ease = state.reduced ? 1 : 1 - Math.exp(-frameDelta * 2.8);
    if (!state.reduced && !state.paused) ambientTime.current += frameDelta;
    const s = state.stage;
    const poses: Record<number,number[]>={0:[12,11,17,47],1:[0,70,.1,27],2:[14,34,24,34],3:[9,18,17,42],4:[3,9,24,43],5:[12,17,20,47],6:[1,14,28,44],7:[17,19,24,43],12:[16,15,24,47]};
    // Elevated broadside views keep the full corridor visible above foreground
    // terrain. Only the dam uses the downstream (negative-Z) inspection angle.
    const inspectionPoses = [[2,13,21,38],[4,10.5,22,38],[3,12,21,38],[7,10,-19,38]];
    const explorerPose = state.structuralView ? inspectionPoses[state.system] : [5,15,24,40];
    const current=state.topDown?[0,32,2.5,42]:s===5?explorerPose:(poses[s]??poses[7]);
    const previous=state.storytelling?(poses[Math.max(0,s-1)]??current):current;
    const transition=state.storytelling?smooth01(state.progress/.42):1;
    const [x,y,z,fov]=current.map((v,i)=>THREE.MathUtils.lerp(previous[i],v,transition));
    const drift = state.reduced || state.paused ? 0 : Math.sin(ambientTime.current * .1) * .16;
    targetCamera.set(x + (state.reduced ? 0 : pointer.current.x * .45) + drift, y, z + (state.reduced ? 0 : pointer.current.y * .3));
    camera.position.lerp(targetCamera, ease);
    if(state.topDown) {
      targetLook.set(-2.5,.5,0);
    } else if(s===5) {
      targetLook.set(-3.2,.7,0);
    } else targetLook.set(s===7?-1:s===0||s===12?-5:-3,1,0);
    lookAt.current.lerp(targetLook, ease);
    camera.lookAt(lookAt.current);
    const perspective=camera as THREE.PerspectiveCamera;
    perspective.fov=THREE.MathUtils.lerp(perspective.fov,fov,ease);perspective.updateProjectionMatrix();
    if (riverMesh.current) {
      const wMat = riverMesh.current.material as THREE.ShaderMaterial;
      wMat.uniforms.uTime.value = ambientTime.current;
    }
    if (ground.current) {
      const material = ground.current.material as THREE.ShaderMaterial;
      material.uniforms.uTopo.value = THREE.MathUtils.lerp(material.uniforms.uTopo.value, s===1?0:s===2?transition:s===3?.65:s===6||s===7?.4:.25, ease);
      material.uniforms.uContours.value = THREE.MathUtils.lerp(material.uniforms.uContours.value, s===5 && state.contours===false ? 0 : 1, ease);
      material.uniforms.uTopDown.value = THREE.MathUtils.lerp(material.uniforms.uTopDown.value, state.topDown ? 1 : 0, ease);
      material.uniforms.uMap.value=THREE.MathUtils.lerp(material.uniforms.uMap.value,s===1?transition:0,ease);
      material.uniforms.uData.value=THREE.MathUtils.lerp(material.uniforms.uData.value,s===6?1:0,ease);
      material.uniforms.uRoad.value=THREE.MathUtils.lerp(material.uniforms.uRoad.value,s===5&&state.system===0?1:0,ease);
      material.uniforms.uBridge.value=THREE.MathUtils.lerp(material.uniforms.uBridge.value,(s>=4&&s!==5)||(s===5&&state.system===1)?1:0,ease);
      material.uniforms.uReveal.value = intro;
      const palette = TERRAIN_PALETTES[state.palette ?? "limestone"];
      const colorEase = state.reduced ? 1 : 1 - Math.exp(-frameDelta * 5.5);
      material.uniforms.uStone.value.lerp(new THREE.Color(palette.stone), colorEase);
      material.uniforms.uChalk.value.lerp(new THREE.Color(palette.chalk), colorEase);
      material.uniforms.uContour.value.lerp(new THREE.Color(palette.contour), colorEase);
      const finish = STRUCTURE_FINISHES[state.finish ?? "concrete"];
      for (const item of finishMaterials.current) item.material.color.lerp(new THREE.Color(finish[item.part]), colorEase);
      ground.current.visible = state.terrain;
      const relief=s===1?THREE.MathUtils.lerp(1,.14,transition):s===2?THREE.MathUtils.lerp(.14,1,transition):1;
      ground.current.scale.y = THREE.MathUtils.lerp(ground.current.scale.y, relief, ease);
    }
    const assemblyTarget = s === 0 ? 1 : s < 4 ? 0 : s === 4 ? state.progress : 1;
    assemblyProgress.current = state.reduced ? assemblyTarget : THREE.MathUtils.lerp(assemblyProgress.current, assemblyTarget, ease);
    const assembled = assemblyProgress.current;
    const type = s === 5 ? state.system : 1;
    [road, bridge, pipe, dam].forEach((ref, i) => {
      if (!ref.current) return;
      const target = (s === 5 || s >= 4 || s === 0) && state.structure && i === type ? assembled : 0;
      const rawReveal = THREE.MathUtils.lerp(ref.current.userData.reveal ?? 0, target > 0 ? 1 : 0, state.reduced ? 1 : 1 - Math.exp(-frameDelta * 5.2));
      const reveal = target === 0 && rawReveal < .04 ? 0 : rawReveal;
      ref.current.userData.reveal = reveal;
      ref.current.scale.y = 1;
      ref.current.visible = reveal > .008;
      // Cache model materials once, avoiding a full scene traversal every frame.
      if (!ref.current.userData.fadeMaterials) {
        const fadeMaterials = new Set<THREE.Material>();
        ref.current.traverse(child => {
          if (child instanceof THREE.Mesh && !(child.material instanceof THREE.ShaderMaterial)) {
            (Array.isArray(child.material) ? child.material : [child.material]).forEach(material => fadeMaterials.add(material));
          }
        });
        ref.current.userData.fadeMaterials = Array.from(fadeMaterials);
      }
      (ref.current.userData.fadeMaterials as THREE.Material[]).forEach(material => {
        material.userData.baseOpacity ??= material.opacity;
        material.transparent = true;
        material.opacity = material.userData.baseOpacity * reveal;
        material.depthWrite = reveal > .5;
      });
    });
    if (bridgePiers.current) bridgePiers.current.children.forEach((pier, i) => {
      const rise = Math.max(.001, Math.min(1, (assembled-.08) * 3.6 - i * .09));
      pier.scale.y = THREE.MathUtils.lerp(pier.scale.y, rise, ease);
    });
    if (bridgeDeck.current) {
      bridgeDeck.current.visible = assembled > .43;
      const deckReveal=smooth01((assembled-.43)/.38);
      bridgeDeck.current.children.forEach(child=>{if(child instanceof THREE.Mesh) child.geometry.setDrawRange(0,Math.floor(deckReveal*179)*6);});
    }
    if(bridgeDetail.current)bridgeDetail.current.visible=assembled>.82;
    if(s===12&&finalStart.current===null)finalStart.current=clock.elapsedTime;
    if(s!==12)finalStart.current=null;
    const finalElapsed=finalStart.current===null?0:clock.elapsedTime-finalStart.current;
    const overlays = sceneOverlayVisibility(state, elapsed, finalElapsed);
    if (alignment.current) {
      const material = alignment.current.material as THREE.MeshBasicMaterial;
      material.opacity = THREE.MathUtils.lerp(material.opacity, s===0?.3:s===3?smooth01((state.progress-.3)/.4):s>=4?1:0, ease);
      const draw=s===3?smooth01((state.progress-.3)/.55):s===12&&!state.reduced?Math.min(1,finalElapsed/2):s===0&&!state.reduced?Math.min(1,Math.max(0,(elapsed-1)/2)):1;
      alignment.current.geometry.setDrawRange(0,Math.floor(draw*179)*6);
      alignment.current.visible = overlays.alignment;
    }
    if (alternatives.current) {
      alternatives.current.visible = overlays.alternatives;
      alternatives.current.children.forEach((child,i)=>{const mesh=child as THREE.Mesh;const material=mesh.material as THREE.MeshBasicMaterial;material.opacity=.55*(1-smooth01((state.progress-.4-i*.1)/.4));});
    }
    if (boundary.current) {
      boundary.current.visible = overlays.boundary;
      boundary.current.scale.y = ground.current?.scale.y ?? 1;
      const edgeMesh=boundary.current.children[0] as THREE.Mesh;
      edgeMesh.geometry.setDrawRange(0,Math.floor((s===1?smooth01((state.progress-.1)/.6):1)*160)*6);
    }
    if (nodes.current) {
      nodes.current.visible = overlays.nodes && s !== 5;
      nodes.current.scale.y = ground.current?.scale.y ?? 1;
    }
    if(riverMesh.current)riverMesh.current.visible=state.hydrology;
    if ((!state.paused && !state.reduced) || (!state.reduced&&elapsed<5) || performance.now() < settleUntil.current) invalidate();
  });

  return <>
    <hemisphereLight args={["#ffffff", "#cbd5e1", 1.15]}/>
    <directionalLight
      position={[-10, 18, 11]}
      intensity={1.85}
      color="#fffcf5"
      castShadow
      shadow-mapSize={[2048, 2048]}
      shadow-bias={-0.0004}
      shadow-camera-left={-20}
      shadow-camera-right={20}
      shadow-camera-top={20}
      shadow-camera-bottom={-20}
      shadow-camera-near={1}
      shadow-camera-far={55}
    />
    <directionalLight position={[14, 10, -14]} intensity={.55} color="#bae6fd"/>
    <mesh ref={ground} geometry={resources.geo} material={resources.mat}/>
    <mesh geometry={resources.geo} position={[0, .006, 0]} receiveShadow visible={state.terrain}>
      <shadowMaterial transparent opacity={.22} color="#0f172a"/>
    </mesh>
    <mesh ref={riverMesh} geometry={resources.river} material={resources.waterMat}/>
    <group ref={boundary}><mesh geometry={resources.edge}><meshBasicMaterial color={SCENE.tealBright} transparent opacity={.65} side={THREE.DoubleSide}/></mesh></group>
    <group ref={alternatives}>{resources.alt.map((g, i) => <mesh geometry={g} key={i}><meshBasicMaterial color={SCENE.contour} transparent opacity={.35} side={THREE.DoubleSide}/></mesh>)}</group>
    <group ref={road} scale={[1,.001,1]}><RoadStructure/><mesh geometry={resources.roadShoulder} receiveShadow><meshStandardMaterial color={SCENE.footing} roughness={.92} side={THREE.DoubleSide}/></mesh><mesh geometry={resources.groundRoad} receiveShadow><meshStandardMaterial color={SCENE.asphalt} roughness={.88} side={THREE.DoubleSide}/></mesh><mesh geometry={resources.roadLine}><meshBasicMaterial color={SCENE.tealBright} side={THREE.DoubleSide}/></mesh>{resources.roadEdges.map((g,i)=><mesh key={i} geometry={g}><meshBasicMaterial color={SCENE.concreteEdge} side={THREE.DoubleSide}/></mesh>)}</group>
    <group ref={bridge} scale={[1,.001,1]}>
      <group ref={bridgeDeck}>
      <mesh geometry={resources.bridgeRoad} castShadow receiveShadow><meshStandardMaterial color={SCENE.asphalt} roughness={.9} side={THREE.DoubleSide}/></mesh>
      <group ref={bridgeDetail}><BridgeDetails/><BridgeStructure/></group>
      {[resources.railA, resources.railB].map((geo,i) => <mesh geometry={geo} key={i} castShadow><meshBasicMaterial color={SCENE.concreteEdge} side={THREE.DoubleSide}/></mesh>)}
      {resources.bridgeEdges.map((g,i)=><mesh key={i} geometry={g}><meshBasicMaterial color={SCENE.concreteEdge} side={THREE.DoubleSide}/></mesh>)}
      </group>
      <group ref={bridgePiers}>
      {[-6,-2,2,6].map(x => { const base = height(x,route(x))-.15; const h = Math.max(.15, deck(x)-.4-base); return <group key={x} position={[x,base,route(x)]}>
        {[-.3,.3].map(z=><mesh key={z} position={[0,h/2,z]} castShadow receiveShadow><cylinderGeometry args={[.095,.12,h,16]}/><meshStandardMaterial color={SCENE.concrete} roughness={.82}/></mesh>)}
        <mesh position={[0,h,0]} castShadow receiveShadow><boxGeometry args={[.35,.17,1.05]}/><meshStandardMaterial color={SCENE.concreteEdge} roughness={.75}/></mesh>
        <mesh position={[0,.07,0]} castShadow receiveShadow><boxGeometry args={[.65,.2,1.2]}/><meshStandardMaterial color={SCENE.footing} roughness={.85}/></mesh>
        {[-.36,0,.36].map(z=><mesh key={z} position={[0,h+.12,z]}><boxGeometry args={[.18,.06,.14]}/><meshStandardMaterial color={SCENE.ink}/></mesh>)}
      </group>; })}
      </group>
    </group>
    <group ref={pipe} scale={[1,.001,1]}><PipelineStructure/><mesh geometry={resources.pipeGeo} castShadow receiveShadow><meshStandardMaterial color={SCENE.steel} roughness={.42} metalness={.68}/></mesh>{[-10,-5,0,5,10].map(x=><group key={x} position={[x,height(x,route(x))+.16,route(x)]}><mesh castShadow><cylinderGeometry args={[.085,.085,.12,12]}/><meshStandardMaterial color={SCENE.concrete} roughness={.82}/></mesh><mesh position={[0,.13,0]} rotation={[Math.PI/2,0,0]}><torusGeometry args={[.08,.012,6,12]}/><meshStandardMaterial color={SCENE.tealBright}/></mesh></group>)}</group>
    <group ref={dam} scale={[1,.001,1]}><DamStructure/>
      <mesh geometry={resources.damBody} castShadow receiveShadow><meshStandardMaterial color={SCENE.concrete} roughness={.84}/></mesh>
      <mesh position={[0,2.41,0]} castShadow receiveShadow><boxGeometry args={[16,.08,.46]}/><meshStandardMaterial color={SCENE.concreteEdge} roughness={.75}/></mesh>
      {[-.18,.18].map(z=><mesh key={z} position={[0,2.51,z]} castShadow><boxGeometry args={[16,.14,.04]}/><meshStandardMaterial color={SCENE.steel} metalness={.65} roughness={.4}/></mesh>)}
      <group visible={state.hydrology && state.system === 3}>
      <mesh geometry={resources.reservoir} material={resources.waterMat}/>
      {resources.waterBoundary.map((g,i)=><mesh key={i} geometry={g}><meshBasicMaterial color={SCENE.waterEdge} transparent opacity={.65} side={THREE.DoubleSide}/></mesh>)}
      </group>
    </group>
    <mesh ref={alignment} geometry={resources.line} position={[0,.05,0]}><meshBasicMaterial color={SCENE.tealBright} transparent opacity={0} side={THREE.DoubleSide}/></mesh>
    <group ref={nodes}>{[[-10,2],[-5,-6],[7,5],[11,-5]].map(([x,z],i)=><group key={i} position={[x,height(x,z)+.08,z]}><mesh rotation={[-Math.PI/2,0,0]}><ringGeometry args={[.15,.18,24]}/><meshBasicMaterial color={SCENE.tealBright} side={THREE.DoubleSide}/></mesh><mesh><sphereGeometry args={[.04,8,8]}/><meshBasicMaterial color={SCENE.tealBright}/></mesh></group>)}</group>
  </>;
}

function ContextObserver({ onLost }: { onLost: () => void }) {
  const { gl } = useThree();
  useEffect(() => observeSceneContext(gl.domElement, onLost, () => gl.getContext().isContextLost()), [gl, onLost]);
  return null;
}

class SceneBoundary extends Component<{ children: ReactNode; fallback: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}
export default function EngineeringTerrain({ state, pointer }: { state: TerrainState; pointer: React.RefObject<{x: number; y: number}> }) {
  const [contextLost, setContextLost] = useState(false);
  const handleContextLoss = useCallback(() => setContextLost(true), []);
  const fallback = <div className="geo-scene-fallback"><svg viewBox="0 0 1400 800" preserveAspectRatio="xMidYMid slice" aria-hidden="true">{Array.from({length:35},(_,i)=><path key={i} d={`M0 ${350+i*14} Q250 ${60+i*20} 490 ${300+i*12} T900 ${200+i*18} T1500 ${100+i*20}`} fill="none" stroke={SCENE.contour} strokeOpacity=".4"/>)}<path d="M0 700 Q450 600 780 470 T1400 500" fill="none" stroke={SCENE.teal} strokeWidth="2"/></svg><span>Illustrative terrain · 3D view unavailable</span></div>;
  if (contextLost) return fallback;
  return <SceneBoundary fallback={fallback}><Canvas shadows="soft" frameloop="demand" dpr={[1,1.5]} camera={{ position:[15,12.5,18], fov:47, near:.1, far:120 }} gl={{ antialias:true, alpha:true, powerPreference:"high-performance" }} fallback={fallback}><ContextObserver onLost={handleContextLoss}/><Landscape state={state} pointer={pointer}/></Canvas></SceneBoundary>;
}


