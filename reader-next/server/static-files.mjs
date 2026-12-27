// The built client files, each compressed once. srvx's own static handler compresses a file again for every request, at brotli's slowest
// setting: the largest script took over a second to start arriving, every time. A deployed file never changes while the server
// runs, so its compressed body is kept in memory (text files only: about the size of dist/client's scripts and stylesheets, compressed).
import { readdir } from "node:fs/promises";
import { join } from "node:path";
import { promisify } from "node:util";
import { brotliCompress, gzip } from "node:zlib";
import { serveStatic } from "srvx/static";

const COMPRESS = { br: promisify(brotliCompress), gzip: promisify(gzip) };
/** Files that shrink. The others (woff2, png, …) are compressed already and are sent as they are. */
const SHRINKS = /\.(?:js|mjs|css|svg|json|txt|xml|html?|ttf|otf|ico|webmanifest)$/;

/** The encoding to answer with, or null: brotli first, as it is the smaller. */
export const encodingOf = (accept) => (/\bbr\b/.test(accept) ? "br" : /\bgzip\b/.test(accept) ? "gzip" : null);

/** A srvx middleware serving `dir`, and `warm(folder)`, which compresses a folder's files before anyone asks for them. */
export function staticFiles(dir) {
  const files = serveStatic({ dir });
  // asked for with no Accept-Encoding, srvx answers with the plain file
  const plain = (url, method = "GET") => files(new Request(url, { method }), () => null);
  const kept = new Map(); // "<encoding> <path>" → a promise of the compressed file, so requests that arrive together share one compression

  async function compress(url, encoding) {
    const res = await plain(url);
    if (!res) return null;
    const body = await COMPRESS[encoding](Buffer.from(await res.arrayBuffer()));
    return { body, headers: { "content-type": res.headers.get("content-type"), "content-length": String(body.length), "content-encoding": encoding, vary: "Accept-Encoding" } };
  }
  async function compressed(url, encoding) {
    const key = `${encoding} ${new URL(url).pathname}`;
    let file = kept.get(key);
    if (!file) {
      file = compress(url, encoding);
      kept.set(key, file);
      // only files that exist are kept, or made-up addresses would fill the memory
      const drop = () => kept.delete(key);
      file.then((f) => f ?? drop(), drop);
    }
    return file;
  }

  const middleware = async (request, next) => {
    if (request.method !== "GET" && request.method !== "HEAD") return next();
    const encoding = SHRINKS.test(new URL(request.url).pathname) ? encodingOf(request.headers.get("accept-encoding") ?? "") : null;
    if (!encoding) return (await plain(request.url, request.method)) ?? next();
    const file = await compressed(request.url, encoding);
    return file ? new Response(request.method === "HEAD" ? null : file.body, { headers: file.headers }) : next();
  };
  const warm = async (folder) => {
    for (const name of await readdir(join(dir, folder)).catch(() => [])) if (SHRINKS.test(name)) await compressed(`http://localhost/${folder}/${name}`, "br").catch(() => null);
  };
  return { middleware, warm };
}
