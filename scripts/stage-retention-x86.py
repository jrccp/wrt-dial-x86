#!/usr/bin/env python3
"""Stage the x86 P0 candidate from exact pinned public sources.
Run after stage-packages.py/stage-ui-multiwan.py/stage-geodata.py. No flashing.
The sensitive active proxy restoration remains intentionally held pending
its board-specific compatibility/traffic checks. A candidate, not release proof.
"""
from pathlib import Path
import argparse,hashlib,shutil,subprocess
P=argparse.ArgumentParser();P.add_argument("target",type=Path);A=P.parse_args()
ROOT=A.target.resolve();HERE=Path(__file__).resolve().parent
BASE="package/base-files/files/"
DOCKER="feeds/packages/utils/dockerd/files/dockerd.init"
DAEDE="package/jrccp/luci-app-daede/root/etc/uci-defaults/90-luci-app-daede-init"
SETTINGS="package/emortal/default-settings/files/99-default-settings"
CHINESE="package/emortal/default-settings/files/99-default-settings-chinese"
checks={
 BASE+"sbin/sysupgrade":"89ae066aeaebe56f8b8b2059f6e11b7eb0fef5f2f028a11e1eee6fd42e8a1bd8",
 BASE+"etc/init.d/done":"5e1a170f7855f5294fb2c026301d7165695a081dca095780a0b898319c6b6252",
 BASE+"etc/init.d/boot":"c0ae7cf1c94a6b4170f190059049a0387b56969f5a21d137f61a50107a5cf8dd",
 BASE+"lib/preinit/80_mount_root":"49dd41d36e10a3d6d0c2d7598ba84c13f20a72236aeb2999b65866e5994cebe6",
 DOCKER:"36573a8260be9392a9adc1e19a5874480a133681bcfcf08b41a214d2ffbad49b",
 DAEDE:"f46856310be07484bdf11870e7fde09cddceb3d96331c3c034254fe708a99e69",
 SETTINGS:"9544defaad5e71ec52d6d2795b36fdf25e9a10ef339e8e68e3ec95de3c0f07a9",
 CHINESE:"c526e75f0edd34d6334f1bd002e3f756f2703e63bfe35eae085fce449c9a1e11",
}
old={}
for path,sha in checks.items():
    b=(ROOT/path).read_bytes()
    if hashlib.sha256(b).hexdigest()!=sha:raise SystemExit(f"P0 pinned source drift: {path}")
    old[path]=b.decode()
def once(s,old,new):
    if s.count(old)!=1:raise SystemExit(f"P0 context drift: {old[:70]}")
    return s.replace(old,new,1)
