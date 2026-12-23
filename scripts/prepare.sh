#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
git init upstream
git -C upstream fetch --depth=1 https://github.com/immortalwrt/immortalwrt.git 78eb1c4aeb24ef3f48676a682255beb7fa31bc8b
git -C upstream checkout --detach FETCH_HEAD
test "$(git -C upstream rev-parse HEAD)" = 78eb1c4aeb24ef3f48676a682255beb7fa31bc8b
pin() {
  git init "$1"
  git -C "$1" fetch --depth=1 "$2" "$3"
  git -C "$1" checkout --detach FETCH_HEAD
  test "$(git -C "$1" rev-parse HEAD)" = "$3"
}
pin sources/daede https://github.com/kenzok8/openwrt-daede.git 75fa363da809c3b6b74a02f8a2d1abca2d4758c3
pin sources/honk https://github.com/daeuniverse/openwrt-packages.git 2feceaca37f9f54754a95a574a86220f508854ac
pin sources/argon https://github.com/jerrykuku/luci-theme-argon.git ffddd4c3c27c55031881c7e7906f649206c4ee04
pin sources/vantage https://github.com/anothaDev/luci-theme-vantage.git 94995f023d6551c921c34f977f588779fd4d7dde
pin sources/multidial https://github.com/jrccp/wrt-re-ss-01.git 94e565c18c76c97f1fb49e74c84be8ba1eb7b150
(
  cd sources/multidial/packages/luci-app-jrccp-multidial
  sh -n root/usr/libexec/rpcd/jrccp.multidial
  node --check htdocs/luci-static/resources/view/jrccp-multidial/index.js
  node tests/test_view.js
  python3 tests/test_mock.py
)
pin sources/geosite-notices https://github.com/Loyalsoldier/v2ray-rules-dat.git 186f503ea5b368a227e8d153bde51b20d39f8112
mkdir -p sources/assets
asset() {
  curl -fsSL --retry 3 "$1" -o "sources/assets/$2"
  printf '%s  %s\n' "$3" "sources/assets/$2" | sha256sum -c
}
asset https://github.com/daeuniverse/dae/releases/download/v2.1.3/dae-linux-x86_64.tar.xz dae.tar.xz 739e22572ca9ea14c1090c88ad2c54054efcc23d6b341ebbb576b04072382f5c
asset https://github.com/daeuniverse/honk/releases/download/v0.1.0-beta.7/honk-core-v0.1.0-beta.7-x86_64-unknown-linux-musl-stock-full.tar.gz honk.tar.gz 83d5267e3c95431405d1fb4c74c7586627419e6a98649b3d49aa1abde28eb653
asset https://github.com/AdguardTeam/AdGuardHome/releases/download/v1.0.2/AdGuardHome_linux_amd64.tar.gz agh.tar.gz 65272303eebdbf85f12a752e3c6e779c2761aa77f98ee03f9ff20134314fec2c
# Binary archives need not ship notices or examples. Pin files from the matching release commits.
asset https://raw.githubusercontent.com/daeuniverse/dae/0d85246c7aec30ca02bf82fcae213587f162de5c/LICENSE dae.LICENSE 4df3c306dddaaf4baffdff5ca820cc679ac8cd6dc263c6a74517783e42fa7a3b
asset https://raw.githubusercontent.com/daeuniverse/dae/0d85246c7aec30ca02bf82fcae213587f162de5c/example.dae dae.example f60c2d1628a0e65ef2259ee32e3d68a2670a8d4297aea71d382950685d0803cd
asset https://raw.githubusercontent.com/daeuniverse/honk/f7415d0ac505e330cf22bda562719d396e6b9a26/LICENSE honk.LICENSE 3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986
asset https://raw.githubusercontent.com/AdguardTeam/AdGuardHome/f22b1d1a1418189d6d2b07742f25df6fc3c4b32b/LICENSE.txt agh.LICENSE 3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986
fwbase='https://kernel.googlesource.com/pub/scm/linux/kernel/git/firmware/linux-firmware/+/7fce6f02416348da6dd874c627550bfea12fb8ad'
firmware_file() {
  printf 'Fetching exact Intel firmware commit path %s\n' "$1"
  local dst="sources/assets/$2"
  curl --globoff -fsSL --retry 3 "$fwbase/$1?format=TEXT" | base64 -d > "$dst"
  test -s "$dst"
}
firmware_file intel/iwlwifi/iwlwifi-so-a0-gf-a0-89.ucode iwlwifi-so-a0-gf-a0-89.ucode
firmware_file intel/iwlwifi/iwlwifi-so-a0-gf-a0.pnvm iwlwifi-so-a0-gf-a0.pnvm
# Upstream b1b9128 moved/renamed the bundled license before the selected firmware commit.
firmware_file LICENSES/LICENCE.iwlwifi-firmware LICENCE.iwlwifi_firmware
test "$(wc -c < sources/assets/iwlwifi-so-a0-gf-a0-89.ucode)" -gt 65536
test "$(wc -c < sources/assets/iwlwifi-so-a0-gf-a0.pnvm)" -gt 1024
grep -qi 'intel corporation' sources/assets/LICENCE.iwlwifi_firmware
sha256sum sources/assets/iwlwifi-* > ax211-inputs.sha256
cp feeds.lock upstream/feeds.conf
cp x86.config upstream/.config
cd upstream
grep -Fx 'KERNEL_PATCHVER:=6.18' target/linux/x86/Makefile
for driver in VIRTIO_PCI VIRTIO_NET VIRTIO_BLK SCSI_VIRTIO; do
  grep -Fx "CONFIG_${driver}=y" target/linux/x86/64/config-6.18
