import { describe, expect, it } from "vitest";
import { dailyCounts, localDayKey } from "@/components/mini-charts";

describe("local calendar days", () => {
  it("keeps a plain date as the same day", () => {
    expect(localDayKey("2026-12-10")).toBe("2026-12-10");
  });

  it("puts a timestamp on the viewer's own day, not the UTC day", () => {
    const stamp = new Date(2026, 11, 10, 1, 30).toISOString(); // 01:30 local time
    expect(localDayKey(stamp)).toBe("2026-12-10");
  });

  it("counts sessions per local day, oldest first", () => {
    const today = new Date(2026, 11, 31, 12, 0);
    const sessions = [new Date(2026, 11, 31, 0, 15).toISOString(), "2026-12-30", "2026-12-30"];
    const counts = dailyCounts(sessions, 3, today);
    expect(counts.map((d) => [d.key, d.count])).toEqual([
      ["2026-12-29", 0],
      ["2026-12-30", 2],
      ["2026-12-31", 1],
    ]);
  });
});