new={}
p=BASE+"lib/preinit/80_mount_root";s=old[p]
s=once(s,'\tboot_run_hook preinit_mount_root\n','''\t# x86 hook 79_move_config first moves boot-partition archive to root.
\tboot_run_hook preinit_mount_root
\t. /usr/libexec/jrccp-retention.sh
\tlocal jrccp_class jrccp_list jrccp_core=0
\tjrccp_class="$(jrccp_preinit_class "")"
\tif [ "$jrccp_class" = archive ]; then
\t\tif [ -f /sysupgrade.tgz ] && [ ! -f /tmp/sysupgrade.tar ]; then
\t\t\tjrccp_validate_archive /sysupgrade.tgz gzip &&
\t\t\tjrccp_list="$(tar tzf /sysupgrade.tgz 2>/dev/null)" &&
\t\t\tjrccp_x86_archive_core_ok "$jrccp_list" && jrccp_core=1
\t\telif [ -f /tmp/sysupgrade.tar ] && [ ! -f /sysupgrade.tgz ]; then
\t\t\tjrccp_validate_archive /tmp/sysupgrade.tar plain &&
\t\t\tjrccp_list="$(tar tf /tmp/sysupgrade.tar 2>/dev/null)" &&
\t\t\tjrccp_x86_archive_core_ok "$jrccp_list" && jrccp_core=1
\t\tfi
\tfi
\tif { [ "$jrccp_class" = archive ] && [ "$jrccp_core" != 1 ]; } ||
\t   [ "$(cat /etc/jrccp-retention/boot-state.v1 2>/dev/null)" = restore-rejected ]; then
\t\tjrccp_x86_reject_restore "" || echo "P0: could not persist rejected restore"
\t\techo "P0: restore archive rejected; no extraction and no default WAN/DNS startup"
\t\treturn 1
\tfi
''')
s=once(s,'\t\t[ -f /sysupgrade.tgz ] && tar xzf /sysupgrade.tgz\n\t\t[ -f /tmp/sysupgrade.tar ] && tar xf /tmp/sysupgrade.tar','''\t\tif [ -f /sysupgrade.tgz ]; then jrccp_extract_restore /sysupgrade.tgz gzip / || jrccp_core=0; fi
\t\tif [ -f /tmp/sysupgrade.tar ]; then jrccp_extract_restore /tmp/sysupgrade.tar plain / || jrccp_core=0; fi''')
s=once(s,'\t\tsync\n\t}\n}', '''\t\tsync
\t}
\tif [ "$jrccp_class" = archive ] && [ "$jrccp_core" != 1 ]; then
\t\tjrccp_x86_reject_restore "" || echo "P0: could not persist failed restore"
\t\treturn 1
\tfi
\t# Archive cannot override these ephemeral observations after extraction.
\tif ! jrccp_preinit_note "" "$jrccp_class"; then
\t\trm -f /tmp/jrccp-preinit-class.v1
\t\tjrccp_class=unknown; jrccp_core=0
\t\techo "P0: classification write failed; no positive restoration"
\tfi
\tif ! jrccp_atomic /tmp/jrccp-core-archive-ok.v1 "$jrccp_core"; then
\t\trm -f /tmp/jrccp-core-archive-ok.v1
\t\tjrccp_core=0
\tfi
\tif [ "$jrccp_class" = archive ]; then
\t\t# Links only, before procd scans rc.d. Protected services hold if prerequisites unknown.
\t\tjrccp_x86_apply_plan "" x86-64-generic preinit || echo "P0: retained plan incomplete"
\tfi
}''')
new[p]=s
p=BASE+"etc/init.d/boot";s=old[p]
a=s.index('uci_apply_defaults() {');b=s.index('\nboot() {',a)
s=s[:a]+'''uci_apply_defaults() {
\t. /lib/functions/system.sh
\tcd /etc/uci-defaults || return 1
\tlocal applied="" failed=0 action file
\tfor file in *; do
\t\t[ -e "$file" ] || [ -L "$file" ] || continue
\t\tif ! jrccp_safe_default_name "$file"; then
\t\t\tjrccp_quarantine_default "" "$file" || failed=1
\t\t\tcontinue
\t\tfi
\t\tif [ "$JRCCP_BOOT_MODE" = retained ] && [ "$file" != 10_disable_services ] &&
\t\t   ! jrccp_default_provenance "" "$file"; then
\t\t\tjrccp_quarantine_default "" "$file" || failed=1
\t\t\tcontinue
\t\tfi
\t\taction="$(jrccp_default_action "$file")"
\t\tcase "$action" in
\t\t\tparse) :;;
\t\t\tskip) applied="$applied $file";;
\t\t\trun) ( . "./$(basename "$file")" ) && applied="$applied $file" || failed=1;;
\t\t\t*) failed=1;;
\t\tesac
\tdone
\tif [ "$JRCCP_BOOT_MODE" = retained ]; then
\t\tjrccp_x86_apply_plan "" x86-64-generic final || failed=1
\t\tif [ "$failed" = 0 ] && [ -e /etc/uci-defaults/10_disable_services ]; then
\t\t\tjrccp_x86_stash_legacy_default "" || failed=1
\t\tfi
\tfi
\tuci commit || failed=1
\tsync
\t[ -z "$applied" ] || rm -f $applied || failed=1
\tif [ "$failed" = 0 ]; then
\t\tjrccp_boot_finish "" || echo "P0: completion marker failed"
\telse
\t\techo "P0: first boot incomplete; retained on retry"
\tfi
}
''' +s[b:]
s=once(s,'\t# update wifi config before additional ieee80211 hotplug events','''\t. /usr/libexec/jrccp-retention.sh
\tJRCCP_BOOT_MODE=retained
\tjrccp_boot_prepare "" || JRCCP_BOOT_MODE=retained
\tif [ "$JRCCP_BOOT_MODE" = rejected ]; then
\t\tjrccp_x86_reject_restore "" || echo "P0: recovery isolation incomplete"
\t\treturn 1
\tfi

\t# update wifi config before additional ieee80211 hotplug events''')
s=once(s,'\t[ -f /etc/board.json ] && /sbin/wifi config','\t[ "$JRCCP_BOOT_MODE" != retained ] && [ -f /etc/board.json ] && /sbin/wifi config')
new[p]=s
p=BASE+"etc/init.d/done";s=old[p]
s=once(s,'\tmount_root done\n','''\tmount_root done
\tif [ "$(cat /etc/jrccp-retention/boot-state.v1 2>/dev/null)" = restore-rejected ]; then
\t\techo "P0: rejected restore retained for local recovery"
\t\treturn 1
\tfi
\t. /usr/libexec/jrccp-retention.sh
\tif [ -e /sysupgrade.tgz ] || [ -e /tmp/sysupgrade.tar ]; then
\t\t[ "$(cat /etc/jrccp-retention/boot-state.v1 2>/dev/null)" = completed ] || return 1
\t\tjrccp_x86_preserve_archive "" /sysupgrade.tgz gzip || return 1
\t\tjrccp_x86_preserve_archive "" /tmp/sysupgrade.tar plain || return 1
\tfi
''')
new[p]=s
p=BASE+"sbin/sysupgrade";s=old[p]
s=once(s,'include /lib/upgrade\n','''include /lib/upgrade
. /usr/libexec/jrccp-retention.sh

jrccp_filter_current_backup() {
    local clean path
    clean="$(mktemp /tmp/jrccp-conffiles.XXXXXX)" || return 1
    if jrccp_filter_backup_list < "$CONFFILES" > "$clean"; then
        jrccp_x86_select_current_data < "$clean" > "$CONFFILES" || { rm -f "$clean"; return 1; }
        rm -f "$clean"
        return 0
    fi
    rm -f "$clean"
    return 1
}
''')
s=once(s,'\tlocal disabled\n\tlocal err','\tlocal disabled intent docker_intent\n\tlocal err')
s=once(s,'\task_bool 0 "Edit config file list" && vi "$CONFFILES"\n','''\task_bool 0 "Edit config file list" && vi "$CONFFILES"
\tjrccp_filter_current_backup || return 1
\tjrccp_x86_check_backup_coverage "" "$CONFFILES" || { echo "P0: local config/data coverage incomplete or application state active; backup refused" >&2; return 1; }
''')
s=once(s,'\t\tif [ $ret -eq 0 ]; then\n\t\t\tfor service in /etc/init.d/*; do','''\t\tif [ $ret -eq 0 ]; then
\t\t\tintent="$(jrccp_capture_manifest "" x86-64-generic)" || ret=1
\t\t\tif [ $ret -eq 0 ]; then
\t\t\t\ttar_print_member "/etc/jrccp-retention/service-intent.v1" "$intent" "$(date -r /etc/rc.d "+%s")" || ret=1
\t\t\tfi
\t\tfi
\t\tif [ $ret -eq 0 ]; then
\t\t\t# Only a proven separate mounted volume receives the source-side identity record.
\t\t\tif docker_intent="$(jrccp_x86_capture_docker_data "")"; then
\t\t\t\ttar_print_member "/etc/jrccp-retention/docker-data-intent.v1" "$docker_intent" "$(date -r /etc/rc.d "+%s")" || ret=1
\t\t\tfi
\t\tfi
\t\tif [ $ret -eq 0 ]; then
\t\t\tfor service in /etc/init.d/*; do''')
s=once(s,'if [ $CONF_BACKUP_LIST -eq 1 ]; then\n\trun_hooks "$CONFFILES" $sysupgrade_init_conffiles','''if [ $CONF_BACKUP_LIST -eq 1 ]; then
\trun_hooks "$CONFFILES" $sysupgrade_init_conffiles
\tjrccp_filter_current_backup || exit 1''')
s=once(s,'\nif [ -n "$CONF_IMAGE" ]; then\n\tcase "$(get_magic_word','''
# Preserve-config mode is not a full-image-write or an arbitrary replacement archive.
if [ "$SAVE_CONFIG" = 1 ] || [ -n "$CONF_IMAGE" ]; then
    [ -z "$CONF_IMAGE" ] || { echo "P0: replacement archive requires separate compatibility verification." >&2; exit 1; }
    jrccp_x86_pre_upgrade "$IMAGE" || exit 1
fi
if [ -n "$CONF_IMAGE" ]; then
\tcase "$(get_magic_word''')
s=once(s,'\terr=$?\n\tset +o pipefail\n','''\terr=$?
\tset +o pipefail
\tif [ "$err" = 0 ] && [ -n "$conf_tar" ]; then
\t\tjrccp_validate_archive "$conf_tar" gzip || err=1
\tfi
''')
# Mandatory guard on manual restoring archives: don't bypass through a pipe.
s=once(s,'if [ -n "$CONF_RESTORE" ]; then\n','''if [ -n "$CONF_RESTORE" ]; then
\t[ "$CONF_RESTORE" != "-" ] || { echo "P0: restore from a verified local archive file, not an unvalidated stream." >&2; exit 1; }
\tjrccp_validate_archive "$CONF_RESTORE" gzip || { echo "P0: restore archive rejected." >&2; exit 1; }
''')
s=once(s,'\t\ttar -C / -x${TAR_V}zf "$CONF_RESTORE"','\t\tjrccp_extract_restore "$CONF_RESTORE" gzip /')
new[p]=s
p=DOCKER;s=old[p]
s=once(s,'boot() {\n\tuciadd\n','''boot() {
\t. /usr/libexec/jrccp-retention.sh
\tjrccp_x86_docker_guard "" || { logger -t dockerd "P0: Docker data identity missing or changed; start refused"; return 1; }
\t# Existing restored Docker network/firewall settings remain user-owned.
\t[ -f /etc/jrccp-retention/last-service-plan.v1 ] || uciadd
''')
s=once(s,'start_service() {\n','''start_service() {
\t. /usr/libexec/jrccp-retention.sh
\tjrccp_x86_docker_guard "" || { logger -t dockerd "P0: Docker data identity missing or changed; start refused"; return 1; }
''')
s=once(s,'reload_service() {\n','''reload_service() {
\t. /usr/libexec/jrccp-retention.sh
\tjrccp_x86_docker_guard "" || return 1
''')
new[p]=s
p=DAEDE;s=old[p]
s=once(s,'''if [ -x /etc/init.d/dae ] && [ ! -x /etc/init.d/daed ]; then
\tif [ "$(uci -q get daede.config.active_backend)" != dae ]; then
\t\tuci -q set daede.config.active_backend=dae
\t\tuci -q commit daede
\tfi
fi
''','''# Fresh package config already selects dae. Never rewrite restored backend identity.
''')
# The pinned DAE init already contains the correct timezone/asset path: byte-for-byte
# replay of all four upstream sed statements is identical. Avoid rewriting program
# files at first boot and avoid fresh-only old Daed geodata links.
a=s.index('# Remove --disable-timestamp from dae init')
b=s.index('# Seed default dae form sections',a)
s=s[:a]+'''# All required program/asset files are staged at build time. No old Daed links.\n\n'''+s[b:]
new[p]=s
p=SETTINGS;s=old[p]
s=once(s,'ln -sf "/sbin/ip" "/usr/bin/ip"\n','# /usr/bin/ip compatibility symlink installed with the new image.\n')
new[p]=s
p=CHINESE;s=old[p]
s=once(s,'sed -i.bak ', 'sed -i ')
new[p]=s
for path,s in new.items():
    f=ROOT/path;f.write_text(s)
    subprocess.run(["sh","-n",str(f)],check=True)
    print("PATCH",path,hashlib.sha256(f.read_bytes()).hexdigest())
