#!/usr/bin/env python3
"""R24 exact-image functional diagnostics; no physical devices or user config."""
import pathlib as P, gzip, hashlib, subprocess as sp, sys, time, shutil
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
stage=p/'patched-fixture';stage.mkdir()
shutil.copyfile(p/'dockerd-r25.init',stage/'dockerd.init')
media=p/'patch.ext4'
with media.open('xb') as f:f.truncate(8*1024*1024)
sp.run(['mke2fs','-q','-t','ext4','-m','0','-d',str(stage),str(media)],check=True)
vm=start('R24-FUNCTIONAL',args(f'file={disk},format=raw,if=none,id=bootdisk,snapshot=on',
    ['-device','virtio-scsi-pci,id=scsi0','-device','scsi-hd,drive=bootdisk,bus=scsi0.0,bootindex=1','-drive',f'file={media},format=raw,if=virtio,readonly=on'],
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
apk --no-network --repositories-file /dev/null list --quiet --manifest | grep -Ei 'adguard|docker|mwan|multi|vantage|argon|daed|honk|oaf'
ls -l /etc/rc.d | grep -Ei 'adguard|docker|mwan|multi' || true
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
for t in argon bootstrap bootstrap-dark bootstrap-light vantage; do
 uci set luci.main.mediaurlbase=/luci-static/$t
 uci commit luci
 rm -f /tmp/luci-indexcache*
 curl -sSL -D /tmp/luci-head -o /tmp/luci-index http://127.0.0.1/cgi-bin/luci/
 cat /tmp/luci-head
 grep -q 'luci_password' /tmp/luci-index || { head -c 400 /tmp/luci-index; exit 1; }
 echo THEME_RENDER_PASS_$t
done
ubus -v list jrccp.multidial
ubus call jrccp.multidial status '{}'
''')
    check('DOCKER',r'''set -ex
/etc/init.d/dockerd stop || true
test "$(cat /sys/class/block/vda/ro)" = 1
mkdir -p /tmp/patch
mount -t ext4 -o ro,noload /dev/vda /tmp/patch
cp /tmp/patch/dockerd.init /etc/init.d/dockerd
chmod +x /etc/init.d/dockerd
sh -n /etc/init.d/dockerd
df -P /opt/docker
/etc/init.d/dockerd start
i=0; until docker info >/tmp/docker-info 2>&1; do i=$((i+1)); if [ "$i" -ge 60 ]; then cat /tmp/docker-info; logread | tail -100; exit 1; fi; sleep 1; done
cat /tmp/docker-info
test "$(docker info --format '{{.Driver}}')" = vfs
mkdir -p /tmp/jr-test-root/bin /tmp/jr-test-root/lib
cp /bin/busybox /tmp/jr-test-root/bin/busybox
for f in /lib/ld-musl* /lib/libc.so*; do [ -e "$f" ] || continue; cp -L "$f" /tmp/jr-test-root/lib/"$(basename "$f")"; done
tar -C /tmp/jr-test-root -cf /tmp/jr-test-root.tar .
docker import /tmp/jr-test-root.tar jrccp-diagnostic:local
docker run --rm --network none jrccp-diagnostic:local /bin/busybox echo JR_NO_NET_PASS
docker run --rm --network bridge jrccp-diagnostic:local /bin/busybox ip addr
docker network inspect bridge
docker volume create jr25-test-volume
docker run --rm --network none -v jr25-test-volume:/data jrccp-diagnostic:local /bin/busybox sh -c 'echo survived >/data/sentinel'
/etc/init.d/dockerd restart
i=0; until docker info >/dev/null 2>&1; do i=$((i+1)); test "$i" -lt 60; sleep 1; done
docker run --rm --network none -v jr25-test-volume:/data jrccp-diagnostic:local /bin/busybox cat /data/sentinel | grep -Fx survived
logread | grep -Ei 'dockerd|containerd' | tail -40 || true
''',280)
    check('AGH_NATIVE',r'''set -ex
command -v AdGuardHome || command -v adguardhome
ls -l /etc/init.d/adguardhome
mkdir -p /etc/adguardhome /opt/adguardhome/work
cat >/etc/adguardhome/adguardhome.yaml <<'YAML'
http:
  address: 0.0.0.0:8080
dns:
  bind_hosts: ['0.0.0.0']
  port: 5353
  upstream_dns: ['127.0.0.1:1856']
  bootstrap_dns: ['2001:db8::53']
  upstream_mode: parallel
  cache_enabled: true
  cache_size: 4194304
  cache_optimistic: false
  fallback_dns: []
  use_private_ptr_resolvers: false
  resolve_clients: false
filtering:
  filtering_enabled: false
  protection_enabled: false
filters: []
whitelist_filters: []
users: []
schema_version: 34
YAML
uci set adguardhome.config.enabled=1
uci set adguardhome.config.config_file=/etc/adguardhome/adguardhome.yaml
uci set adguardhome.config.work_dir=/opt/adguardhome/work
uci commit adguardhome
/usr/bin/AdGuardHome --no-check-update --check-config --config /etc/adguardhome/adguardhome.yaml --work-dir /opt/adguardhome/work
dnsmasq --conf-file=/dev/null --listen-address=127.0.0.1 --bind-interfaces --port=1856 --pid-file=/tmp/r25dns.pid --address=/r25-test.invalid/192.0.2.123 --address=/r25-test.invalid/2001:db8::123 --no-resolv
/etc/init.d/adguardhome enable
/etc/init.d/adguardhome start
sleep 8
ubus call service list '{"name":"adguardhome"}'
netstat -lntup
logread | grep -i 'adguard' | tail -50 || true
pidof AdGuardHome || pidof adguardhome
curl -sSL -o /tmp/aghweb http://127.0.0.1:8080/
test -s /tmp/aghweb
nslookup r25-test.invalid 127.0.0.1#5353 | tee /tmp/r25-answer
 grep -q '192.0.2.123' /tmp/r25-answer
 grep -qi '2001:db8::123' /tmp/r25-answer
''',160)
    check('MULTIDIAL',r'''set -ex
find /usr/share/luci/menu.d /usr/share/rpcd/acl.d /www/luci-static/resources -iname '*multidial*'
ls -l /usr/sbin | grep -Ei 'mwan|multidial'
uci show mwan3
mwan3 status || true
ubus call jrccp.multidial status '{}'
ip link add link eth0 name jrtest0 type macvlan mode bridge
ip link show jrtest0
ip link del jrtest0
''')
finally:
    end(vm)
print('R24_DIAGNOSTIC_RESULTS',failed,flush=True)
if failed: sys.exit(1)
