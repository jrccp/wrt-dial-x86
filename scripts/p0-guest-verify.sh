#!/bin/sh
# Runs ONLY in the same disconnected disposable exact-image VM after an actual upgrade.
set -eu
phase="$1"
DATA=/mnt/p0-data
. /usr/libexec/jrccp-retention.sh
[ "$(cat /etc/jrccp-retention/boot-state.v1)" = completed ]
case "$phase" in
  retained) [ "$(cat /tmp/jrccp-boot-mode.v1)" = retained ];;
  normal) [ "$(cat /tmp/jrccp-boot-mode.v1)" = normal ];;
  *) exit 1;;
esac
# Wait for the stored UUID mount on ordinary reboot; never substitute a new directory.
tries=0
while [ ! -f "$DATA/p0-setup-complete" ]; do
    tries=$((tries+1)); [ "$tries" -lt 60 ] || exit 1; sleep 1
done
[ "$(cat "$DATA/p0-setup-complete")" = configured-before-upgrade ]
[ "$(cat "$DATA/p0-partition-marker.txt")" = p0-extra-partition ]
sha256sum -c "$DATA/retained-data.sha256"
sh /mnt/p0-transport/p0-program-manifest.sh > /tmp/current-programs.sha256
cmp "$DATA/fresh-programs.sha256" /tmp/current-programs.sha256 || { diff -u "$DATA/fresh-programs.sha256" /tmp/current-programs.sha256; exit 1; }
for c in network firewall dhcp system fstab wireless; do
    [ -f "/etc/config/$c" ] || continue
    uci -q export "$c" | sha256sum | sed "s/  -/  $c/"
done >/tmp/current-core-uci.sha256
cmp "$DATA/core-uci-semantic.sha256" /tmp/current-core-uci.sha256 || { diff -u "$DATA/core-uci-semantic.sha256" /tmp/current-core-uci.sha256; exit 1; }
sha256sum -c "$DATA/core-uci-byte.sha256"
echo 'Same-image fresh/retained program SHA/type/mode and core UCI semantics/bytes equal.' 
[ "$(uci -q get dhcp.@dnsmasq[0].noresolv)" = 1 ]
[ "$(uci -q get dhcp.@dnsmasq[0].server)" = 127.0.0.1#1856 ]
# Fixture proves config survives, not unobserved real DNS data-plane behavior.
recovery=/etc/jrccp-retention/recovery
archive="$recovery/$(cat "$recovery/latest-archive.v1")"
test -f "$archive"
jrccp_validate_archive "$archive" gzip
actual="$(sha256sum "$archive")"; actual="${actual%% *}"
test "$(basename "$archive")" = "restore-$actual.tgz"
test -z "$(sysupgrade -l | grep -F /etc/jrccp-retention/recovery/ || :)"
test -n "$(find "$recovery" -name 'legacy-default-*.txt' -type f)"
# No real DNS verification in offline QEMU => no automatic cleanup of archived stale files.

[ "$(uci -q get network.p0wan.proto)" = pppoe ]
[ "$(uci -q get network.p0wan.username)" = p0-synthetic-user ]
[ "$(uci -q get network.p0wan.password)" = p0-not-a-real-password ]
[ "$(uci -q get network.p0wan.device)" = eth0.123 ]
[ "$(uci -q get network.p0wan.peerdns)" = 0 ]
[ "$(uci -q get network.p0wan.ipv6)" = 1 ]
[ "$(uci -q get network.p0wan6.proto)" = dhcpv6 ]
[ "$(uci -q get network.p0wan6.reqprefix)" = 56 ]
[ "$(uci -q get network.p0vlan.vid)" = 123 ]
[ "$(uci -q get firewall.p0zone.input)" = REJECT ]
[ "$(uci -q get firewall.p0zone.network)" = p0wan ]
[ "$(uci -q get dhcp.p0host.ip)" = 192.0.2.10 ]
[ "$(uci -q get system.@system[0].hostname)" = p0-retained ]
[ "$(uci -q get daede.config.active_backend)" = dae ]
[ "$(uci -q get dae.config.enabled)" = 0 ]
[ "$(uci -q get honk.config.enabled)" = 1 ]
[ "$(uci -q get adguardhome.config.enabled)" = 0 ]
if [ "$phase" = retained ]; then
    [ "$(uci -q get luci.main.mediaurlbase)" = /luci-static/vantage ]
    /etc/init.d/dae enabled
else
    [ "$(uci -q get luci.main.mediaurlbase)" = /luci-static/bootstrap ]
    ! /etc/init.d/dae enabled
fi
! /etc/init.d/honk enabled
! /etc/init.d/adguardhome enabled
! /etc/init.d/mwan3 enabled
! pidof dae honk-core AdGuardHome >/dev/null
grep -Fx 'honk enabled pending-verified-restore-off' /etc/jrccp-retention/last-service-plan.v1
/etc/init.d/dockerd enabled
jrccp_x86_docker_guard ""
tries=0
while ! docker info >/dev/null 2>&1; do
    tries=$((tries+1)); [ "$tries" -lt 90 ] || exit 1; sleep 1
done
vol="$(docker volume inspect --format '{{.Mountpoint}}' p0_fixture)"
case "$vol" in "$DATA/docker/volumes/"*) ;; *) exit 1;; esac
[ "$(cat "$vol/p0-marker.txt")" = p0-volume-persistence ]
[ "$(uci -q get dockerd.globals.data_root)" = "$DATA/docker/" ]
# Validate actual missing-mount refusal. Stop daemon; the external test partition
# is safe to unmount, and is remounted against the same UUID afterwards.
if [ "$phase" = retained ]; then
    /etc/init.d/dockerd stop
    tries=0
    while pidof dockerd >/dev/null; do
        tries=$((tries+1)); [ "$tries" -lt 45 ] || exit 1; sleep 1
    done
    cd /
    umount "$DATA"
    if jrccp_x86_docker_guard ""; then echo 'Docker missing mount unexpectedly passed'; exit 1; fi
    mount -t ext4 /dev/vda3 "$DATA"
    jrccp_x86_docker_guard ""
    /etc/init.d/dockerd start
    # Synthetic owner changes after first restore must persist on reboot.
    /etc/init.d/dae disable
    uci set luci.main.mediaurlbase=/luci-static/bootstrap
    uci commit luci
    sync
fi
echo "P0_VERIFY_${phase}_PASS"
