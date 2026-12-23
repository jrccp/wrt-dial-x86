#!/usr/bin/env python3
"""P0 exact-image candidate-to-candidate upgrade in a disposable offline VM.
No production image or physical disk. Existing audit.raw stays read-only source.
"""
from pathlib import Path
import time
import hashlib,os,shutil,struct,subprocess,sys,tempfile,uuid,zlib
import pexpect
img=Path(sys.argv[1]).resolve(); audit=Path(sys.argv[2]).resolve()
raw=audit/'audit.raw'; assert raw.is_file() and img.is_file()
HERE=Path(__file__).resolve().parent
UUID='6f5b928a-39c7-4dd1-9b8c-896bd0eb1c11'
def call(*args): subprocess.run(args,check=True)
def partitions(path):
    with path.open('rb') as f:
        f.seek(512);h=f.read(512); assert h[:8]==b'EFI PART'
        hlen,crc=struct.unpack_from('<II',h,12)
        assert zlib.crc32(h[:16]+b'\0'*4+h[20:hlen])==crc
        pos,num,size,crc=struct.unpack_from('<QIII',h,72)
        f.seek(pos*512);t=f.read(num*size);assert zlib.crc32(t)==crc
        parts={}
        for i in range(num):
            entry=t[i*size:(i+1)*size]
            if not any(entry[:16]):continue
            a,b=struct.unpack_from('<QQ',entry,32);parts[i+1]=(a,b-a+1,str(uuid.UUID(bytes_le=entry[:16])))
        return parts
def make_ext(path,size,source,fs_uuid=None):
    with path.open('xb') as f:f.truncate(size)
    cmd=['mke2fs','-q','-F','-t','ext4','-d',str(source)]
    if fs_uuid:cmd+=['-U',fs_uuid]
    call(*cmd,str(path))
