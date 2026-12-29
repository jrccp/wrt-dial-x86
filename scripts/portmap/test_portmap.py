#!/usr/bin/env python3
import os, pathlib, subprocess, tempfile, re, shutil
source=pathlib.Path(__file__).with_name('jrccp-portmap').read_text()
# Test actual helper's identity/parking logic with a fake sysfs and command boundary.
ids=[('02:00:00:00:00:%02x'%i,'0000:00:%02x.0'%(0x12+i),'virtio_net') for i in range(3)]
ids += [('02:00:00:00:00:03','0000:00:10.0','r8125'),('02:00:00:00:00:04','0000:00:11.0','mlx5_core')]
def run(order,missing=None,live=False,duplicate=False,parked=False):
    with tempfile.TemporaryDirectory() as t:
        p=pathlib.Path(t); sys=p/'net'; sys.mkdir(); bins=p/'bin'; bins.mkdir()
        for pos,i in enumerate(order):
            if i==missing:continue
            mac,pci,driver=ids[i]; n=sys/(f'jrp{20+i}' if parked and pos!=i else f'eth{pos}'); n.mkdir()
            d=p/'devices'/pci
            if driver=='virtio_net':d=d/f'virtio{i}'
            d.mkdir(parents=True)
            dr=p/'drivers'/driver; dr.mkdir(parents=True,exist_ok=True)
            (d/'driver').symlink_to(dr);(n/'device').symlink_to(d)
            for k,v in [('address',mac),('addr_assign_type','0'),('type','1'),('ifindex',str(20+i))]:(n/k).write_text(v+'\n')
        mapping=p/'map'; mapping.touch()
        import json
        selected=ids.copy()
        if duplicate:selected[1]=selected[0]
        (p/'ids.json').write_text(json.dumps(selected))
        scripts={
          'uci':"""#!/usr/bin/env python3
import sys,os,json
ids=json.load(open(os.environ['IDFILE']))
if sys.argv[2]=='show':
 for i in range(len(ids)):print(f'jrccp_portmap.eth{i}=port')
else:
 k=sys.argv[3].split('.')
 if k[1]=='meta':print(1)
 else: print(ids[int(k[1][3:])][['mac','pci','driver'].index(k[2])])
""",
          'ip':"""#!/usr/bin/env python3
import sys,os,pathlib
s=pathlib.Path(os.environ['SYSDIR'])
assert sys.argv[1:4]==['link','set','dev']
if sys.argv[5]=='name':
 assert not (s/sys.argv[6]).exists(); (s/sys.argv[4]).rename(s/sys.argv[6])
""",
          'pidof':'#!/bin/sh\nexit '+('0' if live else '1')+'\n',
          'sleep':'#!/bin/sh\nexit 0\n',
          'sort':"#!/bin/sh\n[ \"$#\" = 2 ] && [ \"$1\" = -u ] || exit 23\nexec /usr/bin/sort -u \"$2\"\n",
        }
        for n,s in scripts.items():f=bins/n;f.write_text(s);f.chmod(0o755)
        h=p/'helper'; h.write_text(source.replace('SYS=/sys/class/net',f'SYS={sys}').replace('[ -f /etc/config/$MAP ]',f'[ -f {mapping} ]'))
        env=dict(os.environ,PATH=str(bins)+':'+os.environ['PATH'],SYSDIR=str(sys),IDFILE=str(p/'ids.json'))
        r=subprocess.run(['sh',str(h),'apply'],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        if live or duplicate:
            assert r.returncode!=0,r.stderr
            assert all((sys/f'eth{pos}'/'address').read_text().strip()==ids[i][0] for pos,i in enumerate(order))
            return
        assert r.returncode==0,r.stderr
        for role,ident in enumerate(ids):
            n=sys/f'eth{role}'
            if role==missing:assert not n.exists(),r.stderr
            else:assert (n/'address').read_text().strip()==ident[0], (role,r.stderr)
        if missing is None:
            cap=subprocess.check_output(['sh',str(h),'capture'],env=env,text=True)
            assert all(m in cap and p in cap and d in cap for m,p,d in ids)
        print('PASS',order,'missing',missing)
run([0,1,2,3,4])
run([3,4,0,1,2])
run([4,3,2,1,0])
run([3,4,0,1,2],missing=4)
run([3,4,0,1,2],live=True)
run([3,4,0,1,2],duplicate=True)
run([4,3,2,1,0],parked=True)
print('PORTMAP_HOST_TEST_PASS')
