#!/usr/bin/env python3
"""Apply only local, reproducible policy to fixed public theme and multi-WAN sources."""
from pathlib import Path
import re, shutil, subprocess

root=Path('upstream')
src=Path('sources')
dest=root/'package/jrccp'
luci=root/'feeds/luci'
mw=root/'feeds/packages/net/mwan3'

def edit(path, old, new):
    text=path.read_text()
    assert text.count(old)==1,(path,old,text.count(old))
    path.write_text(text.replace(old,new,1))

def copy(orig, dst):
    shutil.copytree(orig,dst,ignore=shutil.ignore_patterns('.git','.github','node_modules','__pycache__'))

assert (src/'argon/Makefile').read_text().count('PKG_VERSION:=3.2.3')==1
for app in ('luci-theme-vantage','luci-app-vantage'):
    assert 'PKG_VERSION:=1.4.1\n' in (src/'vantage'/app/'Makefile').read_text()
    copy(src/'vantage'/app,dest/app)
copy(src/'argon',dest/'luci-theme-argon')

# Use a factory default, not a first-boot overwrite of a restored preference.
edit(luci/'modules/luci-base/root/etc/config/luci', "/luci-static/bootstrap", "/luci-static/argon")
vp=dest/'luci-theme-vantage/root/etc/uci-defaults/30_luci-theme-vantage'
edit(vp, '''if [ "$PKG_UPGRADE" != 1 ] && [ "$new" = 1 ]; then
	uci -q set luci.main.mediaurlbase=/luci-static/vantage || undo
	staged="$staged luci.main.mediaurlbase"
fi''','''# Leave the owner's existing selection, or the firmware factory default, intact.''')
# Argon may also select a default, but must never overwrite another choice on sysupgrade.
ap=dest/'luci-theme-argon/root/etc/uci-defaults/30_luci-theme-argon'
edit(ap,'		set luci.main.mediaurlbase=/luci-static/argon'+'\n','')
for part in (ap,vp):
    subprocess.run(['sh','-n',part],check=True)

badge='<span class="jrccp-build-by">build by jrccp</span>'
for name,base,anchor in (
    ('argon',dest/'luci-theme-argon','<!-- Logo End -->'),
    ('vantage',dest/'luci-theme-vantage','<script src="{{ media }}/login.js"></script>'),
    ('bootstrap',luci/'themes/luci-theme-bootstrap','<section'),
):
    p=base/'ucode/template/themes'/name
    login=p/'sysauth.ut'
    if name=='bootstrap':
        # The template has exactly one login button.
        anchor='<button class="btn cbi-button-positive important">'
    edit(login,anchor,badge+'\n'+anchor)
    edit(p/'footer.ut','</footer>',badge+'\n</footer>')

banner=root/'package/base-files/files/etc/banner'
s=banner.read_text()
assert 'build by jrccp' not in s
banner.write_text(s+' build by jrccp\n')
# Theme updater package and legacy standalone argon configurator are not installed.
assert not (dest/'luci-app-vantage-updater').exists()
assert not (dest/'luci-app-argon-config').exists()

mp=dest/'luci-app-jrccp-multidial'
copy(src/'multidial/packages/luci-app-jrccp-multidial',mp)
shutil.copyfile('scripts/multidial.Makefile',mp/'Makefile')
backend=mp/'root/usr/libexec/rpcd/jrccp.multidial'
edit(backend,'''setopt "network.$w.defaultroute" 0 && setopt "network.$w.peerdns" 0''',
             '''setopt "network.$w.defaultroute" 1 && setopt "network.$w.ip4table" 500 && setopt "network.$w.peerdns" 0''')
backend.chmod(0o755)
view=mp/'htdocs/luci-static/resources/view/jrccp-multidial/index.js'
edit(view,'本插件只创建附加 IPv4 PPPoE 会话，不启用负载均衡、IPv6-PD 或单连接带宽叠加。','本页面只管理附加 IPv4 PPPoE 会话。负载均衡请在「网络 → 负载均衡 (MWAN3)」单独启用和验收。不支持 IPv6-PD 多拨或单连接带宽叠加。')
edit(view,'负载均衡：未实现','负载均衡：在 MWAN3 单独设置')
test=mp/'tests/test_mock.py'
edit(test,"    assert result['jrccp_md_w2']['defaultroute']=='0'","    assert result['jrccp_md_w2']['defaultroute']=='1'\n    assert result['jrccp_md_w2']['ip4table']=='500'")
for cmd in (['sh','-n',backend],['node','--check',view],['python3',test]):
    subprocess.run(cmd,check=True)
