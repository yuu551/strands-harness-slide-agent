"""Invoke exactly one authorized trial. Runtime identifier is read from the stack."""
import base64,datetime,io,json,sys,time,uuid,zipfile,re
from pathlib import Path
import boto3
from botocore.config import Config

from results import key,load_result,files
import tempfile

def recover(session,bucket,dest,request):
    data,raw=load_result(session.client('s3'),bucket,request['run'])
    record={**request,**data}
    record['recovered']=datetime.datetime.now().astimezone().isoformat()
    if raw:
        # Check all entries before writing. An interrupted recovery can safely be repeated.
        contents=list(files(raw))
        for name,body in contents:
            p=dest/name
            if p.resolve().is_relative_to(dest.resolve()) is False:raise ValueError('unsafe destination')
            p.parent.mkdir(parents=True,exist_ok=True)
            if p.exists():
                if p.read_bytes()!=body:raise ValueError('local file differs')
            else:
                with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:f.write(body)
                Path(f.name).replace(p)
    record['complete']=all((dest/f'slides.{s}').is_file() for s in ['pptx','pdf','md']) and any(
        r.get('result')=='PPTX・PDF完成' for r in record.get('trace',[]))
    report=dest/('probe.json' if data.get('probe') else 'trial.json')
    report.write_text(json.dumps(record,ensure_ascii=False,indent=2))
    print(dest.name,record['complete'],record.get('wall'),data.get('sha256','')[:10])

def main(label,mode,*args):
    if not re.fullmatch(r'(?:tuning|H|S|noView|probe)\d+',label):raise ValueError('trial name')
    if mode not in ('run','recover','submit','revise'):raise ValueError('mode')
    dest=Path(label)
    session=boto3.Session(region_name='us-east-1')
    stack=session.client('cloudformation').describe_stacks(StackName='StrandsSlideAgent')['Stacks'][0]
    outputs={v['OutputKey']:v['OutputValue'] for v in stack['Outputs']}
    bucket=outputs['BundleBucket']
    marker=dest/'request.json'
    if mode=='recover':
        return recover(session,bucket,dest,json.loads(marker.read_text()))
    group='S' if label.startswith('S') else 'H'
    account=session.client('sts').get_caller_identity()['Account']
    client=session.client('bedrock-agentcore',config=Config(read_timeout=920,retries={'total_max_attempts':1}))
    extra={}
    if mode=='revise':
        from revision import snapshot
        source,page,instruction=args
        if not re.fullmatch('[HS][0-9]+',source):raise ValueError('source')
        parent=json.loads((Path(source)/'request.json').read_text())['run']
        meta,raw=load_result(session.client('s3'),bucket,parent)
        if not any(t.get('result')=='PPTX・PDF完成' for t in meta['trace']):raise ValueError('incomplete source')
        extra=dict(snapshot=snapshot(raw),parent=parent,page=int(page),instruction=instruction)
    dest.mkdir()
    run_id=label+'-'+uuid.uuid4().hex
    request=dict(label=label,run=run_id,started=datetime.datetime.now().astimezone().isoformat())
    marker.write_text(json.dumps(request,indent=2))
    t=time.monotonic()
    response=client.invoke_agent_runtime(agentRuntimeArn=f"arn:aws:bedrock-agentcore:us-east-1:{account}:runtime/{outputs['RuntimeId']}",
        runtimeSessionId=str(uuid.uuid4()),contentType='application/json',accept='application/json',
        payload=json.dumps(dict(condition=group,view=not label.startswith('noView'),run=run_id,**extra)).encode())
    receipt=json.loads(response['response'].read())
    if receipt.get('run')!=run_id or not receipt.get('stored'):raise ValueError(receipt.get('error','missing receipt'))
    request.update(wall=round(time.monotonic()-t,3),finished=datetime.datetime.now().astimezone().isoformat())
    (dest/'received.tmp').write_text(json.dumps(request,indent=2))
    (dest/'received.tmp').replace(marker)
    if mode in ('run','revise'):recover(session,bucket,dest,request)
    else:print('S3 upload OK',receipt['bytes'])

if __name__=='__main__':
    try:main(sys.argv[1],sys.argv[2] if len(sys.argv)>2 else 'run',*sys.argv[3:])
    except Exception as e:raise SystemExit(type(e).__name__+' (use recover after a lost connection)') from None
