#!/usr/bin/env python3
"""Exact unmodified R25 COW manual interface-swap web reproduction.
Five synthetic PCI devices, exact role topology, real isolated peer and PPPoE."""
import pathlib as P, gzip, hashlib, subprocess as sp, time, sys, socket, http.client, pexpect
from labvm import start,cmd,end,args
from stock_boot_readiness import run_script, wait_ready
p=P.Path(__file__).resolve().parent
image=p/'candidate/NOT-FOR-FLASH-x86-6.18.68.img.gz'
assert hashlib.file_digest(image.open('rb'),'sha256').hexdigest()=='afff5f4a8bc1f00c1909c4d6fffb760eb643a09ede4ed957531fba922781ff74'
raw=p/'base.raw'
with gzip.open(image,'rb') as i,raw.open('xb') as o:
    while b:=i.read(1024*1024):
        if any(b):o.write(b)
        else:o.seek(len(b),1)
    o.truncate(o.tell())
disk=p/'work.qcow2'
sp.run(['qemu-img','create','-f','qcow2','-F','raw','-b',str(raw),str(disk)],check=True)
media=p/'diag.ext4'
stage=p/'diag'; stage.mkdir()
sp.run(['gcc','-O2','-static','-Wall','-Wextra','-Werror',str(p/'tcprobe.c'),'-o',str(stage/'tcprobe')],check=True)
with media.open('xb') as f:f.truncate(8*1024*1024)
sp.run(['mke2fs','-q','-t','ext4','-m','0','-d',str(stage),str(media)],check=True)
net=[]
for i in range(5):
    back=('tap,id=n4,ifname=r26ppp,script=no,downscript=no' if i==4 else
          'tap,id=n3,ifname=r26lan,script=no,downscript=no' if i==3 else
          'tap,id=n1,ifname=r26direct,script=no,downscript=no' if i==1 else f'hubport,id=n{i},hubid={i}')
    net+=['-netdev',back,'-device',f'virtio-net-pci,netdev=n{i},mac=02:26:00:00:00:{i:02x},addr={0x10+i:x}']
def boot(tag):
    return start(tag,args(f'file={disk},format=qcow2,if=none,id=bootdisk',
      ['-device','virtio-scsi-pci,id=scsi0','-device','scsi-hd,drive=bootdisk,bus=scsi0.0,bootindex=1','-drive',f'file={media},format=raw,if=virtio,readonly=on'],net))
def upload(vm,tag,s,t=180):run_script(vm,tag,s.encode('ascii'),t)
def off(vm):vm.sendline('sync; poweroff');vm.expect(pexpect.EOF,timeout=180)

def web_probe(tag, expect=None):
    result={}
    for addr in ('192.168.1.1','192.168.0.1'):
        try:
            c=http.client.HTTPConnection(addr,80,timeout=4)
            c.request('GET','/cgi-bin/luci/');r=c.getresponse()
            status=r.status; login=r.getheader('x-luci-login-required'); form=b'luci_password' in r.read()
            c.close(); result[addr]=(status,login,form)
        except Exception as exc:result[addr]=(type(exc).__name__,str(exc))
    print('HOST_WEB_PROBE',tag,result,flush=True)
    ok=result['192.168.1.1']==(403,'yes',True)
    if expect is not None:assert ok==expect,(tag,result)
    return ok
