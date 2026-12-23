#!/usr/bin/env python3
"""Actual pinned AGH binary + synthetic local UDP resolver/trap. No production or external domain queries."""
from pathlib import Path
import socket, struct, subprocess, tempfile, threading, time
import json, sys
ROOT=Path(__file__).resolve().parent
BIN=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/'AdGuardHome'
def port():
 s=socket.socket();s.bind(('127.0.0.1',0));p=s.getsockname()[1];s.close();return p
class Mock:
 def __init__(self,reply):
  self.reply=reply;self.calls=[];self.s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);self.s.bind(('127.0.0.1',0));self.port=self.s.getsockname()[1];self.s.settimeout(.1);self.stop=False;self.t=threading.Thread(target=self.serve,daemon=True);self.t.start()
 def serve(self):
  while not self.stop:
   try:q,a=self.s.recvfrom(4096)
   except TimeoutError:continue
   except OSError:return
   self.calls.append(q)
   if not self.reply:continue
   i=12
   while q[i]:i+=q[i]+1
   i+=5;qt=struct.unpack('!H',q[i-4:i-2])[0];answer=(b'\xc0\x0c'+struct.pack('!HHIH',qt,1,1,4 if qt==1 else 16)+(b'\xc0\x00\x02\x01' if qt==1 else b'\x20\x01\x0d\xb8'+b'\0'*11+b'\x01'))
   self.s.sendto(q[:2]+b'\x81\x80'+b'\x00\x01\x00\x01\x00\x00\x00\x00'+q[12:i]+answer,a)
 def close(self):self.stop=True;self.s.close();self.t.join(timeout=.3)
def query(p,label,qt):
 wire=b''.join(bytes([len(x)])+x.encode() for x in label.split('.'))+b'\0'
 q=b'\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00'+wire+struct.pack('!HH',qt,1)
 with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
  s.settimeout(6);s.sendto(q,('127.0.0.1',p));r=s.recv(4096)
 assert r[:2]==q[:2];return r[3]&15,struct.unpack('!H',r[6:8])[0]
def scenario(label,reply,fallback):
 with tempfile.TemporaryDirectory(prefix='p0-agh-',dir=ROOT) as td:
  d=Path(td);p=port();web=port();primary=Mock(reply);trap=Mock(True)
  c={'http':{'address':f'127.0.0.1:{web}'},'dns':{'bind_hosts':['127.0.0.1'],'port':p,'upstream_dns':[f'127.0.0.1:{primary.port}'],'fallback_dns':[f'127.0.0.1:{trap.port}'] if fallback else [],'bootstrap_dns':[f'127.0.0.1:{trap.port}'],'upstream_timeout':'1s','cache_enabled':False,'use_private_ptr_resolvers':False,'resolve_clients':False,'ratelimit':0},
     'filtering':{'filtering_enabled':False,'protection_enabled':False},'filters':[],'whitelist_filters':[],'users':[],'schema_version':35}
  conf=d/'AdGuardHome.yaml';conf.write_text(json.dumps(c));conf.chmod(0o600)
  log=d/'agh.log'
  try:
   with log.open('w') as l:
    proc=subprocess.Popen([str(BIN),'--no-check-update','--config',str(conf),'--work-dir',td,'--web-addr',f'127.0.0.1:{web}'],stdout=l,stderr=subprocess.STDOUT)
    try:
     for _ in range(100):
      if 'listening' in log.read_text().lower() or 'starting the DNS proxy server' in log.read_text():break
      if proc.poll() is not None:raise RuntimeError(log.read_text())
      time.sleep(.1)
     time.sleep(.4)
     result=[query(p,f'p0-{label}-{qt}.test',qt) for qt in (1,28)]
     print(label,'rcode/answers',result,'primary',len(primary.calls),'fallback/bootstrap trap',len(trap.calls),flush=True)
     assert len(primary.calls)>=2,(label,log.read_text())
     if reply:assert result==[(0,1),(0,1)] and not trap.calls
     elif fallback:assert result==[(0,1),(0,1)] and len(trap.calls)>=2
     else:assert result==[(2,0),(2,0)] and not trap.calls,(label,result,len(trap.calls))
    finally:
     proc.terminate();proc.wait(10)
  except Exception:
   print(log.read_text()[-8000:]);raise
  finally:primary.close();trap.close()
if __name__=='__main__':
 for label,reply,fallback in [('healthy',True,False),('no-fallback',False,False),('explicit-fallback',False,True)]:scenario(label,reply,fallback)