done
grep -Fx 'LINUX_VERSION-6.18 = .67' target/linux/generic/kernel-6.18
cat >target/linux/generic/kernel-6.18 <<'EOF'
LINUX_VERSION-6.18 = .70
LINUX_KERNEL_HASH-6.18.70 = 92226180b2aebb92a50e71842f84d94d032ac5bbca38adbb9fd975ddeba4c31c
EOF
./scripts/feeds update -a
while read -r kind name url; do
  test "$kind" = src-git
  test "$(git -C "feeds/$name" rev-parse HEAD)" = "${url##*^}"
done < feeds.conf
# Keep video pinned for dependencies, but do not register its unrelated recursive Qt5 menu.
for feed in packages luci routing telephony; do
  ./scripts/feeds install -a -p "$feed"
done
for p in dae daed luci-app-dae luci-app-daed luci-app-daede honk luci-app-honk luci-lib-daeuniverse adguardhome luci-theme-argon luci-app-argon-config luci-theme-vantage luci-app-vantage; do
  for link in package/feeds/*/"$p"; do
    if [ -e "$link" ] || [ -L "$link" ]; then test -L "$link"; rm -- "$link"; fi
  done
done
cd "$root"
python3 scripts/stage-packages.py
python3 scripts/stage-ui-multiwan.py
python3 scripts/stage-geodata.py
python3 scripts/test_retention_x86.py
python3 scripts/test_program_manifest.py
python3 scripts/test_legacy_daed_export.py upstream/package/jrccp/dae/dae
# Synthetic DNS-only mock services. Do NOT give them any route outside loopback.
sudo unshare -n -- sh -c 'ip link set lo up; exec python3 scripts/test_agh_no_fallback.py upstream/package/jrccp/adguardhome/AdGuardHome'
sudo unshare -n -- sh -c 'ip link set lo up; exec python3 scripts/test_honk_dns.py upstream/package/jrccp/honk/honk-core' 
python3 scripts/stage-retention-x86.py upstream
cd upstream
make defconfig
python3 ../scripts/compare-busybox-custom.py .config
python3 - <<'PY'
from pathlib import Path
import re
c=Path('.config').read_text().splitlines()
missing=[]
for line in Path('../x86.config').read_text().splitlines():
    if line.startswith('CONFIG_PACKAGE_') or any(line.startswith(k) for k in (
            'CONFIG_LUCI_LANG_zh_Hans=', 'CONFIG_TARGET_x86_64_DEVICE_generic=', 'CONFIG_TARGET_KERNEL_PARTSIZE=', 'CONFIG_TARGET_ROOTFS_PARTSIZE=',
            'CONFIG_GRUB_EFI_IMAGES=', 'CONFIG_GRUB_IMAGES=', 'CONFIG_TARGET_ROOTFS_SQUASHFS=',
            'CONFIG_KERNEL_DEBUG_INFO_BTF=', 'CONFIG_SIGNED_PACKAGES=', 'CONFIG_SIGN_EACH_PACKAGE=')):
        if line not in c:
            missing.append(line)
assert not missing, 'defconfig did not preserve: ' + ', '.join(missing)
assert 'CONFIG_PACKAGE_daed=y' not in c and 'CONFIG_PACKAGE_daed=m' not in c
for pkg in ('xtables-legacy','iptables-zz-legacy','ip6tables-zz-legacy','luci-app-argon-config','luci-app-vantage-updater'):
    assert f'CONFIG_PACKAGE_{pkg}=y' not in c and f'CONFIG_PACKAGE_{pkg}=m' not in c, pkg
c=Path('tmp/.packageinfo').read_text()
for pkg,version in [('dae','2.1.3-r1'),('honk','0.1.0_beta7-r1'),('adguardhome','1.0.2-r1'),('luci-app-daede','1.18.0-r1'),('jrccp-ax211-firmware','2026.12.14-r1')]:
    assert len(re.findall(r'^Package: '+re.escape(pkg)+r'$',c,re.M))==1,pkg
    marker='Source-Makefile: package/jrccp/'+pkg+'/Makefile\n'
    block=c.split(marker,1)[1].split('\nSource-Makefile:',1)[0]
    assert 'Version: '+version+'\n' in block,(pkg,block[:400])
PY
mkdir -p dl
curl -fsSL --retry 3 https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-6.18.70.tar.xz -o dl/linux-6.18.70.tar.xz
printf '%s\n' '92226180b2aebb92a50e71842f84d94d032ac5bbca38adbb9fd975ddeba4c31c  dl/linux-6.18.70.tar.xz' | sha256sum -c

# Reconcile only known .67 -> .70 differences, pinned on both sides.
# Independent complete clean-tar patch run: 244/275/82/4, zero fuzz/rejects.
python3 - <<'PY'
from pathlib import Path
import hashlib, re, tarfile
def blob(b):
    return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()

sources = {
    'drivers/net/ethernet/mediatek/mtk_eth_soc.c': 'e6180bf39411ef68c109412e3dfc6e7c57dcfdb7',
    'drivers/net/phy/phy_device.c': '879e4b0c89293f0e9956226ebf58da765434a4b8',
    'drivers/usb/host/xhci.h': 'dc3225d2ef091e5b79f5b46947b1d88c64d3d93d',
    'drivers/usb/host/xhci.c': '341939a92b2416ea4a8d007c584a13dd022790f7',
    'drivers/usb/host/xhci-ring.c': '053f751c12a15feb7b3d5a81142aeb8e6a9c11fa',
    'mm/execmem.c': 'be9b4e5ea37a1a74c4a03e7d4c17c3a3d1d26f5e',
}
data = {}
with tarfile.open('dl/linux-6.18.70.tar.xz', 'r|xz') as archive:
    for member in archive:
        name = member.name.removeprefix('linux-6.18.70/')
        if name in sources:
            assert member.isfile() and name not in data
            data[name] = archive.extractfile(member).read()
            assert blob(data[name]) == sources[name], name
assert set(data) == set(sources), set(sources)-set(data)
base = Path('target/linux/generic/backport-6.18')
p = base/'736-v7.4-net-ethernet-mtk_eth_soc-reset-dma_addr-for-every-RX.patch'
b = p.read_bytes()
assert blob(b) == '3b786403aaf3ecd7a245eb4703ce93208d57d6e9'
s = data['drivers/net/ethernet/mediatek/mtk_eth_soc.c']
hunks = re.split(rb'^@@[^\n]*@@[^\n]*\n', b, flags=re.M)[1:]
assert len(hunks) == 2
for i,h in enumerate(hunks,1):
    lines = [x for x in h.splitlines(keepends=True) if x[:1] in (b' ',b'-',b'+')]
    before = b''.join(x[1:] for x in lines if x[:1] != b'+')
    after = b''.join(x[1:] for x in lines if x[:1] != b'-')
    assert before and after and s.count(before) == 0 and s.count(after) == 1, (i,s.count(before),s.count(after))
    print(f'736 hunk {i} already applied exactly once')
p.unlink()

# Move the exact stable lockdep fix into the new helper; do not revert it.
p = base/'786-01-v7.4-net-phy-add-phy_detach_internal-helper.patch'
b = p.read_bytes()
assert blob(b) == '3b980dbaead6890ab1d49d37e9aa12766acbcb29'
old = b'\t\thwprov = rtnl_dereference(dev->hwprov);\n'
new = b'\t\t/* Drivers may detach without RTNL while dev is unregistered,\n\t\t * but then nothing else can reach hwprov.\n\t\t */\n\t\thwprov = rcu_dereference_protected(dev->hwprov,\n\t\t\t\t\t\t   lockdep_rtnl_is_held() ||\n\t\t\t\t\t\t   dev->reg_state != NETREG_REGISTERED);\n'
s = data['drivers/net/phy/phy_device.c']
assert s.count(old) == 0 and s.count(new) == 1
for sign in (b'+',b'-'):
    assert b.count(sign+old) == 1
    b = b.replace(sign+old,b''.join(sign+l for l in new.splitlines(keepends=True)),1)
