import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SlashCommandPalette, { SLASH_COMMANDS, filterSlashCommands } from "./SlashCommandPalette";

afterEach(cleanup);

describe("SlashCommandPalette", () => {
  it("filters slash commands matching leading / token and ignores multi-word sentences", () => {
    expect(filterSlashCommands("/")).toHaveLength(SLASH_COMMANDS.length);
    expect(filterSlashCommands("/heat").map((c) => c.command)).toEqual(["/heatmap"]);
    expect(filterSlashCommands("/plan")).toHaveLength(1);
    expect(filterSlashCommands("/plan build a pavilion")).toEqual([]);
    expect(filterSlashCommands("Design a pavilion")).toEqual([]);
  });

  it("renders accessible listbox options and invokes onSelect on mousedown", () => {
    const onSelect = vi.fn();
    const matches = filterSlashCommands("/");
    render(<SlashCommandPalette commands={matches} activeIndex={1} onSelect={onSelect} />);

    const options = screen.getAllByRole("option");
    expect(options).toHaveLength(SLASH_COMMANDS.length);
    expect(options[1]).toHaveAttribute("aria-selected", "true");

    fireEvent.mouseDown(options[5]);
    expect(onSelect).toHaveBeenCalledWith(matches[5]);
  });
});
