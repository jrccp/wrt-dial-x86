#!/usr/bin/env python3
"""Isolated reproducible official 25.12.1 BIOS/scsi -> candidate upgrade test.
Run from x86-r16-boot-audit63 after sourcing env.sh. Never uses production disks."""
import os, pathlib as P, hashlib, gzip, struct, zlib, subprocess as sp, time, re, json, sys, shutil
from labvm import start,cmd,end,args,pexpect
from stock_boot_readiness import run_script
lab=P.Path(__file__).resolve().parent
OLD_SHA='c04ea7cfbbdb49b4c834b87053d7e21cfa11c83f1f56503e52488e5ec9e5f665'
stock=lab/'old.img.gz'
base=lab/'old4g.raw'
seed=lab/'stock-seeded.qcow2'
config='network firewall dhcp system dae daed honk daede dockerd mwan3 appfilter jrccp_portmap'.split()
def sha(p):
    with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(*a):sp.run(a,check=True)
def sparse_expand():
    assert sha(stock)==OLD_SHA
    assert not base.exists()
    with gzip.open(stock,'rb') as i,base.open('xb') as o:
        while b:=i.read(1024*1024):
            if any(b):o.write(b)
            else:o.seek(len(b),1)
        o.truncate(o.tell())
    with base.open('r+b') as f:
        f.seek(512); hdr=bytearray(f.read(512))
        assert hdr[:8]==b'EFI PART'
        n,sz=struct.unpack_from('<II',hdr,80)
        assert n==128 and sz==128
        f.seek(2*512); entries=bytearray(f.read(n*sz))
        assert zlib.crc32(entries)==struct.unpack_from('<I',hdr,88)[0]
        assert struct.unpack_from('<QQ',entries,32)==(512,66047)
        start2,end2=struct.unpack_from('<QQ',entries,128+32)
        assert start2==66048
        final2=start2+8388608-1
        alt=final2+33
        struct.pack_into('<Q',entries,128+40,final2)
        crc=zlib.crc32(entries)
        def header(cur,backup,table):
            h=bytearray(hdr)
            struct.pack_into('<QQ',h,24,cur,backup)
            struct.pack_into('<Q',h,48,alt-33)
            struct.pack_into('<Q',h,72,table)
            struct.pack_into('<I',h,88,crc)
            struct.pack_into('<I',h,16,0)
            struct.pack_into('<I',h,16,zlib.crc32(h[:struct.unpack_from('<I',h,12)[0]]))
            return h
        f.truncate((alt+1)*512)
        for lba,data in [(1,header(1,alt,2)),(2,entries),(alt-32,entries),(alt,header(alt,1,alt-32))]:
            f.seek(lba*512);f.write(data)
        # Correct PMBR protective length, emulating original GPT disk extension.
        f.seek(446+12);f.write(struct.pack('<I',alt))
    base.chmod(0o400)
    print('stock exact source',sha(stock),'4GiB p2',start2,final2,'backup GPT',alt,flush=True)
def newcow(dst,src,fmt):
    assert not dst.exists()
    run('qemu-img','create','-q','-f','qcow2','-F',fmt,'-b',str(src),str(dst))
def machine(tag,disk,media=None):
    ext=['-device','virtio-scsi-pci,id=scsi0','-device','scsi-hd,drive=sys,bus=scsi0.0,bootindex=1']
    if media:ext+=['-drive',f'file={media},format=raw,if=virtio,readonly=on']
    net=[]
    for i in range(5):
        backend=('tap,id=n0,ifname=r25stock,script=no,downscript=no' if i==0 else f'user,id=n{i},net=198.18.{i}.0/24,restrict=on,ipv6=off')
        net+=['-netdev',backend,'-device',f'virtio-net-pci,netdev=n{i},mac=52:54:00:12:34:5{i},addr={0x10+i:x}']
    return start(tag,args(f'file={disk},format=qcow2,if=none,id=sys,discard=unmap,detect-zeroes=unmap',ext,net))
