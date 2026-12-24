"""Read-only browser checks of B78 public-reader candidates. All external network blocked."""
from pathlib import Path
from playwright.sync_api import sync_playwright
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from threading import Thread
from functools import partial
import os,json,sys
here=Path(__file__).resolve().parent
base=Path(sys.argv[1]) if len(sys.argv)>1 else here/'preview'
engine=sys.argv[2] if len(sys.argv)>2 else 'chromium'
class Quiet(SimpleHTTPRequestHandler):
 def log_message(self,*args):pass
paths=['/','/instruments/','/instruments/guitar/','/instruments/classical-guitar/','/instruments/digital-piano-buyback-moving-checks/','/instruments/electronic-drums/','/instruments/pa/','/instruments/mic-preamps/','/instruments/speaker-cabinets/','/model-search/','/models/roland-fp-30x-digital-piano-buyback-model-guide/','/models/boss-gt-1000core-buyback-model-guide/','/guides/regional-sell-or-dispose/','/guides/manufacturer-identification/','/guides/instrument-types/guitar/','/guides/instrument-types/bass/','/guides/instrument-types/drum/','/guides/instrument-types/keys/','/guides/instrument-types/wind/','/guides/comparisons/djm-750mk2-vs-mg12xu-dj-pa-mixer-difference-buyback/','/guides/dj/pioneer-ddj-flx6-gt-buyback/','/guides/wind/yamaha-yfl212-yfl312-buyback/','/guides/effects/boss-rc505mkii-buyback/','/guides/amps/marshall-dsl20cr-dsl40cr-buyback/','/faq/','/contact/']
if os.environ.get('MEMO_ONLY')=='1':
 paths=['/instruments/guitar/','/instruments/digital-piano-buyback-moving-checks/','/instruments/electronic-drums/','/instruments/mic-preamps/','/models/roland-fp-30x-digital-piano-buyback-model-guide/','/models/boss-gt-1000core-buyback-model-guide/','/guides/manufacturer-identification/','/guides/instrument-types/guitar/','/guides/instrument-types/bass/','/guides/instrument-types/drum/','/guides/instrument-types/keys/','/guides/instrument-types/wind/']
