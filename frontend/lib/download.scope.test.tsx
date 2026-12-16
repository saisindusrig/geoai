import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { downloadFile } from "./download";
import { DownloadButton } from "@/components/ui/download-button";
const mocks=vi.hoisted(()=>({fetch:vi.fn()}));
vi.mock("./api",()=>({fetchBinary:mocks.fetch}));vi.mock("./toast",()=>({toast:vi.fn(),useToastStore:{getState:()=>({dismiss:vi.fn()})}}));
beforeEach(()=>{vi.clearAllMocks();});afterEach(()=>{cleanup();vi.restoreAllMocks();});
it("does not create a download if its scope is aborted while reading the response",async()=>{
  let finish!:(v:Response)=>void;mocks.fetch.mockReturnValue(new Promise(r=>{finish=r;}));const controller=new AbortController();
  const click=vi.spyOn(HTMLAnchorElement.prototype,"click").mockImplementation(()=>{});
  const request=downloadFile("/api/projects/91001/exports/pdf","synthetic.pdf",controller.signal);controller.abort();finish(new Response("SYNTHETIC"));
  await expect(request).rejects.toMatchObject({name:"AbortError"});expect(click).not.toHaveBeenCalled();
});
it("aborts the old request when a button changes project and allows a new explicit attempt",async()=>{
  const signals:AbortSignal[]=[];mocks.fetch.mockImplementation((_path,signal:AbortSignal)=>{signals.push(signal);return new Promise((_yes,no)=>signal.addEventListener("abort",()=>no(new DOMException("Cancelled","AbortError"))));});
  const view=render(<DownloadButton path="/api/projects/91001/exports/pdf" filename="test.pdf">Export</DownloadButton>);
  fireEvent.click(screen.getByRole("button"));await waitFor(()=>expect(signals).toHaveLength(1));
  view.rerender(<DownloadButton path="/api/projects/91002/exports/pdf" filename="test.pdf">Export</DownloadButton>);
  await waitFor(()=>expect(screen.getByRole("button")).toBeEnabled());expect(signals[0].aborted).toBe(true);
  fireEvent.click(screen.getByRole("button"));await waitFor(()=>expect(signals).toHaveLength(2));view.unmount();expect(signals[1].aborted).toBe(true);
});
it("preserves explicit failure/retry and prevents duplicate clicks",async()=>{
  let reject!:(e:Error)=>void;mocks.fetch.mockReturnValue(new Promise((_r,no)=>{reject=no;}));
  render(<DownloadButton path="/api/projects/91001/exports/pdf" filename="test.pdf">Export</DownloadButton>);
  fireEvent.click(screen.getByRole("button"));fireEvent.click(screen.getByRole("button"));expect(mocks.fetch).toHaveBeenCalledOnce();
  await act(async()=>reject(Error("Offline")));expect(screen.getByRole("button")).toHaveTextContent("Retry:");
});
it("rejects an exact report response for another revision before creating a download",async()=>{
 const click=vi.spyOn(HTMLAnchorElement.prototype,"click").mockImplementation(()=>{});
 mocks.fetch.mockResolvedValue(new Response("%PDF-SYNTHETIC",{headers:{"Content-Type":"application/pdf","X-Struvo-Report-Mode":"latest_saved"}}));
 await expect(downloadFile("/api/projects/91001/exports/pdf?mode=exact_revision","test.pdf",new AbortController().signal,{projectId:91001,scenarioId:92001,revisionId:93001})).rejects.toThrow("did not confirm");expect(click).not.toHaveBeenCalled();
});
it("rejects a non-PDF body even when identity headers match",async()=>{
 const click=vi.spyOn(HTMLAnchorElement.prototype,"click").mockImplementation(()=>{});
 mocks.fetch.mockResolvedValue(new Response("HTML instead",{headers:{"Content-Type":"application/pdf","X-Struvo-Report-Mode":"exact_revision","X-Struvo-Project-Id":"91001","X-Struvo-Scenario-Id":"92001","X-Struvo-Revision-Id":"93001","X-Struvo-Document-SHA256":"a".repeat(64)}}));
 await expect(downloadFile("/api/projects/91001/exports/pdf?mode=exact_revision","test.pdf",new AbortController().signal,{projectId:91001,scenarioId:92001,revisionId:93001})).rejects.toThrow("signature");expect(click).not.toHaveBeenCalled();
});