def fixture(work):
    disk=work/'sysupgrade-fixture.raw'
    # Sparse clone, never modify the actual candidate or primary audit.raw.
    call('cp','--sparse=always',str(raw),str(disk))
    orig=partitions(raw);assert orig[1][:2]==(512,65536) and orig[2][:2]==(66048,8388608) and set(orig)=={1,2,128}
    start=((orig[2][0]+orig[2][1]+2047)//2048)*2048
    size=262144; end=start+size-1
    with disk.open('r+b') as f:f.truncate((end+2048)*512)
    # Fix GPT backup and add one extra partition ONLY to the disposable test disk.
    call('sgdisk','-e',str(disk));call('sgdisk','-n',f'3:{start}:{end}','-t','3:8300','-c','3:P0-DATA',str(disk))
    got=partitions(disk)
    assert all(got[i]==orig[i] for i in orig) and got[3][:2]==(start,size),got
    call('sgdisk','-v',str(disk))
    stage=work/'data-root';stage.mkdir();(stage/'docker').mkdir();(stage/'p0-partition-marker.txt').write_text('p0-extra-partition\n')
    filesystem=work/'p0-data.ext4';make_ext(filesystem,size*512,stage,UUID)
    with filesystem.open('rb') as a,disk.open('r+b') as b:b.seek(start*512);shutil.copyfileobj(a,b)
    # Read-only offline transport: the exact gzip image and fixture script bytes.
    transstage=work/'trans-src';transstage.mkdir()
    try:os.link(img,transstage/'candidate.img.gz')
    except OSError:shutil.copyfile(img,transstage/'candidate.img.gz')
    with img.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    (transstage/'candidate.sha256').write_text(digest+'  candidate.img.gz\n')
    for n in ('p0-guest-setup.sh','p0-guest-verify.sh','p0-program-manifest.sh'):shutil.copyfile(HERE/n,transstage/n)
    trans=work/'transport.ext4'
    make_ext(trans,((img.stat().st_size+(64<<20)+4095)//4096)*4096,transstage)
    print('Verified synthetic p3 extra partition:',got[3],flush=True)
    return disk,trans

def qemu_args(disk,trans=None):
    args=['-M','pc','-accel','tcg','-smp','2','-m','2048','-display','none','-serial','stdio',
          '-monitor','none','-nic','none','-no-reboot',
          '-drive',f'file={disk},format=raw,if=virtio']
    if trans:args+=['-drive',f'file={trans},format=raw,if=virtio,readonly=on']
    return args
def boot(disk,trans,label,action,expected="completed"):
    start=time.monotonic()
    with (audit/f'p0-{label}.log').open('w',encoding='utf8') as log:
        vm=pexpect.spawn('qemu-system-x86_64',qemu_args(disk,trans),encoding='utf8',codec_errors='replace',timeout=300,echo=False)
        vm.logfile_read=log
        def check(tag,cmd,timeout=180):
            vm.sendline(f'{cmd}; rc=$?; printf "\\n__JRCCP_P0_{tag}_RC_%s__\\n" "$rc"')
            vm.expect(rf'\r*\n__JRCCP_P0_{tag}_RC_(\d+)__\r*\n',timeout=timeout)
            assert vm.match.group(1)=='0',(label,tag,cmd)
        try:
            vm.expect('Please press Enter to activate this console')
            vm.sendline('')
            vm.expect(r'root@[^:]*:[^\r\n]*#\s*')
            # Reaching shell is not init-complete. Wait for durable P0 marker,
            # board config and S95 done to have run (restore archive removed).
            if expected=="completed":
                check('BOOT_READY','i=0; while ! { test "$(cat /etc/jrccp-retention/boot-state.v1 2>/dev/null)" = completed && test ! -e /sysupgrade.tgz && test ! -e /tmp/sysupgrade.tar; }; do i=$((i+1)); test "$i" -lt 120 || break; sleep 1; done; test "$i" -lt 120',180)
            else:
                check('RECOVERY_READY','i=0; while ! { test "$(cat /etc/jrccp-retention/boot-state.v1 2>/dev/null)" = restore-rejected && test -f /sysupgrade.tgz; }; do i=$((i+1)); test "$i" -lt 120 || break; sleep 1; done; test "$i" -lt 120',180)
            print('P0_BOOT_READY_SECONDS',label,round(time.monotonic()-start,3),flush=True)
            if trans:check('MOUNT_TRANSPORT','mkdir -p /mnt/p0-transport && mount -t ext4 -o ro /dev/vdb /mnt/p0-transport')
            action(vm,check)
        finally:
            if vm.isalive():vm.terminate(force=True)
def shutdown(vm,cmd,timeout=300):
    vm.sendline(cmd);vm.expect(pexpect.EOF,timeout=timeout)
    vm.close()
def run_upgrade(disk,trans):
    def first(vm,check):
        check('SETUP','sh /mnt/p0-transport/p0-guest-setup.sh',240)
        # No -p, -n, or -F; actually execute the normal retained upgrade.
        shutdown(vm,'sysupgrade /tmp/jrccp-p0-image.img.gz',360)
    def retained(vm,check):
        check('VERIFY1','sh /mnt/p0-transport/p0-guest-verify.sh retained',240)
        shutdown(vm,'reboot',240)
    def normal(vm,check):
        check('VERIFY2','sh /mnt/p0-transport/p0-guest-verify.sh normal',240)
        shutdown(vm,'reboot',240)
    boot(disk,trans,'initial',first)
    boot(disk,trans,'restored',retained)
    boot(disk,trans,'second-reboot',normal)
    result=partitions(disk)
    orig=partitions(raw);start=((orig[2][0]+orig[2][1]+2047)//2048)*2048
    assert result[3][:2]==(start,262144) and all(result[i]==orig[i] for i in orig),result
    print('P0 real same-candidate sysupgrade, synthetic retained configuration, p3 Docker volume, service intent and second reboot PASS.',flush=True)

def legacy_fixture(work,rejected=False):
    import tarfile,io
    # Separate retained-archive fixture (not a claimed old production build):
    # user-owned dataset with default LAN, legacy disabled-only state.
    disk=work/('rejected-archive-fixture.raw' if rejected else 'legacy-archive-fixture.raw')
    call('cp','--sparse=always',str(raw),str(disk))
    archive=work/('rejected.tar.gz' if rejected else 'legacy.tar.gz')
    entries={
      'etc/config/system':"config system\n\toption hostname 'p0legacy'\n",
      'etc/config/network':"config interface 'lan'\n\toption device 'br-lan'\n\toption proto 'static'\n\toption ipaddr '192.168.1.1'\n\toption netmask '255.255.255.0'\n",
      'etc/config/dhcp':"config dnsmasq\n\toption domainneeded '1'\n",
      'etc/config/firewall':"config defaults\n\toption input 'REJECT'\n\toption output 'ACCEPT'\n\toption forward 'REJECT'\n",
      'etc/uci-defaults/10_disable_services':"/etc/init.d/honk disable\n/etc/init.d/dockerd disable\n\nexit 0\n",
    }
    if rejected:
        entries['etc/init.d/boot']='#!/bin/sh\n# synthetic forbidden startup payload; must never be extracted\n'
    with tarfile.open(archive,'w:gz') as t:
        for name,data in entries.items():
            b=data.encode();info=tarfile.TarInfo(name);info.size=len(b);info.mode=0o600;t.addfile(info,io.BytesIO(b))
    # p1 is FAT (x86 generic EFI image); write only fixture, never the release image.
    call('mcopy','-o','-i',f'{disk}@@{512*512}',str(archive),'::sysupgrade.tgz')
    def verify(vm,check):
        check('LEGACY','test "$(cat /tmp/jrccp-boot-mode.v1)" = retained && test "$(uci -q get system.@system[0].hostname)" = p0legacy && test "$(uci -q get network.lan.ipaddr)" = 192.168.1.1 && ! /etc/init.d/dae enabled && ! /etc/init.d/honk enabled && ! /etc/init.d/dockerd enabled && grep -Fxq "dae unknown restricted-off" /etc/jrccp-retention/last-service-plan.v1')
        shutdown(vm,'reboot',240)
    if not rejected:
        boot(disk,None,'legacy-archive',verify)
        print('P0 actual legacy disabled-only restore archive, default LAN not mistaken for fresh PASS.',flush=True)
    else:
        def recovery(vm,check):
            check('RECOVERY','test "$(cat /etc/jrccp-retention/boot-state.v1)" = restore-rejected && test "$(cat /tmp/jrccp-boot-mode.v1)" = rejected && test -f /sysupgrade.tgz && cmp /etc/init.d/boot /rom/etc/init.d/boot && ! /etc/init.d/network enabled && ! /etc/init.d/dnsmasq enabled && ! /etc/init.d/odhcpd enabled && ! pidof netifd dnsmasq odhcpd >/dev/null')
            shutdown(vm,'reboot',240)
        boot(disk,None,'rejected-archive',recovery,'rejected')
        boot(disk,None,'rejected-second-boot',recovery,'rejected')
        print('P0 actual rejected archive never extracted, no core network/DNS startup links, survives reboot PASS.',flush=True)
    disk.unlink()

with tempfile.TemporaryDirectory(prefix='p0-ci-',dir=audit) as d:
    work=Path(d)
    disk,trans=fixture(work);run_upgrade(disk,trans)
    # Remove synthetic test images only; leave prior audit.raw and all logs.
    disk.unlink();trans.unlink()
    legacy_fixture(work)
    legacy_fixture(work,rejected=True)
print('P0 candidate release gate passed (NOT previous-production-version migration).')
