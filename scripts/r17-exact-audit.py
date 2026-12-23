#!/usr/bin/env python3
"""Runtime audit of the immutable R17 candidate from build 51280057149; no compilation."""
import hashlib, pathlib, pexpect, struct, sys, uuid, zlib
from stock_boot_readiness import wait_ready, run_script, _serial_check
P=pathlib.Path
img=P(sys.argv[1]);out=P(sys.argv[2]);out.mkdir(exist_ok=True)
def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
assert img.stat().st_size==146439095
assert sha(img)=='1ebb23ba79f0fe43d924f8272821cff32463f8f0193908b2d485102d37257a56'
raw=out/'audit.raw'
with img.open('rb') as f,raw.open('xb') as w:
    d=zlib.decompressobj(31);zero=bytes(1<<20);h=hashlib.sha256()
    while not d.eof:
        s=d.unconsumed_tail or f.read(1<<17);assert s
        part=d.decompress(s,1<<20);h.update(part)
        if part==zero: w.seek(len(part),1)
        else: w.write(part)
        assert w.tell()<5*1024**3
    w.truncate()
    assert w.tell()==4328816128
    assert h.hexdigest()=='5c6bbdf9f263c30ab52695ac5ce4396ea821b22a370f767beb64a6c9ceb038f1'
raw.chmod(0o400)
with raw.open('rb') as f:
    m=f.read(512);assert m[510:]==b'\x55\xaa' and any(m[:440])
    g=f.read(512);assert g[:8]==b'EFI PART'
    hl,c=struct.unpack_from('<II',g,12);assert 92<=hl<=512 and zlib.crc32(g[:16]+b'\0'*4+g[20:hl])==c
    pos,n,s,c=struct.unpack_from('<QIII',g,72);assert 128<=n<=512 and 128<=s<=512
    f.seek(pos*512);t=f.read(n*s);assert zlib.crc32(t)==c
    parts={}
    for i in range(n):
        q=t[i*s:(i+1)*s]
        if any(q[:16]):
            a,b=struct.unpack_from('<QQ',q,32);parts[i+1]=(a,b-a+1,str(uuid.UUID(bytes_le=q[:16])))
    assert set(parts)=={1,2,128} and parts[1][:2]==(512,65536) and parts[2][:2]==(66048,8388608)
    assert parts[128][2]=='21686148-6449-6e6f-744e-656564454649'
print('Exact R17 disk SHA and GPT PASS',parts,flush=True)
manifest='303ca952b1d498fb6ab6db8f30b1f27fb2da9894016bf51d9afbd7f833bfd911'
key='7edada463207c66eb46aaaa7c539955e0b9a10f309b68bb89f4855e3a16bfa9b'
base=['-M','pc','-accel','tcg','-smp','2','-m','2048','-display','none','-serial','stdio','-monitor','none','-no-reboot']
common=['test "$(uname -r)" = 6.18.70','test -s /sys/kernel/btf/vmlinux',
        f'test "$(sha256sum /etc/apk/keys/public-key.pem | cut -d " " -f1)" = {key}',
        f'test "$(apk --no-network --repositories-file /dev/null list --quiet --manifest | LC_ALL=C sort | sha256sum | cut -d " " -f1)" = {manifest}']
for kind,disk,driver,dev in (
    ('BIOS','sda',None,['-nic','none','-drive',f'file={raw},format=raw,if=ide,snapshot=on']),
    ('blk','vda','virtio_blk',['-drive',f'file={raw},format=raw,if=none,id=bootdisk,snapshot=on','-netdev','hubport,id=n0,hubid=0','-device','virtio-net-pci,netdev=n0','-device','virtio-blk-pci,drive=bootdisk,bootindex=1']),
    ('scsi','sda','virtio_scsi',['-drive',f'file={raw},format=raw,if=none,id=bootdisk,snapshot=on','-netdev','hubport,id=n0,hubid=0','-device','virtio-net-pci,netdev=n0','-device','virtio-scsi-pci,id=scsi0','-device','scsi-hd,drive=bootdisk,bus=scsi0.0,bootindex=1']),
):
    with (out/(kind+'.log')).open('w',encoding='utf8') as log:
        vm=pexpect.spawn('qemu-system-x86_64',base+dev,encoding='utf8',codec_errors='replace',timeout=240,echo=False)
        vm.logfile_read=log
        try:
            vm.expect('Please press Enter to activate this console');vm.sendline('')
            vm.expect(r'root@[^:]*:[^\r\n]*#\s*')
            wait_ready(vm,'EXACT_'+kind)
            checks=common+[f'test "$(cat /sys/class/block/{disk}/{disk}1/size)" = 65536',f'test "$(cat /sys/class/block/{disk}/{disk}2/size)" = 8388608',f'test -s /sys/class/block/{disk}/{disk}128/size']
            if driver:
                checks += [f'ls -d /sys/bus/virtio/drivers/{driver}/virtio[0-9]* >/dev/null','ls -d /sys/bus/virtio/drivers/virtio_net/virtio[0-9]* >/dev/null','found=0; for x in /sys/class/net/*/device/driver; do [ "$(basename "$(readlink -f "$x")")" != virtio_net ] || found=1; done; test "$found" = 1']
            for i,check in enumerate(checks):
                _serial_check(vm,f'{kind}_{i}',check,90);print(kind,i,'PASS',flush=True)
            if kind=='BIOS':
                _serial_check(vm,'MODE','test ! -x /etc/hotplug.d/iface/15-mwan3 && test ! -d /var/run/mwan3')
                for event in ('ifup','ifdown','connected','disconnected'):
                    _serial_check(vm,'DISPATCH_'+event,f'ACTION={event} INTERFACE=lan DEVICE=br-lan /sbin/hotplug-call iface; test ! -d /var/run/mwan3',90)
                run_script(vm,'GUEST',P('scripts/guest-test.sh').read_bytes(),240)
                print('R17 corrected full guest audit PASS',flush=True)
        finally:vm.terminate(force=True)
raw.unlink()
print('R17 exact immutable image BIOS + VirtIO runtime audit PASS. No image publication; native migration separate.',flush=True)
