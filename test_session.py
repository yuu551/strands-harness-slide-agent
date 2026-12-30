# /// script
# requires-python = ">=3.14"
# dependencies = ["boto3==1.45.7"]
# ///
"""Local checks for sessions. No AWS access."""
import base64, contextlib, io, json, os, tempfile, unittest, uuid, zipfile
from pathlib import Path
from unittest.mock import patch

import invoke, results

RUNNER=Path(__file__).with_name('runner.py').read_text()

class S3:
    def __init__(self):self.items={}
    def put_object(self,Bucket,Key,Body,IfNoneMatch=None,**_):
        if IfNoneMatch and Key in self.items:raise RuntimeError('PreconditionFailed')
        self.items[Key]=Body
    def get_object(self,Bucket,Key,**_):return {'Body':io.BytesIO(self.items[Key])}
    def get_paginator(self,_):return self
    def paginate(self,Bucket,Prefix):yield {'Contents':[{'Key':k} for k in self.items if k.startswith(Prefix)]}

class Aws:
    def __init__(self,reply):self.s3,self.reply,self.calls=S3(),reply,[]
    def client(self,name,**_):return self.s3 if name=='s3' else self
    def describe_stacks(self,**_):
        return {'Stacks':[{'Outputs':[dict(OutputKey='BundleBucket',OutputValue='b'),dict(OutputKey='RuntimeArn',OutputValue='arn')]}]}
    def invoke_agent_runtime(self,runtimeSessionId,payload,**_):
        self.calls.append((runtimeSessionId,json.loads(payload)))
        return {'response':io.BytesIO(json.dumps(self.reply(self,runtimeSessionId)).encode())}

def archive(**extra):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        for name,text in {'slides.md':'# A','slides.pdf':'%PDF',**extra}.items():z.writestr(name,text)
    return base64.b64encode(b.getvalue()).decode()

class Test(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir,os.getcwd())
        os.chdir(tmp.name)

    def cli(self,aws,*args):
        out=io.StringIO()
        with patch.object(invoke.boto3,'Session',return_value=aws),contextlib.redirect_stdout(out):
            code=invoke.main(list(args))
        return code,out.getvalue()

    def test_new_then_follow_up(self):
        def reply(aws,sid):
            n=len(results.turns(aws.s3,'b',sid))+1
            results.save(aws.s3,'b',sid,n,dict(archive=archive(),built=n==1,answer=f'回答{n}'))
            return dict(session=sid,turn=n)
        aws=Aws(reply)
        _,out=self.cli(aws,'S3の紹介')
        sid=aws.calls[0][0]
        self.assertIn(sid,out)
        self.assertGreaterEqual(len(sid),33)
        self.assertTrue(Path('output',sid,'1','slides.pdf').is_file())
        self.cli(aws,'--session',sid,'3枚目を短く','--model','sonnet')
        self.assertEqual(aws.calls[1],(sid,{'prompt':'3枚目を短く','model':'sonnet'}))
        # The PDF of turn 1 must not be presented as the result of turn 2.
        self.assertFalse(Path('output',sid,'2','slides.pdf').exists())
        _,out=self.cli(aws,'--session',sid,'--fetch')
        self.assertIn('回答2',out)
        self.assertEqual(len(aws.calls),2)

    def test_errors(self):
        aws=Aws(lambda *_:{'error':'処理中'})
        code,out=self.cli(aws,'S3')
        self.assertEqual(code,1)
        self.assertIn('処理中',out)
        for args in ([],['--fetch'],['--session','../x','直して'],['--session',str(uuid.uuid4()),'直して'],['あ'*2001]):
            with self.subTest(args=args[:1]),contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):self.cli(aws,*args)
        self.assertEqual(len(aws.calls),1)

    def test_results_are_write_once_and_checked(self):
        s3,sid=S3(),str(uuid.uuid4())
        results.save(s3,'b',sid,1,{'archive':archive()})
        with self.assertRaises(RuntimeError):results.save(s3,'b',sid,1,{})
        saved=json.loads(s3.items[results.key(sid,1)])
        s3.items[results.key(sid,1)]=json.dumps({**saved,'archive':archive(**{'slides.md':'# B'})}).encode()
        with self.assertRaises(ValueError):results.load(s3,'b',sid,1)
        with self.assertRaises(ValueError):list(results.files(base64.b64decode(archive(**{'../x':''}))))

    def test_workspace_is_restored(self):
        for d in ('d02/pages','d11','f03','f10/figs','f12','r04'):
            Path('history',d).mkdir(parents=True)
            Path('history',d,'request.txt').write_text(d)
        Path('history/d11/report.json').write_text('{}')
        Path('history/f10/figs/a.svg').write_text('<svg/>')
        Path('history/f10/make_figs.py').write_text("raise SystemExit('executed')")
        for n in ('slides.md','slides.pdf','slides.pptx'):Path(n).write_text('x')
        first={}
        exec(RUNNER,first)
        first['archive']()
        raw=Path('result.zip').read_bytes()
        new=Path('new')
        new.mkdir()
        os.chdir(new)
        Path('previous.zip').write_bytes(raw)
        g={}
        exec(RUNNER,g)
        self.assertEqual(g['restore'](),'restored')
        self.assertEqual((g['draft'],g['fig'],g['rejected'],g['last_fig']),(11,12,4,10))
        self.assertEqual(g['turn'](),'ready')
        self.assertEqual((g['draft_start'],g['rejected_start'],g['views']),(11,4,0))
        self.assertEqual(sorted(p.name for p in Path('history').iterdir()),['d11','f10'])
        self.assertIn('executed',g['process']('read','figs/src/make_figs.py'))
        self.assertIn('拒否',g['process']('read','slides.md',1,900))
        self.assertTrue(Path('figs/a.svg').is_file())

if __name__=='__main__':unittest.main()
