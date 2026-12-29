#!/usr/bin/env python3
"""Run product helper against synthetic sysfs. No user MACs or networks."""
import os, pathlib, subprocess, tempfile, json, itertools
base=pathlib.Path(__file__).parent
source=(base/'jrccp-portmap').read_text()
profile=(base/'pve-five-port.profile').read_text()
ids=[('02:00:00:00:00:%02x'%i,'0000:00:%02x.0'%(0x12+i),'virtio_net','0x1af4','0x1000') for i in range(3)]
ids += [('02:00:00:00:00:03','0000:00:10.0','r8125','0x10ec','0x8125'),('02:00:00:00:00:04','0000:00:11.0','mlx5_core','0x15b3','0x1016')]
def exercise(order, *, absent=False, missing=None, live=False, duplicate=False, bad_vendor=False, bad_driver=False, wrong_topology=False, parked=False, extra=False):
    with tempfile.TemporaryDirectory() as t:
        p=pathlib.Path(t); sys=p/'net'; sys.mkdir(); bins=p/'bin'; bins.mkdir()
        for pos,i in enumerate(order):
            if i==missing:continue
            mac,pci,driver,vendor,device=ids[i]
            n=sys/(f'jrp{20+i}' if parked and pos!=i else f'eth{pos}'); n.mkdir()
            d=p/'devices'/pci; d.mkdir(parents=True)
            (d/'vendor').write_text(('0xffff' if bad_vendor and i==4 else vendor)+'\n')
            (d/'device').write_text(device+'\n')
            if driver=='virtio_net':
                d=d/f'virtio{i}'; d.mkdir()
            dr=p/'drivers'/('wrong_driver' if bad_driver and i==4 else driver)
            dr.mkdir(parents=True,exist_ok=True)
            (d/'driver').symlink_to(dr); (n/'device').symlink_to(d)
            for k,v in [('address',mac),('addr_assign_type','0'),('type','1'),('ifindex',str(20+i))]:(n/k).write_text(v+'\n')
        if extra:
            n=sys/'eth5';n.mkdir(); d=p/'devices'/'0000:00:15.0';d.mkdir();(d/'vendor').write_text('0x1af4\n');(d/'device').write_text('0x1000\n');(d/'driver').symlink_to(p/'drivers'/'virtio_net');(n/'device').symlink_to(d)
            for k,v in [('address','02:00:00:00:00:05'),('addr_assign_type','0'),('type','1'),('ifindex','25')]: (n/k).write_text(v+'\n')
        mapping=p/'map'
        if not absent:mapping.touch()
        prof=p/'profile'; prof.write_text(profile)
        selected=ids.copy()
        if duplicate:selected[1]=selected[0]
        (p/'ids.json').write_text(json.dumps(selected))
        topology={'network.lan.device':'eth4','network.wan.device':'eth3','network.wan.proto':'pppoe','network.lan1.device':'br-lan1','network.modem.device':'eth2'}
        if wrong_topology:topology['network.lan.device']='eth3'
        (p/'topology.json').write_text(json.dumps(topology))
        scripts={
          'uci':"""#!/usr/bin/env python3
import sys,os,json
ids=json.load(open(os.environ['IDFILE']))
if sys.argv[2]=='show':
 for i in range(len(ids)):print(f'jrccp_portmap.eth{i}=port')
else:
 key=sys.argv[3]
 if key.startswith('network.'):
  d=json.load(open(os.environ['TOPOLOGY'])); print(d[key])
 else:
  k=key.split('.')
  if k[1]=='meta':print(1)
  else:print(ids[int(k[1][3:])][['mac','pci','driver'].index(k[2])])
""",
          'ip':"""#!/usr/bin/env python3
import sys,os,pathlib
s=pathlib.Path(os.environ['SYSDIR'])
assert sys.argv[1:4]==['link','set','dev']
with open(os.environ['IPC'], 'a') as f:f.write(' '.join(sys.argv[1:])+'\\n')
if sys.argv[5]=='name':
 assert not (s/sys.argv[6]).exists(); (s/sys.argv[4]).rename(s/sys.argv[6])
""",
          'pidof':'#!/bin/sh\nexit '+('0' if live else '1')+'\n',
          'sleep':'#!/bin/sh\nexit 0\n',
          'logger':'#!/bin/sh\nexit 0\n',
          'sort':"#!/bin/sh\n[ \"$#\" = 1 ] && [ \"$1\" = -u ] || { [ \"$#\" = 2 ] && [ \"$1\" = -u ]; } || exit 23\nexec /usr/bin/sort \"$@\"\n",
        }
        for name,s in scripts.items(): f=bins/name;f.write_text(s);f.chmod(0o755)
        helper=p/'helper';helper.write_text(source.replace('SYS=/sys/class/net',f'SYS={sys}').replace('MAPFILE=/etc/config/jrccp_portmap',f'MAPFILE={mapping}').replace('PROFILE=/usr/share/jrccp-portmap/pve-five-port.profile',f'PROFILE={prof}'))
        env=dict(os.environ,PATH=str(bins)+':'+os.environ['PATH'],SYSDIR=str(sys),IDFILE=str(p/'ids.json'),TOPOLOGY=str(p/'topology.json'),IPC=str(p/'ip.log'))
        before={n.name:(n/'address').read_text() for n in sys.iterdir()}
        r=subprocess.run(['sh',str(helper),'apply'],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        reject=live or duplicate or missing is not None or bad_vendor or bad_driver or extra or wrong_topology
        if reject:
            assert (r.returncode==0)==(wrong_topology and not live),r.stderr
            assert {n.name:(n/'address').read_text() for n in sys.iterdir()}==before,r.stderr
            assert not (p/'ip.log').exists(),r.stderr
            if absent:assert not mapping.exists(),r.stderr
            print('NO_RENAME_PASS',order,dict(missing=missing,duplicate=duplicate,live=live,bad_vendor=bad_vendor,bad_driver=bad_driver,extra=extra,wrong_topology=wrong_topology),flush=True)
            return
        assert r.returncode==0,r.stderr
        for role,ident in enumerate(ids):
            n=sys/f'eth{role}'
            assert (n/'address').read_text().strip()==ident[0],(role,r.stderr)
        cap=subprocess.check_output(['sh',str(helper),'capture'],env=env,text=True)
        assert all(m in cap and p in cap and d in cap for m,p,d,_,_ in ids)
        if absent:
            assert mapping.read_text()==cap and mapping.stat().st_mode&0o777==0o600
            assert 'exact five-port PCI/driver profile matched' in r.stderr
        print('IDENTITY_PASS',order,'absent',absent,flush=True)
exercise([0,1,2,3,4])
exercise([3,4,0,1,2])
exercise([4,3,2,1,0])
exercise([3,4,0,1,2],missing=4)
exercise([3,4,0,1,2],live=True)
exercise([3,4,0,1,2],duplicate=True)
exercise([4,3,2,1,0],parked=True)
# Actual observed swap; all-5 enumeration reversal and unchanged.
exercise([0,1,2,4,3],absent=True)
exercise([4,3,2,1,0],absent=True)
exercise([0,1,2,3,4],absent=True)
exercise([0,1,2,4,3],absent=True,missing=4)
exercise([0,1,2,4,3],absent=True,bad_vendor=True)
exercise([0,1,2,4,3],absent=True,bad_driver=True)
exercise([0,1,2,4,3],absent=True,wrong_topology=True)
exercise([0,1,2,4,3],absent=True,live=True)
exercise([0,1,2,4,3],absent=True,extra=True)
print('PORTMAP_HOST_TEST_PASS')
