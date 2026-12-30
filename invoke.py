# /// script
# requires-python = ">=3.14"
# dependencies = ["boto3==1.45.7"]
# ///
"""Ask the deployed agent for slides, or continue an earlier session."""
import argparse, json, sys, uuid
from pathlib import Path

import boto3
from botocore.config import Config

from results import files, load, session, turns

REGION='us-east-1'

def fetch(s3,bucket,sid,turn):
    """Save one turn under output/<session>/<turn>/ and describe it."""
    data,raw=load(s3,bucket,sid,turn)
    dest=Path('output')/sid/str(turn)
    dest.mkdir(parents=True,exist_ok=True)
    for name,body in files(raw) if raw else ():
        # Without a new build, the PDF and PPTX in the workspace are from an earlier turn.
        if name in ('slides.pdf','slides.pptx') and not data.get('built'):continue
        path=dest/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(body)
    (dest/'trial.json').write_text(json.dumps(data,ensure_ascii=False,indent=2))
    if data.get('answer'):print('\n'+data['answer'].strip())
    if data.get('error') or data.get('limit'):print('\n途中で止まりました:',data.get('error') or data['limit'])
    print('\n完成:' if data.get('built') else '\nPDFは書き出していません。記録:',dest/('slides.pdf' if data.get('built') else 'trial.json'))
    print(f"続きを頼む: uv run invoke.py --session {sid} '直したいこと'")

def main(argv=None):
    p=argparse.ArgumentParser(description='スライドを作る。--session を付けると続きから直す。')
    p.add_argument('prompt',nargs='?',help='作りたいスライド、または直したいこと')
    p.add_argument('--session',metavar='ID',help='続きを頼むセッションID')
    p.add_argument('--model',choices=['haiku','sonnet'],help='省略時は haiku。続きでは前回と同じモデル')
    p.add_argument('--fetch',action='store_true',help='依頼せずに、保存済みの最新の結果を取得する')
    a=p.parse_args(argv)
    if a.fetch and (not a.session or a.prompt):p.error('--fetch は --session と一緒に、依頼文なしで使います')
    if not a.fetch and not (a.prompt or '').strip():p.error('依頼文を指定してください')
    if len(a.prompt or '')>2000:p.error('依頼文は2000文字までです')
    try:sid=session(a.session or str(uuid.uuid4()))
    except ValueError:p.error('セッションIDの形式が違います')

    aws=boto3.Session(region_name=REGION)
    stack=aws.client('cloudformation').describe_stacks(StackName='StrandsSlideAgent')['Stacks'][0]
    out={v['OutputKey']:v['OutputValue'] for v in stack['Outputs']}
    s3,bucket=aws.client('s3'),out['BundleBucket']
    if a.session:
        saved=turns(s3,bucket,sid)
        if not saved:p.error('このセッションの結果は保存されていません')
        if a.fetch:return fetch(s3,bucket,sid,saved[-1])

    print('セッションID:',sid,flush=True)
    print('作業中です。数分かかることがあります。',flush=True)
    client=aws.client('bedrock-agentcore',config=Config(read_timeout=920,retries={'total_max_attempts':1}))
    request={'prompt':a.prompt.strip()}
    if a.model:request['model']=a.model
    try:
        response=client.invoke_agent_runtime(agentRuntimeArn=out['RuntimeArn'],runtimeSessionId=sid,
            contentType='application/json',accept='application/json',payload=json.dumps(request).encode())
        receipt=json.loads(response['response'].read())
    except Exception as e:
        print(f'応答を受け取れませんでした（{type(e).__name__}）。数分待ってから取得できます:\nuv run invoke.py --session {sid} --fetch')
        return 1
    if 'turn' not in receipt:
        print('エラー:',receipt.get('error'))
        return 1
    fetch(s3,bucket,sid,receipt['turn'])

if __name__=='__main__':sys.exit(main())
