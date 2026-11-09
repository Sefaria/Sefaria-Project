// @vitest-environment node
import {it,expect,vi} from 'vitest';
import {installInternalApiFetch,withUpstreamHealth} from '../../server/internal-fetch';
it('review: an API search POST gets no server deadline',async()=>{
 const orig=globalThis.fetch;const flag=(globalThis as any).__sefariaFetchPatched;
 const fake=vi.fn(async (_:unknown,init?:RequestInit)=>new Response(JSON.stringify({hasSignal:!!init?.signal})));
 globalThis.fetch=fake as typeof fetch;delete (globalThis as any).__sefariaFetchPatched;
 installInternalApiFetch();
 try{
  await fetch('https://example.test/api/search-wrapper/es8',{method:'POST',body:'{}'});
  expect(fake.mock.calls[0]?.[1]?.signal).toBeUndefined();
  await fetch('https://example.test/api/v3/texts/Genesis.1');
  expect(fake.mock.calls[1]?.[1]?.signal).toBeInstanceOf(AbortSignal);
 }finally{globalThis.fetch=orig;(globalThis as any).__sefariaFetchPatched=flag;}
});

it('review: a 429 response does not mark upstream health failed',async()=>{
 const orig=globalThis.fetch;const flag=(globalThis as any).__sefariaFetchPatched;
 globalThis.fetch=(async()=>new Response('{}',{status:429})) as typeof fetch;delete (globalThis as any).__sefariaFetchPatched;installInternalApiFetch();
 const health={failed:false};
 try{await withUpstreamHealth(health,()=>fetch('https://example.test/api/v3/texts/Genesis.1'));expect(health.failed).toBe(false);}
 finally{globalThis.fetch=orig;(globalThis as any).__sefariaFetchPatched=flag;}
});