def ready(vm):
    cmd(vm,'READY','i=0; until pidof uhttpd >/dev/null && ip -o link show eth0 && ip -o link show eth1 && ubus -t 2 list network.interface.lan | grep -q network.interface.lan; do i=$((i+1)); test "$i" -lt 120 || break; sleep 1; done; test "$i" -lt 120',timeout=260)
def management(vm):
    import socket,http.client
    cmd(vm,'MGMT_SERVICE','ip -4 -o addr show br-lan.1; cat /sys/class/net/eth4/statistics/rx_packets /sys/class/net/eth4/statistics/tx_packets; netstat -lntp; uci show uhttpd; uci show dropbear; logread | tail -30')
    for i in range(25):
        try:
            c=http.client.HTTPConnection('192.168.1.1',80,timeout=3)
            c.request('GET','/'); r=c.getresponse(); print('management HTTP status',r.status,flush=True); assert r.status in (200,301,302,303,307,308,401,403);c.close()
            with socket.create_connection(('192.168.1.1',22),timeout=3) as sock:
                sock.settimeout(3); banner=sock.makefile('rb').readline(256); print('management SSH banner',repr(banner),flush=True); assert banner.startswith(b'SSH-')
            print('MAPPED_ETH4_HTTP_SSH_PASS',flush=True);return
        except (OSError,AssertionError,http.client.HTTPException) as exc:
            print('management attempt',i+1,type(exc).__name__,repr(exc),flush=True);time.sleep(2)
    cmd(vm,'MGMT_FAILURE','ip neigh show; cat /sys/class/net/eth4/statistics/rx_packets /sys/class/net/eth4/statistics/tx_packets; nft list chain inet fw4 input_lan; logread | tail -50')
    raise AssertionError('no management HTTP/SSH on mapped eth4')
def filetext(vm,tag,k,expected_sha):
    # Old stock BusyBox has neither od nor base64. Serial-config fixtures are ASCII.
    # Delimit actual cat output, then cryptographically verify the original raw bytes.
    a=cmd(vm,tag,"printf '\\n__CFG_BEGIN__\\n'; cat /etc/config/"+k+" && printf '__CFG_END__\\n'")
    m=re.search(r'^__CFG_BEGIN__\n(.*?)^__CFG_END__\n',a,re.M|re.S)
    assert m,(tag,a)
    raw=m.group(1)
    assert hashlib.sha256(raw.encode('ascii')).hexdigest()==expected_sha,(tag,repr(raw))
    return raw
def poweroff(vm):
    vm.sendline('sync; poweroff');vm.expect(pexpect.EOF,timeout=240)
