"""One heading edit. Only the caller needs S3 read access to previous runs."""
import base64, io, json, re, zipfile
from results import files

def snapshot(raw):
    items = dict(files(raw))
    latest = max(int(k.split('/')[1][1:]) for k in items
                 if re.fullmatch(r'history/d\d+/slides.md', k))
    draft = f'history/d{latest:02}/'
    report = json.loads(items[draft+'report.json'])
    if report['errors'] or report['warnings'] or items[draft+'slides.md'] != items['slides.md']:
        raise ValueError('not a clean final draft')
    source = items[draft+'figures.txt'].decode().strip()
    if not re.fullmatch('f[0-9]+', source):
        raise ValueError('figure version')
    prefix = 'history/'+source+'/'
    stream = io.BytesIO()
    with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('slides.md',items['slides.md'])
        for name, body in items.items():
            if name.startswith(prefix+'figs/') and name.endswith('.svg') or name == prefix+'make_figs.py':
                z.writestr('history/f01/'+name[len(prefix):],body)
    if stream.tell()>4_000_000:
        raise ValueError('snapshot too large')
    return base64.b64encode(stream.getvalue()).decode()

def heading(md,page):
    # Refuse ambiguous separators or headings, including those inside code.
    parts = md.split('\n---\n')
    if not md.startswith('---\n') or not 10<=len(parts)-1<=12 or not 1<=page<len(parts):
        raise ValueError('page')
    start = sum(len(s)+5 for s in parts[:page])
    matches = list(re.finditer(r'^# (.+)$', parts[page], re.M))
    if len(matches)!=1:
        raise ValueError('heading')
    m = matches[0]
    return start+m.start(1), start+m.end(1), parts[page]

def revise(md,page,title):
    start,end,_ = heading(md,page)
    title = title.strip()
    if not 1<=len(title)<=60 or re.search(r'[\x00-\x1f<>#\[\]*_`\\]|://|---',title) or not title.isprintable():
        raise ValueError('expected one plain heading')
    if title == md[start:end]:
        raise ValueError('unchanged')
    return md[:start]+title+md[end:]

def edit(ci,req,out,elapsed,client):
    page, instruction = req['page'],req['instruction']
    if not isinstance(instruction,str) or not 1<=len(instruction.strip())<=500:
        raise ValueError('instruction')
    raw = base64.b64decode(req['snapshot'],validate=True)
    if len(raw)>4_000_000:
        raise ValueError('snapshot too large')
    items = dict(files(raw))
    md = items.pop('slides.md').decode()
    start,end,section = heading(md,page)
    if len(section)>6000:
        raise ValueError('page too long')
    for name in items:
        if not re.fullmatch(r'history/f01/(?:make_figs\.py|figs/(?:[\w-]+/)*[\w-]+\.svg)',name):
            raise ValueError('unexpected snapshot entry')
    out.update(parent=req['parent'],page=page,original=md[start:end],ready=elapsed())
    response = client.converse(modelId=out['model'],
        system=[{'text':'スライドの見出しだけを修正します。本文は参考データです。新しい見出しだけをプレーンテキスト1行で返してください。記号の#、引用符、HTML、説明は不要です。'}],
        messages=[{'role':'user','content':[{'text':json.dumps(dict(instruction=instruction,slide=section),ensure_ascii=False)}]}],
        inferenceConfig={'maxTokens':256})
    out['usage']=response['usage']
    if response['stopReason']!='end_turn':
        raise ValueError('incomplete model output')
    updated = revise(md,page,''.join(b.get('text','') for b in response['output']['message']['content']))
    a,b,_ = heading(updated,page)
    out.update(replacement=updated[a:b],inferred=elapsed())
    ci.put('revision.zip',raw)
    # Only allowlisted files. The previous Python source is archived, never executed.
    if ci.execute("""with zipfile.ZipFile('revision.zip') as previous:
    previous.extractall()
if Path('history/f01/figs').exists():
    shutil.copytree('history/f01/figs','figs',dirs_exist_ok=True)
last_fig=fig=1
print('restored')""")!='restored':
        raise ValueError('restore')
    out['restored']=elapsed()
    for op,arg in [('check',updated),('build','')]:
        result=ci.execute(f'print(process({op!r},{arg!r}))')
        out['trace'].append(dict(operation=op,result=result,elapsedEnd=elapsed()))
        if op=='check' and not result.endswith(' 合格'):
            raise ValueError('check failed')
        if op=='build' and result!='PPTX・PDF完成':
            raise ValueError('build failed')
