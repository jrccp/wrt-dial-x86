#!/usr/bin/env python3
"""Audit the exact packaged disk and boot it on isolated BIOS QEMU."""
import hashlib, pathlib, struct, subprocess, sys, uuid, zlib
import pexpect
from stock_boot_readiness import run_script, wait_ready
img=pathlib.Path(sys.argv[1])
out=pathlib.Path(sys.argv[2]);out.mkdir(exist_ok=True)
# x86/64 provides VirtIO in the kernel itself. Require built-ins in the compiled kernel.
configs=list(pathlib.Path('upstream/build_dir').glob('target-*/linux-x86_64/linux-6.18.68/.config'))
assert len(configs)==1,configs
kernel_config=set(configs[0].read_text().splitlines())
for driver in ('VIRTIO_PCI','VIRTIO_NET','VIRTIO_BLK','SCSI_VIRTIO'):
    assert f'CONFIG_{driver}=y' in kernel_config, f'Kernel missing built-in {driver}'
print('Verified built-in VirtIO PCI, network, block and SCSI in',configs[0])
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
        wait_ready(vm, 'BIOS')
        root=pathlib.Path('upstream/package/jrccp')
        lines=[
            'test "$(uname -r)" = 6.18.68',
            'test -s /sys/kernel/btf/vmlinux',
            'test -x /www/cgi-bin/luci',
            'test -x /etc/init.d/dockerd',
            'test -x /usr/libexec/jrccp-agh-restore && test -x /etc/init.d/jrccp-agh-restore && /etc/init.d/jrccp-agh-restore enabled',
            'test -s /usr/share/luci/menu.d/luci-app-adguardhome.json',
            'grep -Fx /etc/adguardhome/adguardhome.yaml /lib/upgrade/keep.d/adguardhome',
            'grep -Fx /etc/jrccp/agh-migrate.yaml /lib/upgrade/keep.d/adguardhome',
            'test -x /usr/lib/docker/cli-plugins/docker-compose',
            'test -x /usr/bin/util-linux-flock',
            '! pidof dae daed daed-guard honk-core AdGuardHome dockerd oafd >/dev/null',
            'test "$(uci -q get dae.config.enabled)" = 0',
            'test "$(uci -q get daed.config.enabled)" = 0',
            'test -x /usr/bin/dae && test -x /usr/bin/daed && test -x /usr/bin/daed-guard',
            'test -x /usr/bin/oafd && test -x /etc/init.d/appfilter && ! /etc/init.d/appfilter enabled',
            'test -s /etc/fwxd/feature.bin',
            'test "$(uci -q get honk.config.enabled)" = 0',
            'test "$(uci -q get adguardhome.config.enabled)" = 0',
            'test "$(uci -q get daede.config.active_backend)" = dae',
            'test -s /sys/class/block/sda/sda128/size',
        ]
        lines += [
            'grep -Fx " build by jrccp" /etc/banner',
            'test "$(uci -q get luci.main.mediaurlbase)" = /luci-static/argon',
            'test "$(uci -q get luci.themes.Argon)" = /luci-static/argon',
            'test "$(uci -q get luci.themes.Vantage)" = /luci-static/vantage',
            'test "$(uci -q get luci.themes.Bootstrap)" = /luci-static/bootstrap',
            'test -s /usr/share/rpcd/ucode/luci.vantage',
            'test -s /usr/share/licenses/v2ray-geosite/GPL-3.0',
            'test /usr/share/dae/geosite.dat -ef /usr/share/v2ray/geosite.dat',
            'test /usr/share/dae/geoip.dat -ef /usr/share/v2ray/geoip.dat',
            '[ "$(sha256sum /usr/share/v2ray/geosite.dat | cut -d" " -f1)" = a5cb3b92ad037a8dd2c7e92e6e73ee108113df53a31ef40dd1fbe4dacb84c376 ]',
            '[ "$(sha256sum /usr/share/v2ray/geoip.dat | cut -d" " -f1)" = eedb24b3b9fcba27e06b92c0428dab90d9496083091ae4cf39e11387fd99d0e2 ]',
            'test -s /www/luci-static/resources/view/jrccp-multidial/index.js',
            'test -x /usr/libexec/rpcd/jrccp.multidial',
            'test -x /etc/init.d/mwan3 && ! /etc/init.d/mwan3 enabled',
            '! pidof mwan3track mwan3rtmon >/dev/null',
            'test "$(uci -q get mwan3.wan.enabled)" = 0',
            'test "$(uci -q get mwan3.wan_wifi.enabled)" = 0',
            'iptables -V | grep -F nf_tables && ip6tables -V | grep -F nf_tables',
            'ubus -t 5 list | grep -Fx luci.vantage',
            'ubus -t 5 list | grep -Fx jrccp.multidial',
            'find /usr -name "base.zh*.lmo" | grep -q .',
            '! uci -q show network | grep -F jrccp_md',
        ]
        for src,dst in [('honk/honk-core','usr/bin/honk-core'),('adguardhome/AdGuardHome','usr/bin/AdGuardHome'),
                        *[(f'jrccp-ax211-firmware/{n}',f'lib/firmware/{n}') for n in ('iwlwifi-so-a0-gf-a0-89.ucode','iwlwifi-so-a0-gf-a0.pnvm')]]:
            with (root/src).open('rb') as file:
                digest=hashlib.file_digest(file,'sha256').hexdigest()
            lines.append(f'test "$(sha256sum /{dst} | cut -d " " -f1)" = "{digest}"')
        # Keep serial writes small and check each isolated result individually.
        for i,cmd in enumerate(lines):
            vm.sendline(f'{cmd}; rc=$?; printf "\\n__CHECK_%02d_RC_%d__\\n" {i} "$rc"')
            vm.expect(rf'\r*\n__CHECK_{i:02d}_RC_(\d+)__\r*\n')
            assert vm.match.group(1)=='0',(i,cmd)

        # Run integration probes inside the isolated exact-image VM, never on a real router.
        run_script(vm, 'GUEST', pathlib.Path('scripts/guest-test.sh').read_bytes(), 180)
        print('BIOS GPT image boot, BTF, supplied payload hashes and safe defaults PASS')
    finally:
        vm.terminate(force=True)

