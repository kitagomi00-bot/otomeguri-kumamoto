#!/usr/bin/env python3
"""Public static-output gate. No private checkout, build, real enquiry or DNS change."""
import argparse, concurrent.futures, hashlib, json, re, shutil, subprocess, time
from pathlib import Path, PurePosixPath
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, unquote, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOTS={'_astro','images','contact','editorial-policy','faq','guide-index','guides','instruments','manufacturers','model-search','models','sell-preparation'}
ROOT_FILES={'index.html','404.html','robots.txt','favicon.ico'}
EXT={'.html','.css','.js','.mjs','.webp','.png','.jpg','.jpeg','.avif','.gif','.svg','.ico','.woff','.woff2','.txt'}
SKIP={'.nojekyll','CNAME'}
CSS_URL=re.compile(r"url\(\s*(?:\"([^\"]*)\"|'([^']*)'|([^)\s]+))\s*\)",re.I)
def css_refs(body):
    return [next(x for x in m.groups() if x is not None) for m in CSS_URL.finditer(body)]
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def need(ok,msg):
    if not ok: raise SystemExit(msg)
def route(name):
    if name=='index.html': return '/'
    if name.endswith('/index.html'): return '/'+name[:-10]
    if name.endswith('.html'): return '/'+name[:-5]
    return '/'+name
class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids=set(); self.refs=[]; self.errors=[]; self.noindex=False; self.in_style=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if a.get('id'):
            if a['id'] in self.ids: self.errors.append('duplicate id '+a['id'])
            self.ids.add(a['id'])
        if tag=='base': self.errors.append('base element')
        if tag=='meta' and (a.get('name') or '').lower()=='robots':
            self.noindex='noindex' in (a.get('content') or '').lower().replace(' ','').split(',')
        if tag=='meta' and (a.get('http-equiv') or '').lower()=='refresh': self.errors.append('meta refresh')
        if tag=='form' and a.get('action'): self.errors.append('form external action')
        for key in ('href','src','poster','action','data-src'):
            if a.get(key): self.refs.append(a[key])
        if a.get('srcset') and not a['srcset'].startswith('data:'):
            self.refs.extend(x.strip().split()[0] for x in a['srcset'].split(',') if x.strip())
        if a.get('style'): self.refs.extend(css_refs(a['style']))
        if tag=='style': self.in_style=True
    def handle_endtag(self,tag):
        if tag=='style': self.in_style=False
    def handle_data(self,data):
        if self.in_style: self.refs.extend(css_refs(data))
