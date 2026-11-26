import { render, screen, cleanup } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NumberField } from "./NumberField";

afterEach(cleanup);
describe("precision numeric confirmation", () => {
  it('accepts an explicitly confirmed zero for non-negative planning quantities',async()=>{
    const commit=vi.fn(),user=userEvent.setup();render(<NumberField label="BOQ quantity" value={2} min={0} onChange={commit}/>);const input=screen.getByLabelText('BOQ quantity');await user.clear(input);await user.type(input,'0');await user.keyboard('{Enter}');expect(commit).toHaveBeenCalledExactlyOnceWith(0);
  });
  it('rejects negative planning rates without replacing the accepted value',async()=>{
    const commit=vi.fn(),user=userEvent.setup();render(<NumberField label="BOQ rate" value={25} min={0} hideLabel onChange={commit}/>);const input=screen.getByLabelText('BOQ rate');await user.clear(input);await user.type(input,'-1');await user.tab();expect(screen.getByRole('alert')).toHaveTextContent('at least 0');expect(commit).not.toHaveBeenCalled();await user.click(input);await user.keyboard('{Escape}');expect(input).toHaveValue('25');
  });
  it("commits once on Enter, never on keystrokes", async () => {
    const commit = vi.fn(); const user = userEvent.setup();
    render(<NumberField label="East m" value={12.5} onChange={commit}/>);
    const input = screen.getByLabelText("East m");
    await user.clear(input); await user.type(input,"15.125"); expect(commit).not.toHaveBeenCalled();
    await user.keyboard("{Enter}"); expect(commit).toHaveBeenCalledExactlyOnceWith(15.125);
  });
  it("shows an inline error without clamping and Escape restores the original value", async () => {
    const commit = vi.fn(); const user = userEvent.setup();
    render(<NumberField label="Scale X" value={1} positive onChange={commit}/>);
    const input = screen.getByLabelText("Scale X"); await user.clear(input); await user.type(input,"-2"); await user.tab();
    expect(screen.getByRole("alert")).toHaveTextContent("greater than zero"); expect(commit).not.toHaveBeenCalled(); expect(input).toHaveValue("-2");
    await user.click(input); await user.keyboard("{Escape}"); expect(input).toHaveValue("1");
  });
  it("rounds display noise without changing stored coordinates on blur", async () => {
    const commit=vi.fn(); const user=userEvent.setup();
    render(<NumberField label="Up m" value={1.5999999999999999} onChange={commit}/>);
    const input=screen.getByLabelText("Up m"); expect(input).toHaveValue("1.6");
    await user.click(input); await user.tab(); expect(commit).not.toHaveBeenCalled();
  });
  it("shows refreshed accepted values without silently committing", () => {
    const commit=vi.fn();const view=render(<NumberField label="Up m" value={1} onChange={commit}/>);
    view.rerender(<NumberField label="Up m" value={7} onChange={commit}/>);
    expect(screen.getByLabelText("Up m")).toHaveValue("7");expect(commit).not.toHaveBeenCalled();
  });
  it('reports pending input until invalid text is canceled with Escape',async()=>{
    const commit=vi.fn(),pending=vi.fn(),user=userEvent.setup();
    render(<NumberField label="Scale X" value={1} positive onChange={commit} onPendingChange={pending}/>);
    const input=screen.getByLabelText('Scale X');await user.clear(input);await user.type(input,'-2');await user.tab();
    expect(pending).toHaveBeenLastCalledWith(true);expect(commit).not.toHaveBeenCalled();
    await user.click(input);await user.keyboard('{Escape}');expect(pending).toHaveBeenLastCalledWith(false);expect(input).toHaveValue('1');
  });
  it('resolves same-value confirmation without committing rounded display precision',async()=>{
    const commit=vi.fn(),pending=vi.fn(),user=userEvent.setup();
    render(<NumberField label="East m" value={1.25} onChange={commit} onPendingChange={pending}/>);
    const input=screen.getByLabelText('East m');await user.click(input);await user.tab();expect(pending).not.toHaveBeenCalled();
    await user.clear(input);await user.type(input,'1.2500');await user.keyboard('{Enter}');
    expect(pending).toHaveBeenLastCalledWith(false);expect(commit).not.toHaveBeenCalled();
  });
});