assert b.count(b'@@ -1612,6 +1612,95 @@') == 1
assert b.count(b'@@ -1821,83 +1910,6 @@') == 1
b = b.replace(b'@@ -1612,6 +1612,95 @@',b'@@ -1612,6 +1612,100 @@',1).replace(b'@@ -1821,83 +1910,6 @@',b'@@ -1821,88 +1915,6 @@',1)
assert blob(b) == 'e84488d7bf4016579f84639b4a7ec589d33822d4'
p.write_bytes(b)
print('786-01 rebased retaining .70 RCU locking fix')

# Both xHCI changes (042aad8d / 7e0ef433) are superseded by .70, including
# HID enumeration/ep0 disconnect follow-up 6895dbdc. Exact source blobs
# above are mandatory, so no older endpoint state machine is replayed.
h = data['drivers/usb/host/xhci.h']
c = data['drivers/usb/host/xhci.c']
r = data['drivers/usb/host/xhci-ring.c']
for marker in (b'unsigned int\t\tconnected:1;', b'#define EP_DROP_PENDING\t\tBIT(9)'):
    assert h.count(marker) == 1, marker
for marker in (b'if (ep->ep_state & (EP_CLEARING_TT | EP_DROP_PENDING)) {', b'virt_dev->eps[i].ep_state &= ~EP_DROP_PENDING;'):
    assert c.count(marker) == 1, marker
