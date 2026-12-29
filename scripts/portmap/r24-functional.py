#!/usr/bin/env python3
"""R24 exact-image functional diagnostics; no physical devices or user config."""
import pathlib as P, gzip, hashlib, subprocess as sp, sys, time
from labvm import start,cmd,end,args,pexpect
from stock_boot_readiness import run_script
p=P.Path(__file__).resolve().parent
image=p/'candidate/NOT-FOR-FLASH-x86-6.18.68.img.gz'
assert hashlib.file_digest(image.open('rb'),'sha256').hexdigest()=='4d29f3beae030b70988dbf229eb73ce6a1e8846a8035e2e77d124d0afcfe02fb'
disk=p/'r24-functional.raw'
with gzip.open(image,'rb') as i,disk.open('xb') as o:
    while b:=i.read(1024*1024):
        if any(b): o.write(b)
        else: o.seek(len(b),1)
    o.truncate(o.tell())
vm=start('R24-FUNCTIONAL',args(f'file={disk},format=raw,if=none,id=bootdisk,snapshot=on',
    ['-device','virtio-scsi-pci,id=scsi0','-device','scsi-hd,drive=bootdisk,bus=scsi0.0,bootindex=1'],
    ['-netdev','user,id=n0,restrict=on,net=192.168.1.0/24','-device','virtio-net-pci,netdev=n0']))
failed=[]
def check(name,sh,timeout=180):
    print('BEGIN',name,flush=True)
    try:run_script(vm,name,sh.encode('ascii'),timeout)
    except Exception as e:
        print('FAIL',name,type(e).__name__,str(e)[-400:],flush=True);failed.append(name)
    else:print('PASS',name,flush=True)
try:
    cmd(vm,'READY','i=0; until logread | grep -q "init complete"; do i=$((i+1)); test "$i" -lt 120 || break; sleep 1; done; test "$i" -lt 120',timeout=260)
    check('BASE',r'''set -ex
uname -r
apk info | grep -Ei 'adguard|docker|mwan|multi|vantage|argon|daed|honk|oaf'
ls -l /etc/rc.d | grep -Ei 'adguard|docker|mwan|multi'
for f in /etc/init.d/adguardhome /etc/init.d/dockerd /etc/config/adguardhome /etc/config/dockerd /etc/config/luci; do echo "$f"; test ! -f "$f" || cat "$f"; done
find /usr/share/luci/menu.d /usr/share/rpcd/acl.d /www/luci-static -iname '*vantage*' -o -iname '*multidial*' -o -iname '*docker*'
mount
df -h
''')
    check('LUCI',r'''set -ex
test -s /usr/share/luci/menu.d/luci-app-jrccp-multidial.json
find /usr/share/luci/menu.d /usr/share/rpcd/acl.d /www/luci-static -iname '*vantage*' -o -iname '*multidial*' -o -iname '*docker*'
ubus list
uci show luci
wget -O /tmp/luci-index http://127.0.0.1/cgi-bin/luci/
test -s /tmp/luci-index
''')
    check('DOCKER',r'''set -ex
/etc/init.d/dockerd start
i=0; until docker info >/tmp/docker-info 2>&1; do i=$((i+1)); if [ "$i" -ge 60 ]; then cat /tmp/docker-info; logread | tail -100; exit 1; fi; sleep 1; done
cat /tmp/docker-info
mkdir -p /tmp/jr-test-root/bin /tmp/jr-test-root/lib
cp /bin/busybox /tmp/jr-test-root/bin/busybox
for f in /lib/ld-musl* /lib/libc.so*; do [ -e "$f" ] || continue; cp -L "$f" /tmp/jr-test-root/lib/"$(basename "$f")"; done
tar -C /tmp/jr-test-root -cf /tmp/jr-test-root.tar .
docker import /tmp/jr-test-root.tar jrccp-diagnostic:local
docker run --rm --network none jrccp-diagnostic:local /bin/busybox echo JR_NO_NET_PASS
docker run --rm --network bridge jrccp-diagnostic:local /bin/busybox ip addr
docker network inspect bridge
logread | grep -Ei 'dockerd|containerd' | tail -40 || true
''',280)
    check('AGH_NATIVE',r'''set -ex
command -v AdGuardHome || command -v adguardhome
ls -l /etc/init.d/adguardhome
find /etc /opt /usr/bin -maxdepth 3 -iname '*adguard*'
/etc/init.d/adguardhome start
sleep 8
ubus call service list '{"name":"adguardhome"}'
netstat -lntup
logread | grep -i 'adguard' | tail -50 || true
pidof AdGuardHome || pidof adguardhome
''',160)
    check('MULTIDIAL',r'''set -ex
find /usr/share/luci/menu.d /usr/share/rpcd/acl.d /www/luci-static/resources -iname '*multidial*'
ls -l /usr/sbin | grep -Ei 'mwan|multidial'
uci show mwan3
mwan3 status
ip link add link eth0 name jrtest0 type macvlan mode bridge
ip link show jrtest0
ip link del jrtest0
''')
finally:
    end(vm)
print('R24_DIAGNOSTIC_RESULTS',failed,flush=True)
if failed: sys.exit(1)
