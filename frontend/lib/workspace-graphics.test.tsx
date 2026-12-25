import { afterEach, expect, it, vi } from "vitest";
import {
  bindWorkspaceGraphics,
  graphicsSettings,
  resolveEffectiveQuality,
  terrainLodSettings,
  type GraphicsQuality,
} from "./workspace-graphics";
import type { LocalHardwareProfile } from "./local-hardware";
afterEach(()=>vi.unstubAllGlobals());
it("bounds visual resolution without a device identifier or geometry input",()=>{
 expect(graphicsSettings("balanced",1280,900)).toEqual({scale:1,shadows:false,fxaa:false});
 expect(graphicsSettings("performance",1280,900).scale).toBe(.65);
 expect(graphicsSettings("high",1280,900)).toEqual({scale:1.25,shadows:true,fxaa:true});
 expect(graphicsSettings("auto",1280,900).scale).toBe(1);
 expect(graphicsSettings("auto",10000,10000).scale).toBe(.65);
 expect(graphicsSettings("auto",0,0).scale).toBe(1);
});
it("maps graphics quality to terrain and tileset LOD thresholds",()=>{
 expect(terrainLodSettings("high")).toEqual({globeMaxScreenSpaceError:0.75,tilesetMaxScreenSpaceError:2,globeTileCacheSize:1000});
 expect(terrainLodSettings("balanced")).toEqual({globeMaxScreenSpaceError:1.25,tilesetMaxScreenSpaceError:4,globeTileCacheSize:500});
 expect(terrainLodSettings("auto")).toEqual({globeMaxScreenSpaceError:1.25,tilesetMaxScreenSpaceError:4,globeTileCacheSize:500});
 expect(terrainLodSettings("performance")).toEqual({globeMaxScreenSpaceError:3.5,tilesetMaxScreenSpaceError:10,globeTileCacheSize:200});
});
it("redraws quality and resize changes, recovers context and cleans subscriptions",()=>{
 let resize:()=>void=()=>{};const disconnect=vi.fn();
 vi.stubGlobal("ResizeObserver",class {constructor(cb:()=>void){resize=cb}observe(){}disconnect=disconnect});
 const canvas=document.createElement("canvas");Object.defineProperty(canvas,"clientWidth",{value:1280,configurable:true});Object.defineProperty(canvas,"clientHeight",{value:900});
 const viewer={canvas,resolutionScale:1,useBrowserRecommendedResolution:false,shadows:false,useDefaultRenderLoop:true,resize:vi.fn(),isDestroyed:()=>false,scene:{requestRenderMode:false,maximumRenderTimeChange:0,requestRender:vi.fn(),postProcessStages:{fxaa:{enabled:false}}}};
 let quality:GraphicsQuality="auto";const context=vi.fn(),restored=vi.fn();
 const binding=bindWorkspaceGraphics(viewer,()=>quality,context,restored);
 expect(viewer.scene.requestRenderMode).toBe(true);expect(viewer.scene.maximumRenderTimeChange).toBe(Infinity);
 quality="performance";binding.update();expect(viewer.resolutionScale).toBe(.65);
 quality="high";window.dispatchEvent(new Event("orientationchange"));expect(viewer.shadows).toBe(true);expect(viewer.scene.postProcessStages.fxaa.enabled).toBe(true);
 canvas.dataset.sunShadows="OFF";resize();expect(viewer.shadows).toBe(false);expect(viewer.resize).toHaveBeenCalled();
 canvas.dataset.sunShadows="BALANCED";quality="performance";binding.update();expect(viewer.shadows).toBe(true);
 const lost=new Event("webglcontextlost",{cancelable:true});canvas.dispatchEvent(lost);
 expect(lost.defaultPrevented).toBe(true);expect(viewer.useDefaultRenderLoop).toBe(false);expect(context).toHaveBeenLastCalledWith("lost");
 const calls=viewer.resize.mock.calls.length;binding.update();expect(viewer.resize).toHaveBeenCalledTimes(calls);
 canvas.dispatchEvent(new Event("webglcontextrestored"));expect(restored).toHaveBeenCalledTimes(1);
 binding.dispose();canvas.dispatchEvent(new Event("webglcontextrestored"));window.dispatchEvent(new Event("resize"));
 expect(restored).toHaveBeenCalledTimes(1);expect(disconnect).toHaveBeenCalledTimes(1);expect(viewer.resize).toHaveBeenCalledTimes(calls);
});
it("scales auto quality and LOD using detected local hardware capabilities",()=>{
 const highHw:LocalHardwareProfile={cpuCores:12,workerPoolSize:4,deviceMemoryGb:32,memoryTier:"high",gpuVendor:"NVIDIA",gpuRenderer:"NVIDIA GeForce RTX 4080",gpuTier:"discrete",maxTextureSize:32768,webgl2:true,webgpu:true,meshCacheBudgetBytes:512*1024*1024,indexedDbCacheBudgetBytes:250*1024*1024,recommendedQuality:"high"};
 const lowHw:LocalHardwareProfile={cpuCores:2,workerPoolSize:1,deviceMemoryGb:4,memoryTier:"low",gpuVendor:"Google",gpuRenderer:"Google SwiftShader",gpuTier:"software",maxTextureSize:4096,webgl2:true,webgpu:false,meshCacheBudgetBytes:128*1024*1024,indexedDbCacheBudgetBytes:64*1024*1024,recommendedQuality:"performance"};
 expect(resolveEffectiveQuality("auto",highHw)).toBe("high");
 expect(resolveEffectiveQuality("auto",lowHw)).toBe("performance");
 expect(graphicsSettings("auto",1280,900,highHw)).toMatchObject({shadows:true,fxaa:true});
 expect(graphicsSettings("auto",1280,900,lowHw)).toMatchObject({shadows:false,fxaa:false});
 expect(terrainLodSettings("auto",highHw).globeTileCacheSize).toBe(1200);
 expect(terrainLodSettings("auto",lowHw).globeTileCacheSize).toBe(200);
});
it("clamps resolutionScale and disables shadows/FXAA when canvas.dataset.largeScene is true",()=>{
 vi.stubGlobal("ResizeObserver",class {observe(){}disconnect(){}});
 const canvas=document.createElement("canvas");
 Object.defineProperty(canvas,"clientWidth",{value:1280,configurable:true});
 Object.defineProperty(canvas,"clientHeight",{value:900,configurable:true});
 const viewer={canvas,resolutionScale:1,useBrowserRecommendedResolution:false,shadows:false,useDefaultRenderLoop:true,resize:vi.fn(),isDestroyed:()=>false,scene:{requestRenderMode:false,maximumRenderTimeChange:0,requestRender:vi.fn(),postProcessStages:{fxaa:{enabled:false}}}};
 const binding=bindWorkspaceGraphics(viewer,()=>"high",vi.fn(),vi.fn());
 expect(viewer.resolutionScale).toBe(1.25);
 expect(viewer.shadows).toBe(true);
 expect(viewer.scene.postProcessStages.fxaa.enabled).toBe(true);
 canvas.dataset.largeScene="true";
 binding.update();
 expect(viewer.resolutionScale).toBe(1);
 expect(viewer.shadows).toBe(false);
 expect(viewer.scene.postProcessStages.fxaa.enabled).toBe(false);
 expect(canvas.dataset.graphicsScale).toBe("1.000");
 binding.dispose();
});
