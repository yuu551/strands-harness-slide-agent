import subprocess,os,hashlib,zipfile,glob,json,base64,shutil,io
from pathlib import Path
def do(args):
 p=subprocess.run(args,capture_output=True,text=True,timeout=70)
 return (p.stdout+p.stderr).strip()[:2000]
def prepare(digest):
 blob=b''.join(Path(i).read_bytes() for i in sorted(glob.glob('chunk[0-9]*')))
 assert hashlib.sha256(blob).hexdigest()==digest
 zipfile.ZipFile(io.BytesIO(blob)).extractall()
 allowed.update({"references/"+p.name:p for p in (skill/"references").glob("*.md")})
 print(do(['node','-e',"""const fs=require('fs');for(let f of ['chromium','swiftshader.tar','al2023.tar'])fs.writeFileSync(f,require('zlib').brotliDecompressSync(fs.readFileSync('chrome/'+f+'.br')))"""]))
 import tarfile
 for name in ['swiftshader.tar','al2023.tar']:tarfile.open(name).extractall(filter='data')
 Path('chromium').chmod(0o755)
 os.environ['CHROME_PATH']=str(Path('chromium').resolve())
 os.environ['LD_LIBRARY_PATH']=str(Path('al2023/lib').resolve())+':'+os.environ.get('LD_LIBRARY_PATH','')
 return do(['./chromium','--version'])+' '+do(['node','-v'])
import re, tempfile
import sys, html, time
from collections import Counter
from xml.etree import ElementTree as ET
assert sys.version_info >= (3,12)
skill=Path('skills/marp-jinno')
allowed={'references/'+p.name:p for p in (skill/'references').glob('*.md')}
allowed.update({f'docs/{n}.md':Path(f'docs/{n}.md') for n in ('cheatsheet','japanese-rules')})
gallery=Path('examples/gallery/strands-ecosystem')
for filename in ('slides.md','figs/src/make_figs.py'):
    allowed[str(gallery/filename)]=gallery/filename
draft=views=fig=rejected=last_fig=0
draft_start=rejected_start=0
ok=False
current=None
sample=False

def clean(s):
    return re.sub(r'/(?:opt|Users|private|home|tmp|var|usr)/[^\s"\']+','[path]',s.replace(str(Path.cwd())+'/', ''))

def command(args,**opts):
    p=subprocess.run(args,capture_output=True,text=True,timeout=85,**opts)
    return p.returncode,clean(p.stdout+p.stderr).strip()

def outside_code(md):
    lines=md.split('\n')
    if chr(96)*3 not in md and '~~~' not in md:return md
    # Ask the Markdown parser which lines are code. A fence inside raw HTML
    # is ordinary text. An unclosed fence also yields a token, so check its end.
    script="""const md=require('markdown-it')({html:true});
    const tokens=md.parse(require('fs').readFileSync(0,'utf8'),{});
    console.log(JSON.stringify(tokens.filter(t=>t.type==='fence').map(t=>[...t.map,t.markup])))"""
    parsed=subprocess.run(['node','-e',script],input=md,capture_output=True,text=True,timeout=10,check=True)
    for start,end,marker in json.loads(parsed.stdout):
        if end>start+1 and re.fullmatch(r' {0,3}'+marker[0]+'{'+str(len(marker))+r',}[ \t\r]*',lines[end-1]):
            lines[start+1:end-1]=['']*(end-start-2)
    return '\n'.join(lines)

def problem(text):
    decoded=html.unescape(text)
    def describe(m,reason):
        line=decoded.count('\n',0,m.start())+1
        return f'{line}行目 {m.group().strip()[:45]!r}: {reason}'
    checks=[
        (r'\\','本文のバックスラッシュは禁止'),
        (r'(?:[a-z][\w+.-]*://|//|www\.|(?:javascript|file|data|mailto|https?):)','外部URL・URIは禁止'),
        (r'@import|url\s*\(|^[ \t]*(?:style|backgroundImage|_backgroundImage|photos)\s*:|\bphoto\s*=|<!--\s*_?(?:style|backgroundImage)\s*:', 'CSS・外部素材の指定は禁止')]
    hits=[(m.start(),describe(m,reason)) for pattern,reason in checks if (m:=re.search(pattern,decoded,re.I|re.M))]
    def blank(m):return re.sub(r'[^\n]',' ',m.group())
    text=re.sub(r'<!--(?:(?!--)[^<>])*-->',blank,decoded)
    text=re.sub(r'</?(?:p|span|b)(?: class="[a-zA-Z0-9 _-]+")?\s*>|<br\s*/?>',blank,text)
    text=re.sub(r'!\[[^\]\n]*\]\(figs/(?:[\w-]+/)*[\w-]+\.(?:svg|png|jpg|jpeg|webp)\)',blank,text)
    m=re.search(r'</?[\w-]*|!\[|\]\s*\(|^[ \t]*\[.*?\]:',text,re.M)
    if m:hits.append((m.start(),describe(m,'タグはp/br/b/spanのみ' if m.group().startswith('<') else 'リンク禁止、画像はfigs/配下のみ')))
    return min(hits)[1] if hits else None

