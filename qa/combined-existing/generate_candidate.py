"""Public standard-runner generation/assembly, exact static inputs; no production or deployment."""
from pathlib import Path,PurePosixPath
import json,hashlib,zipfile,stat,re,sys
from urllib.parse import urlsplit, unquote, urljoin
from lxml import html
ROOT=Path.cwd()
Q=ROOT/'control/qa/combined-existing'
R=ROOT/'reader'
EXPECTED={'kitakyushu':'9a59a69a4548ad74d2225be97efe5226ae9aa3d8ca1a2d972bfc1159ac4b98dc','kumamoto':'10f1fa8b669f6731b633e4fa7458d6356cb97ad92aeefdb9189139b8966fa892'}
ROB=b'<meta name="robots" content="noindex, nofollow, noarchive">'
HEADER=b'/*\n  X-Robots-Tag: noindex, nofollow, noarchive\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: no-referrer\n'
ROBOTSTXT=b'User-agent: *\nDisallow: /\n'
GUIDE='guides/regional-sell-or-dispose/index.html'
def sha(b):return hashlib.sha256(b).hexdigest()
def safe(n):
 p=PurePosixPath(n)
 return str(p)==n and not p.is_absolute() and not any(x in ('','.','..','.git','.github','node_modules','docs','evidence','spec','fixtures','tests','tenants','operations') for x in p.parts)
def unzip(z):
 with zipfile.ZipFile(z) as zz:
  assert len(zz.infolist())<1500 and sum(x.file_size for x in zz.infolist())<100_000_000
  d={}
  for x in zz.infolist():
   if x.is_dir():continue
   n=x.filename
   assert safe(n) and n not in d and stat.S_IFMT(x.external_attr>>16) in (0,stat.S_IFREG),n
   d[n]=zz.read(x)
 return d
def write(root,data):
 for n,b in data.items():
  f=root/n;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b)
def b53(region):
 repo=ROOT/('public-kk' if region=='kitakyushu' else 'public-k')
 arch=ROOT/('baseline-kk' if region=='kitakyushu' else 'baseline-k')/f'otomeguri_{region}_20261214_review_only.zip'
 assert sha(arch.read_bytes())==EXPECTED[region]
 record=json.loads((Q/'b53-records.json').read_text())[region]
 import io
 delta=b''.join((repo/'preview-batch53'/f'part-{i:02d}.bin').read_bytes() for i in range(8))
 assert sha(delta)==record['request']['delta_sha256']
 files=unzip(arch);files.update(unzip(io.BytesIO(delta)))
 manifest=record['manifest']['files']
 data={n:files[n] for n in manifest}
 assert {n:sha(b) for n,b in data.items()}==manifest
 return repo,data
def prepare():
 z=Q/'reader-source.zip'
 assert sha(z.read_bytes())=='98d08eb8a8c68b9d4fec9e45d6d1307faa6e205ca21e93f85a300c719cd40116'
 files=unzip(z);expected=json.loads((Q/'reader-source-manifest.json').read_text())
 assert {n:sha(b) for n,b in files.items()}==expected
 assert not any(n.startswith('public/') or 'prepared-batch' in n for n in files)
 assert all(n.startswith(('src/','data/','scripts/')) or n in ['.nvmrc','astro.config.mjs','package-lock.json','package.json','tsconfig.json'] for n in files)
 assert not any((b'ghp_' in b or b'-----BEGIN PRIVATE KEY-----' in b) for b in files.values())
 adjustments=(Q/'reader-adjustments.json').read_bytes()
 assert sha(adjustments)=='fba4a972704b86b62828936c0dc1ba437ebceea2f9eb06cf12a9fb1a9c9de5e3'
 for n,change in json.loads(adjustments).items():
  assert n in files and sha(files[n])==change['old'],n
  files[n]=change['new'].encode()
 write(R,files)
 _,a=b53('kumamoto');_,b=b53('kitakyushu')
 def assets(x):return {n:v for n,v in x.items() if n.startswith('images/')}
 assert assets(a)==assets(b)
 write(R/'public',assets(a)|{'_headers':HEADER,'robots.txt':ROBOTSTXT})
 print('Approved public assets:',len(assets(a)),'reader source files:',len(files))
def exact(p,s):
 a=re.findall(p,s,re.S)
 assert len(a)==1,(p,len(a))
 return a[0]
