// @feature PLT-016
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { IDBFactory } from "fake-indexeddb";
import { createStore, keys, set } from "idb-keyval";
import { createIdbStorage, resetIdbStore, sweepDisk } from "./storage";

const entry = { buster: "x", queryHash: "h", queryKey: ["k"], state: { data: "x", dataUpdatedAt: 0, status: "success" } } as never;
const storedKeys = async () => (await keys(createStore("sefaria-reader", "queries"))).sort();

/** One entry the index knows, and one written straight into the value store, which it does not. */
async function storeKnownAndUnknown() {
  await createIdbStorage()!.setItem("sr-text-known", entry);
  await set("sr-text-unknown", "x", createStore("sefaria-reader", "queries"));
}

beforeEach(() => {
  globalThis.indexedDB = new IDBFactory();
  resetIdbStore();
});
afterEach(() => {
  vi.restoreAllMocks();
});

// Regression: a failed read of the index counted as an empty index, so every stored entry looked unknown and was deleted
describe("a clean-up that cannot read its index", () => {
  it("removes nothing while the read fails, warns once, and cleans up once it works again", async () => {
    await storeKnownAndUnknown();
    let failing = false;
    const factory = globalThis.indexedDB;
    const open = factory.open.bind(factory);
    factory.open = ((...args: Parameters<IDBFactory["open"]>) => {
      const req = open(...args);
      if (args[0] === "sefaria-reader-meta") {
        req.addEventListener("success", () => {
          const db = req.result;
          const transaction = db.transaction.bind(db);
          db.transaction = (...txArgs: Parameters<IDBDatabase["transaction"]>) => {
            if (failing) throw new DOMException("The read failed", "UnknownError");
            return transaction(...txArgs);
          };
        });
      }
      return req;
    }) as IDBFactory["open"];
    resetIdbStore();
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);

    failing = true;
    await expect(sweepDisk()).resolves.toEqual({ removed: 0, keptBytes: 0 });
    await expect(sweepDisk()).resolves.toEqual({ removed: 0, keptBytes: 0 });
    expect(await storedKeys()).toEqual(["sr-text-known", "sr-text-unknown"]);
    await expect(Promise.resolve(createIdbStorage()!.getItem("sr-text-known"))).resolves.toEqual(entry);

    failing = false;
    expect((await sweepDisk()).removed).toBe(1);
    expect(await storedKeys()).toEqual(["sr-text-known"]);
    expect(warn).toHaveBeenCalledTimes(1);
    expect(warn.mock.calls[0]![0]).toMatch(/^\[cache\].*index could not be read.*nothing was removed/);
  });

  it("removes nothing when opening the index database throws", async () => {
    await storeKnownAndUnknown();
    const factory = globalThis.indexedDB;
    const open = factory.open.bind(factory);
    factory.open = ((...args: Parameters<IDBFactory["open"]>) => {
      if (args[0] === "sefaria-reader-meta") throw new DOMException("The operation is insecure.", "SecurityError");
      return open(...args);
    }) as IDBFactory["open"];
    resetIdbStore();
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);

    await expect(sweepDisk()).resolves.toEqual({ removed: 0, keptBytes: 0 });
    expect(await storedKeys()).toEqual(["sr-text-known", "sr-text-unknown"]);
    expect(warn).toHaveBeenCalledTimes(1);
    expect(warn.mock.calls[0]![0]).toMatch(/^\[cache\].*index could not be read.*nothing was removed/);
  });
});