def upload(vm,label,script,timeout=420):run_script(vm,label,script.encode('ascii'),timeout)
SEED=r'''set -eu
test "$(uname -r)" = 6.12.94
test "$(cat /sys/class/block/sda/sda2/size)" = 8388608
test "$(uci get network.lan.device)" = br-lan
/etc/init.d/network stop
i=0; while pidof netifd >/dev/null; do i=$((i+1)); test "$i" -lt 30; sleep 1; done
for p in /sys/class/net/eth*; do
 n=$(basename "$p"); idx=$(cat "$p/ifindex")
 ip link set dev "$n" down
 ip link set dev "$n" name "r23old$idx"
done
printf "config schema 'meta'\n\toption version '1'\n" >/etc/config/jrccp_portmap
for p in /sys/class/net/r23old*; do
 n=$(basename "$p"); mac=$(cat "$p/address")
 last=$(printf '%s' "$mac" | cut -d: -f6 | cut -c2)
 role=$((4-last))
 pci=$(basename "$(dirname "$(readlink -f "$p/device")")")
 driver=$(basename "$(readlink -f "$p/device/driver")")
 test "$driver" = virtio_net
 ip link set dev "$n" name "eth$role"
 printf "\nconfig port 'eth%s'\n\toption mac '%s'\n\toption pci '%s'\n\toption driver '%s'\n" "$role" "$mac" "$pci" "$driver" >>/etc/config/jrccp_portmap
done
uci -q delete network.@device[0].ports || :
uci add_list network.@device[0].ports=eth4
uci set network.wan.device=eth3
uci set network.wan.proto=none
uci set network.wan6.device=@rrppp
uci set network.wan6.auto=0
uci set network.modem=interface
uci set network.modem.proto=static
uci set network.modem.device=eth2
uci set network.modem.ipaddr=192.168.8.2
uci set network.modem.netmask=255.255.255.0
uci set network.extra=interface
uci set network.extra.proto=static
uci set network.extra.device=eth1
uci set network.extra.ipaddr=192.168.2.1
uci set network.extra.netmask=255.255.255.0
uci set network.lan.device=br-lan.1
uci set network.lan.ipaddr=192.168.1.1/24
uci set network.lan.ip6assign=64
uci set network.rrv1=bridge-vlan
uci set network.rrv1.device=br-lan
uci set network.rrv1.vlan=1
uci add_list network.rrv1.ports='eth4:u*'
uci set network.rrv186=bridge-vlan
uci set network.rrv186.device=br-lan
uci set network.rrv186.vlan=186
uci add_list network.rrv186.ports='eth4:t'
uci set network.rrdirect=interface
uci set network.rrdirect.proto=static
uci set network.rrdirect.device=br-lan.186
uci set network.rrdirect.ipaddr=192.168.0.1
uci set network.rrdirect.netmask=255.255.255.0
uci set network.rrdirect.ip6assign=62
uci set network.rrppp=interface
uci set network.rrppp.proto=pppoe
uci set network.rrppp.device=eth3
uci set network.rrppp.username=synthetic-user
uci set network.rrppp.password=synthetic-pass
uci set network.rrppp.auto=0
uci set network.rrppp.peerdns=0
uci add_list network.rrppp.dns=192.0.2.90
uci add_list network.rrppp.dns=192.0.2.10
uci set network.rrppp.ipv6=1
uci set dhcp.rrdirect=dhcp
uci set dhcp.rrdirect.interface=rrdirect
uci set dhcp.rrdirect.ignore=1
uci set dhcp.rrdirect.dhcpv6=server
uci set dhcp.rrdirect.ra=server
uci set firewall.rrdirect=zone
uci set firewall.rrdirect.name=rrdirect
uci add_list firewall.rrdirect.network=rrdirect
uci set firewall.rrdirect.input=REJECT
uci set firewall.rrdirect.output=ACCEPT
uci set firewall.rrdirect.forward=REJECT
uci set firewall.rrforward=forwarding
uci set firewall.rrforward.src=rrdirect
uci set firewall.rrforward.dest=wan
for rule in first second; do
 uci set firewall.rr_$rule=rule
 uci set firewall.rr_$rule.name=R21-$rule
 uci set firewall.rr_$rule.src=lan
 uci set firewall.rr_$rule.proto=tcp
 uci set firewall.rr_$rule.dest_port=2290
done
uci set firewall.rr_first.target=ACCEPT
uci set firewall.rr_second.target=REJECT
uci set system.@system[0].hostname=R21-STOCK-SYNTHETIC
uci set luci.main.mediaurlbase=/luci-static/bootstrap
uci commit
for n in dae daed honk daede mwan3 appfilter; do
 [ ! -e /etc/config/$n ] || exit 21
 printf "config synthetic 'rr'\n\toption marker 'R21-%s'\n\toption enabled '0'\n" "$n" >/etc/config/$n
done
# Model the currently observed old WRT Docker UCI and separate AGH data volume.
# No user credentials, actual production DNS, or public network access.
uci set network.docker=interface
uci set network.docker.device=docker0
uci set network.docker.proto=none
uci set network.docker.auto=0
uci set network.r25docker=device
uci set network.r25docker.type=bridge
uci set network.r25docker.name=docker0
uci set firewall.docker=zone
uci set firewall.docker.name=docker
uci set firewall.docker.input=ACCEPT
uci set firewall.docker.output=ACCEPT
uci set firewall.docker.forward=ACCEPT
uci add_list firewall.docker.network=docker
uci commit network
uci commit firewall
cat >/etc/config/dockerd <<'UCI'
config globals 'globals'
	option data_root '/opt/docker/'
	option log_level 'warn'
	option iptables '1'
UCI
mkdir -p /opt/docker/volumes/agh-conf/_data /etc/jrccp
umask 077
cat >/opt/docker/volumes/agh-conf/_data/AdGuardHome.yaml <<'YAML'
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
cp /opt/docker/volumes/agh-conf/_data/AdGuardHome.yaml /etc/jrccp/agh-migrate.yaml
printf '\n/etc/jrccp/agh-migrate.yaml\n' >> /etc/sysupgrade.conf
test ! -e /etc/config/adguardhome
printf 'new firmware must not retain this old executable\n' >/usr/bin/rr-old
chmod 755 /usr/bin/rr-old
printf 'old cache\n' >/etc/rr-cache.tmp
/etc/init.d/network start
sleep 4
/etc/init.d/firewall restart
fw4 check
sysupgrade -l >/tmp/rr-files
for n in network firewall dhcp system dae daed honk daede dockerd mwan3 appfilter jrccp_portmap; do
 grep -Fxq "etc/config/$n" /tmp/rr-files || grep -Fxq "/etc/config/$n" /tmp/rr-files
done
grep -Eq '^/?etc/jrccp/agh-migrate.yaml$' /tmp/rr-files
! grep -Eq 'rr-old|rr-cache|/opt/docker/volumes' /tmp/rr-files
sysupgrade -b /tmp/rr-config.tgz
tar -tzf /tmp/rr-config.tgz | grep -q etc/config/network
tar -tzf /tmp/rr-config.tgz | grep -q etc/jrccp/agh-migrate.yaml
echo OLD_25_12_1_SEED_PASS
'''
def live(vm,tag,expected):
    ready(vm)
    time.sleep(5)
    upload(vm, 'ROLECHECK', r"""set -eux
uci show jrccp_portmap
uci show network
ip -4 -o addr show
ip -o link show
for i in 0 1 2 3 4; do
 n=eth$i
 test "$(cat /sys/class/net/$n/address)" = "$(uci get jrccp_portmap.$n.mac)"
 pci=$(basename "$(dirname "$(readlink -f "/sys/class/net/$n/device")")")
 test "$pci" = "$(uci get jrccp_portmap.$n.pci)"
 test "$(basename "$(readlink -f "/sys/class/net/$n/device/driver")")" = "$(uci get jrccp_portmap.$n.driver)"
done
test "$(uci get network.rrppp.device)" = eth3
test "$(uci get network.modem.device)" = eth2
test "$(uci get network.extra.device)" = eth1
test "$(uci get network.lan.ip6assign)" = 64
test "$(uci get network.rrdirect.ip6assign)" = 62
test "$(uci get network.rrppp.ipv6)" = 1
ip -4 -o addr show br-lan.1 | grep -q '192.168.1.1/24'
ip -4 -o addr show br-lan.186 | grep -q '192.168.0.1/24'
ip -4 -o addr show eth2 | grep -q '192.168.8.2/24'
ip -4 -o addr show eth1 | grep -q '192.168.2.1/24'
""")
    cmd(vm,'KERNEL','test "$(uname -r)" = '+expected+' && test "$(cat /sys/class/block/sda/sda2/size)" = 8388608')
    cmd(vm,'LATE','i=0; until nft list chain inet fw4 input_lan 2>/dev/null | grep -q R21-first && ip link show br-lan.1 && ip link show br-lan.186; do i=$((i+1)); test "$i" -lt 120 || break; sleep 1; done; test "$i" -lt 120',timeout=260)
    cmd(vm,'LINKS','ip -o link show; ip -o addr show; test "$(uci get network.rrppp.dns)" = "192.0.2.90 192.0.2.10" && test "$(uci get network.rrppp.device)" = eth3')
    cmd(vm,'VLAN','test "$(cat /sys/class/net/br-lan/bridge/vlan_filtering)" = 1 && grep -E "br-lan[.]1[[:space:]]*[|][[:space:]]*1[[:space:]]*[|][[:space:]]*br-lan" /proc/net/vlan/config && grep -E "br-lan[.]186[[:space:]]*[|][[:space:]]*186[[:space:]]*[|][[:space:]]*br-lan" /proc/net/vlan/config')
    cmd(vm,'TAGUCI','test "$(uci get network.rrv1.ports)" = "eth4:u*" && test "$(uci get network.rrv186.ports)" = eth4:t')
    cmd(vm,'ORDER',r'''nft list chain inet fw4 input_lan | awk '/R21-first/ && /accept/{a=NR} /R21-second/ && /reject/{b=NR} END{exit !(a && a<b)}' && fw4 check''')
    out=cmd(vm,'HASH','for n in '+' '.join(config)+'; do uci -q export "$n" >/tmp/u && echo "RAW=$n $(sha256sum /etc/config/$n)" && echo "UCI=$n $(sha256sum /tmp/u)" || exit 2; done')
    vals={f'{scope}-{key}':v for scope,key,v in re.findall(r'^(RAW|UCI)=(\w+) ([0-9a-f]{64}) ',out,re.M)}
    assert len(vals)==2*len(config),out
    (lab/(tag+'.json')).write_text(json.dumps(vals,indent=2)+'\n')
    return vals
