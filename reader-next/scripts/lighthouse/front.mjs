// The measurement's stand-in for what sits between a reader and the servers in production (Cloudflare, then nginx):
//
//  - one origin: /api/ and /static/ go to the API (the cassette), everything else to the reader's server, as nginx routes them;
//  - HTTP/2 over TLS (a throwaway self-signed certificate), so ~100 small files are not queued six at a time as over HTTP/1.1;
//  - compression as a browser receives it. The reader's server compresses its own files (scripts, stylesheets, fonts), and those go on as
//    they are. It sends pages plain, and Django and nginx send plain bodies; what is in front of them compresses. Checked on
//    www.sefaria.org on 2026-12-27: /api/ JSON arrives as gzip, at the size level 6 gives (by Varnish if varnish.gzipJson is on there,
//    which the chart leaves off by default, else by Cloudflare), and other text as Cloudflare's brotli (quality 4 is its default).
//
// What still differs from production is listed in DIFFERENCES, which every summary carries.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { request } from "node:http";
import { createSecureServer } from "node:http2";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { constants, createBrotliCompress, createGzip } from "node:zlib";

export const DIFFERENCES = [
  "the API answers from recordings on this machine: no Varnish, Django or network time in its responses",
  "HTTP/2 only (Cloudflare also offers HTTP/3), and no edge cache in front of hashed assets",
  "signed out, and analytics off (their ids are deployment settings)",
  "third parties (Typekit, the Library Assistant, Google Sheets on /texts) are the live ones",
];

const COMPRESSIBLE = /^(?:text\/|application\/(?:json|javascript|x-javascript|xml|manifest\+json)|image\/svg\+xml|font\/(?:ttf|otf)|application\/(?:x-font-ttf|vnd\.ms-fontobject))/;

/** The encoding production answers with, or null for a body it sends as it is. */
export function encodingFor(contentType, acceptEncoding = "") {
  if (!COMPRESSIBLE.test(contentType ?? "")) return null;
  const json = contentType.startsWith("application/json");
  if (!json && /\bbr\b/.test(acceptEncoding)) return "br";
  return /\bgzip\b/.test(acceptEncoding) ? "gzip" : null;
}

const compressor = (encoding) =>
  encoding === "br"
    ? createBrotliCompress({ params: { [constants.BROTLI_PARAM_QUALITY]: 4 }, flush: constants.BROTLI_OPERATION_FLUSH })
    : createGzip({ level: 6 });

function certificate() {
  const dir = mkdtempSync(join(tmpdir(), "reader-lighthouse-tls-"));
  try {
    const key = join(dir, "key.pem");
    const cert = join(dir, "cert.pem");
    execFileSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=localhost", "-keyout", key, "-out", cert], { stdio: "ignore" });
    return { key: readFileSync(key), cert: readFileSync(cert) };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

// connection-level headers: HTTP/2 forbids them, and the body's length changes when it is compressed
const DROP = new Set(["connection", "keep-alive", "transfer-encoding", "proxy-connection", "upgrade"]);

/** Starts the front on a free loopback port; resolves to its origin and a close function. */
export function startFront({ appPort, apiPort }) {
  // Compressed API and asset bodies are kept: production answers these from a cache, so a page is not charged for compressing 6 MB
  const cache = new Map();
  const server = createSecureServer({ ...certificate(), allowHTTP1: true }, (req, res) => {
    const api = /^\/(?:api|static)\//.test(req.url);
    const headers = Object.fromEntries(Object.entries(req.headers).filter(([k]) => !k.startsWith(":") && !DROP.has(k)));
    headers.host = req.headers[":authority"] ?? req.headers.host;
    headers["x-forwarded-proto"] = "https";
    if (api) headers["accept-encoding"] = "identity"; // the cassette's body, compressed here as production does
    const key = req.method === "GET" && (api || req.url.startsWith("/assets/")) ? `${req.headers["accept-encoding"]} ${req.url}` : null;
    const hit = key && cache.get(key);
    if (hit) return void res.writeHead(hit.status, hit.headers).end(hit.body);

    const upstream = request({ host: "127.0.0.1", port: api ? apiPort : appPort, method: req.method, path: req.url, headers }, (r) => {
      const out = Object.fromEntries(Object.entries(r.headers).filter(([k]) => !DROP.has(k)));
      const encoding = r.headers["content-encoding"] ? null : encodingFor(r.headers["content-type"], req.headers["accept-encoding"]);
      if (encoding) {
        delete out["content-length"];
        out["content-encoding"] = encoding;
        out.vary = out.vary ? `${out.vary}, Accept-Encoding` : "Accept-Encoding";
      }
      res.writeHead(r.statusCode, out);
      const body = encoding ? r.pipe(compressor(encoding)) : r;
      if (key && r.statusCode === 200) {
        const chunks = [];
        body.on("data", (c) => chunks.push(c));
        body.on("end", () => cache.set(key, { status: r.statusCode, headers: out, body: Buffer.concat(chunks) }));
      }
      body.on("error", () => res.destroy());
      body.pipe(res);
    });
    upstream.on("error", () => (res.headersSent ? res.destroy() : res.writeHead(502, { "content-type": "text/plain" }).end("upstream unreachable")));
    res.on("close", () => upstream.destroy());
    req.pipe(upstream);
  });
  const sessions = new Set();
  server.on("session", (s) => {
    sessions.add(s);
    s.on("close", () => sessions.delete(s));
  });
  server.on("sessionError", () => {}); // the browser went away mid-response
  return new Promise((resolve, reject) => {
    server.on("error", reject);
    server.listen(0, "localhost", () =>
      resolve({
        origin: `https://localhost:${server.address().port}`,
        close: () => {
          for (const s of sessions) s.destroy();
          server.close();
        },
      }),
    );
  });
}