def stage(args):
    source=Path(args.source).resolve(strict=True); dest=Path(args.site).resolve()
    need(not dest.exists(),'Output must not exist')
    need(re.fullmatch(r'[a-f0-9]{40}',args.revision),'Invalid approved commit')
    actual=subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()
    need(actual==args.revision,'Checkout does not match approved commit')
    rows=subprocess.check_output(['git','-C',str(source),'ls-tree','-r','-z','--full-tree','HEAD']).split(b'\0')
    entries={}
    for row in rows:
        if not row: continue
        info,raw=row.split(b'\t',1); mode,kind,oid=info.decode().split()
        name=raw.decode('utf-8'); p=PurePosixPath(name)
        need(kind=='blob' and mode=='100644','Nonregular tracked file: '+name)
        if name in SKIP: continue
        need(not p.is_absolute() and str(p)==name and all(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*',part) for part in p.parts),'Unexpected path: '+name)
        need((name in ROOT_FILES or len(p.parts)>1 and p.parts[0] in ROOTS) and p.suffix.lower() in EXT,'Unapproved output path: '+name)
        need(not any(x in {'src','data','docs','evidence','fixtures','tests','node_modules','functions'} for x in p.parts[:-1]),'Internal path: '+name)
        f=source/name
        need(f.is_file() and not f.is_symlink() and all(not (source/PurePosixPath(*p.parts[:i])).is_symlink() for i in range(1,len(p.parts)+1)),'Unsafe file: '+name)
        need(f.stat().st_size<=25*1024*1024,'File exceeds Pages limit: '+name)
        entries[name]=f
    need(0<len(entries)<=20000,'Pages file count limit')
    need({'index.html','404.html','robots.txt','contact/index.html','instruments/index.html','model-search/index.html'}<=entries.keys(),'Required public paths absent')
    need(entries['robots.txt'].read_text().strip()=='User-agent: *\nDisallow: /','Robots policy changed: requires separate approval')
    pages={}; errors=[]
    region='熊本市' if args.region=='kumamoto' else '北九州市'
    foreign='北九州市' if args.region=='kumamoto' else '熊本市'
    for name,f in entries.items():
        if f.suffix.lower()=='.html':
            p=Page(); body=f.read_text(encoding='utf-8');p.feed(body);p.close();pages[name]=p
            if not p.noindex: errors.append(name+': missing noindex')
            if foreign in body: errors.append(name+': foreign city')
            errors.extend(name+': '+x for x in p.errors)
    need(len(pages)>=293,'Missing existing public pages')
    home=entries['index.html'].read_text(encoding='utf-8')
    need(region+'の楽器買取' in home and foreign not in home,'Regional home mismatch')
    need({'appraisal-steps','phone-intake','line-intake','email-intake'}<=pages['contact/index.html'].ids,'Missing contact anchors')
    hosts={'kumamoto.otomeguri-kaitori.com','kitakyushu.otomeguri-kaitori.com'}
    own=args.region+'.otomeguri-kaitori.com'
    checked=0
    def check_ref(name,ref):
        nonlocal checked
        if not ref or ref.startswith(('data:','blob:')): return
        try: u=urlsplit(urljoin('https://site.invalid'+route(name),ref))
        except ValueError: errors.append(name+': malformed ref');return
        if u.scheme in {'tel','mailto','javascript'}:
            errors.append(name+': live/unsafe link '+ref);return
        if u.netloc in hosts and u.netloc!=own:
            errors.append(name+': cross-region '+ref);return
        if u.scheme!='https' or u.netloc not in {'site.invalid',own}: return
        checked+=1
        target=unquote(u.path).lstrip('/')
        options=[target+'index.html'] if not target or target.endswith('/') else [target,target+'/index.html',target+'.html']
        found=[x for x in options if x in entries]
        if not found: errors.append(name+': missing '+ref)
        elif u.fragment and any(x in pages for x in found) and not any(unquote(u.fragment) in pages[x].ids for x in found if x in pages):
            errors.append(name+': missing anchor '+ref)
    for name,p in pages.items():
        for ref in p.refs: check_ref(name,ref)
    for name,f in entries.items():
        if name.endswith('.css'):
            for ref in css_refs(f.read_text(encoding='utf-8')): check_ref(name,ref)
    if errors:
        print('\n'.join(errors[:150]));raise SystemExit(f'{len(errors)} static errors; do not deploy')
    dest.mkdir(parents=True)
    hashes={}
    for name,f in sorted(entries.items()):
        out=dest/name;out.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,out)
        hashes[name]=digest(out)
        need(hashes[name]==digest(f),'Copy changed bytes: '+name)
    Path(args.manifest).write_text(json.dumps({'region':args.region,'revision':actual,'files':hashes},indent=2)+'\n')
    print(json.dumps({'revision':actual,'html':len(pages),'files':len(entries),'references':checked,'bytes':sum(x.stat().st_size for x in entries.values()),'output':str(dest),'site_changed':False},ensure_ascii=False))
def verify(args):
    m=json.loads(Path(args.manifest).read_text()); origin=args.origin.rstrip('/')
    u=urlsplit(origin)
    need(u.scheme=='https' and not u.path and not u.query and not u.fragment and u.netloc==u.hostname and
         (u.hostname==m['region']+'.otomeguri-kaitori.com' or re.fullmatch(r'(?:migration-review\.)?[a-z0-9-]+\.pages\.dev',u.hostname or '')),'Unexpected remote origin')
    def get(name,expected):
        target=origin+quote(route(name),safe='/')
        try:
            try: response=urlopen(Request(target,headers={'Accept-Encoding':'identity','User-Agent':'Otomeguri-release-check/1.0'}),timeout=25)
            except HTTPError as e:
                if name!='404.html' or e.code!=404: raise
                response=e
            with response as r:
                if urlsplit(r.geturl()).netloc!=u.netloc: raise ValueError('Unexpected redirect host')
                data=r.read(25*1024*1024+1)
                if hashlib.sha256(data).hexdigest()!=expected: raise ValueError('Bytes differ from approved output')
                content_type=r.headers.get('Content-Type','').lower()
                if name.endswith('.html') and 'text/html' not in content_type: raise ValueError('Invalid HTML type')
                if name.endswith('.css') and 'text/css' not in content_type: raise ValueError('Invalid CSS type')
                if name.endswith(('.webp','.png','.jpg','.jpeg','.gif','.svg','.avif')) and not content_type.startswith('image/'): raise ValueError('Invalid image type')
            return None
        except Exception as e: return name+': '+str(e)
    first=None
    for attempt in range(6):
        first=get('index.html',m['files']['index.html'])
        if not first: break
        time.sleep(10)
    need(not first,'Remote home not ready: '+str(first))
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        errors=[x for x in pool.map(lambda v:get(*v),m['files'].items()) if x]
    if errors: print('\n'.join(errors[:100]));raise SystemExit(f'{len(errors)} remote mismatches')
    print('Remote exact file verification passed:',origin,len(m['files']),m['revision'])
if __name__=='__main__':
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='task',required=True)
    s=sub.add_parser('stage')
    for name in ('source','site','manifest','revision'): s.add_argument('--'+name,required=True)
    s.add_argument('--region',choices=['kumamoto','kitakyushu'],required=True)
    v=sub.add_parser('verify-remote');v.add_argument('--manifest',required=True);v.add_argument('--origin',required=True)
    a=p.parse_args();stage(a) if a.task=='stage' else verify(a)
