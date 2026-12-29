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
shutil.copyfile(p/'agh-restore.sh',stage/'agh-restore.sh')
(stage/'dnscheck.c').write_text("#include <arpa/inet.h>\n#include <errno.h>\n#include <stdio.h>\n#include <stdlib.h>\n#include <stdint.h>\n#include <string.h>\n#include <sys/socket.h>\n#include <sys/time.h>\n#include <unistd.h>\n\nstatic uint16_t u16(const unsigned char *p) { return (uint16_t)((p[0]<<8)|p[1]); }\nstatic int skipname(const unsigned char *p, int n, int pos) {\n    while(pos<n) {\n        unsigned int k=p[pos++];\n        if(k==0) return pos;\n        if((k&192)==192) return pos<n ? pos+1 : -1;\n        if(k>63 || pos+(int)k>n) return -1;\n        pos+=(int)k;\n    }\n    return -1;\n}\nstatic int exact(int fd, unsigned char *p, int n) {\n    for(int i=0;i<n;) { int r=read(fd,p+i,n-i); if(r<=0) return -1; i+=r; }\n    return n;\n}\nint main(int argc,char **argv) {\n    // One query, explicit expected DNS record. Never connects outside the guest.\n    if(argc!=3) return 2;\n    int tcp=!strcmp(argv[1],\"tcp\");\n    int t=!strcmp(argv[2],\"A\")?1:28;\n    unsigned char q[]={0x25,0x12,1,0,0,1,0,0,0,0,0,0,3,'r','2','5',4,'t','e','s','t',0,0,0,0,1};\n    q[23]=(unsigned char)t;\n    struct sockaddr_in a={.sin_family=AF_INET,.sin_port=htons(5353)};\n    inet_pton(AF_INET,\"127.0.0.1\",&a.sin_addr);\n    int fd=socket(AF_INET,tcp?SOCK_STREAM:SOCK_DGRAM,0);\n    struct timeval tv={.tv_sec=8};\n    if(fd<0 || setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv)<0 ||\n       setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&tv,sizeof tv)<0 ||\n       connect(fd,(struct sockaddr*)&a,sizeof a)<0) { perror(\"DNS connect\"); return 3; }\n    unsigned char b[4096]; int n;\n    if(tcp) {\n        b[0]=0; b[1]=sizeof q; memcpy(b+2,q,sizeof q);\n        if(write(fd,b,sizeof q+2)!=(int)sizeof q+2 || exact(fd,b,2)!=2) { perror(\"DNS TCP\"); return 4; }\n        n=u16(b);\n        if(n>(int)sizeof b || exact(fd,b,n)!=n) return 5;\n    } else {\n        if(write(fd,q,sizeof q)!=(int)sizeof q) return 6;\n        n=read(fd,b,sizeof b);\n    }\n    close(fd);\n    if(n<12 || u16(b)!=0x2512 || !(b[2]&128) || (b[3]&15)||u16(b+4)!=1) { fprintf(stderr,\"bad DNS header len=%d\\n\",n);return 7; }\n    int pos=skipname(b,n,12);\n    if(pos<0 || pos+4>n) return 8;\n    pos+=4;\n    unsigned char want[16]; int z=t==1?4:16;\n    inet_pton(t==1?AF_INET:AF_INET6,t==1?\"192.0.2.123\":\"2001:db8::123\",want);\n    for(int i=0;i<u16(b+6);i++) {\n        pos=skipname(b,n,pos);\n        if(pos<0 || pos+10>n) return 9;\n        int type=u16(b+pos),cls=u16(b+pos+2),len=u16(b+pos+8);pos+=10;\n        if(pos+len>n) return 10;\n        if(type==t && cls==1 && len==z && !memcmp(b+pos,want,z)) {\n            printf(\"DNS_%s_%s_PASS\\n\",argv[1],argv[2]);return 0;\n        }\n        pos+=len;\n    }\n    fprintf(stderr,\"expected record missing, answers=%u\\n\",u16(b+6));\n    return 11;\n}\n")
sp.run(['gcc','-O2','-static','-Wall','-Wextra','-Werror',str(stage/'dnscheck.c'),'-o',str(stage/'dnscheck')],check=True)
(stage/'dnscheck.c').unlink()
media=p/'patch.ext4'
with media.open('xb') as f:f.truncate(8*1024*1024)
sp.run(['mke2fs','-q','-t','ext4','-m','0','-d',str(stage),str(media)],check=True)
vm=start('R24-FUNCTIONAL',args(f'file={disk},format=raw,if=none,id=bootdisk,snapshot=on',
    ['-device','virtio-scsi-pci,id=scsi0','-device','scsi-hd,drive=bootdisk,bus=scsi0.0,bootindex=1','-drive',f'file={media},format=raw,if=virtio,readonly=on'],
    ['-netdev','user,id=n0,restrict=on,net=192.168.1.0/24','-device','virtio-net-pci,netdev=n0','-netdev','tap,id=n1,ifname=r25ppp,script=no,downscript=no','-device','virtio-net-pci,netdev=n1']))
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
printf '%s\n%s\n' 'r25fixture-password' 'r25fixture-password' | passwd root
curl -sS -c /tmp/luci-cookie -o /tmp/login-response -X POST --data 'luci_username=root&luci_password=r25fixture-password' http://127.0.0.1/cgi-bin/luci/
grep -q sysauth /tmp/luci-cookie
curl -fsS -b /tmp/luci-cookie -o /tmp/multi-page http://127.0.0.1/cgi-bin/luci/admin/network/jrccp-multidial
grep -q 'jrccp-multidial' /tmp/multi-page
! grep -q 'name="luci_password"' /tmp/multi-page
curl -fsS -b /tmp/luci-cookie -o /tmp/dockerman-menu http://127.0.0.1/cgi-bin/luci/admin/services/dockerman/overview
! grep -q 'name="luci_password"' /tmp/dockerman-menu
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
for f in /lib/ld-musl* /lib/libc.so* /lib/libgcc_s.so*; do [ -e "$f" ] || continue; cp -L "$f" /tmp/jr-test-root/lib/"$(basename "$f")"; done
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
mkdir -p /etc/jrccp
sh /tmp/patch/agh-restore.sh
test ! -e /etc/adguardhome/adguardhome.yaml
test "$(uci get adguardhome.config.enabled)" = 0
printf 'invalid: [not valid YAML\n' >/etc/jrccp/agh-migrate.yaml
! sh /tmp/patch/agh-restore.sh
test -s /etc/jrccp/agh-migrate.yaml
test ! -e /etc/adguardhome/adguardhome.yaml
cat >/etc/jrccp/agh-migrate.yaml <<'YAML'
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
source_hash=$(sha256sum /etc/jrccp/agh-migrate.yaml | cut -d' ' -f1)
sh /tmp/patch/agh-restore.sh
test ! -e /etc/jrccp/agh-migrate.yaml
test "$(sha256sum /etc/adguardhome/adguardhome.yaml | cut -d' ' -f1)" = "$source_hash"
test "$(uci get adguardhome.config.enabled)" = 1
test "$(uci get adguardhome.config.work_dir)" = /opt/adguardhome/work
/etc/init.d/adguardhome enabled
/etc/init.d/dockerd enabled
dnsmasq --conf-file=/dev/null --listen-address=127.0.0.1 --bind-interfaces --port=1856 --pid-file=/tmp/r25dns.pid --address=/r25.test/192.0.2.123 --address=/r25.test/2001:db8::123 --no-resolv
/etc/init.d/adguardhome enable
/etc/init.d/adguardhome start
sleep 8
ubus call service list '{"name":"adguardhome"}'
netstat -lntup
logread | grep -i 'adguard' | tail -50 || true
pidof AdGuardHome || pidof adguardhome
curl -sSL -o /tmp/aghweb http://127.0.0.1:8080/
test -s /tmp/aghweb
cp /tmp/patch/dnscheck /tmp/dnscheck
chmod 755 /tmp/dnscheck
/tmp/dnscheck udp A
/tmp/dnscheck udp AAAA
/tmp/dnscheck tcp A
/tmp/dnscheck tcp AAAA
''',160)
    check('MULTIDIAL',r'''set -ex
