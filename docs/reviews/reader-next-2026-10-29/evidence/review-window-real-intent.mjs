import {chromium} from 'playwright';
const b=await chromium.launch({headless:true});const p=await b.newPage({viewport:{width:1440,height:900}});
await p.goto('http://127.0.0.1:3399/Genesis.1?lang=en');await p.waitForSelector('html[data-hydrated=true]');
for(let i=0;i<18;i++){
 await p.locator('[data-reader-scroller]').evaluate(e=>{window.dispatchEvent(new WheelEvent('wheel',{deltaY:2000}));e.scrollTop=e.scrollHeight-500;});
 await p.waitForTimeout(650);
 if(i%4===0)console.log(i,p.url(),await p.locator('[data-reader-scroller] section[data-ref]').evaluateAll(es=>es.map(e=>e.dataset.ref)));
}
console.log('final',p.url(),await p.locator('[data-reader-scroller] section[data-ref]').evaluateAll(es=>es.map(e=>e.dataset.ref)));
await b.close();
