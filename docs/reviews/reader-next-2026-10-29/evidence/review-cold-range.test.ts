import {it,expect} from 'vitest';
import {http,HttpResponse} from 'msw';
import {server} from '../../../test/msw/server';
import {readFixture} from '../../../test/msw/fixtures';
import {makeQueryClient} from '~/lib/cache/query-client';
import {RefIndex} from '~/lib/cache/ref-index';
import {loadReaderPassage,textQueryKey} from './queries';
it('review: cold long-range resolution fetches and caches the complete range before the section cap',async()=>{
 const raw:any=readFixture('genesis-1/v3-texts.json');const requested='Genesis 1:1-10:5';const seen:string[]=[];
 server.use(http.get('https://www.sefaria.org/api/v3/texts/:ref',({params})=>{
  const r=String(params.ref);seen.push(r);
  if(r!==requested)return HttpResponse.json(raw);
  return HttpResponse.json({...raw,ref:requested,sections:['1','1'],toSections:['10','5'],isSpanning:true,spanningRefs:Array.from({length:10},(_,i)=>`Genesis ${i+1}`),versions:raw.versions.map((v:any)=>({...v,text:Array.from({length:10},()=>v.text)}))});
 }));
 const qc=makeQueryClient();await loadReaderPassage(qc,new RefIndex(false),requested);
 expect(seen[0]).toBe(requested);
 expect((qc.getQueryData(textQueryKey(requested,{})) as any).segments.length).toBeGreaterThan(100);
});