def tag(p,s,b):return s.replace(exact(p,s),exact(p,b),1)
def parsed(b):return html.fromstring(b)
def ids(b):return set(parsed(b).xpath('//*[@id]/@id'))
def assemble(region):
 repo,old=b53(region)
 root=R/'dist'/region
 data={p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob('*') if p.is_file()}
 expected={n for n in old if n.endswith('.html')}
 actual={n for n in data if n.endswith('.html')}
 assert actual==expected|{GUIDE},(region,'route inventory',sorted(actual-expected-{GUIDE}),sorted(expected-actual))
 assert len(actual)==294
 # Exact existing public B74 delta, containing eight vetted B69 regional blocks.
 d=json.loads((repo/'release-delta.json').read_text())
 changes={}
 for item in d['updates']:
  n=item['path'];b=(repo/'release-delta'/n).read_bytes();assert sha(b)==item['new_sha256']
  changes[n]=b
 title=r'<title>[^<]*</title>';desc=r'<meta name="description"[^>]*>'
 regional=r'<section class="regional-appraisal-context".*?</section>'
 style=r'<style>\.regional-appraisal-context\{[^<]*</style>'
 sub=r'(<p\b[^>]*\bclass="otomeguri-subline"[^>]*>)(.*?)(</p>)'
 overlays=[]
 for n,b in changes.items():
  if not n.endswith('.html'):continue
  s=data[n].decode();src=b.decode()
  if re.search(regional,src):
   s=tag(title,s,src);s=tag(desc,s,src)
   assert not re.search(regional,s) and '</main>' in s and '</head>' in s
   s=s.replace('</main>',exact(regional,src)+'</main>',1).replace('</head>',exact(style,src)+'</head>',1)
   overlays.append(n)
  if n=='index.html':
   for p in (title,desc):s=tag(p,s,src)
   a=exact(sub,s);b=exact(sub,src);s=s.replace("".join(a),a[0]+b[1]+a[2],1)
  if n=='models/boss-gt-1000core-buyback-model-guide/index.html':
   s=s.replace('本体寸法920g','本体重量約920g')
   assert '本体寸法920g' not in s
  data[n]=s.encode()
 assert len(overlays)==8
 # Manufacturer identification guide lacked a search-description tag in the reader template.
 n='guides/manufacturer-identification/index.html'
 s=data[n].decode()
 assert not re.search(desc,s) and s.count('</head>')==1
 s=s.replace('</head>','<meta name="description" content="楽器を売る前に、Fender・YAMAHA・Roland・BOSSの型番や製造番号を確認する方法と、状態・付属品・搬出条件の整理ポイントを紹介します。"></head>',1)
 data[n]=s.encode()
 # Preserve all previously referenced public assets, attribution, and old CSS bytes.
 for n,b in old.items():
  if n.startswith('images/') or n.startswith('_astro/'):
   assert n not in data or data[n]==b,n
   data[n]=b
 data['_headers']=HEADER;data['robots.txt']=ROBOTSTXT
 assert 'sitemap.xml' not in data
 problems=[]
 def fail(n,kind):problems.append((n,kind))
 pages={}
 for n in sorted(actual):
  b=data[n];t=parsed(b);pages[n]=t
  robots=t.xpath('//meta[@name="robots"]/@content')
  if robots!=['noindex, nofollow, noarchive'] or t.xpath('//link[@rel="canonical"]'):fail(n,'index-policy')
  if len(t.xpath('//h1'))!=1 or len(t.xpath('//title'))!=1:fail(n,'h1-title')
  if n!='404.html' and len(t.xpath('//meta[@name="description"]'))!=1:fail(n,'description')
  vals=t.xpath('//*[@id]/@id')
  if len(vals)!=len(set(vals)):fail(n,'duplicate-id')
  if n in old and not ids(old[n])<=set(vals):fail(n,'previous-anchor-loss')
  visible=' '.join(t.xpath('//body//text()[not(ancestor::script) and not(ancestor::style)]'))
  local_other='北九州市' if region=='kumamoto' else '熊本市'
  if local_other in visible:fail(n,'foreign-region')
  if any(a in visible for a in ('貸出先','貸出事業','内部台帳','開発用','非公開制作中','非公開プレビュー','公開不可','制作資料','制作側')):fail(n,'internal-visible-copy')
  if t.xpath('//form[@action and not(@action="" or @action="#")]'):fail(n,'form-destination')
  if any(re.match(r'^(tel:|mailto:|https?://(?:line\.me|lin\.ee)/)',h,re.I) for h in t.xpath('//a/@href')):fail(n,'intake-destination')
 for n,t in pages.items():
  base='https://site.invalid/'+n
  for h in t.xpath('//a/@href|//img/@src|//link[@rel="stylesheet"]/@href'):
   u=urlsplit(urljoin(base,h))
   if u.hostname!='site.invalid':continue
   path=unquote(u.path).lstrip('/')
   target=path+'index.html' if path.endswith('/') or not path else path
   if target not in data and target+'/index.html' in data:target+='/index.html'
   if target not in data:fail(n,'missing-internal-link');continue
   if u.fragment and target in pages and unquote(u.fragment) not in set(pages[target].xpath('//*[@id]/@id')):fail(n,'missing-fragment')
 # B55 reader-search structure: 93 existing model rows, no fresh expansion.
 s=data['model-search/index.html'].decode()
 if s.count('参考相場：未掲載')!=93:fail('model-search/index.html','existing-search-row-count')
 if '地域の' not in data['index.html'].decode():fail('index.html','regional-home')
 summary={'region':region,'status':'PASS' if not problems else 'BLOCKED','html_count':len(actual),'old_paths_preserved':expected<=actual,'new_reader_urls':[GUIDE],'new_model_urls':0,'overlay_count':len(overlays),'asset_count':len([n for n in data if n.startswith('images/')]),'problems':sorted(set(problems))}
 dest=ROOT/'result';dest.mkdir(exist_ok=True)
 (dest/f'{region}-report.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
 print(region,'HTML',len(actual),'regional overlay',len(overlays),'issues',len(problems), sorted(set(problems)))
 # Quarantined structural issues may be reviewed from saved noindex output. Never export private/cross-region/intake/index-policy output.
 if any(k in {'index-policy','foreign-region','internal-visible-copy','form-destination','intake-destination'} for _,k in problems):raise SystemExit(1)
 p=dest/(f'{region}-'+('blocked-noindex.zip' if problems else 'noindex-candidate.zip'))
 with zipfile.ZipFile(p,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
  for n,b in sorted(data.items()):z.writestr(n,b)
 (dest/f'{region}-manifest.json').write_text(json.dumps({'archive_sha256':sha(p.read_bytes()),'files':{n:sha(b) for n,b in sorted(data.items())}},indent=2))
 if problems:raise SystemExit(1)
if __name__=='__main__':
 if sys.argv[1]=='prepare':prepare()
 else:assemble(sys.argv[1])
