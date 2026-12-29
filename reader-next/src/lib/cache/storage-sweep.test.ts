// @feature PLT-016
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { IDBFactory } from "fake-indexeddb";
import { createStore, keys, set } from "idb-keyval";
import { createIdbStorage, resetIdbStore, sweepDisk } from "./storage";

const entry = (n: number) => ({ buster: "x", queryHash: "h", queryKey: ["k"], state: { data: "x".repeat(n), dataUpdatedAt: 0, status: "success" } }) as never;

beforeEach(() => {
  globalThis.indexedDB = new IDBFactory();
  resetIdbStore();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("sweepDisk when the metadata index cannot be read", () => {
  it("removes nothing and warns once, then removes the unknown entry once the index can be read again", async () => {
    await createIdbStorage()!.setItem("sr-text-known", entry(10));
    await set("sr-text-orphan", entry(10), createStore("sefaria-reader", "queries"));

    const factory = globalThis.indexedDB as IDBFactory;
    const open = factory.open.bind(factory);
    let failures = 0;
    factory.open = ((...args: Parameters<IDBFactory["open"]>) => {
      const req = open(...args);
      if (args[0] === "sefaria-reader-meta") {
        req.addEventListener("success", () => {
          const db = req.result;
          const original = db.transaction.bind(db);
          db.transaction = ((...targs: Parameters<typeof original>) => {
            if (failures < 2) {
              failures++;
              throw new DOMException("boom", "UnknownError");
            }
            return original(...targs);
          }) as typeof db.transaction;
        });
      }
      return req;
    }) as IDBFactory["open"];
    resetIdbStore();

    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);

    expect(await sweepDisk()).toEqual({ removed: 0, keptBytes: 0 });
    expect((await keys(createStore("sefaria-reader", "queries"))).sort()).toEqual(["sr-text-known", "sr-text-orphan"]);

    expect(await sweepDisk()).toEqual({ removed: 0, keptBytes: 0 });
    expect((await keys(createStore("sefaria-reader", "queries"))).sort()).toEqual(["sr-text-known", "sr-text-orphan"]);

    const third = await sweepDisk();
    expect(third.removed).toBe(1);
    expect(await keys(createStore("sefaria-reader", "queries"))).toEqual(["sr-text-known"]);

    expect(warn).toHaveBeenCalledTimes(1);
    expect(warn.mock.calls[0]?.[0]).toMatch(/^\[cache\]/);
  });
});
