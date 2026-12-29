#!/usr/bin/env python3
"""Stage only verified public package sources; never import local configurations."""
from pathlib import Path
import hashlib, json, re, shutil, subprocess, tarfile
root=Path('upstream')
dst=root/'package/jrccp'
dst.mkdir()
assets=Path('sources/assets')
daede=Path('sources/daede')
honk=Path('sources/honk')
def clone_dir(s,d):
    shutil.copytree(s,d)
def edit(p, old, new):
    s=p.read_text()
    assert s.count(old)==1,(p,old)
    p.write_text(s.replace(old,new,1))
def member(archive, names, dest, mode=0o644):
    with tarfile.open(archive,'r:*') as tar:
        entries=[e for e in tar.getmembers() if e.isfile() and Path(e.name).name in names]
        assert len(entries)==1, (archive, names, [e.name for e in entries])
        with tar.extractfile(entries[0]) as src, dest.open('wb') as out:
            shutil.copyfileobj(src,out)
    assert dest.stat().st_size
    dest.chmod(mode)
def package(name, version, title, license, deps, installs, userid=''):
    p=dst/name
    p.mkdir(exist_ok=True)
    (p/'Makefile').write_text('''# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk
PKG_NAME:=%s
PKG_VERSION:=%s
PKG_RELEASE:=1
PKG_LICENSE:=%s
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-$(PKG_VERSION)
include $(INCLUDE_DIR)/package.mk
STRIP:=:
RSTRIP:=:
define Package/%s
  SECTION:=net
  CATEGORY:=Network
  TITLE:=%s
  DEPENDS:=%s
%s
endef
define Build/Prepare
\tmkdir -p $(PKG_BUILD_DIR)
endef
define Build/Configure
endef
define Build/Compile
endef
define Package/%s/conffiles
%s
endef
define Package/%s/install
%s
endef
$(eval $(call BuildPackage,%s))
''' %(name,version,license,name,title,deps,userid,name,
       '\n'.join('/'+target for _,target,typ in installs if typ=='CONF'),name,
       '\n'.join('\t$(INSTALL_DIR) $(1)/'+str(Path(d).parent)+'\n\t$(INSTALL_'+t+') ./'+s+' $(1)/'+d for s,d,t in installs),name))
    return p
bpf='@TARGET_x86_64 +ca-bundle +kmod-veth +kmod-sched-core +kmod-sched-bpf +v2ray-geoip +v2ray-geosite +flock +ip-full'
# Compile maintained DAE and Daed from their pinned source archives.
for name in ('dae','daed'):
    clone_dir(daede/name,dst/name)
    m=dst/name/'Makefile'
    edit(m,'+ca-bundle +kmod-sched-core','+flock +ip-full +ca-bundle +kmod-sched-core')
h=package('honk','0.1.0_beta8','Honk official musl stock-full x86_64','GPL-3.0-only',
    bpf+' +kmod-nft-core +kmod-nft-queue +kmod-nfnetlink-queue +kmod-nf-conntrack',[
    ('honk-core','usr/bin/honk-core','BIN'),('LICENSE','usr/share/licenses/honk/LICENSE','DATA'),
    ('files/honk.init','etc/init.d/honk','BIN'),('files/honk.config','etc/config/honk','CONF'),
    ('files/config.dae','etc/honk/config.dae','CONF'),('keep','lib/upgrade/keep.d/honk','DATA')])