overlay=ROOT/"files"
iplink=overlay/"usr/bin/ip";iplink.parent.mkdir(parents=True,exist_ok=True)
if iplink.exists() or iplink.is_symlink():raise SystemExit("P0 build-time ip link already exists")
iplink.symlink_to("/sbin/ip")
print("NEW files/usr/bin/ip -> /sbin/ip")
helper=overlay/"usr/libexec/jrccp-retention.sh";helper.parent.mkdir(parents=True,exist_ok=True)
shutil.copyfile(HERE/"jrccp-retention-x86.sh",helper);helper.chmod(0o755)
subprocess.run(["sh","-n",str(helper)],check=True)
keep=overlay/"lib/upgrade/keep.d/98-jrccp-retention"
keep.parent.mkdir(parents=True,exist_ok=True)
keep.write_text("""# Private data paths in local sysupgrade archive; no old executable start links.
/etc/config/
/etc/dae/
/etc/daed/
/etc/honk/
/etc/adguardhome/
/etc/adguardhome.yaml
/etc/AdGuardHome.yaml
/etc/docker/
/etc/ssl/adguardhome.crt
/etc/ssl/adguardhome.key
/etc/sysupgrade.conf
""")
print("NEW",helper.relative_to(ROOT),hashlib.sha256(helper.read_bytes()).hexdigest())
print("NEW",keep.relative_to(ROOT),hashlib.sha256(keep.read_bytes()).hexdigest())
print("P0 STAGING CANDIDATE ONLY: actual two-boot upgrade gate and protected active backend compatibility still required.")