find /usr/share/luci/menu.d /usr/share/rpcd/acl.d /www/luci-static/resources -iname '*multidial*'
ls -l /usr/sbin | grep -Ei 'mwan|multidial'
uci show mwan3
mwan3 status || true
ubus call jrccp.multidial status '{}'
test ! -e /sys/class/net/eth1/master
ip link add link eth1 name jrtest0 type macvlan mode bridge
ip link show jrtest0
ip link del jrtest0
uci set network.wan=interface
uci set network.wan.proto=pppoe
uci set network.wan.device=eth1
uci set network.wan.auto=1
uci set network.wan.username=synthetic-test-only
uci set network.wan.password=synthetic-test-only
uci set network.wan.peerdns=0
uci set network.wan.ipv6=0
uci -q delete network.wan.disabled || true
uci set network.wan6=interface
uci set network.wan6.device=@wan
uci set network.wan6.proto=dhcpv6
uci set network.wan6.auto=0
zone=
for z in $(uci -X show firewall | sed -n 's/^firewall\.\([A-Za-z0-9_]*\)=zone$/\1/p'); do
 if [ "$(uci -q get firewall.$z.name)" = wan ]; then zone=$z; fi
done
if [ -z "$zone" ]; then
 zone=r25wan
 uci set firewall.$zone=zone
 uci set firewall.$zone.name=wan
 uci set firewall.$zone.input=REJECT
 uci set firewall.$zone.output=ACCEPT
 uci set firewall.$zone.forward=REJECT
