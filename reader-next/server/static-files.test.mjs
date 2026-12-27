import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { brotliDecompressSync, gunzipSync } from "node:zlib";
import { staticFiles } from "./static-files.mjs";

const SCRIPT = "export const a = 1;\n".repeat(500);
let dir, files;
before(() => {
  dir = mkdtempSync(join(tmpdir(), "static-files-"));
  mkdirSync(join(dir, "assets"));
  writeFileSync(join(dir, "assets/a.js"), SCRIPT);
  writeFileSync(join(dir, "assets/f.woff2"), "font");
  files = staticFiles(dir);
});
after(() => rmSync(dir, { recursive: true, force: true }));

const get = (path, accept, method = "GET") => files.middleware(new Request(`http://x${path}`, { method, headers: accept ? { "accept-encoding": accept } : {} }), () => new Response("next", { status: 404 }));
const bytes = async (res) => Buffer.from(await res.arrayBuffer());

test("a script is sent in the best encoding the browser takes, whole", async () => {
  const br = await get("/assets/a.js", "gzip, deflate, br");
  assert.equal(br.headers.get("content-encoding"), "br");
  assert.equal(br.headers.get("vary"), "Accept-Encoding");
  assert.match(br.headers.get("content-type"), /javascript/);
  assert.equal(brotliDecompressSync(await bytes(br)).toString(), SCRIPT);
  assert.equal(gunzipSync(await bytes(await get("/assets/a.js", "gzip"))).toString(), SCRIPT);
  const plain = await get("/assets/a.js");
  assert.equal(plain.headers.get("content-encoding"), null);
  assert.equal((await bytes(plain)).toString(), SCRIPT);
});

test("it is compressed once: a later request gets the kept body", async () => {
  await files.warm("assets");
  writeFileSync(join(dir, "assets/a.js"), "changed on disk");
  assert.equal(brotliDecompressSync(await bytes(await get("/assets/a.js", "br"))).toString(), SCRIPT);
  writeFileSync(join(dir, "assets/a.js"), SCRIPT);
});

test("a file that is compressed already is sent as it is", async () => {
  const res = await get("/assets/f.woff2", "br");
  assert.equal(res.headers.get("content-encoding"), null);
  assert.equal((await bytes(res)).toString(), "font");
});

test("HEAD has the headers and no body; a missing file and a POST go on to the app", async () => {
  const head = await get("/assets/a.js", "br", "HEAD");
  assert.equal(head.headers.get("content-encoding"), "br");
  assert.equal((await bytes(head)).length, 0);
  assert.equal((await get("/assets/none.js", "br")).status, 404);
  assert.equal((await get("/Genesis.1", "br")).status, 404);
  assert.equal((await get("/assets/a.js", "br", "POST")).status, 404);
});
