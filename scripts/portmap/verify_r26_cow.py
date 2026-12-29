#!/usr/bin/env python3
"""Exact R25 COW preflight; patch only R26 portmap helper/profile in fixture.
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
net=[]
for i in range(5):
    back=('tap,id=n0,ifname=r26ppp,script=no,downscript=no' if i==0 else
          'tap,id=n1,ifname=r26lan,script=no,downscript=no' if i==1 else
          'tap,id=n3,ifname=r26direct,script=no,downscript=no' if i==3 else f'hubport,id=n{i},hubid={i}')
    net+=['-netdev',back,'-device',f'virtio-net-pci,netdev=n{i},mac=02:26:00:00:00:{i:02x},addr={0x10+i:x}']
def boot(tag):
    return start(tag,args(f'file={disk},format=qcow2,if=none,id=bootdisk',
      ['-device','virtio-scsi-pci,id=scsi0','-device','scsi-hd,drive=bootdisk,bus=scsi0.0,bootindex=1'],net))
def upload(vm,tag,s,t=180):run_script(vm,tag,s.encode('ascii'),t)
def off(vm):vm.sendline('sync; poweroff');vm.expect(pexpect.EOF,timeout=180)
def web(addr,tag):
    c=http.client.HTTPConnection(addr,80,timeout=10)
    c.request('GET','/cgi-bin/luci/');r=c.getresponse()
    assert r.status==403 and r.getheader('x-luci-login-required')=='yes',(r.status,r.getheaders())
    assert b'luci_password' in r.read();c.close()
    print('DIRECT_LAN_LUCI_LOGIN_PASS',tag,addr,flush=True)
    with socket.create_connection((addr,22),timeout=5) as s:
        assert s.makefile('rb').readline(256).startswith(b'SSH-')
    print('DIRECT_LAN_LUCI_SSH_PASS',tag,addr,flush=True)
vm=boot('R26_SEED')
try:
    wait_ready(vm,'SEED')
    helper=(p/'jrccp-portmap').read_text()
    expected=hashlib.sha256(helper.encode()).hexdigest()
    upload(vm,'INSTALL_HELPER',"set -eu\ncat >/usr/sbin/jrccp-portmap <<'R26_HELPER'\n"+helper+"R26_HELPER\nchmod 755 /usr/sbin/jrccp-portmap\ntest \"$(sha256sum /usr/sbin/jrccp-portmap | cut -d' ' -f1)\" = "+expected,240)
    upload(vm,'SEED_REAL_TOPOLOGY',r'''set -eux
test ! -e /etc/config/jrccp_portmap
# QEMU represents physical PCI slots with synthetic VirtIO, never claims real physical hardware.
mkdir -p /usr/share/jrccp-portmap
for pair in eth0:12 eth1:13 eth2:14 eth3:10 eth4:11; do
 role=${pair%:*}; slot=${pair#*:}; pci=0000:00:$slot.0
 path=/sys/bus/pci/devices/$pci
 printf '%s %s %s %s %s\n' "$role" "$pci" "$(cat "$path/vendor")" "$(cat "$path/device")" virtio_net
done >/usr/share/jrccp-portmap/pve-five-port.profile
# The fallback is driven by PCI roles, not the enum at this boot.
cat /usr/share/jrccp-portmap/pve-five-port.profile
ip -br link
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
uci -q delete dropbear.@dropbear[0].Interface || :
uci -q delete dropbear.@dropbear[0].DirectInterface || :
uci commit dropbear
uci commit network
uci commit firewall
test ! -e /etc/config/jrccp_portmap
echo EXACT_LOGICAL_TOPOLOGY_WITHOUT_MAP_SEEDED
''',180)
    off(vm)
finally:end(vm)
for tag in ('BOOT1','BOOT2'):
    vm=boot(tag)
    try:
        wait_ready(vm,tag)
        upload(vm,'VERIFY_ROLE_'+tag,r'''set -eux
test -s /etc/config/jrccp_portmap
for pair in eth0:02 eth1:03 eth2:04 eth3:00 eth4:01; do
 role=${pair%:*}; last=${pair#*:}; test "$(cat /sys/class/net/$role/address)" = "02:26:00:00:00:$last"
 test "$(uci get jrccp_portmap.$role.mac)" = "02:26:00:00:00:$last"
done
test "$(ls -l /etc/config/jrccp_portmap | awk '{print $1}')" = -rw-------
test "$(uci get network.lan.device)" = eth4
test "$(uci get network.wan.device)" = eth3
test "$(uci get network.lan1.device)" = br-lan1
test "$(uci get network.modem.device)" = eth2
ip -4 addr show eth4 | grep -q '192.168.1.1/24'
ip -4 addr show br-lan1 | grep -q '192.168.0.1/24'
ip -4 addr show eth2 | grep -q '192.168.8.2/24'
nft list chain inet fw4 input | grep -E 'iifname "eth4".*jump input_lan'
nft list chain inet fw4 input | grep -E 'iifname "br-lan1".*jump input_lan1'
i=0; until [ "$(ubus call network.interface.wan status | jsonfilter -e '@.up')" = true ]; do i=$((i+1)); if [ "$i" -ge 60 ]; then logread | tail -100; exit 1; fi; sleep 2; done
test "$(ubus call network.interface.wan status | jsonfilter -e '@.device')" = eth3
test "$(ubus call network.interface.wan status | jsonfilter -e '@.l3_device')" = pppoe-wan
uci show dropbear
netstat -lntp | grep ':22 '
! /usr/sbin/jrccp-portmap apply
logread | grep jrccp-portmap
''',280)
        if tag=='BOOT1':cmd(vm,'FALLBACK_LOG','logread | grep -q "Five-port profile verified and local identity map saved"')
        web('192.168.1.1',tag); web('192.168.0.1',tag)
        cmd(vm,'RUNTIME_MAP','sha256sum /etc/config/jrccp_portmap; sysupgrade -l | grep -Eq "^/?etc/config/jrccp_portmap$"')
        print('REAL_BOOT_WITHOUT_SAVED_MAP_AND_PPPOE_WEB_PASS',tag,flush=True)
        off(vm)
    finally:end(vm)
print('R26_COW_REAL_TOPOLOGY_PASS',flush=True)