fi
uci -q del_list firewall.$zone.network=wan || true
uci add_list firewall.$zone.network=wan
uci commit network
uci commit firewall
uci show network
uci show firewall
ubus call jrccp.multidial status '{}' | tee /tmp/multi-status
jsonfilter -i /tmp/multi-status -e '@.candidates[0].name' | grep -Fx wan
ubus call network reload
/etc/init.d/firewall reload
up() { [ "$(ubus -t 2 call network.interface.$1 status | jsonfilter -e '@.up')" = true ]; }
i=0; until up wan; do i=$((i+1)); if [ "$i" -ge 60 ]; then logread | tail -90; exit 1; fi; sleep 2; done
ubus call jrccp.multidial apply '{"wan":"wan","count":3}' | tee /tmp/multi-apply
test "$(jsonfilter -i /tmp/multi-apply -e '@.ok')" = true
test "$(jsonfilter -i /tmp/multi-apply -e '@.changed')" = true
echo MULTI_CONFIG_AFTER_RPC
uci -q show network | grep -E 'jrccp_md|network.wan' || true
grep -A8 -B2 'jrccp_md' /etc/config/network || true
uci -q changes network || true
ubus list 'network.interface.*'
if ! uci -q get network.jrccp_md_w2; then
 echo MULTI_RPC_FILE_NOT_COMMITTED
 cp /usr/libexec/rpcd/jrccp.multidial /tmp/multi-debug
 sed -i 's@cleanup() {.*@cleanup() { [ -z "$tmp" ] || { echo STAGED_FILES >\\&2; ls -la "$tmp" "$tmp/stage" "$tmp/delta" >\\&2; cat "$tmp/batch" "$tmp/stage/network" >\\&2; }; rmdir /var/lock/jrccp-multidial 2>/dev/null; }@' /tmp/multi-debug
 printf '%s\n' '{"wan":"wan","count":3}' | sh -x /tmp/multi-debug call apply || true
 echo MULTI_CONFIG_AFTER_DIRECT
 uci -q show network | grep -E 'jrccp_md|network.wan' || true
 grep -A8 -B2 'jrccp_md' /etc/config/network || true
 uci -q changes network || true
 exit 1
fi
ubus call network reload
sleep 3
ubus list 'network.interface.*'
for p in 2 3; do
 w=jrccp_md_w$p
 i=0; until up "$w"; do i=$((i+1)); if [ "$i" -ge 60 ]; then logread | tail -90; exit 1; fi; sleep 2; done
 test "$(uci get network.$w.defaultroute)" = 1
 test "$(uci get network.$w.ip4table)" = 500
 test "$(uci get network.$w.peerdns)" = 0
 ip link show jrccp_md$p
 ubus call network.interface.$w status
done
up wan
ubus call jrccp.multidial status '{}'
echo REAL_LOCAL_PPPOE_THREE_SESSION_PASS
ubus call jrccp.multidial apply '{"wan":"wan","count":1}' | tee /tmp/multi-remove
test "$(jsonfilter -i /tmp/multi-remove -e '@.ok')" = true
! uci -q get network.jrccp_md_w2
! uci -q get network.jrccp_md_w3
i=0; until up wan; do i=$((i+1)); test "$i" -lt 30; sleep 2; done
echo MAIN_WAN_REMAINS_UP
''',400)
finally:
    end(vm)
print('R24_DIAGNOSTIC_RESULTS',failed,flush=True)
if failed: sys.exit(1)
