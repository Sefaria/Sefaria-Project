import {createServer} from 'node:http';
import {readFileSync} from 'node:fs';
const root=new URL('./fixtures/api/',import.meta.url);
const map=JSON.parse(readFileSync(new URL('requests.json',root),'utf8'));
const norm=(s)=>{const u=new URL(s,'http://x');const p=[...u.searchParams].sort(([a,av],[b,bv])=>(a+av).localeCompare(b+bv));return decodeURIComponent(u.pathname).replace(/_/g,' ')+(p.length?'?'+new URLSearchParams(p):'');};
const recorded=new Map(Object.entries(map).map(([k,v])=>[norm(k),v]));
createServer(async(req,res)=>{
 res.setHeader('Access-Control-Allow-Origin','*');res.setHeader('content-type','application/json');
 let data;const f=recorded.get(norm(req.url));
 if(f)data=JSON.parse(readFileSync(new URL(f,root),'utf8'));
 else if(req.url.startsWith('/api/remote-config'))data={};
 else if(req.url.startsWith('/api/name/')) data={is_ref:true};
 else if(req.url.startsWith('/api/links/'))data=[];
 else if(req.url.startsWith('/api/related/'))data={links:[],sheets:[],topics:[],manuscripts:[],media:[],guides:[]};
 else if(req.url.startsWith('/api/v3/texts/Genesis')){
  const ref=decodeURIComponent(req.url.split('/api/v3/texts/')[1].split('?')[0]).replace(/_/g,' ');
  data=JSON.parse(readFileSync(new URL('genesis-1/v3-texts.json',root),'utf8'));
  const n=Number(/Genesis (\d+)/.exec(ref)?.[1]||1);
  data.ref=`Genesis ${n}`;data.heRef=`בראשית ${n}`;data.sectionRef=data.ref;data.sections=[n];data.toSections=[n];data.next=`Genesis ${n+1}`;data.prev=n>1?`Genesis ${n-1}`:null;data.spanningRefs=[data.ref];
 }
 else {res.statusCode=404;data={error:'review fixture unavailable: '+req.url};}
 res.end(JSON.stringify(data));
}).listen(3398,'127.0.0.1',()=>console.log('Offline review fixture API ready :3398'));
process.env.PORT='3399';process.env.HOST='127.0.0.1';process.env.PUBLIC_API_ORIGIN='http://127.0.0.1:3398';process.env.SEFARIA_API_ORIGIN='http://127.0.0.1:3398';process.env.PUBLIC_SITE_ORIGIN='';process.env.NODE_ENV='production';
await import('./server/index.mjs');