def init():
    if not base.exists():sparse_expand()
    newcow(seed,base,'raw')
    vm=machine('R21_STOCK_SEED',seed)
    try:
        ready(vm);upload(vm,'STOCK_SEED',SEED)
        live(vm,'STOCK_BEFORE','6.12.94')
        management(vm)
        poweroff(vm)
    finally:end(vm)
    seed.chmod(0o400)
    print('OLD_25_12_1_SEED_PASS',sha(seed),flush=True)

def dns_over_client(tag):
    import socket, struct, ipaddress, http.client
    name=f'{tag.lower()}.r25.test'
    # Isolated host-side Linux TAP -> mapped management eth4 VLAN1 -> AGH:5353.
    # No SLIRP forwarding: exercise a real Ethernet peer and preserve LAN verification.
    for tcp in (False,True):
        for typ,addr in ((1,'192.0.2.123'),(28,'2001:db8::123')):
            q=struct.pack('!6H',0x2512,0x0100,1,0,0,0)+b''.join(bytes([len(s)])+s.encode() for s in name.split('.'))+b'\0'+struct.pack('!2H',typ,1)
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM if tcp else socket.SOCK_DGRAM) as sock:
                sock.settimeout(10)
                sock.connect(('192.168.1.1',5353))
                def exact(n):
                    b=b''
                    while len(b)<n:
                        c=sock.recv(n-len(b))
                        assert c,'DNS socket closed'
                        b+=c
                    return b
                if tcp:
                    sock.sendall(struct.pack('!H',len(q))+q)
                    b=exact(struct.unpack('!H',exact(2))[0])
                else:
                    sock.send(q)
                    b=sock.recv(4096)
            id,flags,qd,an,_,_=struct.unpack('!6H',b[:12])
            assert id==0x2512 and flags&0x8000 and flags&15==0 and qd==1 and an>0,(id,flags,qd,an,b)
            def skipname(pos):
                while True:
                    k=b[pos];pos+=1
                    if k==0:return pos
                    if k&0xc0==0xc0:return pos+1
                    assert k<=63
                    pos+=k
            pos=skipname(12)+4
            found=False
            for _ in range(an):
                pos=skipname(pos)
                rt,cls,ttl,ln=struct.unpack('!HHIH',b[pos:pos+10]);pos+=10
                found |= rt==typ and cls==1 and b[pos:pos+ln]==ipaddress.ip_address(addr).packed
                pos+=ln
            assert found,(name,tcp,typ,b)
            print('AGH_LAN_DNS_PASS',tag,'TCP' if tcp else 'UDP',typ,addr,flush=True)
    c=http.client.HTTPConnection('192.168.1.1',8080,timeout=10)
    c.request('GET','/');r=c.getresponse()
    assert r.status in (200,301,302,303,307,308),(r.status,r.read(200))
    print('AGH_LAN_WEB_PASS',tag,r.status,flush=True);c.close()

