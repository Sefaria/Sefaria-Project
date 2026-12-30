// Runs a per-sheet job over the local Mongo in parallel worker threads, split by sheet id.
// READ ONLY: opens the collection for find() and nothing else.
import { Worker, isMainThread, workerData, parentPort } from 'node:worker_threads';
import { MongoClient } from 'mongodb';

export const MONGO = process.env.SHEETS_MONGO ?? 'mongodb://localhost:27017/?directConnection=true';
export const MAX_ID = 724000;

export interface Range { from: number; to: number; every: number; filter: Record<string, unknown> }

export async function runPool<R>(file: string, opts: { workers?: number; chunk?: number; every?: number; filter?: Record<string, unknown>; seconds?: number }, merge: (r: R) => void) {
  const chunk = opts.chunk ?? 4000;
  // Interleave chunks so that a time-boxed run still covers the whole id range evenly.
  const starts = Array.from({ length: Math.ceil(MAX_ID / chunk) }, (_, i) => i * chunk);
  const queue = starts.map((s, i) => ({ s, k: (i * 0.6180339887) % 1 })).sort((a, b) => a.k - b.k).map((x) => x.s);
  const total = queue.length;
  const deadline = Date.now() + (opts.seconds ?? 3600) * 1000;
  let done = 0;
  await Promise.all(Array.from({ length: opts.workers ?? 6 }, () => new Promise<void>((resolve, reject) => {
    const w = new Worker(file, { workerData: { pool: true } });
    const next = () => {
      const from = Date.now() < deadline ? queue.shift() : undefined;
      if (from === undefined) { w.postMessage(null); return; }
      w.postMessage({ from, to: from + chunk, every: opts.every ?? 1, filter: opts.filter ?? {} } satisfies Range);
    };
    w.on('message', (r: R) => { merge(r); done++; next(); });
    w.on('error', reject);
    w.on('exit', () => resolve());
    next();
  })));
  return { done, total };
}

export async function serve<R>(job: (sheets: AsyncIterable<any>) => Promise<R>, projection: Record<string, 0 | 1>) {
  if (isMainThread || !workerData?.pool) return;
  const client = await new MongoClient(MONGO, { maxPoolSize: 1 }).connect();
  const col = client.db('sefaria').collection('sheets');
  parentPort!.on('message', async (r: Range | null) => {
    if (!r) { await client.close(); parentPort!.close(); return; }
    const id: any = { $gte: r.from, $lt: r.to };
    if (r.every > 1) id.$mod = [r.every, 0];
    parentPort!.postMessage(await job(col.find({ id, ...r.filter }, { projection, batchSize: 500 })));
  });
}