out=here/'screens';out.mkdir(exist_ok=True)
rows=[];functional=[]
with sync_playwright() as p:
 browser=p[engine].launch(**({'executable_path':'/usr/bin/chromium','args':['--no-sandbox','--disable-dev-shm-usage']} if engine=='chromium' and Path('/usr/bin/chromium').exists() else {}))
 for region in ('kumamoto','kitakyushu'):
  server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(base/region)));Thread(target=server.serve_forever,daemon=True).start()
  origin=f'http://127.0.0.1:{server.server_port}'
  for width in (320,390):
   ctx=browser.new_context(viewport={'width':width,'height':844},is_mobile=True,has_touch=True,device_scale_factor=1)
   ctx.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
   for path in paths:
    page=ctx.new_page();errors=[];missing=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('response',lambda r:missing.append(r.url.removeprefix(origin)) if r.url.startswith(origin) and r.status>=400 else None)
    try:
     resp=page.goto(origin+path,wait_until='load',timeout=12000)
     page.locator('main').wait_for(timeout=5000)
     page.evaluate("""async()=>{let imgs=[...document.images]; for(let i of imgs)i.loading='eager'; await Promise.race([Promise.all(imgs.map(i=>i.decode().catch(()=>{}))),new Promise(r=>setTimeout(r,2500))]);}""")
     metrics=page.evaluate("""()=>{const sel=s=>document.querySelector(s);const h=sel('main h1'),main=sel('main');const rect=e=>{let r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height}};return {width:innerWidth,scrollWidth:document.documentElement.scrollWidth,heading:h?.innerText,headingRect:h?rect(h):null,mainHeight:Math.round(main.getBoundingClientRect().height),badImages:[...document.images].filter(i=>!i.complete||!i.naturalWidth).map(i=>i.getAttribute('src')),hero:sel('.otomeguri-visual img')?rect(sel('.otomeguri-visual img')):null,categories:sel('#buyback-categories')?rect(sel('#buyback-categories')):null,dock:[...document.querySelectorAll('body *')].filter(e=>getComputedStyle(e).position==='fixed'&&e.getBoundingClientRect().height>=24&&e.getBoundingClientRect().width>=100).map(e=>({class:e.className?.toString(),rect:rect(e),bg:getComputedStyle(e).backgroundColor})).slice(0,10),memo:sel('.article-appraisal-memo-link a')?.getAttribute('href')||null,memoRect:sel('.article-appraisal-memo-link a')?rect(sel('.article-appraisal-memo-link a')):null,memoNavRect:sel('.article-appraisal-memo-link')?rect(sel('.article-appraisal-memo-link')):null,memoDisplay:sel('.article-appraisal-memo-link')?getComputedStyle(sel('.article-appraisal-memo-link')).display:null};}""")
     failures=[]
     if not resp or resp.status!=200:failures.append('http')
     if not metrics['heading'] or not metrics['headingRect'] or metrics['headingRect']['w']<=0:failures.append('heading')
     if metrics['scrollWidth']>width+2:failures.append('horizontal-overflow')
     if metrics['badImages']:failures.append('image')
     if errors:failures.append('javascript')
     if missing:failures.append('local-response')
     if os.environ.get('MEMO_ONLY')=='1':
      t=metrics['memoRect'];nav=metrics['memoNavRect']
      if not t or not nav or metrics['memoDisplay']!='flex' or t['h']<44 or t['x']<nav['x'] or t['x']+t['w']>nav['x']+nav['w']+1 or nav['x']+nav['w']>width+1:failures.append('memo-style')
     rows.append(dict(region=region,width=width,path=path,metrics=metrics,failures=failures,errors=errors,missing=missing))
     if width==390 and path in ['/', '/model-search/','/guides/instrument-types/guitar/','/guides/regional-sell-or-dispose/']:
      page.screenshot(path=str(out/f'{engine}-{region}-{path.strip("/").replace("/","-") or "home"}.png'))
     if width==390 and path=='/model-search/':
      q=page.locator('#r50-query');q.fill('FP-30X');page.locator('form button[type=submit]').click();page.wait_for_timeout(150)
      count=page.locator('#r50-count').inner_text();visible=page.locator('#r50-results li:visible').count()
      text=page.locator('#r50-results').inner_text()
      functional.append({'region':region,'check':'search FP-30X','count':count,'visible':visible,'pass':visible>=1 and visible<93 and 'FP-30X' in text})
     if width==390 and path=='/guides/instrument-types/guitar/':
      a=page.locator('.article-appraisal-memo-link a');a.click();page.wait_for_load_state('domcontentloaded')
      functional.append({'region':region,'check':'memo navigation','url':page.url.removeprefix(origin),'pass':('/contact/?memo=guitar' in page.url and '#appraisal-memo-guitar' in page.url and page.locator('#appraisal-memo-guitar').count()==1)})
    except Exception as e: rows.append(dict(region=region,width=width,path=path,failures=['exception'],exception=str(e)[:400]))
    finally:page.close()
   ctx.close()
  server.shutdown()
 browser.close()
res={'engine':engine,'rows':rows,'functional':functional,'total':len(rows),'failed':sum(bool(x['failures']) for x in rows)}
(here/f'{engine}-qa.json').write_text(json.dumps(res,ensure_ascii=False,indent=2))
print(json.dumps({'total':res['total'],'failed':res['failed'],'failures':[{'region':r['region'],'width':r['width'],'path':r['path'],'failures':r['failures'],'exception':r.get('exception'),'metrics':{k:r.get('metrics',{}).get(k) for k in ('width','scrollWidth','badImages')},'missing':r.get('missing'),'errors':r.get('errors')} for r in rows if r['failures']],'functional':functional},ensure_ascii=False))