def plugins(vm,tag):
    upload(vm,'PLUGIN_READY',r'''set -eux
test ! -e /etc/jrccp/agh-migrate.yaml
test -s /etc/adguardhome/adguardhome.yaml
test "$(uci get adguardhome.config.enabled)" = 1
test "$(uci get adguardhome.config.work_dir)" = /opt/adguardhome/work
/etc/init.d/adguardhome enabled
/etc/init.d/dockerd enabled
test -s /usr/share/luci/menu.d/luci-app-adguardhome.json
test -s /usr/share/luci/menu.d/luci-app-jrccp-multidial.json
test -s /usr/share/luci/menu.d/luci-app-dockerman.json
test -s /www/luci-static/resources/view/adguardhome/config.js
test -s /www/luci-static/resources/view/jrccp-multidial/index.js
for t in argon bootstrap bootstrap-dark bootstrap-light vantage; do
 uci show luci | grep -F "='/luci-static/$t'"
done
test "$(uci get luci.main.mediaurlbase)" = /luci-static/bootstrap
i=0; until pidof AdGuardHome >/dev/null && docker info >/dev/null 2>&1; do i=$((i+1)); if [ "$i" -ge 90 ]; then logread | tail -100; exit 1; fi; sleep 2; done
test "$(docker info --format '{{.Driver}}')" = vfs
test -z "$(docker ps -a --filter name=adguardhome -q)"
grep -q '127.0.0.1:1856' /etc/adguardhome/adguardhome.yaml
grep -q 'port: 5353' /etc/adguardhome/adguardhome.yaml
grep -q '0.0.0.0:8080' /etc/adguardhome/adguardhome.yaml
sysupgrade -l | grep -Eq '^/?etc/adguardhome/adguardhome.yaml$'
dnsmasq --conf-file=/dev/null --listen-address=127.0.0.1 --bind-interfaces --port=1856 --pid-file=/tmp/r25dns.pid --address=/r25.test/192.0.2.123 --address=/r25.test/2001:db8::123 --no-resolv
''',280)
    cmd(vm,'DNS_LISTEN','netstat -lntup; ip neigh show; nft list chain inet fw4 input_lan; logread | grep -Ei "AdGuardHome|jrccp-agh" | tail -40')
    try:
        dns_over_client(tag)
    except Exception:
        cmd(vm,'DNS_FAILURE','netstat -lntup; ip route; ip neigh show; nft list chain inet fw4 input_lan; logread | tail -100')
        raise
    if tag=='AFTER1':
        upload(vm,'DOCKER_FIRST',r'''set -ex
mkdir -p /tmp/r25-root/bin /tmp/r25-root/lib
cp /bin/busybox /tmp/r25-root/bin/busybox
for f in /lib/ld-musl* /lib/libc.so* /lib/libgcc_s.so*; do [ -e "$f" ] || continue; cp -L "$f" /tmp/r25-root/lib/"$(basename "$f")"; done
tar -C /tmp/r25-root -cf /tmp/r25-root.tar .
docker import /tmp/r25-root.tar jrccp-r25:local
docker run --rm --network none jrccp-r25:local /bin/busybox echo R25_DOCKER_NONE_PASS
docker run --rm --network bridge jrccp-r25:local /bin/busybox ip addr | grep -q '172.17.'
docker volume create jr25-reboot-volume
docker run --rm --network none -v jr25-reboot-volume:/data jrccp-r25:local /bin/busybox sh -c 'echo reboot-persisted >/data/sentinel'
''',180)
    else:
        upload(vm,'DOCKER_REBOOT',r'''set -ex
docker run --rm --network none -v jr25-reboot-volume:/data jrccp-r25:local /bin/busybox cat /data/sentinel | grep -Fx reboot-persisted
docker run --rm --network bridge jrccp-r25:local /bin/busybox ip addr | grep -q '172.17.'
''',100)
    # Actual authenticated LuCI views, not only installed packages.
    upload(vm,'AUTH_LUCI',r'''set -ex
printf '%s\n%s\n' 'r25fixture-password' 'r25fixture-password' | passwd root
curl -sS -c /tmp/r25-cookie -o /tmp/r25-login -X POST --data 'luci_username=root&luci_password=r25fixture-password' http://127.0.0.1/cgi-bin/luci/
grep -q sysauth /tmp/r25-cookie
for route in admin/network/jrccp-multidial admin/services/dockerman/overview admin/services/adguardhome; do
 curl -fSs -b /tmp/r25-cookie -o /tmp/r25-page http://127.0.0.1/cgi-bin/luci/$route
 test -s /tmp/r25-page
 if grep -q 'name="luci_password"' /tmp/r25-page; then exit 1; fi
 echo PAGE_AUTHENTICATED_$route
done
''',120)

