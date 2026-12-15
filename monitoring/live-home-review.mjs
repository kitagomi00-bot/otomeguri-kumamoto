import {pathToFileURL} from 'node:url';
import fs from 'node:fs/promises';
const {webkit}=await import(pathToFileURL(process.env.REVIEW_PLAYWRIGHT_MODULE).href);
const targets={kumamoto:'https://kumamoto.otomeguri-kaitori.com/',kitakyushu:'https://kitakyushu.otomeguri-kaitori.com/'};
await fs.mkdir('live-home-review',{recursive:true});
const browser=await webkit.launch({headless:true});
let failed=false;
for(const [region,url] of Object.entries(targets)){
  const ctx=await browser.newContext({viewport:{width:390,height:844},deviceScaleFactor:1,isMobile:true,hasTouch:true,locale:'ja-JP',timezoneId:'Asia/Tokyo'});
  try{
    const page=await ctx.newPage();
    const response=await page.goto(url,{waitUntil:'domcontentloaded',timeout:45000});
    if(!response?.ok()||new URL(page.url()).origin!==new URL(url).origin) throw Error('Unexpected live URL or response');
    await page.evaluate(async()=>{await Promise.race([document.fonts.ready,new Promise(r=>setTimeout(r,4000))]);});
    const data=await page.evaluate(()=>{
      const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none';};
      return {title:document.title,url:location.href,viewport:innerHeight,height:document.documentElement.scrollHeight,width:document.documentElement.scrollWidth,
        headings:[...document.querySelectorAll('h1,h2,h3')].filter(visible).map(e=>({tag:e.tagName,text:e.textContent.trim().replace(/\s+/g,' ').slice(0,180),y:Math.round(e.getBoundingClientRect().top+scrollY)})),
        details:[...document.querySelectorAll('details')].map(e=>({open:e.open,label:e.querySelector('summary')?.textContent?.trim().slice(0,160)})),
        visibleText:document.body.innerText.slice(0,24000),canonical:document.querySelector('link[rel=canonical]')?.href};
    });
    data.http=response.status();data.observedAt=new Date().toISOString();
    await fs.writeFile('live-home-review/'+region+'.json',JSON.stringify(data,null,2));
    console.log('LIVE_REPORT '+region+' '+JSON.stringify({...data,visibleText:undefined}));
    // Only public homepage pixels. Output compact chunks for the read-only log retrieval route.
    const stops=[['top',0],['middle',Math.max(0,Math.round(data.height/2-422))],['bottom',Math.max(0,data.height-844)]];
    for(const [label,y] of stops){
      await page.evaluate(v=>scrollTo(0,v),y);
      await page.waitForTimeout(350);
      const jpg=await page.screenshot({type:'jpeg',quality:55,animations:'disabled',path:'live-home-review/'+region+'-'+label+'.jpg'});
      const s=jpg.toString('base64');
      if(s.length<=220000) for(let i=0;i<s.length;i+=3000) console.log('LIVE_JPEG '+region+'-'+label+' '+(i/3000)+' '+s.slice(i,i+3000));
      else console.log('LIVE_JPEG_ARTIFACT_ONLY '+region+'-'+label);
    }
    // Cap very long pages; full screenshot is optional, not a substitute for actual viewport images.
    if(data.height<=24000) await page.screenshot({fullPage:true,type:'jpeg',quality:60,animations:'disabled',path:'live-home-review/'+region+'-full.jpg'});
  }catch(e){failed=true;console.log('LIVE_ERROR '+region+' '+String(e.message).slice(0,500));}
  finally{await ctx.close();}
}
await browser.close();if(failed) process.exitCode=1;