subprocess.run(['node','tests/test_view.js'],cwd=mp,check=True)

# Force the nft provider and keep non-overlapping alternatives out of the solver.
mkmw=mw/'Makefile'
edit(mkmw,'+iptables \\\n','+iptables-nft \\\n')
edit(mkmw,'+IPV6:ip6tables \\\n','+IPV6:ip6tables-nft \\\n')
source=mw/'files/etc/config/mwan3'
assert "option mmx_mask '0x3F00'" in source.read_text()
interfaces=['wan']+[f'jrccp_md_w{i}' for i in range(2,9)]+['wan_wifi']
config=["config globals 'globals'\n\toption mmx_mask '0x3F00'\n\tlist rt_table_lookup '500'\n"]
for i,name in enumerate(interfaces):
    config.append(f'''config interface '{name}'
	option enabled '0'
	option family 'ipv4'
	option initial_state 'offline'
	option reliability '1'
	list track_ip '1.1.1.1'
	list track_ip '9.9.9.9'
''')
    config.append(f'''config member 'dial{i}'
	option interface '{name}'
	option metric '{2 if name=='wan_wifi' else 1}'
	option weight '1'
''')
policy="config policy 'wired_wifi'\n\toption last_resort 'default'\n"
policy+=''.join(f"\tlist use_member 'dial{i}'\n" for i in range(len(interfaces)))
config.append(policy)
config.append("""config rule 'lan_balanced'
	option family 'ipv4'
	option src_iface 'lan'
	option dest_ip '0.0.0.0/0'
	option use_policy 'wired_wifi'
""")
source.write_text('\n'.join(config))
# Prevent an inactive upstream hotplug event from manufacturing the running-state directory.
edit(mw/'files/etc/hotplug.d/iface/15-mwan3','mwan3_init\n\n/etc/init.d/mwan3 running || {\n\t[ "$MWAN3_STARTUP" = "init" ] || procd_lock\n\tLOG notice "mwan3 hotplug $ACTION on $INTERFACE not called because globally disabled"\n\texit 0\n}',
     '# Check global state before mwan3_init creates the state directory.\n# The init service creates it before dispatching its startup hotplug events.\n/etc/init.d/mwan3 running || {\n\tLOG notice "mwan3 hotplug $ACTION on $INTERFACE not called because globally disabled"\n\texit 0\n}\n\nmwan3_init')
subprocess.run(['sh','-n',mw/'files/etc/hotplug.d/iface/15-mwan3'],check=True)

# Avoid mark/rule collision instead of assuming releases agree.
edit(mw/'files/etc/init.d/mwan3','start_service() {','''start_service() {
	if pidof dae daed daed-guard honk-core >/dev/null 2>&1 ||
	   [ "$(uci -q get dae.config.enabled)" = 1 ] ||
	   [ "$(uci -q get daed.config.enabled)" = 1 ] ||
	   [ "$(uci -q get honk.config.enabled)" = 1 ]; then
		logger -t mwan3 "JRCCP: disable the transparent proxy before enabling MWAN3"
		return 1
	fi''')
for name in ('dae','daed','honk'):
    p=dest/name/'files'/f'{name}.init'
    edit(p,'start_service() {','''start_service() {
	if /etc/init.d/mwan3 enabled >/dev/null 2>&1 ||
	   [ -d /var/run/mwan3 ] || pidof mwan3rtmon mwan3track >/dev/null 2>&1; then
		logger -t jrccp "Disable and stop MWAN3 before starting the transparent proxy"
		return 1
	fi''')
    subprocess.run(['sh','-n',p],check=True)
p=root/'include/rootfs.mk'
edit(p,' dae daed honk adguardhome dockerd appfilter " | grep -q',' dae daed honk adguardhome dockerd appfilter mwan3 " | grep -q')
print('Pinned public LuCI themes, preserved translations, and staged opt-in nft-backed multi-WAN.')