def candidate(file,hashv,kernel):
    file=P.Path(file).resolve()
    assert sha(file)==hashv
    assert seed.exists() and (lab/'STOCK_BEFORE.json').exists()
    work=lab/('candidate-'+hashv[:12]);work.mkdir()
    disk=work/'upgrade.qcow2';newcow(disk,seed,'qcow2')
    media=work/'source.ext4';stage=work/'stage';stage.mkdir()
    shutil.copyfile(file,stage/'image.img.gz')
    with media.open('xb') as f:f.truncate(max(128*1024*1024, file.stat().st_size*2+32*1024*1024))
    run('mke2fs','-q','-t','ext4','-m','0','-L','R21source','-d',str(stage),str(media));media.chmod(0o400)
    vm=machine('R21_STOCK_BEFORE',disk,media)
    try:
        cmd(vm,'OLD_BOOT_COMPLETE','i=0; until logread | grep -q "init complete"; do i=$((i+1)); test "$i" -lt 120 || break; sleep 1; done; test "$i" -lt 120',timeout=260)
        upload(vm,'RESTORE_OLD_ROLES',r"""set -eu
/etc/init.d/network stop
i=0; while pidof netifd >/dev/null; do i=$((i+1)); test "$i" -lt 30; sleep 1; done
for p in /sys/class/net/eth*; do
 n=$(basename "$p"); idx=$(cat "$p/ifindex"); ip link set dev "$n" down; ip link set dev "$n" name "r23old$idx"
done
for p in /sys/class/net/r23old*; do
 n=$(basename "$p"); mac=$(cat "$p/address")
 last=$(printf '%s' "$mac" | cut -d: -f6 | cut -c2)
 role=$((4-last)); test "$mac" = "$(uci get jrccp_portmap.eth$role.mac)"
 ip link set dev "$n" name "eth$role"
done
/etc/init.d/network start
/etc/init.d/firewall restart
""")
        before=live(vm,'BEFORE','6.12.94')
        # Old stock has no portmap service; we manually moved links after its boot.
        # Rebind an address-scoped Dropbear only in this old fixture, never after candidate boot.
        cmd(vm,'OLD_FIXTURE_REBIND_SSH','/etc/init.d/dropbear restart; i=0; until netstat -lntp | grep -q "192.168.1.1:22"; do i=$((i+1)); test "$i" -lt 60 || break; sleep 1; done; test "$i" -lt 60',timeout=180)
        management(vm)
        oldtexts={k:filetext(vm,'OLD_'+k,k,before['RAW-'+k]) for k in ('dhcp','system','daede','mwan3')}
        assert before==json.loads((lab/'STOCK_BEFORE.json').read_text())
        cmd(vm,'COPY','test "$(cat /sys/class/block/vda/ro)" = 1 && mkdir -p /tmp/media && mount -t ext4 -o ro,noload /dev/vda /tmp/media && cp /tmp/media/image.img.gz /tmp/r21.img.gz && umount /tmp/media && test "$(sha256sum /tmp/r21.img.gz | cut -d" " -f1)" = '+hashv,timeout=480)
        cmd(vm,'PRETEST','sysupgrade -T /tmp/r21.img.gz',timeout=480)
        if os.environ.get('JRCCP_PRETEST_ONLY')=='1':
            print('STOCK_REBOOT_REVERSE_MAP_HTTP_SSH_PRETEST_PASS',flush=True)
            poweroff(vm)
            return
        vm.sendline('sysupgrade /tmp/r21.img.gz')
        vm.expect('Commencing upgrade',timeout=300)
        vm.expect(pexpect.EOF,timeout=3600)
        log=vm.before.replace('\r','')
        assert 'Writing image to /dev/sda2' in log and 'reboot' in log.lower(), log[-2000:]
        assert not re.search('Upgrade aborted|No space left|failed to write|Read-only file system',log,re.I)
    finally:end(vm)
    for tag in ('AFTER1','AFTER2'):
        vm=machine('R21_STOCK_'+tag,disk,media)
        try:
            val=live(vm,tag,kernel)
            diff=[k for k,v in val.items() if before.get(k)!=v]
            print('raw/UCI changed',tag,diff,flush=True)
            expected={'dhcp':lambda a:a.replace("\toption leasefile '/tmp/odhcpd.leases'\n\toption leasetrigger '/usr/sbin/odhcpd-update'\n",'').replace("\toption hostsdir '/tmp/hosts'\n","\toption hostsdir '/tmp/hosts'\n\toption leasedir '/tmp/odhcpd/leases'\n"),
                      'system':lambda a:a.replace("\toption apk_mirror 'https://mirrors.vsean.net/openwrt'\n","\toption apk_mirror 'https://mirrors.vsean.net/openwrt'\n\toption anon_mount '1'\n"),
                      'daede':lambda a:"\n"+a+"\nconfig daede 'config'\n\toption active_backend 'daed'\n\n",
                      'mwan3':lambda a:"\n"+a+"\nconfig globals 'globals'\n\toption local_source 'none'\n\n"}
            # Compare exact bytes by reading base64 alternatives through serial: files are
            # ASCII, use sha of the reviewed transformation (not broad exclusions).
            if tag=='AFTER1':
                allowed={f'{scope}-{k}' for scope in ('RAW','UCI') for k in expected}
                assert set(diff)==allowed,diff
                for k,transform in expected.items():
                    raw=oldtexts[k]
                    # cmd returns actual shell output, including terminal CR stripped.
                    # Compare expected differences directly against displayed raw bytes.
                    new=filetext(vm,'NEW_'+k,k,val['RAW-'+k])
                    assert transform(raw)==new,(k,repr(transform(raw)),repr(new))
                post=val
            else: assert val==post
            cmd(vm,'DRIVERS','test -d /sys/module/mlx5_core && test -d /sys/module/mlxfw && test -d /sys/module/r8125')
            cmd(vm,'PORTMAP','test -e /etc/rc.d/S15jrccp-portmap && logread | grep -q "eth4 identity verified"')
            cmd(vm,'REFUSE_LIVE','! /usr/sbin/jrccp-portmap apply')
            cmd(vm,'CLEAN','test ! -e /usr/bin/rr-old && test ! -e /etc/rr-cache.tmp && test ! -e /boot/sysupgrade.tgz && test ! -e /tmp/sysupgrade.tar && test ! -e /sysupgrade.tgz && test -s /sys/kernel/btf/vmlinux')
            management(vm)
            plugins(vm,tag)
            poweroff(vm)
        finally:end(vm)
    print('R25_STOCK_NATIVE_UPGRADE_FIVE_REVERSED_ROLES_TWO_REBOOTS_PLUGIN_PASS',hashv,flush=True)
if __name__=='__main__':
    if sys.argv[1]=='seed':init()
    elif sys.argv[1]=='upgrade':candidate(*sys.argv[2:])
    else:raise ValueError(sys.argv[1])
