import { describe, expect, it } from "vitest";
import { ProjectEventTracker, type ProjectEventMessage } from "./project-events";

function makeEvent(sequence: number, event_type = "part.executed"): ProjectEventMessage {
  return {
    id: sequence,
    project_id: 1,
    sequence,
    event_type,
    revision_id: sequence,
    etag: `"rev-${sequence}-abc"`,
    actor_id: 1,
    payload: {},
  };
}

describe("ProjectEventTracker", () => {
  it("applies strictly consecutive events and deduplicates older or repeated sequences", () => {
    const tracker = new ProjectEventTracker(5);
    expect(tracker.accept(makeEvent(4))).toBe("duplicate");
    expect(tracker.accept(makeEvent(5))).toBe("duplicate");
    expect(tracker.sequence).toBe(5);

    expect(tracker.accept(makeEvent(6))).toBe("applied");
    expect(tracker.accept(makeEvent(7))).toBe("applied");
    expect(tracker.accept(makeEvent(7))).toBe("duplicate");
    expect(tracker.sequence).toBe(7);
  });

  it("detects sequence gaps so clients trigger full snapshot refetch", () => {
    const tracker = new ProjectEventTracker(2);
    expect(tracker.accept(makeEvent(5))).toBe("gap");
    expect(tracker.sequence).toBe(5);
    expect(tracker.accept(makeEvent(6))).toBe("applied");
  });

  it("sync advances cursor only forward", () => {
    const tracker = new ProjectEventTracker(3);
    tracker.sync(1);
    expect(tracker.sequence).toBe(3);
    tracker.sync(8);
    expect(tracker.sequence).toBe(8);
  });
});