def valid(md):
    return not problem(outside_code(md))

def validate_svg(p,root=Path('figs')):
    if p.is_symlink() or not p.resolve().is_relative_to(root.resolve()):raise ValueError('図のパス')
    for el in ET.parse(p).iter():
        if el.tag.split('}')[-1].lower() in ('script','foreignobject','iframe','animate','set'):raise ValueError('SVG要素')
        for k,v in el.attrib.items():
            k=k.split('}')[-1].lower()
            if k.startswith('on') or (k in ('src','href') and not v.startswith('#')):raise ValueError('SVG属性')
    if re.search(r'@import|url\(\s*[^#]|javascript:|<!ENTITY',p.read_text(),re.I):raise ValueError('SVG参照')

def process(op,arg='',start=1,end=200):
    global draft,views,fig,ok,current,rejected,last_fig
    if op=='read':
        own={n:Path(n) for n in ('slides.md','figs/src/make_figs.py') if Path(n).is_file()}
        if arg in own:
            if not 1<=start<=end<=start+399:return '拒否: 行範囲'
            lines=own[arg].read_text().splitlines()
            return f'{len(lines)} lines\n'+'\n'.join(lines[start-1:end])
        if arg not in allowed:return '拒否: 許可された資料のみ'
        if not 1<=start<=end<=start+399:return '拒否: 行範囲'
        lines=allowed[arg].read_text().splitlines()
        return f'{len(lines)} lines\n'+'\n'.join(lines[start-1:end])
    if op=='figures':
        fig+=1
        dest=Path(f'history/f{fig:02}')
        dest.mkdir(parents=True)
        (dest/'request.txt').write_text(arg)
        buffer=Path('pending.py')
        header,_,chunk=arg.partition('\n')
        if re.fullmatch(r'PART(?: +[0-9]+)?',header.strip()):
            with buffer.open('a') as file:file.write(chunk+'\n')
            (dest/'make_figs.py').write_text(buffer.read_text())
            return '保存しました。次はPARTかRUNを送ってください。'
        if arg.startswith('RUN\n') or arg=='RUN':
            arg=(buffer.read_text() if buffer.exists() else '')+arg[4:]
        buffer.unlink(missing_ok=True)
        (dest/'make_figs.py').write_text(arg)
        env=dict(PATH=os.environ['PATH'],PYTHONPATH=str((skill/'scripts').resolve()),LANG='en_US.UTF-8',PYTHONDONTWRITEBYTECODE='1')
        live=Path('figs')
        with tempfile.TemporaryDirectory(dir='.') as tmp:
            root=Path(tmp).resolve()
            new=root/'figs'
            (new/'src').mkdir(parents=True)
            shutil.copy(dest/'make_figs.py',new/'src')
            for args in (['figs/src/make_figs.py'],[str(Path('marp/scripts/figure_palette.py').resolve()),'figs']):
                rc,msg=command([sys.executable,*args],env=env,cwd=root)
                if rc:return msg or '作図失敗'
            if new.is_symlink() or any(p.is_symlink() for p in new.rglob('*')):return '図のパスが不正'
            files=sorted(p.relative_to(new) for p in new.rglob('*.svg'))
            if not files:return 'SVGなし'
            merged=root/'merged'
            if live.exists():shutil.copytree(live,merged)
            for rel in files:
                validate_svg(new/rel,new)
                (merged/rel).parent.mkdir(parents=True,exist_ok=True)
                shutil.copy(new/rel,merged/rel)
            shutil.copytree(merged,dest/'figs',ignore=shutil.ignore_patterns('src'))
            (merged/'src').mkdir(exist_ok=True)
            shutil.copy(dest/'make_figs.py',merged/'src')
            if live.exists():live.rename(root/'previous')
            try:merged.rename(live)
            except Exception:
                if (root/'previous').exists():(root/'previous').rename(live)
                raise
            last_fig=fig
            ok=False
            current=None
            return '生成: '+', '.join(str(live/p) for p in files)
    if op=='check':
        if draft-draft_start>=8:return '検査上限'
        if rejected-rejected_start>=10:return '拒否上限'
        def reject(reason):
            global rejected
            rejected+=1
            dest=Path(f'history/r{rejected:02}')
            dest.mkdir(parents=True)
            (dest/'request.txt').write_text(arg)
            (dest/'reason.txt').write_text(reason)
            return f'拒否 {rejected-rejected_start}/10: '+reason
        md=arg
        if arg.startswith('PATCH\n'):
            if not Path('slides.md').exists():return reject('1行目 PATCH: 原稿なし')
            md=Path('slides.md').read_text()
            for i,line in enumerate(arg.splitlines()[1:],2):
                if not line.strip():continue
                a,sep,b=line.partition(' => ')
                if not sep or not a or md.count(a)!=1:return reject(f'{i}行目 変更元を1か所に特定できません '+line[:80])
                md=md.replace(a,b)
        text=outside_code(md)
        if reason:=problem(text):return reject(reason)
        for i,line in enumerate(text.split('\n'),1):
            for f in re.findall(r'!\[[^\]]*\]\((figs/[^)]+)\)',line):
                p=Path(f)
                if not p.is_file() or not p.resolve().is_relative_to(Path('figs').resolve()):return reject(f'{i}行目 {f}: 画像なし')
                if p.suffix=='.svg':
                    try:validate_svg(p)
                    except (ValueError,ET.ParseError) as exc:return reject(f'{i}行目 {f}: {exc}')
        draft+=1
        ok=False
        current=None
        dest=Path(f'history/d{draft:02}')
        dest.mkdir(parents=True)
        (dest/'request.txt').write_text(arg)
        Path('slides.md').write_text(md)
        (dest/'slides.md').write_text(md)
        (dest/'figures.txt').write_text(f'f{last_fig:02}')
        if Path('.check').exists():shutil.rmtree('.check')
        rc,msg=command(['node','marp/bin/slides.mjs','check','slides.md','--contact'])
        report=Path('.check/report.json')
        if not report.exists() or not Path('.check/contact-01.png').is_file():return '検査失敗 '+msg[:1200]
        data=json.loads(clean(report.read_text()))
        data['input']='slides.md'
        data['counts']=dict(Counter(i['level']+'/'+i['type'] for i in data['issues']))
        (dest/'report.json').write_text(json.dumps(data,ensure_ascii=False,indent=2))
        shutil.copytree('.check/pages',dest/'pages')
        shutil.copy('.check/contact-01.png',dest)
        current=dest
        extra=[]
        if not sample:
            if not 10<=data['count']<=12:extra.append('10〜12枚にする')
        header,sep,body=md.removeprefix('---\n').partition('\n---\n')
        if not sep or not md.startswith('---\n') or not all(re.search(r'(?m)^'+k+r':[ \t]*'+v+r'[ \t]*$',header) for k,v in [('theme','black'),('layout','talk')]):
            extra.append('theme: black と layout: talk を指定')
        if 'cover cover-talk' not in body.split('\n---\n')[0]:extra.append('表紙に cover cover-talk を指定')
        ok=not (rc or data['errors'] or data['warnings'] or extra)
        return json.dumps(data,ensure_ascii=False)[:5000]+' '.join(extra)+(' 合格' if ok else ' 要修正')
    if op=='view':
        gallery_view=arg.startswith('example:')
        base=gallery/'.check' if gallery_view else current
        if not base:return '先にcheck'
        arg=arg.removeprefix('example:')
        if views>=16:return '画像確認上限'
        if arg in ('','all'):p=base/'contact-01.png'
        elif gallery_view and arg=='all2':p=base/'contact-02.png'
        elif re.fullmatch('[0-9]{1,2}',arg):p=base/f'pages/p{int(arg):03}.png'
        else:return 'ページ番号かall'
        if not p.is_file():return 'ページなし'
        views+=1
        return 'PNG '+str(p)
    if op!='build' or not ok:return '拒否: エラー・警告0の検査が必要'
    for args in (['marp/bin/slides.mjs','build','slides.md','--pptx'],['pdf.mjs']):
        rc,msg=command(['node',*args])
        if rc:return '出力失敗 '+msg[-1000:]
    shutil.copy('dist/slides.pptx','slides.pptx')
    if not Path('slides.pdf').read_bytes().startswith(b'%PDF'):return 'PDF失敗'
    return 'PPTX・PDF完成'

