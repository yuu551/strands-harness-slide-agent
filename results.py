"""Results of each turn in S3. Shared by the Runtime and the CLI."""
import base64, hashlib, io, json, re, zipfile

def session(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}',value):
        raise ValueError('invalid session ID')
    return value

def key(sid,turn):
    return f'results/{session(sid)}/{turn:03}.json'

def files(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sum(e.file_size for e in z.infolist())>100_000_000:raise ValueError('archive size')
        seen=set()
        for f in z.namelist():
            if f in seen or not re.fullmatch(r'slides\.(md|pdf|pptx)|history/[dfr]\d+/(?:[\w-]+/)*[\w.-]+\.(?:txt|py|md|svg|json|png)',f):
                raise ValueError('unexpected file')
            seen.add(f)
            yield f,z.read(f)

def turns(s3,bucket,sid):
    pages=s3.get_paginator('list_objects_v2').paginate(Bucket=bucket,Prefix=f'results/{session(sid)}/')
    return sorted(int(m[1]) for page in pages for o in page.get('Contents',[])
                  if (m:=re.search(r'/(\d{3,})\.json$',o['Key'])))

def save(s3,bucket,sid,turn,data):
    """Write once, so that an earlier version is never replaced."""
    if data.get('archive'):
        data={**data,'sha256':hashlib.sha256(base64.b64decode(data['archive'],validate=True)).hexdigest()}
    payload=json.dumps(data,ensure_ascii=False).encode()
    s3.put_object(Bucket=bucket,Key=key(sid,turn),Body=payload,IfNoneMatch='*',
        ContentType='application/json',ServerSideEncryption='AES256',
        ChecksumSHA256=base64.b64encode(hashlib.sha256(payload).digest()).decode())

def load(s3,bucket,sid,turn):
    data=json.loads(s3.get_object(Bucket=bucket,Key=key(sid,turn),ChecksumMode='ENABLED')['Body'].read())
    raw=base64.b64decode(data.pop('archive',''),validate=True)
    if raw and hashlib.sha256(raw).hexdigest()!=data.get('sha256'):raise ValueError('archive digest')
    return data,raw