clone_dir(honk/'honk/files',h/'files')
member(assets/'honk.tar.gz',{'honk-core'},h/'honk-core',0o755)
shutil.copyfile(assets/'honk.LICENSE',h/'LICENSE')
(h/'keep').write_text('/etc/honk/data/\n')
edit(h/'files/honk.config',"config honk 'config'\n","config honk 'config'\n\toption enabled '0'\n")
agh=package('adguardhome','1.0.3','Official AdGuard Home x86_64','GPL-3.0-only','@TARGET_x86_64 +ca-bundle',[
    ('AdGuardHome','usr/bin/AdGuardHome','BIN'),('LICENSE.txt','usr/share/licenses/adguardhome/LICENSE.txt','DATA'),
    ('files/adguardhome.init','etc/init.d/adguardhome','BIN'),('files/adguardhome.conf','etc/config/adguardhome','CONF'),
    ('files/adguardhome.sysctl','etc/sysctl.d/50-adguardhome.conf','DATA'),
    ('files/adguardhome.json','etc/capabilities/adguardhome.json','DATA'),('files/adguardhome.defaults','etc/uci-defaults/adguardhome','BIN'),
    ('files/adguardhome.keep','lib/upgrade/keep.d/adguardhome','DATA'),
    ('files/jrccp-agh-restore','usr/libexec/jrccp-agh-restore','BIN'),
    ('files/jrccp-agh-restore.init','etc/init.d/jrccp-agh-restore','BIN')
], '  USERID:=adguardhome=853:adguardhome=853')
clone_dir(root/'feeds/packages/net/adguardhome/files',agh/'files')
# Keep the official native AGH config and the deliberately staged migration copy.
edit(agh/'Makefile','PKG_RELEASE:=1\n','PKG_RELEASE:=2\n')
edit(agh/'Makefile','define Package/adguardhome/conffiles\n','define Package/adguardhome/conffiles\n/etc/adguardhome/adguardhome.yaml\n')
(agh/'files/adguardhome.keep').write_text('/etc/adguardhome/adguardhome.yaml\n/etc/jrccp/agh-migrate.yaml\n')
edit(agh/'files/adguardhome.conf',"option work_dir '/var/lib/adguardhome'","option work_dir '/opt/adguardhome/work'")
shutil.copyfile('scripts/r25/agh-restore.sh',agh/'files/jrccp-agh-restore')
shutil.copyfile('scripts/r25/agh-restore.init',agh/'files/jrccp-agh-restore.init')
for script in ('jrccp-agh-restore','jrccp-agh-restore.init'):
    subprocess.run(['sh','-n',agh/'files'/script],check=True)
# Use the preflight-proven Docker daemon init against precisely the pinned source.
dockerd=root/'feeds/packages/utils/dockerd'
init=dockerd/'files/dockerd.init'
assert hashlib.sha256(init.read_bytes()).hexdigest()=='36573a8260be9392a9adc1e19a5874480a133681bcfcf08b41a214d2ffbad49b'
shutil.copyfile('scripts/r25/dockerd-r25.init',init)
subprocess.run(['sh','-n',init],check=True)
edit(dockerd/'Makefile','PKG_RELEASE:=1\n','PKG_RELEASE:=2\n')
member(assets/'agh.tar.gz',{'AdGuardHome'},agh/'AdGuardHome',0o755)
shutil.copyfile(assets/'agh.LICENSE',agh/'LICENSE.txt')
fwfiles=['iwlwifi-so-a0-gf-a0-89.ucode','iwlwifi-so-a0-gf-a0.pnvm','LICENCE.iwlwifi_firmware']
f=package('jrccp-ax211-firmware','2026.12.14','Intel AX211 SO 89 and matched PNVM','Intel-redistributable','@TARGET_x86_64',[
    (p,'lib/firmware/'+p,'DATA') for p in fwfiles[:2]]+[(fwfiles[2],'usr/share/licenses/jrccp-ax211-firmware/'+fwfiles[2],'DATA')])
for p in fwfiles: shutil.copyfile(assets/p,f/p)
for p in [h/'honk-core',agh/'AdGuardHome']:
    out=subprocess.check_output(['readelf','-h',p],text=True)
    assert 'Advanced Micro Devices X86-64' in out,(p,out)
assert "option enabled '0'" in (agh/'files/adguardhome.conf').read_text()
assert "option enabled '0'" in (dst/'dae/files/dae.config').read_text()
for name,prog in [('dae','dae'),('daed','daed-guard'),('honk','honk-core')]:
    p=dst/name/f'files/{name}.init'
    edit(p,f'PROG="/usr/bin/{prog}"',f'PROG="/usr/bin/{prog}"\nFLOCK="/usr/bin/util-linux-flock"\nPROXY_LOCK="/var/lock/jrccp-proxy-core.lock"')
    edit(p,'procd_set_param command "$PROG"', 'mkdir -p /var/lock\n\tprocd_set_param command "$FLOCK" -n -F "$PROXY_LOCK" "$PROG"')
    if name=='honk':
        edit(p,'want="$PROG\n--config','want="$FLOCK\n-n\n-F\n$PROXY_LOCK\n$PROG\n--config')
    elif name=='dae':
        edit(p,'stop_service() {','''stop_service() {
\t# Hold the same lock during shared namespace cleanup.
\tmkdir -p /var/lock
\texec 9>"$PROXY_LOCK"
\t"$FLOCK" -n 9 || return 0''')
    # The shared lifetime flock serializes even racing procd launches.
    others={'dae':'daed daed-guard honk-core','daed':'dae honk-core','honk':'dae daed daed-guard'}[name]
    edit(p,'start_service() {',f'''start_service() {{
	if pidof {others} >/dev/null 2>&1; then
		logger -t {name} "JRCCP: another proxy engine is active"
		return 1
	fi
	# Reject ambiguous manual starts while another engine owns the lock.
	mkdir -p /var/lock
	"$FLOCK" -n "$PROXY_LOCK" true || return 1''')
    subprocess.run(['sh','-n',p],check=True)
