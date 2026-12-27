// @feature USL-010
import { beforeEach, describe, expect, it, vi } from "vitest";
import { afterHistorySaved, firstPlaceSaved, flushHistoryOnPageHide, onFirstPlaceSaved, registerPendingHistory, resetPendingHistory, trackHistorySave } from "./history-pending";

beforeEach(() => resetPendingHistory());

describe("places on their way to the server", () => {
  it("a list waits for the place being saved, and for one still waiting to be sent", async () => {
    let done = false;
    const flush = vi.fn(() => void trackHistorySave(new Promise<void>((r) => setTimeout(() => ((done = true), r()), 5))));
    const stop = registerPendingHistory(flush);
    await afterHistorySaved();
    expect(flush).toHaveBeenCalledWith({ beacon: false });
    expect(done).toBe(true);
    stop();
    await afterHistorySaved();
    expect(flush).toHaveBeenCalledTimes(1);
  });

  it("a failed save does not fail the list", async () => {
    void trackHistorySave(Promise.reject(new Error("offline"))).catch(() => undefined);
    await expect(afterHistorySaved()).resolves.toBeUndefined();
  });

  it("leaving the page sends what is waiting as a beacon", () => {
    const flush = vi.fn();
    registerPendingHistory(flush);
    flushHistoryOnPageHide();
    expect(flush).toHaveBeenCalledWith({ beacon: true });
  });

  it("tells the first-read note when the reader's first place is saved", () => {
    const heard = vi.fn();
    const stop = onFirstPlaceSaved(heard);
    firstPlaceSaved();
    stop();
    firstPlaceSaved();
    expect(heard).toHaveBeenCalledTimes(1);
  });
});
