#!/usr/bin/env python3
"""Audit the exact packaged disk and boot it on isolated BIOS QEMU."""
import hashlib, pathlib, struct, subprocess, sys, uuid, zlib
import pexpect
img=pathlib.Path(sys.argv[1])
out=pathlib.Path(sys.argv[2]);out.mkdir(exist_ok=True)
raw=out/'audit.raw'
d=zlib.decompressobj(16+zlib.MAX_WBITS)
with img.open('rb') as src, raw.open('wb') as dst:
    while not d.eof:
        data=src.read(1<<20)
        assert data,'truncated gzip'
        chunk=d.decompress(data)
        dst.write(chunk)
        assert dst.tell() < 5 * 1024**3
with raw.open('rb') as f:
    mbr=f.read(512); assert mbr[510:]==b'\x55\xaa' and any(mbr[:440]),'BIOS MBR boot code missing'
    h=f.read(512); assert h[:8]==b'EFI PART','GPT header missing'
    hl,expected=struct.unpack_from('<II',h,12)
    assert 92<=hl<=512 and zlib.crc32(h[:16]+b'\0'*4+h[20:hl])==expected,'GPT header CRC mismatch'
    pos,num,size,expected=struct.unpack_from('<QIII',h,72)
    assert num>=128 and 128<=size<=512 and num<=128*4
    f.seek(pos*512); t=f.read(num*size)
    assert zlib.crc32(t)==expected,'GPT entry CRC mismatch'
    parts={}
    for i in range(num):
        start=i*size; kind=t[start:start+16]
        if not any(kind):continue
        a,b=struct.unpack_from('<QQ',t,start+32)
        parts[i+1]=(a,b-a+1,str(uuid.UUID(bytes_le=kind)))
    print('GPT partitions:',parts)
    assert parts[1][:2]==(512,65536), parts
    assert parts[2][:2]==(66048,8388608), parts
    assert parts[128][2]=='21686148-6449-6e6f-744e-656564454649',parts
    assert set(parts)=={1,2,128},parts
args=['-M','pc','-accel','tcg','-smp','2','-m','2048','-display','none',
      '-serial','stdio','-monitor','none','-nic','none','-no-reboot',
      '-drive',f'file={raw},format=raw,if=ide,snapshot=on']
with (out/'qemu.log').open('w',encoding='utf8') as log:
    vm=pexpect.spawn('qemu-system-x86_64',args,encoding='utf8',codec_errors='replace',timeout=240,echo=False)
    vm.logfile_read=log
    try:
        vm.expect('Please press Enter to activate this console')
        vm.sendline('')
        vm.expect(r'root@[^:]*:[^\r\n]*#\s*')
        root=pathlib.Path('upstream/package/jrccp')
        lines=[
            'test "$(uname -r)" = 6.18.70',
            'test -s /sys/kernel/btf/vmlinux',
            'test -x /www/cgi-bin/luci',
            'test -x /etc/init.d/dockerd',
            'test -x /usr/lib/docker/cli-plugins/docker-compose',
            'test -x /usr/bin/util-linux-flock',
            '! pidof dae honk-core AdGuardHome dockerd >/dev/null',
            'test "$(uci -q get dae.config.enabled)" = 0',
            'test "$(uci -q get honk.config.enabled)" = 0',
            'test "$(uci -q get adguardhome.config.enabled)" = 0',
            'test "$(uci -q get daede.config.active_backend)" = dae',
            'test -s /sys/class/block/sda/sda128/size',
        ]
        for src,dst in [('dae/dae','usr/bin/dae'),('honk/honk-core','usr/bin/honk-core'),('adguardhome/AdGuardHome','usr/bin/AdGuardHome'),
                        *[(f'jrccp-ax211-firmware/{n}',f'lib/firmware/{n}') for n in ('iwlwifi-so-a0-gf-a0-89.ucode','iwlwifi-so-a0-gf-a0.pnvm')]]:
            with (root/src).open('rb') as file:
                digest=hashlib.file_digest(file,'sha256').hexdigest()
            lines.append(f'test "$(sha256sum /{dst} | cut -d " " -f1)" = "{digest}"')
        # Keep serial writes small and check each isolated result individually.
        for i,cmd in enumerate(lines):
            vm.sendline(f'{cmd}; rc=$?; printf "\\n__CHECK_%02d_RC_%d__\\n" {i} "$rc"')
            vm.expect(rf'\r?\n__CHECK_{i:02d}_RC_(\d+)__\r?\n')
            assert vm.match.group(1)=='0',(i,cmd)
        print('BIOS GPT image boot, BTF, supplied payload hashes and safe defaults PASS')
    finally:
        vm.terminate(force=True)
