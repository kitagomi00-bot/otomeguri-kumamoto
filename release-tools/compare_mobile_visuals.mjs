// Compare exact previous approved and candidate static outputs; no network or live site writes.
import assert from 'node:assert/strict';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
const env=process.env, root=env.REVIEW_TOOLS, out=env.VISUAL_OUT;
const {PNG}=createRequire(import.meta.url)(join(root,'pngjs'));
const {default:pixelmatch}=await import(pathToFileURL(join(root,'pixelmatch/index.js')).href);
const {webkit}=await import(pathToFileURL(join(root,'playwright/index.mjs')).href);
const read=async p=>JSON.parse(await readFile(p,'utf8'));
const old=await read(env.VISUAL_OLD_MANIFEST), next=await read(env.VISUAL_NEW_MANIFEST), plan=await read(env.VISUAL_PLAN);
assert.equal(old.region,next.region);assert.equal(plan.region,next.region);
assert.equal(plan.baseline_zip_sha256,old.zip_sha256);assert.equal(plan.candidate_zip_sha256,next.zip_sha256);
const fixed=['/','/instruments/','/instruments/guitar/','/instruments/electronic-drums/','/instruments/cymbals/','/instruments/pa-speakers/','/manufacturers/','/model-search/','/faq/','/contact/'];
const route=f=>f==='index.html'?'/':('/'+f.slice(0,-10).split('/').map(encodeURIComponent).join('/'));
const oldRoutes=new Set(Object.keys(old.files).filter(x=>x.endsWith('index.html')).map(route));
const newRoutes=new Set(Object.keys(next.files).filter(x=>x.endsWith('index.html')).map(route));
const changed=Object.keys(next.files).filter(f=>f.endsWith('index.html')&&old.files[f]!==next.files[f]).map(route);
assert([...oldRoutes].every(r=>newRoutes.has(r)),'Existing route removed');
assert(Array.isArray(plan.allowed_changed_routes));
const allowed=new Map();
for(const item of plan.allowed_changed_routes){
 assert(item&&typeof item.route==='string'&&newRoutes.has(item.route)&&typeof item.reason==='string'&&item.reason.trim()&&!allowed.has(item.route),'Invalid visual change allowance');
 allowed.set(item.route,item.reason);
}
const routes=[...new Set([...fixed,...changed,...allowed.keys()])];
assert(routes.every(r=>newRoutes.has(r)),'Missing required route');
await mkdir(out,{recursive:true});
const oldOrigin='http://127.0.0.1:8766',newOrigin='http://127.0.0.1:8765';
const report={region:next.region,baseline:old.zip_sha256,candidate:next.zip_sha256,viewport:{width:390,height:844},pixelmatchThreshold:0.1,includeAA:false,allowedChangedRoutes:[...allowed],routes:[],failures:[],fixture:null};
function compare(a,b){
 const x=PNG.sync.read(a), y=PNG.sync.read(b);
 const w=Math.max(x.width,y.width), h=Math.max(x.height,y.height);
 function padded(p){const q=new PNG({width:w,height:h});q.data.fill(255);PNG.bitblt(p,q,0,0,p.width,p.height,0,0);return q}
 const p=padded(x),q=padded(y), diff=new PNG({width:w,height:h});
 const pixels=pixelmatch(p.data,q.data,diff.data,w,h,{threshold:0.1,includeAA:false});
 return {pixels,total:w*h,dimensionsChanged:x.width!==y.width||x.height!==y.height,bytes:PNG.sync.write(diff)};
}
const browser=await webkit.launch({headless:true});
async function pageFor(origin,r){
 const context=await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:1,reducedMotion:'reduce',serviceWorkers:'block'});
 await context.route('**/*',r=>{const q=r.request();return q.url().startsWith(origin+'/')&&['GET','HEAD'].includes(q.method())?r.continue():r.abort()});
 const page=await context.newPage();
 try{
 const response=await page.goto(origin+r,{waitUntil:'load',timeout:25000});assert(response?.ok()&&new URL(page.url()).origin===origin,'Page load failure');
 await page.evaluate(async()=>{
  await document.fonts.ready;
  const images=[...document.images].filter(i=>i.getBoundingClientRect().width>0&&i.getBoundingClientRect().height>0);
  for(const i of images)i.loading='eager';
  await Promise.all(images.map(i=>i.decode()));
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
 });
 const height=await page.evaluate(()=>document.documentElement.scrollHeight);
 return {page,context,height};
 }catch(e){await context.close();throw e}
}
async function shot(p,mode){
 if(mode==='full')return p.page.screenshot({fullPage:true,animations:'disabled',timeout:25000});
 const y=mode==='top'?0:mode==='middle'?Math.max(0,(p.height-844)/2):p.height;
 await p.page.evaluate(y=>window.scrollTo({top:y,behavior:'instant'}),y);
 await p.page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
 return p.page.screenshot({animations:'disabled',timeout:25000});
}
try{
 // Actual rendering fixture: same page, then a conspicuous temporary overlay.
 const fixture=await pageFor(oldOrigin,'/');
 try{
  const first=await shot(fixture,'top'), second=await shot(fixture,'top');
  assert.equal(compare(first,second).pixels,0,'Unstable repeat capture');
  await fixture.page.evaluate(()=>{const e=document.createElement('div');e.style.cssText='position:fixed;top:0;left:0;width:120px;height:120px;background:#f0f;z-index:2147483647';document.body.append(e)});
  const altered=await shot(fixture,'top'), result=compare(first,altered);
  assert(result.pixels>1000,'Visible regression fixture was missed');
  report.fixture={unchangedPixels:0,alteredPixels:result.pixels};
  await writeFile(join(out,'fixture-visible-regression.png'),result.bytes);
 }finally{await fixture.context.close()}
 for(const [i,r] of routes.entries()){
  const entry={route:r,allowed:allowed.has(r),reason:allowed.get(r)||null,shots:[]};report.routes.push(entry);
  let a,b;
  try{
   if(oldRoutes.has(r))a=await pageFor(oldOrigin,r);
   b=await pageFor(newOrigin,r);
   const modes=Math.max(a?.height||0,b.height)<=12000?['full']:['top','middle','bottom'];
   entry.coverage=modes;entry.oldHeight=a?.height??null;entry.newHeight=b.height;
   const prefix=String(i+1).padStart(3,'0')+'-'+(r==='/'?'home':r.replace(/[^a-zA-Z0-9_-]/g,'_').slice(0,100));
   for(const mode of modes){
    const after=await shot(b,mode);await writeFile(join(out,prefix+'-'+mode+'-after.png'),after);
    if(!a){entry.shots.push({mode,newRoute:true});continue}
    const before=await shot(a,mode);await writeFile(join(out,prefix+'-'+mode+'-before.png'),before);
    const d=compare(before,after);
    entry.shots.push({mode,pixels:d.pixels,total:d.total,dimensionsChanged:d.dimensionsChanged});
    if(d.pixels||d.dimensionsChanged)await writeFile(join(out,prefix+'-'+mode+'-diff.png'),d.bytes);
   }
   entry.changed=!a||a.height!==b.height||entry.shots.some(s=>s.pixels>0||s.dimensionsChanged);
   if(entry.changed&&!entry.allowed)report.failures.push('Unexpected visual change: '+r);
  }catch(e){report.failures.push(r+': '+String(e.message).slice(0,300))}
  finally{if(a)await a.context.close();if(b)await b.context.close()}
 }
}catch(e){report.failures.push('Fixture/comparison failed: '+String(e.message).slice(0,300))}
finally{await browser.close();await writeFile(join(out,'visual-report.json'),JSON.stringify(report,null,2)+'\n')}
console.log(JSON.stringify(report,null,2));
if(report.failures.length)process.exitCode=1;
