// Read-only public output review. Never submit actual customer information.
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {mkdir,readFile} from 'node:fs/promises';
import {join} from 'node:path';
const {chromium,webkit}=await import(pathToFileURL(process.env.REVIEW_PLAYWRIGHT_MODULE).href);
const origin=new URL(process.env.REVIEW_ORIGIN).origin;
assert(/^https:\/\/(?:[a-z0-9-]+\.)?([a-z0-9-]+\.pages\.dev|otomeguri-kaitori\.com)$/.test(origin)||/^http:\/\/127\.0\.0\.1:\d+$/.test(origin),'Unexpected origin');
const pages=['/','/instruments/','/instruments/guitar/','/instruments/electronic-drums/','/instruments/cymbals/','/instruments/pa-speakers/','/manufacturers/','/model-search/','/faq/','/contact/'];
const screenshotDir=process.env.REVIEW_SCREENSHOTS;
if(process.env.REVIEW_CHANGED_PATHS){
 const changed=JSON.parse(await readFile(process.env.REVIEW_CHANGED_PATHS,'utf8'));
 for(const file of changed){
  if(file.endsWith('/index.html')){
   const route='/'+file.slice(0,-10).split('/').map(encodeURIComponent).join('/');
   if(!pages.includes(route))pages.push(route);
  }
 }
}
if(screenshotDir)await mkdir(screenshotDir,{recursive:true});
const screenshots=[];
async function capture(page,route){
 const slug=route==='/'?'home':route.split('/').filter(Boolean).map(x=>x.replace(/[^a-zA-Z0-9_-]/g,'_')).join('__');
 const height=await page.evaluate(()=>document.documentElement.scrollHeight);
 const filename=slug+'-webkit-390';
 if(height<=12000){
  const file=filename+'-full.png';
  await page.screenshot({path:join(screenshotDir,file),fullPage:true,animations:'disabled',timeout:20000});
  screenshots.push({route,file,coverage:'full',height});
 }else{
  for(const [label,pos] of [['top',0],['middle',Math.round(height/2)],['bottom',height]]){
   await page.evaluate(y=>window.scrollTo(0,y),pos);
   const file=filename+'-'+label+'.png';
   await page.screenshot({path:join(screenshotDir,file),animations:'disabled',timeout:20000});
   screenshots.push({route,file,coverage:label,height});
  }
 }
}
let count=0;const failures=[];
for(const [name,engine] of [['Chromium',chromium],['WebKit',webkit]]){
 const browser=await engine.launch({headless:true});
 try{
 for(const width of [320,375,390,430,1280]){
  const mobile=width!==1280, context=await browser.newContext({viewport:{width,height:mobile?844:900},isMobile:mobile,hasTouch:mobile,deviceScaleFactor:1,serviceWorkers:'block'});
  await context.route('**/*',route=>{const q=route.request();return q.url().startsWith(origin+'/')&&['GET','HEAD'].includes(q.method())?route.continue():route.abort()});
  const page=await context.newPage();page.setDefaultTimeout(8000);page.setDefaultNavigationTimeout(20000);
  let errors=[];page.on('pageerror',e=>errors.push(e.message));page.on('response',r=>{if(r.url().startsWith(origin+'/')&&r.status()>=400)errors.push('HTTP '+r.status()+' '+r.url())});
  async function open(route){errors=[];let r=await page.goto(origin+route,{waitUntil:'load'});assert(r?.ok(),'Page not available: '+route);assert.equal(new URL(page.url()).origin,origin);await page.evaluate(()=>document.fonts.ready)}
  for(const route of pages){
   count++;try{
    await open(route);
    const problems=await page.evaluate(async()=>{
     const p=[],r=x=>x.getBoundingClientRect(),shown=x=>!!x&&r(x).width>0&&r(x).height>0;
     if(document.documentElement.scrollWidth>innerWidth+2)p.push('horizontal overflow');
     const robots=(document.querySelector('meta[name="robots"]')?.content||'').toLowerCase().split(',').map(x=>x.trim());
     if(location.pathname==='/contact/' ? !robots.includes('noindex') : (!robots.includes('index')||robots.includes('noindex')))p.push('wrong search policy');
     // Decode every rendered image, including below-the-fold lazy images.
     const images=[...document.images].filter(shown);
     for(const im of images)im.loading='eager';
     await Promise.allSettled(images.map(im=>im.decode()));
     if(images.some(im=>!im.complete||!im.naturalWidth))p.push('image failed');
     for(const grid of document.querySelectorAll('.buyback-category-grid')){
      const cells=[...grid.children].filter(shown);
      for(const cell of cells){
       const card=cell.querySelector('.buyback-category'),credit=cell.querySelector('.licensed-photo-credit');
       if(card&&r(card).bottom>r(cell).bottom+2)p.push('card outside cell');
       // Closed native details may report nonzero descendant geometry even when not rendered.
       // Check the visible summary, then exercise and measure the expanded credit.
       const details=credit?.closest('details');
       if(details&&card){
        const summary=details.querySelector('summary');
        if(!shown(summary)||r(summary).top<r(card).bottom-1||r(summary).bottom>r(cell).bottom+2)p.push('photo credit summary overlaps card or next row');
        const wasOpen=details.open;
        try{
         if(!wasOpen)summary.click();
         if(!details.open||!shown(credit))p.push('photo credit cannot be opened');
         else if(r(card).bottom>r(credit).top+1||r(credit).bottom>r(cell).bottom+2||r(credit).top<r(summary).bottom-1)p.push('expanded photo credit overlaps card or next row');
         if(shown(credit)&&(r(credit).left<r(cell).left-2||r(credit).right>r(cell).right+2))p.push('expanded photo credit outside cell');
        }finally{if(details.open!==wasOpen)summary.click();}
        if(details.open!==wasOpen)p.push('photo credit cannot restore initial state');
       }else if(card&&shown(credit)&&(r(card).bottom>r(credit).top+1||r(credit).bottom>r(cell).bottom+2))p.push('photo credit overlaps card or next row');
      }
      const cta=grid.parentElement.querySelector('.buyback-all-items-cta');
      if(shown(cta)&&cells.some(cell=>r(cell).bottom>r(cta).top+1))p.push('CTA overlaps cards');
     }
     const dock=document.querySelector('.otomeguri-dock');
     if(!shown(dock))p.push('contact navigation missing');
     else{
      if(r(dock).left<-2||r(dock).right>innerWidth+2)p.push('contact navigation outside viewport');
      for(const key of ['phone','line','email']){
       const a=dock.querySelector('[data-dock-slot="'+key+'"]');
       if(!shown(a)||!a.getAttribute('href')?.startsWith('/contact/#'))p.push('invalid contact navigation '+key);
      }
     }
     return [...new Set(p)];
    });
    assert.equal(problems.length,0,problems.join('; '));assert.equal(errors.length,0,errors.join('; '));
    if(screenshotDir&&name==='WebKit'&&width===390)await capture(page,route);
   }catch(e){failures.push(name+' '+width+' '+route+': '+String(e.message).slice(0,500))}
  }
  if(width===375){
   count++;try{
    await open('/');
    const menu=page.locator('.site-nav--mobile summary');await menu.click();assert(await menu.evaluate(el=>el.parentElement.open),'Menu did not open');await menu.click();
    const card=page.locator('#buyback-categories .buyback-category').first();const href=await card.getAttribute('href');
    await Promise.all([page.waitForURL(u=>u.origin===origin&&u.pathname===new URL(href,origin).pathname),card.click()]);await page.goBack();assert.equal(new URL(page.url()).pathname,'/');
    const searchLink=page.locator('.otomeguri-opening a.otomeguri-appraisal[href="/model-search/"]:visible, .otomeguri-shortcuts a[href="/model-search/"]:visible').first();assert(await searchLink.isVisible(),'Visible homepage model-search navigation missing');await searchLink.click();await page.waitForURL(u=>u.pathname==='/model-search/');
    const total=await page.locator('[data-r50-search-item]:visible').count();assert(total>0,'No models');await page.locator('#r50-query').fill('FP-30X');await page.locator('[data-r50-form] button[type=submit]').click();const n=await page.locator('[data-r50-search-item]:visible').count();assert(n>0&&n<total,'Search failed');
    for(const key of ['phone','line','email']){
     await open('/');const a=page.locator('.otomeguri-dock [data-dock-slot="'+key+'"]');const link=await a.getAttribute('href');
     await Promise.all([page.waitForURL(u=>u.origin===origin&&u.pathname==='/contact/'&&u.hash===new URL(link,origin).hash),a.click()]);
     assert(await page.locator(new URL(link,origin).hash).count(),'Missing enquiry anchor');
     assert.equal(await page.locator('a[href^="tel:"],a[href^="mailto:"]').count(),0,'Unapproved real contact');
    }
   }catch(e){failures.push(name+' navigation: '+String(e.message).slice(0,500))}
  }
  await context.close();
 }
 }finally{await browser.close()}
}
console.log(JSON.stringify({origin,checks:count,failures,screenshots,realIphone:false},null,2));
if(failures.length)process.exitCode=1;
