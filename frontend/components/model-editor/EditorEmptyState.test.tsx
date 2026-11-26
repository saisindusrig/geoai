import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import {afterEach,expect,it,vi} from "vitest";
import EditorEmptyState from "./EditorEmptyState";
afterEach(cleanup);
it("distinguishes a saved-model failure from an empty model",()=>{
  const retry=vi.fn(),view=render(<EditorEmptyState editor={{loading:true,loadError:null,retryModelLoad:retry}}/>);
  expect(screen.getByRole("status")).toHaveTextContent("Loading");
  view.rerender(<EditorEmptyState editor={{loading:false,loadError:"Unavailable",retryModelLoad:retry}}/>);expect(screen.getByRole("alert")).toHaveTextContent("Unavailable");fireEvent.click(screen.getByRole("button"));expect(retry).toHaveBeenCalledOnce();
  view.rerender(<EditorEmptyState editor={{loading:false,loadError:null,retryModelLoad:retry}}/>);expect(screen.getByText("No editable model document")).toBeInTheDocument();expect(screen.queryByRole("alert")).toBeNull();
});
