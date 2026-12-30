# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Run from the sample directory with uv run pack.py KIT DEPS CHROME RUNTIME OUT."""
from pathlib import Path
import sys,subprocess,json,hashlib,zipfile,email,importlib.metadata as md
kit,deps,chrome,runtime,out=map(Path,sys.argv[1:])
assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=kit,text=True).strip()=='72b3b8cd9b597a76a1f953fa8c36a988e3ebce36'
assert (deps/'pnpm-lock.yaml').read_bytes()==(kit/'pnpm-lock.yaml').read_bytes()
assert hashlib.sha256((chrome/'arm.tar').read_bytes()).hexdigest()=='30000a9cf258b2d933cb2a319325d8625281be2bbf97b239445e5119310a5956'
gallery=Path('examples/gallery/strands-ecosystem')
skill=Path('skills/marp-jinno')
files=subprocess.check_output(['git','ls-files','-z'],cwd=kit).decode().strip('\0').split('\0')
out.mkdir(exist_ok=True,parents=True)
packages=[]
snapshot=out
font=Path('font')
faces=''
for weight in (400,700):
    name=f'jetbrains-mono-latin-{weight}-normal.woff2'
    faces+=f'@font-face {{font-family:"JetBrains Mono";font-weight:{weight};src:url("assets/{name}") format("woff2");}}\n'

def add(z,p,name):
    info=zipfile.ZipInfo(str(name))
    info.compress_type=zipfile.ZIP_STORED if p.suffix=='.br' else zipfile.ZIP_DEFLATED
    data=p.read_bytes()
    if str(name)=='marp/themes/petrol.css':
        assert data.count(b'"SF Mono",')==2
        data=data.replace(b'"SF Mono",',b'"JetBrains Mono", "SF Mono",')+b'\n'+faces.encode()
    z.writestr(info,data)
def record(kind,name,version,license):
    packages.append([kind,name,version,str(license).splitlines()[0][:150]])
for d in md.distributions(path=[str(runtime)]):
    m=d.metadata
    license=m.get('License-Expression') or m.get('License') or next((c.split(' :: ')[-1] for c in m.get_all('Classifier',[]) if c.startswith('License ::') and not c.endswith('OSI Approved')),'要確認')
    record('Python',m['Name'],d.version,license)
with zipfile.ZipFile(out/'runtime-v1.zip','w') as z:
    for f in ('app.py','fetch.py','results.py'):add(z,Path(f),f)
    for p in sorted(runtime.rglob('*')):
        rel=p.relative_to(runtime)
        if p.is_file() and rel.parts[0]!='bin' and '__pycache__' not in rel.parts and not rel.parts[0].startswith('.'):add(z,p,rel)
with zipfile.ZipFile(out/'bundle-skill.zip','w') as z:
    for f in ('runner.py','prompt.txt'):add(z,Path(f),f)
    for f in files:
        if Path(f).is_relative_to(skill):add(z,kit/f,f)
with zipfile.ZipFile(out/'bundle-kit.zip','w') as z:
    for f in files:
        if f.startswith(('marp/',str(skill)+'/',str(gallery)+'/')) or f in ['docs/cheatsheet.md','docs/japanese-rules.md','LICENSE','THIRD_PARTY_NOTICES.md','package.json','pnpm-lock.yaml','.marprc.yml']:
            add(z,kit/f,f)
    for p in sorted((kit/gallery/'.check').rglob('*.png')):add(z,p,p.relative_to(kit))
    for p in sorted(font.iterdir()):
        add(z,p,'marp/themes/assets/'+('JetBrainsMono-OFL.txt' if p.name=='LICENSE' else p.name))
    add(z,Path('pdf.mjs'),'pdf.mjs')
    for f in ['al2023.tar.br','swiftshader.tar.br','chromium.br']:add(z,chrome/f,'chrome/'+f)
    modules=deps/'node_modules'
    todo=[(modules,name) for name in ['@marp-team/marp-core','markdown-it-container','lucide','jszip','pptxgenjs','playwright-core']]
    seen=set()
    while todo:
        root,name=todo.pop()
        while not (root/name/'package.json').is_file():
            if root==modules:raise RuntimeError(name)
            root=root.parent
        pkg=root/name
        if pkg in seen:continue
        seen.add(pkg)
        meta=json.loads((pkg/'package.json').read_text())
        record('Node',name,meta['version'],meta.get('license','要確認'))
        todo.extend((pkg/'node_modules',n) for n in meta.get('dependencies',{}))
        for p in sorted(pkg.rglob('*')):
            if p.is_file() and 'node_modules' not in p.relative_to(pkg).parts:add(z,p,p.relative_to(deps))
    assert len([s for s in z.namelist() if '/.check/pages/' in s])==59
record('Font','JetBrains Mono latin 400/700 (@fontsource 5.2.5)','2.211','SIL OFL 1.1')
record('Kit','jinno-slide-kit','72b3b8c','MIT')
record('Font','Noto Sans JP 400/450/700','2.004-H2','SIL OFL 1.1')
record('Browser','Sparticuz/chromium arm64 pack','158.0.1','Chromium BSD + third-party licenses')
(snapshot/'packages.tsv').write_text('type\tpackage\tversion\tlicense\n'+''.join('\t'.join(r)+'\n' for r in sorted(packages)))
summary={}
for p in sorted(out.glob('*.zip')):
    with zipfile.ZipFile(p) as z:
        assert z.testzip() is None
        summary[p.name]=dict(bytes=p.stat().st_size,count=len(z.namelist()),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
        if p.name!='runtime-v1.zip':
            for s in files:
                if s.startswith(str(skill)+'/'):assert z.read(s)==(kit/s).read_bytes()
(snapshot/'bundles.json').write_text(json.dumps(summary,indent=2))
print(summary)
