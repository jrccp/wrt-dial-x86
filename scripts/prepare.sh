#!/usr/bin/env bash
set -Eeuo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
git init upstream
git -C upstream fetch --depth=1 https://github.com/immortalwrt/immortalwrt.git b84931d5b1951dbbf320bb0f5d0c0e8dfbba4948
git -C upstream checkout --detach FETCH_HEAD
test "$(git -C upstream rev-parse HEAD)" = b84931d5b1951dbbf320bb0f5d0c0e8dfbba4948
pin() {
  git init "$1"
  git -C "$1" fetch --depth=1 "$2" "$3"
  git -C "$1" checkout --detach FETCH_HEAD
  test "$(git -C "$1" rev-parse HEAD)" = "$3"
}
pin sources/daede https://github.com/kenzok8/openwrt-daede.git 25cf9906ddca3b49a77df1285cadff6561d2ace6
pin sources/honk https://github.com/daeuniverse/openwrt-packages.git dc6714316c6a56522da8395e6c18e6122541954e
pin sources/oaf https://github.com/destan19/OpenAppFilter.git 0814b87f57181ef238b9a21604c999e98de73cf2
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
asset https://github.com/daeuniverse/honk/releases/download/v0.1.0-beta.8/honk-core-v0.1.0-beta.8-x86_64-unknown-linux-musl-stock-full.tar.gz honk.tar.gz 0dc04465cc1da5c809daad938c2ecce2cba6d8d1882ac84fc251ebe9f5680070
asset https://github.com/AdguardTeam/AdGuardHome/releases/download/v1.0.3/AdGuardHome_linux_amd64.tar.gz agh.tar.gz a0c599480f511178abec1fe1c05a7a7656a9772611618f1968243bd62ccabd2e
# Binary archives need not ship notices or examples. Pin files from the matching release commits.
asset https://raw.githubusercontent.com/daeuniverse/honk/v0.1.0-beta.8/LICENSE honk.LICENSE 3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986
asset https://raw.githubusercontent.com/AdguardTeam/AdGuardHome/v1.0.3/LICENSE.txt agh.LICENSE 3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986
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
grep -Fx 'LINUX_VERSION-6.18 = .68' target/linux/generic/kernel-6.18
grep -Fx 'LINUX_KERNEL_HASH-6.18.68 = 9d7f704852de64d324b3583de3c639762895dfb4a00ef788a7109ac6591e340b' target/linux/generic/kernel-6.18
./scripts/feeds update -a
while read -r kind name url; do
  test "$kind" = src-git
  test "$(git -C "feeds/$name" rev-parse HEAD)" = "${url##*^}"
done < feeds.conf
# Keep video pinned for dependencies, but do not register its unrelated recursive Qt5 menu.
for feed in packages luci routing telephony; do
  ./scripts/feeds install -a -p "$feed"
done
for p in dae daed luci-app-dae luci-app-daed luci-app-daede honk luci-app-honk luci-lib-daeuniverse adguardhome luci-theme-argon luci-app-argon-config luci-theme-vantage luci-app-vantage appfilter oaf open-app-filter luci-app-oaf; do
  for link in package/feeds/*/"$p"; do
    if [ -e "$link" ] || [ -L "$link" ]; then test -L "$link"; rm -- "$link"; fi
  done
done
cd "$root"
python3 scripts/stage-packages.py
python3 scripts/stage-ui-multiwan.py
python3 scripts/stage-geodata.py
cd upstream
make defconfig
bash ../scripts/check-bpf-toolchain.sh --defconfig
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
assert "CONFIG_PACKAGE_daed=y" in c and "CONFIG_DAED_USE_KERNEL_BTF=y" in c and "CONFIG_DAE_USE_KERNEL_BTF=y" in c
for pkg in ('xtables-legacy','iptables-zz-legacy','ip6tables-zz-legacy','luci-app-argon-config','luci-app-vantage-updater'):
    assert f'CONFIG_PACKAGE_{pkg}=y' not in c and f'CONFIG_PACKAGE_{pkg}=m' not in c, pkg
c=Path('tmp/.packageinfo').read_text()
for pkg,version in [('dae','2026.12.27-r1'),('daed','2026.12.27-r1'),('honk','0.1.0_beta8-r1'),('adguardhome','1.0.3-r2'),('luci-app-daede','1.18.0-r1'),('jrccp-ax211-firmware','2026.12.14-r1'),('appfilter','7.0.2-r1')]:
    assert len(re.findall(r'^Package: '+re.escape(pkg)+r'$',c,re.M))==1,pkg
    marker='Source-Makefile: package/jrccp/'+pkg+'/Makefile\n'
    block=c.split(marker,1)[1].split('\nSource-Makefile:',1)[0]
    assert 'Version: '+version+'\n' in block,(pkg,block[:400])
PY
# Verify untouched official kernel configuration; no downstream version rewrite or patch removals.
git diff --exit-code -- target/linux/generic target/linux/x86
make -j"$(nproc)" tools/install V=s
make -j1 toolchain/kernel-headers/prepare V=s PATCH='patch --fuzz=0'
make -j1 target/linux/prepare V=s PATCH='patch --fuzz=0'
python3 - <<'CHECK'
from pathlib import Path
paths=list(Path('build_dir').glob('toolchain-*/linux-6.18.68'))+list(Path('build_dir').glob('target-*/linux-x86_64/linux-6.18.68'))
assert len(paths)==2,paths
for p in paths:
    assert not list(p.rglob('*.rej')),p
    print('Native untouched zero-fuzz kernel patch chain:',p)
CHECK

