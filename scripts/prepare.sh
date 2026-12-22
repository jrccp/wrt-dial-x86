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
cd upstream
make defconfig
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
