"""Gate an approved search-release ZIP; stage exact bytes, no deploy."""
import hashlib,json,re,stat,sys,zipfile,subprocess
from pathlib import Path,PurePosixPath
from html.parser import HTMLParser
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET
import os
def need(ok,msg):
    if not ok: raise SystemExit(msg)
def sha(x): return hashlib.sha256(x).hexdigest()
region,zip_path,digest,baseline_path,baseline_digest,tools_dir,out=sys.argv[1:]
origin='https://'+region+'.otomeguri-kaitori.com'
root=Path(out); root.mkdir()
site=root/'site';site.mkdir()
shadow=root.parent/'shadow';shadow.mkdir()
roots={'_astro','images','contact','editorial-policy','faq','guide-index','guides','instruments','manufacturers','model-search','models','sell-preparation'}
extensions={'.html','.css','.js','.mjs','.webp','.png','.jpg','.jpeg','.avif','.gif','.svg','.ico','.woff','.woff2'}
special={'index.html','404.html','robots.txt','_headers','sitemap.xml','images/buyback/PHOTO_ATTRIBUTIONS.txt'}
def readzip(path,expected):
    p=Path(path);need(re.fullmatch('[a-f0-9]{64}',expected) and sha(p.read_bytes())==expected,'Wrong ZIP SHA256')
    data={}
    with zipfile.ZipFile(p) as z:
        entries=z.infolist()
        need(0<len(entries)<=20000 and sum(x.file_size for x in entries)<100_000_000,'Archive size')
        for x in entries:
            n=x.filename; q=PurePosixPath(n)
            need(n==str(q) and not q.is_absolute() and all(re.fullmatch('[A-Za-z0-9_][A-Za-z0-9_.-]*',k) and k not in {'src','data','docs','draft','functions','tests','node_modules','scripts','fixtures','evidence'} for k in q.parts),'Unsafe path '+n)
            need(n in special or (len(q.parts)>1 and q.parts[0] in roots and q.suffix.lower() in extensions),'Unapproved file '+n)
            need(n not in data and not x.is_dir() and stat.S_IFMT(x.external_attr>>16) in (0,stat.S_IFREG) and not x.flag_bits&1 and x.file_size<=25*1024*1024,'Unsafe ZIP member '+n)
            data[n]=z.read(x)
    return data
class Head(HTMLParser):
    def __init__(self):
        super().__init__();self.robots=[];self.canonical=[];self.desc=[];self.unsafe=[]
    def handle_starttag(self,t,attrs):
        a=dict(attrs)
        if t=='meta' and a.get('name','').lower()=='robots':self.robots.append(a.get('content',''))
        if t=='meta' and a.get('name','').lower()=='description':self.desc.append(a.get('content',''))
        if t=='meta' and a.get('name','').lower() in {'googlebot','bingbot'}:self.unsafe.append('crawler-specific robots')
        if t=='link' and 'canonical' in (a.get('rel') or '').lower().split():self.canonical.append(a.get('href'))
        if t=='a' and re.match(r'^(?:tel:|mailto:|https?://(?:www\.)?line\.me/)',(a.get('href') or '').strip(),re.I):self.unsafe.append('live contact')
        if t=='form' and (a.get('action') or '').strip():self.unsafe.append('form action')
def route(n):
    return '/' + n[:-10] if n.endswith('index.html') else '/'+n
old=readzip(baseline_path,baseline_digest);data=readzip(zip_path,digest)
need(len(old)==501,'Wrong retained baseline')
need(special<=data.keys(),'Required file missing')
need({n for n in old if n.endswith('.html') or n.startswith('images/')}<=data.keys(),'Existing page/image missing; separate migration required')
need(data['_headers']==b'/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: no-referrer\n','Unexpected HTTP headers')
robots=data['robots.txt'].decode().splitlines()
need(robots==['User-agent: *','Allow: /','','Sitemap: '+origin+'/sitemap.xml'] or robots==['User-agent: *','Disallow:','Sitemap: '+origin+'/sitemap.xml'],'Unexpected robots policy')
expected=set()
for n,raw in sorted(data.items()):
    if n.endswith('.html'):
        text=raw.decode();p=Head();p.feed(text);p.close()
        need(len(p.robots)==1 and not p.unsafe,'Unexpected head/contact '+n)
        directives={d.strip().lower() for d in p.robots[0].split(',')}
        if n in {'404.html','contact/index.html'}:
            need('noindex' in directives and 'index' not in directives and not p.canonical,'Excluded page is indexable '+n)
        else:
            need(n.endswith('index.html') and 'index' in directives and 'follow' in directives and not directives & {'noindex','nofollow','none'} and p.canonical==[origin+route(n)] and len(p.desc)==1 and p.desc[0].strip(),'SEO policy mismatch '+n)
            expected.add(origin+route(n))
        # Use the already proven noindex static-link gate on a separate local-only copy.
        # The actual browser review and deploy use the exact unchanged search ZIP bytes.
        pattern=r'<meta\s+name="robots"\s+content="[^"]*"\s*/?>'
        patched,count=re.subn(pattern,'<meta name="robots" content="noindex, nofollow, noarchive">',text)
        need(count==1,'Unknown robots markup '+n)
        shadow_raw=patched.encode()
    elif n in {'_headers','sitemap.xml'}:shadow_raw=None
    elif n=='robots.txt':shadow_raw=b'User-agent: *\nDisallow: /\n'
    else:shadow_raw=raw
    f=site/n;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(raw)
    if shadow_raw is not None:
        f=shadow/n;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(shadow_raw)
ns='{http://www.sitemaps.org/schemas/sitemap/0.9}'
xml=ET.fromstring(data['sitemap.xml'])
need(xml.tag==ns+'urlset','Bad sitemap')
urls=[x.text for x in xml.findall(ns+'url/'+ns+'loc')]
need(len(urls)==len(expected) and set(urls)==expected,'Sitemap/canonical mismatch')
for cmd in [['git','init','-q'],['git','add','-f','.'],['git','-c','user.name=review','-c','user.email=review@example.invalid','commit','-qm','Temporary link review copy']]:
    subprocess.run(cmd,cwd=shadow,check=True)
revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=shadow,text=True).strip()
subprocess.run([sys.executable,str(Path(tools_dir)/'release-tools/stage_public_site.py'),'stage','--source',str(shadow),'--site',str(root.parent/'link-check'),'--manifest',str(root.parent/'link-check.json'),'--region',region,'--revision',revision],check=True)
(root/'manifest.json').write_text(json.dumps({'region':region,'origin':origin,'zip_sha256':digest,'sitemap_count':len(urls),'files':{n:sha(raw) for n,raw in sorted(data.items())}},indent=2)+'\n')
print('Exact search candidate staged:',region,len(expected),'indexable URLs, no deploy.')
