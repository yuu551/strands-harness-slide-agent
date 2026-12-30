"""Cloud hand-off shared by the Runtime and the recovery CLI."""
import base64, hashlib, io, json, os, re, zipfile
from pathlib import Path

def key(run):
    if not re.fullmatch(r'(?:H|noView|tuning|probe|S)\d+-[a-f0-9]{32}',run):
        raise ValueError('invalid run identifier')
    return f'results/{run}.json'

def files(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sum(e.file_size for e in z.infolist())>100_000_000:raise ValueError('archive size')
        seen=set()
        for f in z.namelist():
            if f in seen or not re.fullmatch(r'slides\.(md|pdf|pptx)|history/[dfr]\d+/(?:[\w-]+/)*[\w.-]+\.(?:txt|py|md|svg|json|png)',f):
                raise ValueError('unexpected file')
            seen.add(f)
            body=z.read(f)
            if f.endswith(('.txt','.py','.md','.svg','.json')) and re.search(rb'arn:aws:|/(?:opt|Users|private|home|tmp|var)/|\b\d{12}\b',body):
                raise ValueError('sensitive content')
            yield f,body

def persist(s3,bucket,run,data):
    meta={k:v for k,v in data.items() if k!='archive'}
    def sanitize(v):
        if isinstance(v,str):
            return re.sub(r'arn:aws:[^" ]+|/(?:opt|Users|private|home|tmp|var)/[^\s"]+|\b\d{12}\b','[removed]',v.replace(bucket,'[removed]'))
        if isinstance(v,list):return [sanitize(x) for x in v]
        if isinstance(v,dict):return {k:sanitize(x) for k,x in v.items()}
        return v
    meta=sanitize(meta)
    if data.get('archive'):
        raw=base64.b64decode(data['archive'],validate=True)
        try:
            for f,body in files(raw):
                if bucket.encode() in body:raise ValueError('sensitive content')
            meta.update(archive=data['archive'],sha256=hashlib.sha256(raw).hexdigest())
        except (zipfile.BadZipFile,ValueError) as exc:
            meta['collectionError']=type(exc).__name__
    payload=json.dumps(meta,ensure_ascii=False).encode()
    s3.put_object(Bucket=bucket,Key=key(run),Body=payload,IfNoneMatch='*',
        ContentType='application/json',ServerSideEncryption='AES256',
        ChecksumSHA256=base64.b64encode(hashlib.sha256(payload).digest()).decode())
    return {'run':run,'stored':True,'bytes':len(payload)}

def load_result(s3,bucket,run):
    data=json.loads(s3.get_object(Bucket=bucket,Key=key(run),ChecksumMode='ENABLED')['Body'].read())
    raw=base64.b64decode(data.pop('archive',''),validate=True)
    if raw and hashlib.sha256(raw).hexdigest()!=data.get('sha256'):raise ValueError('archive digest')
    return data,raw