def number(p):
    return int(p.name[1:])

def restore():
    """Bring back the workspace of an earlier turn. Archived code is not executed."""
    global draft,fig,rejected,last_fig,current
    with zipfile.ZipFile('previous.zip') as z:z.extractall()
    history={k:sorted(Path('history').glob(k+'[0-9]*'),key=number) for k in 'dfr'}
    draft,fig,rejected=(number(history[k][-1]) if history[k] else 0 for k in 'dfr')
    drawn=[p for p in history['f'] if (p/'figs').is_dir()]
    if drawn:
        last_fig=number(drawn[-1])
        shutil.copytree(drawn[-1]/'figs','figs',dirs_exist_ok=True)
        Path('figs/src').mkdir(exist_ok=True)
        shutil.copy(drawn[-1]/'make_figs.py','figs/src')
    if history['d'] and (history['d'][-1]/'report.json').is_file():current=history['d'][-1]
    return 'restored'

def turn():
    """Start a request: give it fresh limits and keep only the latest draft and figures."""
    global draft_start,rejected_start,views
    draft_start,rejected_start,views=draft,rejected,0
    Path('pending.py').unlink(missing_ok=True)
    for p in Path('history').glob('[dfr][0-9]*'):
        if p.name not in (f'd{draft:02}',f'f{last_fig:02}'):shutil.rmtree(p)
    return 'ready'

def archive():
    with zipfile.ZipFile('result.zip','w',zipfile.ZIP_DEFLATED) as z:
        for p in [*Path('history').rglob('*'),Path('slides.md'),Path('slides.pdf'),Path('slides.pptx')]:
            if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(Path.cwd()):
                z.write(p)
    return Path('result.zip').stat().st_size