def diagnose(vm,tag):
    upload(vm,'DIAG_'+tag,r"""set -x
ip -br addr
ip -4 route
ip neigh
netstat -lntp | grep -E ':80 |:443 |:22 '
pidof uhttpd rpcd || :
uci -q get network.lan.device
uci -q get network.wan.device
ubus call network.interface.wan status | jsonfilter -e '@.up' -e '@.device' -e '@.l3_device'
nft list chain inet fw4 input
nft list chain inet fw4 input_lan
for n in eth3 eth4 pppoe-wan; do echo "-- $n"; /tmp/r26diag/tcprobe "$n" ingress || :; /tmp/r26diag/tcprobe "$n" egress || :; done
curl -sS -o /dev/null -w 'LOOPBACK_LUCI=%{http_code}\n' --max-time 3 http://127.0.0.1/cgi-bin/luci/ || :
curl -sS -o /dev/null -w 'LAN_LUCI=%{http_code}\n' --max-time 3 http://192.168.1.1/cgi-bin/luci/ || :
exit 0
""",120)
vm=boot('R25_WEB_SEED')
try:
    wait_ready(vm,'SEED')
    upload(vm,'SEED',r"""set -eux
test ! -e /etc/config/jrccp_portmap
for i in 0 1 2 3 4; do test "$(cat /sys/class/net/eth$i/address)" = "02:26:00:00:00:0$i"; done
# eth3 now physically LAN peer, eth4 physically PPP peer. Old logical settings still opposite.
uci set network.lan.device=eth4
uci set network.lan.proto=static
uci set network.lan.ipaddr=192.168.1.1
uci set network.lan.netmask=255.255.255.0
uci set network.lan.ip6assign=64
uci set network.wan=interface
uci set network.wan.device=eth3
uci set network.wan.proto=pppoe
uci set network.wan.username=synthetic-test-only
uci set network.wan.password=synthetic-test-only
uci set network.wan.peerdns=0
uci set network.wan.ipv6=0
uci set network.wan.auto=1
uci set network.wan6=interface
uci set network.wan6.device=@wan
uci set network.wan6.proto=dhcpv6
uci set network.wan6.auto=0
uci set network.modem=interface
uci set network.modem.device=eth2
uci set network.modem.proto=static
uci set network.modem.ipaddr=192.168.8.2
uci set network.modem.netmask=255.255.255.0
for d in $(uci -X show network | sed -n 's/^network\.\([A-Za-z0-9_]*\)=device$/\1/p'); do if [ "$(uci -q get network.$d.name)" = br-lan ]; then uci -q delete network.$d.ports; uci add_list network.$d.ports=eth0; fi; done
uci set network.r26direct=device
uci set network.r26direct.type=bridge
uci set network.r26direct.name=br-lan1
uci add_list network.r26direct.ports=eth1
uci set network.lan1=interface
uci set network.lan1.proto=static
uci set network.lan1.device=br-lan1
uci set network.lan1.ipaddr=192.168.0.1
uci set network.lan1.netmask=255.255.255.0
uci set network.lan1.ip6assign=62
# Ensure WAN and LAN zone logical membership exists, matching real policy.
for zone in lan wan; do
 z=
 for q in $(uci -X show firewall | sed -n 's/^firewall\.\([A-Za-z0-9_]*\)=zone$/\1/p'); do [ "$(uci -q get firewall.$q.name)" != "$zone" ] || z=$q; done
 if [ -z "$z" ]; then
  z=r26$zone
  uci set firewall.$z=zone
  uci set firewall.$z.name=$zone
  uci set firewall.$z.output=ACCEPT
  if [ "$zone" = lan ]; then uci set firewall.$z.input=ACCEPT; uci set firewall.$z.forward=ACCEPT; else uci set firewall.$z.input=REJECT; uci set firewall.$z.forward=REJECT; fi
 fi
 uci -q del_list firewall.$z.network=$zone || :
 uci add_list firewall.$z.network=$zone
done
uci set firewall.r26lan1=zone
uci set firewall.r26lan1.name=lan1
uci add_list firewall.r26lan1.network=lan1
uci set firewall.r26lan1.input=ACCEPT
uci set firewall.r26lan1.output=ACCEPT
uci set firewall.r26lan1.forward=ACCEPT
uci set firewall.r26forward=forwarding
uci set firewall.r26forward.src=lan1
uci set firewall.r26forward.dest=wan
uci commit network
uci commit firewall
test ! -e /etc/config/jrccp_portmap

uci set firewall.@defaults[0].input=DROP
uci commit firewall
echo EXACT_R25_OLD_LOGICAL_ROLE_SEEDED
""",180)
    off(vm)
