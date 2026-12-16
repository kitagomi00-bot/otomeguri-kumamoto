import hashlib,json,os,re,stat,subprocess,sys,zipfile,io
from pathlib import Path,PurePosixPath
def need(x,msg):
    if not x: raise SystemExit(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
region,baseline_file,baseline_sha=sys.argv[1:]
base=Path(baseline_file).read_bytes()
need(sha(base)==baseline_sha,'Baseline mismatch')
control=Path('control')
req=json.loads((control/'preview-batch53/request.json').read_text())
need(req['region']==region and req['approve_preview'] is True and req['approve_production'] is False and req['source_revision']=='788c2527f3cac64959d17ce919c4cd182cf2fc4d','Approval mismatch')
files=sorted((control/'preview-batch53').glob('part-*.bin'))
need(len(files)==8,'Missing delta parts')
delta=b''.join(f.read_bytes() for f in files)
need(sha(delta)==req['delta_sha256'],'Delta mismatch')
def read(raw):
    out={}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for f in z.infolist():
            n=f.filename;p=PurePosixPath(n)
            need(len(out)<20000 and n not in out and not f.is_dir() and len(f.filename)<300 and str(p)==n and not p.is_absolute() and all(re.fullmatch('[A-Za-z0-9_][A-Za-z0-9_.-]*',x) and x not in {'src','data','docs','draft','functions','tests','scripts','fixtures','evidence','node_modules','private'} for x in p.parts),'Unsafe path '+n)
            need(stat.S_IFMT(f.external_attr>>16) in (0,stat.S_IFREG) and f.file_size<=25*1024*1024,'Unsafe member '+n)
            out[n]=z.read(f)
    return out
old=read(base);changes=read(delta)
need(len(old)==501 and all(n.endswith('.html') or n in old or n.startswith(('_astro/','images/')) for n in changes),'Unexpected delta scope')
data={**old,**changes}
expected=json.loads((control/'preview-batch53/manifest.json').read_text())
need(sha((control/'preview-batch53/manifest.json').read_bytes())==req['manifest_sha256'],'Manifest mismatch')
need(expected['source_revision']==req['source_revision'] and expected['region']==region and {n:sha(b) for n,b in data.items()}==expected['files'],'Exact candidate mismatch')
need(len(data)==539 and sum(n.endswith('.html') for n in data)==293 and 'sitemap.xml' not in data,'Unexpected site inventory')
need(data['robots.txt']==b'User-agent: *\nDisallow: /\n' and b'X-Robots-Tag: noindex' in data['_headers'],'Indexing not disabled')
for n,b in data.items():
    if n.endswith('.html'):
        h=b.partition(b'</head>')[0]
        need(h.count(b'<meta name="robots" content="noindex, nofollow, noarchive">')==1 and b'rel="canonical"' not in h,'SEO boundary '+n)
temp=Path(os.environ['RUNNER_TEMP']);shadow=temp/'shadow';shadow.mkdir()
for n,b in data.items():
    if n=='_headers': continue
    f=shadow/n;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b)
for cmd in [['git','init','-q'],['git','add','-f','.'],['git','-c','user.name=review','-c','user.email=review@example.invalid','commit','-qm','Preview-only static output']]:
    subprocess.run(cmd,cwd=shadow,check=True)
rev=subprocess.check_output(['git','rev-parse','HEAD'],cwd=shadow,text=True).strip()
p=temp/'preview'
p.mkdir()
subprocess.run([sys.executable,str(control/'release-tools/stage_public_site.py'),'stage','--source',str(shadow),'--site',str(p/'site'),'--manifest',str(temp/'link-check.json'),'--region',region,'--revision',rev],check=True)
(p/'site'/'_headers').write_bytes(data['_headers'])
actual={f.relative_to(p/'site').as_posix():sha(f.read_bytes()) for f in (p/'site').rglob('*') if f.is_file()}
need(actual==expected['files'],'Staging changed bytes')
(p/'manifest.json').write_text(json.dumps({'region':region,'files':actual},sort_keys=True))
with open(os.environ['GITHUB_OUTPUT'],'a') as f:f.write('revision='+req['source_revision']+'\n')
print('Verified batch 53 preview only:',region,len(data),'files; noindex; no production approval')