for marker in (b'port->connected = !!(portsc & PORT_CONNECT);',
               b'EP_CLEARING_TT | EP_DROP_PENDING))',
               b'if (rhub_port->link_inactive || !rhub_port->connected) {',
               b'xhci_cancel_ring_tds(xhci, ep, ring, -ESHUTDOWN);',
               b'if (ep->ep_state & EP_DROP_PENDING && ep->ep_index != 0) {',
               b'if (ep->vdev->rhub_port->link_inactive || !ep->vdev->rhub_port->connected)'):
    assert r.count(marker) == 1, marker
for name,digest in (
    ('856-02-v7.3-xhci-prevent-endpoint-recovery-after-roothub-disconnect.patch','04d61f63f7c4b36a89087ebb646e5bb947de1a38'),
    ('856-03-v7.3-xhci-avoid-xhc-endpoint-changes-after-disconnect-or-link-error.patch','b5256b8ecf13689608b0d116b04ed43043627930'),
):
    p = base/name
    assert blob(p.read_bytes()) == digest, name
    p.unlink()
    print(name, 'already incorporated/superseded in .70')

# Adjust only the unchanged context of the original patch: variable name
# use_cache was renamed use_rox_cache by .70.
p = Path('target/linux/generic/hack-6.18/301-01-mm-permit-to-declare-custom-execmem-alloc-free-funct.patch')
b = p.read_bytes()
assert blob(b) == 'ae0d490b6ee88a15ae603ce8a56eee4fc5ccf4ae'
s = data['mm/execmem.c']
before = b'\tbool use_cache = range->flags & EXECMEM_ROX_CACHE;\n'
after = b'\tbool use_rox_cache = range->flags & EXECMEM_ROX_CACHE;\n'
assert s.count(before) == 0 and s.count(after) == 1 and b.count(b' '+before) == 1
b = b.replace(b' '+before,b' '+after)
assert blob(b) == 'ed36f60c602d7b11767f4eb1cc1e6eea40e9540a'
p.write_bytes(b)
print('301-01 execmem context rebased without changing functionality')
PY