for n in ('luci-app-honk','luci-lib-daeuniverse'):
    clone_dir(honk/n,dst/n)
    p=dst/n/'Makefile'
    # Versions must be independent of the containing Git checkout.
    if not re.search(r'^PKG_VERSION\s*[:?]?=',p.read_text(),re.M):
        edit(p,'include $(TOPDIR)/rules.mk','include $(TOPDIR)/rules.mk\n\nPKG_VERSION:=20261125\nPKG_RELEASE:=1')
a=dst/'luci-app-daede'
clone_dir(daede/'luci-app-daede',a)
edit(a/'root/etc/config/daede',"option active_backend 'daed'","option active_backend 'dae'")
p=a/'root/etc/uci-defaults/90-luci-app-daede-init'
s=p.read_text();s=s.replace('\n\trm -f /etc/config/daed_luci\n','\n\t# Keep the original legacy configuration for rollback.\n',1)
assert s.endswith('exit 0\n')
p.write_text(s[:-7]+'''if [ -x /etc/init.d/dae ] && [ ! -x /etc/init.d/daed ]; then
\tif [ "$(uci -q get daede.config.active_backend)" != dae ]; then
\t\tuci -q set daede.config.active_backend=dae
\t\tuci -q commit daede
\tfi
fi
exit 0
''')
acl=a/'root/usr/share/rpcd/acl.d/luci-app-daede.json'
s=acl.read_text()
s=re.sub(r'/\*[^*]*\*/','',s,flags=re.S)
d=json.loads(s)
for sec in d.values():
    files=sec.get('write',{}).get('file',{})
    files.pop('/sbin/ip netns del daens',None)
acl.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
p=root/'include/rootfs.mk'
edit(p,'if ! echo " $(3) " | grep -q','if ! echo " $(3) dae daed honk adguardhome dockerd appfilter " | grep -q')
print('Staged three official binaries, AX211 firmware, maintained LuCI and fail-closed proxy arbitration.')

for srcname,destname in [('oaf','oaf'),('open-app-filter','appfilter'),('luci-app-oaf','luci-app-oaf')]:
    clone_dir(Path('sources/oaf')/srcname,dst/destname)
p=dst/'appfilter/files/appfilter.init'
a=p.read_text()
assert a.count("option enable 1")==2 and a.count("option enable '1'")==2
p.write_text(a.replace("option enable 1","option enable 0").replace("option enable '1'","option enable '0'"))
subprocess.run(['sh','-n',p],check=True)
# Boot-only identity mapping. No actual machine MACs or network configs in this repository.
pm=package('jrccp-portmap','1.1.0','Persistent PCI Ethernet identity mapping','GPL-2.0-only','@TARGET_x86_64 +ip-full',[
    ('jrccp-portmap','usr/sbin/jrccp-portmap','BIN'),('jrccp-portmap.init','etc/init.d/jrccp-portmap','BIN'),
    ('pve-five-port.profile','usr/share/jrccp-portmap/pve-five-port.profile','DATA')])
for f in ('jrccp-portmap','jrccp-portmap.init'):
    shutil.copyfile(Path('scripts/portmap')/f, pm/f)
    subprocess.run(['sh','-n',pm/f],check=True)
shutil.copyfile(Path('scripts/portmap/pve-five-port.profile'), pm/'pve-five-port.profile')
assert 'START=10' in (root/'package/base-files/files/etc/init.d/boot').read_text()
assert 'START=20' in (root/'package/network/config/netifd/files/etc/init.d/network').read_text()

