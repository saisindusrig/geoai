import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import EditorSaveStatus from "./EditorSaveStatus";
import type { ComponentProps } from "react";
type Status=ComponentProps<typeof EditorSaveStatus>["editor"];
const base=()=>({saving:false,dirty:false,loading:false,loadError:null,saveError:null,saveConflict:false,saveUnconfirmed:false,savedRevisionId:null,refreshWarning:null,platformPreview:null,aiPreview:null,baseRevision:null,canPersist:true,retryModelLoad:vi.fn(),localSaveStatus:"saved",localSaveError:null,inspectorPending:false} as Status);
afterEach(cleanup);
it("separates pending preview from accepted unsaved changes",()=>{
  const e=base();const view=render(<EditorSaveStatus editor={{...e,platformPreview:{} as Status["platformPreview"]}}/>);
  expect(screen.getByRole("status")).toHaveTextContent("Preview pending");
  view.rerender(<EditorSaveStatus editor={{...e,dirty:true}}/>);expect(screen.getByRole("status")).toHaveTextContent("Changes applied · unsaved");
});
it("shows saving and only claims saved with a confirmed revision ID",()=>{
  const e=base();const view=render(<EditorSaveStatus editor={{...e,saving:true,dirty:true}}/>);expect(screen.getByRole("status")).toHaveTextContent("Saving revision");
  view.rerender(<EditorSaveStatus editor={{...e,savedRevisionId:12}}/>);expect(screen.getByRole("status")).toHaveTextContent("Saved in revision 12");
});
it("provides explicit recovery instead of encouraging stale retries",()=>{
  const e={...base(),dirty:true,saveConflict:true,saveError:"Revision changed"};render(<EditorSaveStatus editor={e}/>);
  expect(screen.getByRole("status")).toHaveTextContent("Revision conflict");expect(screen.getByRole("alert")).toHaveTextContent("Revision changed");
  fireEvent.click(screen.getByRole("button",{name:/Review latest/}));expect(e.retryModelLoad).toHaveBeenCalledOnce();
});
it("labels local persistence separately from a saved server revision",()=>{
  render(<EditorSaveStatus editor={{...base(),canPersist:false}}/>);expect(screen.getByRole("status")).toHaveTextContent("Local sandbox");
});
it('distinguishes an unconfirmed save from a confirmed failure or saved revision',()=>{
 const e={...base(),dirty:true,saveUnconfirmed:true,saveError:'Response mismatch'};render(<EditorSaveStatus editor={e}/>);expect(screen.getByRole('status')).toHaveTextContent('Save unconfirmed · draft retained');expect(screen.getByText(/A server write may have occurred/)).toBeVisible();fireEvent.click(screen.getByRole('button',{name:'Review unconfirmed save / reload'}));expect(e.retryModelLoad).toHaveBeenCalledOnce();
});
