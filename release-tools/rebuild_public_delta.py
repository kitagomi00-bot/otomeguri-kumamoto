"""Reconstruct approved public static baseline plus an explicitly approved static HTML, image and compiled asset delta.
No private checkout, external requests, secrets, build or deployment.
"""
import argparse,hashlib,json,re,stat,zipfile,xml.etree.ElementTree as ET
from pathlib import Path,PurePosixPath
from html.parser import HTMLParser
BASE={
 "kumamoto":("10f1fa8b669f6731b633e4fa7458d6356cb97ad92aeefdb9189139b8966fa892","4e45dd24b7ce28fa83bd4d12c7d53084a034c9f02922a64a8b262c3575da483e"),
 "kitakyushu":("9a59a69a4548ad74d2225be97efe5226ae9aa3d8ca1a2d972bfc1159ac4b98dc","bd2c10c4eaa441d2aed6c2ac8434da390f2fcec748cd08f79f5e97d5d71c821f")}
def sha(x):return hashlib.sha256(x).hexdigest()
def need(x,m):
 if not x:raise SystemExit(m)
def manifest(data):return sha(''.join(f'{sha(v)}  {n}\n' for n,v in sorted(data.items())).encode())
def safe(n):
 p=PurePosixPath(n)
 return str(p)==n and not p.is_absolute() and all(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*',x) and x not in {'src','data','docs','draft','functions','tests','scripts','node_modules','private'} for x in p.parts)
def sitemap(data,origin):
 ns='http://www.sitemaps.org/schemas/sitemap/0.9';ET.register_namespace('',ns)
 root=ET.Element('{'+ns+'}urlset')
 for u in sorted(origin+'/'+n[:-10] for n in data if n.endswith('index.html') and n!='contact/index.html'):
  ET.SubElement(ET.SubElement(root,'{'+ns+'}url'),'{'+ns+'}loc').text=u
 return ET.tostring(root,encoding='utf-8',xml_declaration=True)+b'\n'
def reconstruct(region,baseline):
 zhash,mhash=BASE[region];need(sha(baseline.read_bytes())==zhash,'Wrong baseline ZIP')
 data={}
 with zipfile.ZipFile(baseline) as z:
  need(len(z.infolist())==501 and sum(x.file_size for x in z.infolist())<100_000_000,'Wrong baseline inventory')
  for x in z.infolist():
   n=x.filename
   need(safe(n) and n not in data and not x.is_dir() and stat.S_IFMT(x.external_attr>>16) in (0,stat.S_IFREG) and x.file_size<=25*1024*1024,'Unsafe baseline entry')
   data[n]=z.read(x)
 origin='https://'+region+'.otomeguri-kaitori.com'
 old=b'<meta name="robots" content="noindex, nofollow, noarchive">'
 for n in sorted(data):
  if not n.endswith('.html') or n=='404.html':continue
  h,sep,b=data[n].partition(b'</head>');need(sep and h.count(old)==1,'Unexpected baseline head')
  if n=='contact/index.html':new=b'<meta name="robots" content="noindex, follow">'
  else:
   need(n.endswith('index.html'),'Unexpected route')
   new=('<meta name="robots" content="index, follow, max-image-preview:large"><link rel="canonical" href="'+origin+'/'+n[:-10]+'">').encode()
  data[n]=h.replace(old,new,1)+sep+b
 data['_headers']=b'/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: no-referrer\n'
 data['robots.txt']=('User-agent: *\nAllow: /\n\nSitemap: '+origin+'/sitemap.xml\n').encode()
 data['sitemap.xml']=sitemap(data,origin)
 need(len(data)==502 and manifest(data)==mhash,'Reconstruction differs from independently retained production ZIP bytes')
 return data
PAGE_ROOTS={'instruments','guides','models','manufacturers','model-search','sell-preparation','guide-index','editorial-policy','faq'}
IMAGE_EXT={'.png','.jpg','.jpeg','.webp','.avif','.gif'}
CREDIT='images/buyback/PHOTO_ATTRIBUTIONS.txt'
def image_bytes(n,b):
 ext=PurePosixPath(n).suffix.lower()
 if ext=='.png':return b.startswith(b'\x89PNG\r\n\x1a\n')
 if ext in {'.jpg','.jpeg'}:return b.startswith(b'\xff\xd8\xff')
 if ext=='.webp':return b[:4]==b'RIFF' and b[8:12]==b'WEBP'
 if ext=='.avif':return b[4:8]==b'ftyp' and (b'avif' in b[8:40] or b'avis' in b[8:40])
 if ext=='.gif':return b.startswith((b'GIF87a',b'GIF89a'))
 return False
def apply_delta(data,region,candidate,approved):
 p=candidate/'release-delta.json';need(p.is_file() and not p.is_symlink(),'Missing delta')
 raw=p.read_bytes();need(sha(raw)==approved,'Delta manifest not approved')
 d=json.loads(raw)
 need(set(d)=={'region','baseline_manifest_sha256','approval_ref','updates'} and d['region']==region and d['baseline_manifest_sha256']==BASE[region][1] and isinstance(d['approval_ref'],str) and d['approval_ref'].strip(),'Wrong delta scope')
 changes=d['updates'];need(isinstance(changes,list) and len(changes)<=2000,'Invalid delta list')
 seen=set();images=0;added=0;updated=0
 for u in changes:
  need(isinstance(u,dict) and set(u) in ({'path','old_sha256','new_sha256'},{'path','old_sha256','new_sha256','rights_ref'}),'Unexpected delta fields')
  n=u['path'];need(isinstance(n,str) and safe(n) and n not in seen,'Unsafe or duplicate path')
  q=PurePosixPath(n)
  html=(n=='index.html' or (len(q.parts)>1 and q.parts[0] in PAGE_ROOTS and n.endswith('/index.html')))
  image=len(q.parts)>1 and q.parts[0]=='images' and q.suffix.lower() in IMAGE_EXT
  credit=n==CREDIT
  compiled=len(q.parts)>1 and q.parts[0]=='_astro' and q.suffix.lower() in {'.css','.js','.mjs'}
  need(html or image or credit or compiled,'Unapproved delta path '+n)
  need(re.fullmatch('[a-f0-9]{64}',u['new_sha256'] or ''),'Invalid new hash')
  if n in data:
   need(u['old_sha256']==sha(data[n]),'Old bytes changed '+n)
   updated+=1
  else:
   need(u['old_sha256'] is None and not credit,'New path must have null old hash')
   added+=1
  f=candidate/'release-delta'/n
  need(f.is_file() and all(not (candidate/Path(*f.relative_to(candidate).parts[:i])).is_symlink() for i in range(1,len(f.relative_to(candidate).parts)+1)),'Unsafe replacement')
  b=f.read_bytes();need(sha(b)==u['new_sha256'] and 0<len(b)<=25*1024*1024,'Wrong replacement bytes')
  if image:
   need(isinstance(u.get('rights_ref'),str) and u['rights_ref'].strip() and image_bytes(n,b),'Image format or rights reference missing')
   images+=1
  else:
   b.decode('utf-8');need(len(b)<2_000_000,'Text too large')
   if compiled:
    need(isinstance(u.get('rights_ref'),str) and u['rights_ref'].strip(),'Compiled asset review reference required')
   if credit:
    need(b.startswith(data[n]),'Existing attribution must be retained')
  seen.add(n);data[n]=b
 delta_root=candidate/'release-delta'
 if delta_root.exists():
  need(not delta_root.is_symlink() and all(not f.is_symlink() for f in delta_root.rglob('*')),'Unsafe payload directory')
  need({f.relative_to(delta_root).as_posix() for f in delta_root.rglob('*') if f.is_file()}==seen,'Unexpected or unlisted payload files')
 data['sitemap.xml']=sitemap(data,'https://'+region+'.otomeguri-kaitori.com')
 need(len(data)<=20000 and sum(map(len,data.values()))<100_000_000,'Output size limit')
 print('Delta applied: updated',updated,'added',added,'images',images)
 return len(seen)
def main():
 p=argparse.ArgumentParser();p.add_argument('--region',choices=BASE,required=True);p.add_argument('--baseline',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True);p.add_argument('--delta-sha256',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 data=reconstruct(a.region,a.baseline)
 changed=apply_delta(data,a.region,a.candidate,a.delta_sha256)
 # ZIP_STORED and fixed ZIP metadata give deterministic bytes across runs.
 with zipfile.ZipFile(a.output,'x',compression=zipfile.ZIP_STORED) as z:
  for n,b in sorted(data.items()):
   info=zipfile.ZipInfo(n,(2026,12,14,0,0,0));info.create_system=3;info.external_attr=0o100644<<16;z.writestr(info,b)
 print('BASELINE EXACT MATCH; changed files:',changed,'files:',len(data),'ZIP SHA256:',sha(a.output.read_bytes()),'file manifest SHA256:',manifest(data))
if __name__=='__main__':main()
