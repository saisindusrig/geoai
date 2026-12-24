import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import NewProjectDialog from "./NewProjectDialog";
const mocks=vi.hoisted(()=>({post:vi.fn(),push:vi.fn()}));
vi.mock("@/lib/api",()=>({api:{post:mocks.post},authRequired:()=>true,getAuthToken:()=>null}));
vi.mock("next/navigation",()=>({useRouter:()=>({push:mocks.push})}));
beforeEach(()=>vi.clearAllMocks());afterEach(cleanup);
const show=()=>render(<NewProjectDialog onClose={vi.fn()} returnFocus={vi.fn()}/>);
const submit=()=>{fireEvent.change(screen.getByLabelText("Project name"),{target:{value:"  SYNTHETIC project  "}});fireEvent.submit(screen.getByRole("dialog"));};
it("creates once and navigates only after a confirmed project ID",async()=>{
  let finish!:(v:unknown)=>void;mocks.post.mockReturnValue(new Promise(r=>{finish=r;}));show();submit();fireEvent.submit(screen.getByRole("dialog"));
  expect(mocks.post).toHaveBeenCalledExactlyOnceWith("/api/projects",{name:"SYNTHETIC project",units:"metric"});expect(mocks.push).not.toHaveBeenCalled();
  await act(async()=>finish({id:91001}));expect(mocks.push).toHaveBeenCalledExactlyOnceWith("/projects/91001/workspace");
});
it("preserves the entered name and displays creation failures",async()=>{
  mocks.post.mockRejectedValue(Error("Unavailable"));show();submit();await waitFor(()=>expect(screen.getByRole("alert")).toHaveTextContent("Unavailable"));
  expect(screen.getByLabelText("Project name")).toHaveValue("  SYNTHETIC project  ");expect(mocks.push).not.toHaveBeenCalled();
});
it("does not navigate on a late response after the dialog unmounts",async()=>{
  let finish!:(v:unknown)=>void;mocks.post.mockReturnValue(new Promise(r=>{finish=r;}));const view=show();submit();view.unmount();
  await act(async()=>finish({id:91001}));expect(mocks.push).not.toHaveBeenCalled();
});
it("rejects an unconfirmed project identity without a guessed route",async()=>{
  mocks.post.mockResolvedValue({id:0});show();submit();await waitFor(()=>expect(screen.getByRole("alert")).toHaveTextContent("not confirmed"));expect(mocks.push).not.toHaveBeenCalled();
});
it("does not submit an empty name",()=>{show();fireEvent.submit(screen.getByRole("dialog"));expect(mocks.post).not.toHaveBeenCalled();});
it("omits project type selector from UI and sends initialTemplate when provided",async()=>{
  mocks.post.mockResolvedValue({id:91002});
  render(<NewProjectDialog onClose={vi.fn()} returnFocus={vi.fn()} initialTemplate="building"/>);
  expect(screen.queryByLabelText("Structure / Project type")).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Project name"),{target:{value:"Tower A"}});
  fireEvent.submit(screen.getByRole("dialog"));
  expect(mocks.post).toHaveBeenCalledWith("/api/projects",{name:"Tower A",project_type:"building",units:"metric"});
  await waitFor(()=>expect(mocks.push).toHaveBeenCalledWith("/projects/91002/workspace"));
});
