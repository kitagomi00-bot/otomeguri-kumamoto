"""Create precisely bounded noindex review and indexable production candidates from public B77 artifact."""
from pathlib import Path,PurePosixPath
import zipfile,io,json,hashlib,re,sys,xml.etree.ElementTree as ET
from urllib.parse import urlsplit,urljoin,unquote
from lxml import html
HERE=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
def data(root):return {str(p.relative_to(root)):p.read_bytes() for p in root.rglob('*') if p.is_file()}
def parsed(b):return html.fromstring(b)
def tag_replace(s,expr,new):
 assert len(re.findall(expr,s,re.S))==1
 return re.sub(expr,lambda _:new,s,count=1,flags=re.S)
def write(root,files):
 assert not root.exists()
 for n,b in files.items():
  p=PurePosixPath(n);assert not p.is_absolute() and '..' not in p.parts
  q=root/n;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(b)
def zipread(b):
 with zipfile.ZipFile(io.BytesIO(b)) as z:
  d={}
  for n in z.namelist():
   if n.endswith('/'):continue
   p=PurePosixPath(n);assert not p.is_absolute() and '..' not in p.parts and n not in d
   d[n]=z.read(n)
 return d
def save(root,d):
 with zipfile.ZipFile(root,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
  for n,b in sorted(d.items()):
   zi=zipfile.ZipInfo(n,(2026,12,24,0,0,0));zi.compress_type=zipfile.ZIP_DEFLATED;z.writestr(zi,b,compresslevel=9)
 return sha(root.read_bytes())
def verify(files,region,prod,original):
 expected={n for n in original if n.endswith('.html')}
 actual={n for n in files if n.endswith('.html')}
 assert expected==actual and len(actual)==294
 origin=f'https://{region}.otomeguri-kaitori.com'
 indexes=[]
 pages={n:parsed(files[n]) for n in actual}
 errors=[]
 for n,h in pages.items():
  robots=h.xpath('//meta[@name="robots"]/@content');canon=h.xpath('//link[@rel="canonical"]/@href')
  p='/' if n=='index.html' else '/'+n.removesuffix('index.html')
  if prod and n not in ('404.html','contact/index.html'):
   if robots!=['index, follow, max-image-preview:large'] or canon!=[origin+p]:errors.append((n,'index-policy'))
   indexes.append(origin+p)
  elif prod:
   if len(robots)!=1 or not robots[0].startswith('noindex') or canon:errors.append((n,'noindex-policy'))
  else:
   if robots!=['noindex, nofollow, noarchive'] or canon:errors.append((n,'preview-policy'))
  if len(h.xpath('//h1'))!=1 or len(h.xpath('//title'))!=1:errors.append((n,'title-heading'))
  if n!='404.html' and len(h.xpath('//meta[@name="description"]'))!=1:errors.append((n,'description'))
  ids=h.xpath('//*[@id]/@id')
  if len(ids)!=len(set(ids)):errors.append((n,'duplicate-id'))
  if not set(parsed(original[n]).xpath('//*[@id]/@id'))<=set(ids):errors.append((n,'lost-id'))
  visible=' '.join(h.xpath('//body//text()[not(ancestor::script) and not(ancestor::style)]'))
  if ('北九州市' if region=='kumamoto' else '熊本市') in visible:errors.append((n,'cross-region'))
  if any(x in visible for x in ('貸出先','貸出事業','内部台帳','開発用','非公開制作中','非公開プレビュー','公開不可','制作資料','制作側')):errors.append((n,'internal-copy'))
  if h.xpath('//form[@action and not(@action="" or @action="#")]'):errors.append((n,'intake-form'))
  for href in h.xpath('//a/@href|//img/@src|//link[@rel="stylesheet"]/@href'):
   if re.match(r'^(tel:|mailto:|https?://(?:line\.me|lin\.ee)/)',href,re.I):errors.append((n,'intake-link'))
   u=urlsplit(urljoin('https://site.invalid/'+n,href))
   if u.hostname!='site.invalid':continue
   x=unquote(u.path).lstrip('/');target=x+'index.html' if x.endswith('/') or not x else x
   if target not in files and target+'/index.html' in files:target+='/index.html'
   if target not in files:errors.append((n,'missing-target',href));continue
   if u.fragment and target in pages and unquote(u.fragment) not in set(pages[target].xpath('//*[@id]/@id')):errors.append((n,'missing-fragment',href))
 if prod:
  site=ET.fromstring(files['sitemap.xml'])
  locs=[e.text for e in site.findall('.//{http://www.sitemaps.org/schemas/sitemap/0.9}loc')]
  if len(locs)!=292 or set(locs)!=set(indexes):errors.append(('sitemap','mismatch'))
  if b'Disallow: /' in files['robots.txt'] or b'X-Robots-Tag' in files['_headers']:errors.append(('headers','production blocked'))
 else:
  if 'sitemap.xml' in files or b'Disallow: /' not in files['robots.txt'] or b'X-Robots-Tag: noindex' not in files['_headers']:errors.append(('headers','preview not blocked'))
 if errors:raise ValueError((region,prod,errors[:15],len(errors)))
 return {'html':len(actual),'indexable':len(indexes),'issues':len(errors),'regional_overlays':sum(b'<section class="regional-appraisal-context"' in files[n] for n in actual)}
def main():
 outer=Path(sys.argv[1]);spec=json.loads(Path(sys.argv[2]).read_text());dest=Path(sys.argv[3]);dest.mkdir(exist_ok=True,parents=True)
 # actions/download-artifact extracts the outer artifact, local path can be its intact ZIP instead.
 d=data(outer) if outer.is_dir() else zipread(outer.read_bytes())
 if outer.is_file():assert sha(outer.read_bytes())==spec['artifact_sha256']
 result={}
 for r in ('kumamoto','kitakyushu'):
  q=spec[r];raw=d[f'{r}-noindex-candidate.zip'];assert sha(raw)==q['original_zip_sha256']
  original=zipread(raw);assert sha(d[f'{r}-manifest.json'])==q['manifest_sha256']
  assert {n:sha(b) for n,b in original.items()}==json.loads(d[f'{r}-manifest.json'])['files']
  review=original.copy()
  for n,patch in q['patches'].items():
   assert sha(review[n])==patch['before']
   s=review[n].decode()
   assert 'class="article-appraisal-memo-link"' not in s and len(re.findall(r'<main\b[^>]*>',s))==1
   assert patch['nav'].startswith('<nav class="article-appraisal-memo-link"') and patch['nav'].endswith('</nav>')
   s=re.sub(r'<main\b[^>]*>',lambda x:x.group()+patch['nav'],s,count=1)
   review[n]=s.encode();assert sha(review[n])==patch['after']
  # One distinct stylesheet preserves old CSS bytes/caching. Apply only to existing memo navigation.
  csspath='_astro/otomeguri-article-memo-b78.css'
  css="""/* Memo navigation: readable label, full-sized touch target, no change to article layout rules. */
.article-appraisal-memo-link{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px 14px;box-sizing:border-box;margin:0 0 16px;padding:10px 12px;border:1px solid #e3c8ad;border-radius:12px;background:#fffaf3;color:#4e3527}
.article-appraisal-memo-link>span{font-size:14px;font-weight:600;line-height:1.5}
.article-appraisal-memo-link>a{display:flex;align-items:center;justify-content:space-between;gap:8px;box-sizing:border-box;min-height:44px;max-width:100%;padding:8px 11px;border:1px solid #cda98c;border-radius:8px;background:#fffdf8;color:#873f24;font-size:15px;font-weight:600;line-height:1.5;text-decoration:none;overflow-wrap:anywhere}
@media(max-width:480px){.article-appraisal-memo-link{flex-direction:column;align-items:stretch}.article-appraisal-memo-link>a{width:100%}}
"""
  navpages=[]
  assert csspath not in review
  for n,b in list(review.items()):
   if n.endswith('.html') and b'class="article-appraisal-memo-link"' in b:
    s=b.decode();assert s.count('</head>')==1 and s.count('class="article-appraisal-memo-link"')==1
    review[n]=s.replace('</head>',f'<link rel="stylesheet" href="/{csspath}"></head>',1).encode()
    navpages.append(n)
  assert len(navpages)==211
  review[csspath]=css.encode()
  rr=verify(review,r,False,original)
  write(dest/'preview'/r,review)
  prod=review.copy();origin=f'https://{r}.otomeguri-kaitori.com'
  sitemap=[]
  for n,b in review.items():
   if not n.endswith('.html'):continue
   s=b.decode();old='<meta name="robots" content="noindex, nofollow, noarchive">'
   assert s.count(old)==1
   if n=='404.html':pass
   elif n=='contact/index.html':s=s.replace(old,'<meta name="robots" content="noindex, follow">',1)
   else:
    path='/' if n=='index.html' else '/'+n.removesuffix('index.html')
    url=origin+path;sitemap.append(url)
    s=s.replace(old,'<meta name="robots" content="index, follow, max-image-preview:large"><link rel="canonical" href="'+url+'">',1)
   prod[n]=s.encode()
  prod['_headers']=q['headers'].encode();prod['robots.txt']=q['robots'].encode()
  prod['sitemap.xml']=('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'+''.join('<url><loc>'+u+'</loc></url>\n' for u in sorted(sitemap))+'</urlset>\n').encode()
  assert set(sitemap)==set(q['old_urls'])|{origin+'/guides/regional-sell-or-dispose/'}
  rp=verify(prod,r,True,original)
  assert rr['regional_overlays']==rp['regional_overlays']==8
  write(dest/'production'/r,prod)
  a=save(dest/f'{r}-preview.zip',review);b=save(dest/f'{r}-production.zip',prod)
  manifest={'preview':{n:sha(b) for n,b in review.items()},'production':{n:sha(b) for n,b in prod.items()},'preview_zip_sha256':a,'production_zip_sha256':b}
  (dest/f'{r}-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
  result[r]={'preview':rr,'production':rp,'restored_memos':len(q['patches']),'memo_pages_styled':len(navpages),'preview_zip_sha256':a,'production_zip_sha256':b}
 (dest/'report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
 print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