finally:end(vm)
vm=boot('R25_WEB_MANUAL')
try:
    wait_ready(vm,'MANUAL')
    time.sleep(5)
    cmd(vm,'MOUNT_READONLY_DIAG','test "$(cat /sys/class/block/vda/ro)" = 1 && mkdir -p /tmp/r26diag && mount -t ext4 -o ro,noload /dev/vda /tmp/r26diag && test -x /tmp/r26diag/tcprobe')
    diagnose(vm,'BEFORE_SWAP')
    web_probe('BEFORE_SWAP',False)
    # Reproduce manual change without forcing a service restart or rewriting security rules.
    upload(vm,'MANUAL_SWAP',r"""set -ex
uci set network.lan.device=eth3
uci set network.wan.device=eth4
uci commit network
ubus call network reload
i=0; until [ "$(ubus call network.interface.wan status | jsonfilter -e '@.up')" = true ] && ip -4 addr show eth3 | grep -q '192.168.1.1/24'; do
 i=$((i+1)); if [ "$i" -ge 80 ]; then logread | tail -80; exit 1; fi; sleep 2
done
echo MANUAL_SWAP_PPPOE_AND_ADDRESS_PASS
""",240)
    diagnose(vm,'AFTER_NETWORK_RELOAD')
    after=web_probe('AFTER_NETWORK_RELOAD')
    cmd(vm,'FW_RELOAD','/etc/init.d/firewall reload')
    diagnose(vm,'AFTER_FW_RELOAD')
    after_fw=web_probe('AFTER_FW_RELOAD')
    print('RELOAD_COMPARISON',after,after_fw,flush=True)
    if not after_fw:
        cmd(vm,'UHTTPD_RESTART','/etc/init.d/uhttpd restart')
        diagnose(vm,'AFTER_UHTTPD_RESTART')
        web_probe('AFTER_UHTTPD_RESTART',True)
    # Test the stale DAE interface binding that was observed on the old physical system.
    # Product DAE is used, but user config is never copied; if unsuccessful preserve exact diagnostics.
    def dae_case(lan,tag):
        try:
            upload(vm,'DAE_START_'+tag,r"""set -eux
umask 077
cat >/tmp/r26-web.dae <<'DAE'
global {
  log_level: info
  auto_config_kernel_parameter: true
  disable_waiting_network: true
  lan_interface: """+lan+r"""
  wan_interface: pppoe-wan
  fallback_resolver: '127.0.0.1:1856'
}
dns {
  bind: '127.0.0.1:19999'
  upstream {
    local: 'udp://127.0.0.1:1856'
  }
  routing {
    request {
      fallback: local
    }
  }
}
routing {
  fallback: direct
}
DAE
dnsmasq --conf-file=/dev/null --listen-address=127.0.0.1 --bind-interfaces --port=1856 --pid-file=/tmp/r26dns.pid --address=/r26.test/192.0.2.123 --no-resolv 2>/dev/null || :
/usr/bin/dae run -c /tmp/r26-web.dae >/tmp/r26-web-dae.log 2>&1 &
echo $! >/tmp/r26-web-dae.pid
i=0
until /tmp/r26diag/tcprobe """+lan+r""" ingress && /tmp/r26diag/tcprobe pppoe-wan ingress; do
 i=$((i+1)); if [ "$i" -ge 45 ]; then cat /tmp/r26-web-dae.log; exit 1; fi; sleep 1
done
echo DAE_ATTACH_PASS
""",150)
            diagnose(vm,tag)
            ok=web_probe(tag)
            print('DAE_CASE_RESULT',tag,ok,flush=True)
            return ok
        finally:
            cmd(vm,'DAE_STOP_'+tag,'test ! -f /tmp/r26-web-dae.pid || { kill "$(cat /tmp/r26-web-dae.pid)" 2>/dev/null || :; sleep 3; }; tail -50 /tmp/r26-web-dae.log || :')
    try: stale=dae_case('eth4','STALE_DAE')
    except Exception as exc:
        print('STALE_DAE_SETUP_FAILED',repr(exc),flush=True); stale=None
    correct=dae_case('eth3','UPDATED_DAE')
    assert correct,'correct interface DAE with real host Web failed'
    print('R25_MANUAL_SWAP_WEB_DIAGNOSTIC_RESULTS',after,after_fw,stale,correct,flush=True)
finally:end(vm)
