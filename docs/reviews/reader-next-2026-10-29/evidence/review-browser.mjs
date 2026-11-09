import {chromium} from 'playwright';
const browser=await chromium.launch({headless:true});const page=await browser.newPage({viewport:{width:1440,height:900}});
page.on('pageerror',e=>console.log('PAGE ERROR',e.message));
await page.goto('http://127.0.0.1:3399/Genesis.1?lang=en&p2=Genesis.2&lang2=en');
await page.waitForSelector('html[data-hydrated=true]');
await page.locator('[data-reader-scroller]').nth(1).evaluate(e=>e.__reviewMark=42);
console.log('initial panels',await page.locator('[data-panel-id]').count());
await page.locator('[data-panel-id=p1]').getByRole('button',{name:'Close this text'}).click();
await page.waitForTimeout(500);
console.log('after close',page.url(),'mark',await page.locator('[data-reader-scroller]').first().evaluate(e=>e.__reviewMark));
await page.locator('[role=group][data-ref="Genesis 2:1"]').click();await page.waitForTimeout(500);
console.log('after segment open',page.url(),'mark',await page.locator('[data-reader-scroller]').first().evaluate(e=>e.__reviewMark));
await page.locator('[data-reader-scroller]').first().evaluate(e=>e.__reviewMark=99);
console.log('aside links',await page.getByRole('complementary').getByRole('link').allTextContents());
await page.getByRole('complementary').getByRole('link',{name:'Translations',exact:true}).click();await page.waitForTimeout(500);
console.log('after sidebar mode',page.url(),'mark',await page.locator('[data-reader-scroller]').first().evaluate(e=>e.__reviewMark));
await page.goto('http://127.0.0.1:3399/Genesis.1?lang=en');await page.waitForSelector('html[data-hydrated=true]');
for(let i=0;i<12;i++){
 await page.locator('[data-reader-scroller]').first().evaluate(e=>{e.scrollTop=e.scrollHeight-900;});
 await page.waitForTimeout(550);
}
console.log('window sections',await page.locator('[data-reader-scroller] section[data-ref]').evaluateAll(es=>es.map(e=>e.dataset.ref)));
await browser.close();
