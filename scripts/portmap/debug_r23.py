#!/usr/bin/env python3
"""Real target boot twice with intentionally reversed persisted NIC roles; no external network."""
import pathlib, subprocess, sys, pexpect
from stock_boot_readiness import wait_ready
audit=pathlib.Path(sys.argv[1]).resolve()
disk=audit/'portmap-fixture.qcow2'
subprocess.run(['qemu-img','create','-f','qcow2','-F','raw','-b',str(audit/'audit.raw'),str(disk)],check=True)
def run(vm,cmd,idx):
    vm.sendline(cmd+f'; rc=$?; printf "\\n__PM_{idx}_%s__\\n" "$rc"')
    vm.expect(rf'\r*\n__PM_{idx}_(\d+)__\r*\n',timeout=120)
    assert vm.match.group(1)=='0',(idx,cmd,vm.before[-4000:])
args=['-M','pc','-accel','tcg','-smp','2','-m','2048','-display','none','-serial','stdio','-monitor','none','-no-reboot',
      '-drive',f'file={disk},format=qcow2,if=none,id=bootdisk',
      '-device','virtio-scsi-pci,id=scsi0','-device','scsi-hd,drive=bootdisk,bus=scsi0.0,bootindex=1']
for i in range(5):
    args+=['-netdev',f'hubport,id=n{i},hubid={i}','-device',f'virtio-net-pci,netdev=n{i},mac=02:40:00:00:00:{i:02x},addr={0x12+i:x}']
for boot in (1,2):
    with (audit/f'portmap-boot{boot}.log').open('w') as log:
        vm=pexpect.spawn('qemu-system-x86_64',args,encoding='utf8',codec_errors='replace',timeout=240,echo=False)
        vm.logfile_read=log
        try:
            vm.expect('Please press Enter to activate this console')
            vm.sendline('')
            vm.expect(r'root@[^:]*:[^\r\n]*#\s*')
            wait_ready(vm,f'PORTMAP_{boot}')
            run(vm,'test -x /usr/sbin/jrccp-portmap && test -e /etc/rc.d/S15jrccp-portmap',0)
            run(vm,'test -d /sys/module/mlx5_core && test -d /sys/module/r8125 && test -d /sys/module/mlxfw',1)
            if boot==1:
                run(vm,'for i in 0 1 2 3 4; do test -e /sys/class/net/eth$i/device || exit 1; done',2)
                run(vm,'/usr/sbin/jrccp-portmap capture > /tmp/portmap.orig && test "$(grep -c "^config port " /tmp/portmap.orig)" = 5',3)
                run(vm,"sed -e \"s/config port 'eth0'/config port 'tmp4'/\" -e \"s/config port 'eth1'/config port 'tmp3'/\" -e \"s/config port 'eth3'/config port 'eth1'/\" -e \"s/config port 'eth4'/config port 'eth0'/\" -e \"s/config port 'tmp4'/config port 'eth4'/\" -e \"s/config port 'tmp3'/config port 'eth3'/\" /tmp/portmap.orig > /etc/config/jrccp_portmap && test $(uci -q get jrccp_portmap.meta.version) = 1",4)
                run(vm,'sysupgrade -l | grep -Fx /etc/config/jrccp_portmap',5)
                run(vm,'sync',6)
                vm.sendline('poweroff')
                vm.expect(pexpect.EOF,timeout=120)
            else:
                run(vm,'sleep 15',2)
                run(vm,'logread | grep -i -e jrccp-portmap -e netifd || true; ip -br link; ls -l /sys/class/net',3)
                run(vm,'for n in /sys/class/net/*; do echo "$n"; cat "$n/address" "$n/addr_assign_type" 2>/dev/null; readlink -f "$n/device" "$n/device/driver" 2>/dev/null; done; true',4)
                run(vm,'uci show jrccp_portmap; ps w | grep -E "portmap|netifd"; true',5)
                run(vm,'/etc/init.d/network stop; sleep 3; pidof netifd || true',6)
                run(vm,'sh -x /usr/sbin/jrccp-portmap apply; echo TRACE_RC=$?; ip -br link; true',7)
                run(vm,'logread | grep -i jrccp-portmap || true',8)
                print('DIAGNOSTIC_CAPTURED_NOT_A_PASS',flush=True)
        finally:
            if vm.isalive():vm.terminate(force=True)
disk.unlink()
