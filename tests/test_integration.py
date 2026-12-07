"""Exercise two local gateways over HTTP and the simulated radio."""
import json, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from urllib.request import Request, urlopen
ROOT = Path(__file__).resolve().parents[1]

def call(port, path, data=None):
    req = Request(f'http://127.0.0.1:{port}'+path, data=None if data is None else json.dumps(data).encode(), headers={'Content-Type':'application/json'})
    with urlopen(req, timeout=2) as r: return json.load(r)

def until(check, timeout=20):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:
            if check(): return
        except OSError: pass
        time.sleep(.2)
    raise AssertionError('Condição não atingida dentro do limite')

class Integration(unittest.TestCase):
    def test_complete_flow(self):
        with tempfile.TemporaryDirectory() as temp:
            procs=[]
            def launch(zone,port,peer):
                return subprocess.Popen([sys.executable,str(ROOT/'application/app.py'),'--zone',zone,'--port',str(port),'--peer',f'http://127.0.0.1:{peer}','--db',str(Path(temp)/(zone+'.db')),'--radio-dir',str(Path(temp)/'radio'),'--simulate','--preview'],cwd=ROOT,stdout=subprocess.DEVNULL)
            try:
                procs=[launch('A',18500,18501),launch('B',18501,18500)]
                state=lambda p:call(p,'/api/state')
                until(lambda:all(state(p)['mode']=='MESH' for p in (18500,18501)))
                def send(p,body):return call(p,'/api/messages',{'body':body,'priority':'sos'})['id']
                def delivered(p,mid,channel):return any(m['id']==mid and m['status']=='delivered' and m['transport']==channel for m in state(p)['messages'])
                m1=send(18500,'Teste IP')
                until(lambda:delivered(18500,m1,'MESH'))
                original=next(m for m in state(18500)['messages'] if m['id']==m1)
                call(18501,'/peer/message',original)
                self.assertEqual(sum(m['id']==m1 for m in state(18501)['messages']),1)
                call(18500,'/api/link',{'link':'mesh','enabled':False})
                until(lambda:all(state(p)['mode']=='LORA' for p in (18500,18501)))
                m2=send(18501,'Teste rádio simulado')
                until(lambda:delivered(18501,m2,'LORA'))
                for p in (18500,18501):call(p,'/api/link',{'link':'radio','enabled':False})
                until(lambda:all(state(p)['mode']=='OFFLINE' for p in (18500,18501)))
                m3=send(18500,'Mensagem guardada offline')
                time.sleep(.6)
                self.assertFalse(any(m['id']==m3 for m in state(18501)['messages']))
                call(18500,'/api/link',{'link':'mesh','enabled':True})
                until(lambda:all(state(p)['mode']=='MESH' for p in (18500,18501)))
                until(lambda:delivered(18500,m3,'MESH'))
                self.assertEqual(len(state(18501)['messages']),3)
                procs[0].terminate();procs[0].wait(timeout=5)
                procs[0]=launch('A',18500,18501)
                until(lambda:len(state(18500)['messages'])==3)
                self.assertTrue(delivered(18500,m3,'MESH'))
            finally:
                for proc in procs:
                    if proc.poll() is None:proc.terminate()
                    proc.wait(timeout=5)

if __name__=='__main__':unittest.main(verbosity=2)
