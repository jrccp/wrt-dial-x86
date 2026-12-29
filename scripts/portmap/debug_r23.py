#!/usr/bin/env python3
"""Real target boot twice with intentionally reversed persisted NIC roles; no external network."""
import pathlib, subprocess, sys, pexpect
from stock_boot_readiness import wait_ready, run_script
audit=pathlib.Path(sys.argv[1]).resolve()
disk=audit/'portmap-fixture.qcow2'
subprocess.run(['qemu-img','create','-f','qcow2','-F','raw','-b',str(audit/'audit.raw'),str(disk)],check=True)
def run(vm,cmd,idx):
    vm.sendline('('+cmd+f'); rc=$?; printf "\\n__PM_{idx}_%s__\\n" "$rc"')
    vm.expect(rf'\r*\n__PM_{idx}_(\d+)__\r*\n',timeout=120)
    assert vm.match.group(1)=='0',(idx,cmd,vm.before[-4000:])
args=['-M','pc','-accel','tcg','-smp','2','-m','2048','-display','none','-serial','stdio','-monitor','none','-no-reboot',
      '-drive',f'file={disk},format=qcow2,if=none,id=bootdisk',
      '-device','virtio-scsi-pci,id=scsi0','-device','scsi-hd,drive=bootdisk,bus=scsi0.0,bootindex=1']
for i in range(5):
    args+=['-netdev',f'hubport,id=n{i},hubid={i}','-device',f'virtio-net-pci,netdev=n{i},mac=02:40:00:00:00:{i:02x},addr={0x12+i:x}']
for boot in (1,2,3):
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
                source=pathlib.Path(__file__).with_name('jrccp-portmap').read_bytes()
                patch=b"cat >/usr/sbin/jrccp-portmap <<'JRCCP_PATCH_EOF'\n"+source+b"\nJRCCP_PATCH_EOF\nchmod 0755 /usr/sbin/jrccp-portmap\n"
                run_script(vm,'INJECT_FIXED_HELPER_IN_QEMU_COW',patch,420)
                run(vm,'for i in 0 1 2 3 4; do test -e /sys/class/net/eth$i/device || exit 1; done',2)
                run(vm,'/usr/sbin/jrccp-portmap capture > /tmp/portmap.orig && test "$(grep -c "^config port " /tmp/portmap.orig)" = 5',3)
                run(vm,"sed -e \"s/config port 'eth0'/config port 'tmp4'/\" -e \"s/config port 'eth1'/config port 'tmp3'/\" -e \"s/config port 'eth3'/config port 'eth1'/\" -e \"s/config port 'eth4'/config port 'eth0'/\" -e \"s/config port 'tmp4'/config port 'eth4'/\" -e \"s/config port 'tmp3'/config port 'eth3'/\" /tmp/portmap.orig > /etc/config/jrccp_portmap && test $(uci -q get jrccp_portmap.meta.version) = 1",4)
                run(vm,'sysupgrade -l | grep -Fx /etc/config/jrccp_portmap',5)
                run(vm,'sync',6)
                vm.sendline('poweroff')
                vm.expect(pexpect.EOF,timeout=120)
            else:
                run(vm,'logread | grep -i jrccp-portmap || true; ip -br link',9)
                run(vm,'for i in 0 1 2 3 4; do n=eth$i; test "$(cat /sys/class/net/$n/address)" = "$(uci -q get jrccp_portmap.$n.mac)" || exit 1; p=$(readlink -f /sys/class/net/$n/device); test "$(basename "${p%/*}")" = "$(uci -q get jrccp_portmap.$n.pci)" || exit 1; done',2)
                run(vm,'logread | grep -q "eth4 identity verified"',3)
                run(vm,'! /usr/sbin/jrccp-portmap apply',4)
                run(vm,'test -s /sys/kernel/btf/vmlinux',5)
                print('R24_HELPER_PATCHED_R23_COW_REVERSED_FIVE_PASS',boot,flush=True)
                vm.sendline('sync; poweroff'); vm.expect(pexpect.EOF,timeout=120)
        finally:
            if vm.isalive():vm.terminate(force=True)
disk.unlink()