# Native OpenWrt world depends on tools/stamp-compile first. Calling the
# kernel preparation targets directly on a fresh tree previously reached
# the final Host/Prepare command then failed because the staged sed did
# not exist. Stage the actual pinned OpenWrt host tools (no host symlink,
# system sed override, or bypass), reuse those built stamps in world, and
# verify the exact GNU sed implementation from the pinned recipe.
make -j"$(nproc)" tools/install V=s
test -x staging_dir/host/bin/sed
staging_dir/host/bin/sed --version | grep -Ex '(.*/)?sed \(GNU sed\) 4\.10'

# Prepare BOTH genuine OpenWrt patch chains before the expensive world build.
# Zero fuzz required only for kernel preparation calls.
make -j1 toolchain/kernel-headers/prepare V=s PATCH='patch --fuzz=0'
make -j1 target/linux/prepare V=s PATCH='patch --fuzz=0'
python3 - <<'PY'
from pathlib import Path
import re
paths=list(Path('build_dir').glob('toolchain-*/linux-6.18.70'))+list(Path('build_dir').glob('target-*/linux-x86_64/linux-6.18.70'))
assert len(paths)==2,paths
for p in paths:
    assert not list(p.rglob('*.rej')), p
    s=(p/'drivers/net/ethernet/mediatek/mtk_eth_soc.c').read_text()
    rx=s.split('static int mtk_poll_rx(',1)[1].split('release_desc:',1)
    assert 'dma_addr_t dma_addr;' in rx[0]
    assert rx[0].count('dma_addr = DMA_MAPPING_ERROR;')==1
    assert re.search(r'while \(done < budget\) \{[\s\S]*?dma_addr = DMA_MAPPING_ERROR;[\s\S]*?ring = mtk_get_rx_ring\(eth\);',rx[0])
    assert 'FIELD_GET(RX_DMA_ADDR64_MASK' in rx[1]
    phy=(p/'drivers/net/phy/phy_device.c').read_text().split('static void phy_detach_internal(',1)[1].split('EXPORT_SYMBOL(phy_detach);',1)[0]
    assert 'rcu_dereference_protected(dev->hwprov,' in phy
    assert 'lockdep_rtnl_is_held() ||' in phy and 'dev->reg_state != NETREG_REGISTERED' in phy
    assert 'hwprov = rtnl_dereference(dev->hwprov);' not in phy
    assert 'phy_detach_internal(phydev, true);' in phy
    assert 'phy_detach_internal(phydev, false);' in (p/'drivers/net/phy/phy_device.c').read_text()
    h=(p/'drivers/usb/host/xhci.h').read_text()
    c=(p/'drivers/usb/host/xhci.c').read_text()
    r=(p/'drivers/usb/host/xhci-ring.c').read_text()
    assert 'connected:1;' in h and 'EP_DROP_PENDING' in h
    assert 'virt_dev->eps[i].ep_state &= ~EP_DROP_PENDING;' in c
    assert 'xhci_cancel_ring_tds(xhci, ep, ring, -ESHUTDOWN);' in r
    assert 'port->connected = !!(portsc & PORT_CONNECT);' in r
    assert 'if (ep->ep_state & EP_DROP_PENDING && ep->ep_index != 0)' in r
    mm=(p/'mm/execmem.c').read_text()
    assert 'void *__weak arch_execmem_alloc(enum execmem_type type, size_t size)' in mm
    assert 'bool use_rox_cache = range->flags & EXECMEM_ROX_CACHE;' in mm
    assert 'return arch_execmem_alloc(type, size);' in mm
    assert 'arch_execmem_free(ptr);' in mm
    print('Complete zero-fuzz patch-chain preflight passed:',p)
PY
