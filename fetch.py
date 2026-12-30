import datetime, hashlib, re, urllib.request, urllib.parse

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def validate(url):
    u=urllib.parse.urlsplit(url)
    if u.scheme!='https' or u.netloc!='strandsagents.com' or re.search(r'[\s\\\x00-\x1f]',url):
        raise ValueError('公式サイト以外は拒否')
    return url

class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return super().redirect_request(req,fp,code,msg,headers,validate(newurl))

def fetch(url,log,start=1,end=200):
    rec={'start':now()}
    log.append(rec)
    try:
        rec['url']=validate(url)
        opener=urllib.request.build_opener(Redirect())
        with opener.open(url,timeout=12) as r:
            rec['final']=validate(r.geturl())
            raw=r.read(3000001)
            if len(raw)>3000000: raise ValueError('資料サイズ超過')
            rec['sha256']=hashlib.sha256(raw).hexdigest()
            lines=raw.decode().splitlines()
            if not 1<=start<=end<=start+399:raise ValueError('行範囲')
            rec['lines']=[start,end]
            result='\n'.join(lines[start-1:end])[:16000]
            rec['excerpt']=result
            return f'{len(lines)} lines\n'+result
    finally:
        rec['end']=now()
