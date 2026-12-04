/**
 * Which of the reader's own modules (src/**) went into each client chunk, written to dist/chunk-modules.json after a build. The
 * budgets script (scripts/budgets/measure.mjs) reads it with TanStack Start's manifest to check what a page loads up front by
 * module, not by file name: a module bundled into the entry chunk has no file of its own.
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import type { Plugin } from "vite";

export const CHUNK_MODULES_FILE = "chunk-modules.json";

export function chunkModulesPlugin(): Plugin {
  let root = process.cwd();
  let base = "/";
  return {
    name: "sefaria:chunk-modules",
    apply: "build",
    configResolved(config) {
      root = config.root;
      base = config.base || "/";
    },
    writeBundle(options, bundle) {
      if (this.environment?.name !== "client" || !options.dir) return;
      const out: Record<string, string[]> = {};
      for (const [fileName, item] of Object.entries(bundle)) {
        if (item.type !== "chunk") continue;
        const mods = Object.keys(item.modules)
          .map((id) => relative(root, id.split("?")[0] ?? id))
          .filter((id) => id.startsWith("src/"));
        if (mods.length) out[`${base}${fileName}`] = mods.sort();
      }
      const file = join(dirname(options.dir), CHUNK_MODULES_FILE);
      mkdirSync(dirname(file), { recursive: true });
      writeFileSync(file, JSON.stringify(out));
    },
  };
}
