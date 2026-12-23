#!/usr/bin/env python3
"""Negative fixtures for fresh/retained clean program inventory (not a VM)."""
from pathlib import Path
import tempfile,subprocess,shutil
HERE=Path(__file__).resolve().parent
SCRIPT=HERE/'p0-program-manifest.sh'
def manifest(root):
 return subprocess.check_output(['sh',str(SCRIPT),str(root)],text=True)
with tempfile.TemporaryDirectory(prefix='p0-clean-program-',dir=HERE) as t:
 base=Path(t)/'fresh';ret=Path(t)/'retained'
 for p,data in [('bin/busybox','binary'),('lib/modules/kernel.ko','kernel'),('usr/share/dae/geoip.dat','new-data'),('etc/init.d/dae','new-init'),('etc/ppp/ip-up','new-ppp'),('www/index.html','new-ui'),('www/luci-static/argon/background/README.md','new-doc'),('etc/config/network','factory network')]:
  f=base/p;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(data)
 (base/'usr/bin').mkdir(parents=True);(base/'usr/bin/ip').symlink_to('/sbin/ip')
 shutil.copytree(base,ret,symlinks=True)
 (ret/'etc/config/network').write_text('owner network')
 (ret/'www/luci-static/argon/background/p0-fixture.png').write_text('synthetic data')
 assert manifest(base)==manifest(ret)
 print('PASS user config/media differences do not change system program manifest')
 for path in ['etc/init.d/dae','lib/modules/kernel.ko','etc/ppp/ip-up','usr/share/dae/geoip.dat','www/index.html','www/luci-static/argon/background/README.md']:
  f=ret/path;old=f.read_bytes();f.write_bytes(old+b'old');assert manifest(base)!=manifest(ret);f.write_bytes(old)
  print('PASS old program/data difference detected',path)
 ip=ret/'usr/bin/ip';ip.unlink();ip.symlink_to('/old/ip');assert manifest(base)!=manifest(ret)
 print('PASS changed program symlink detected')
