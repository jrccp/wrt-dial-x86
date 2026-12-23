#!/bin/sh
# Runs ONLY inside a disconnected disposable exact-image VM.
set -eu
IMG=/tmp/jrccp-p0-image.img.gz
DATA=/mnt/p0-data
TRANS=/mnt/p0-transport
UUID=6f5b928a-39c7-4dd1-9b8c-896bd0eb1c11
. /usr/libexec/jrccp-retention.sh
[ "$(cat /tmp/jrccp-boot-mode.v1)" = fresh ]
[ "$(cat /etc/jrccp-retention/boot-state.v1)" = completed ]
[ -f "$TRANS/candidate.img.gz" ]
command -v stat >/dev/null
[ "$(readlink -f "$(command -v stat)")" = /bin/busybox ]
free -k
printf 'stat-proof\n' >/tmp/p0-stat
chmod 600 /tmp/p0-stat
ln -s /tmp/p0-stat /tmp/p0-stat-link
[ "$(stat -Lc '%a:%s' /tmp/p0-stat-link)" = '600:11' ]
[ "$(busybox stat -Lc '%a:%s' /tmp/p0-stat-link)" = '600:11' ]
[ "$(stat -c '%a:%s' /tmp/p0-stat)" = '600:11' ]
case "$(stat -c %Y /tmp/p0-stat)" in ''|*[!0-9]*) exit 1;; esac
! stat /tmp/p0-stat-never-present >/dev/null 2>&1
rm -f /tmp/p0-stat-link /tmp/p0-stat
(cd "$TRANS" && sha256sum -c candidate.sha256)
cp "$TRANS/candidate.img.gz" "$IMG"
mkdir -p "$DATA"
mount -t ext4 /dev/vda3 "$DATA"
[ -f "$DATA/p0-partition-marker.txt" ]
[ -d "$DATA/docker" ]
sh "$TRANS/p0-program-manifest.sh" > "$DATA/fresh-programs.sha256"
test -s "$DATA/fresh-programs.sha256"
# Bind by UUID, not by vda numbering. The extra GPT data partition is part of this test fixture.
[ -f /etc/config/fstab ] || touch /etc/config/fstab
uci -q delete fstab.p0_data || :
uci set fstab.p0_data=mount
uci set fstab.p0_data.uuid="$UUID"
uci set fstab.p0_data.target="$DATA"
uci set fstab.p0_data.enabled=1
uci commit fstab

# Negative preflight cases, not on a production disk.
if sysupgrade -T -p "$IMG"; then echo 'P0 negative -p unexpectedly passed'; exit 1; fi
uci set daede.config.active_backend=daed
uci commit daede
if sysupgrade -T "$IMG"; then echo 'P0 negative missing legacy daemon unexpectedly passed'; exit 1; fi
uci set daede.config.active_backend=dae
uci commit daede
mkdir -p /opt/jrccp-p0-unsafe
echo synthetic >/opt/jrccp-p0-unsafe/fixture
uci set dockerd.globals.data_root=/opt/jrccp-p0-unsafe/
uci commit dockerd
if sysupgrade -T "$IMG"; then echo 'P0 negative root-overlay Docker data unexpectedly passed'; exit 1; fi
# Only the disposable synthetic fixture is removed.
rm -f /opt/jrccp-p0-unsafe/fixture
rmdir /opt/jrccp-p0-unsafe
uci set dockerd.globals.data_root="$DATA/docker/"
uci commit dockerd

# Synthetic routed settings, no physical network backend or real credentials.
uci -q delete network.p0vlan || :
uci set network.p0vlan=device
uci set network.p0vlan.type=8021q
uci set network.p0vlan.name=eth0.123
uci set network.p0vlan.ifname=eth0
uci set network.p0vlan.vid=123
uci -q delete network.p0wan || :
uci set network.p0wan=interface
uci set network.p0wan.device=eth0.123
uci set network.p0wan.proto=pppoe
uci set network.p0wan.username=p0-synthetic-user
uci set network.p0wan.password=p0-not-a-real-password
uci set network.p0wan.ipv6=1
uci set network.p0wan.peerdns=0
uci set network.p0wan.defaultroute=0
uci -q delete network.p0wan6 || :
uci set network.p0wan6=interface
uci set network.p0wan6.device=@p0wan
uci set network.p0wan6.proto=dhcpv6
uci set network.p0wan6.reqprefix=56
uci set network.p0wan6.reqaddress=try
uci commit network
uci -q delete firewall.p0zone || :
uci set firewall.p0zone=zone
uci set firewall.p0zone.name=p0
uci add_list firewall.p0zone.network=p0wan
uci set firewall.p0zone.input=REJECT
uci set firewall.p0zone.forward=REJECT
uci set firewall.p0zone.output=ACCEPT
uci set firewall.p0zone.masq=1
uci commit firewall
uci -q delete dhcp.p0host || :
uci set dhcp.p0host=host
uci set dhcp.p0host.name=p0-fixture
uci set dhcp.p0host.mac=02:00:00:00:00:11
uci set dhcp.p0host.ip=192.0.2.10
uci commit dhcp
uci set system.@system[0].hostname=p0-retained
uci commit system
uci set luci.main.mediaurlbase=/luci-static/vantage
uci commit luci

# Actual local data chosen for fixture only. DAE standby and inactive AGH; active-intent
# Honk (unvalidated) must be held while retaining intent and its file.
mkdir -p /etc/dae/subscriptions /etc/daed /etc/honk/data /etc/adguardhome
printf '# p0 synthetic manually-managed DAE config; daemon off\n' >/etc/dae/config.dae
chmod 600 /etc/dae/config.dae
printf 'p0-synthetic-subscription\n' >/etc/dae/subscriptions/p0-fixture.sub
chmod 600 /etc/dae/subscriptions/p0-fixture.sub
printf 'p0-legacy-data-sentinel (not a real DB)\n' >/etc/daed/p0-legacy-sentinel
printf '# p0 synthetic Honk file; active intent deliberately unvalidated\n' >/etc/honk/config.dae
printf 'p0-config-state\n' >/etc/honk/data/p0-state
printf '# p0 synthetic YAML retained with service disabled\n' >/etc/adguardhome/adguardhome.yaml
uci set dae.config.enabled=0
uci set dae.config.config_file=/etc/dae/config.dae
uci commit dae
uci set honk.config.enabled=1
uci set honk.config.store=file
uci set honk.config.config_file=/etc/honk/config.dae
uci commit honk
uci set adguardhome.config.enabled=0
uci set adguardhome.config.config_file=/etc/adguardhome/adguardhome.yaml
uci commit adguardhome
/etc/init.d/dae enable
/etc/init.d/honk enable
/etc/init.d/adguardhome disable
/etc/init.d/mwan3 disable
! pidof dae honk-core AdGuardHome >/dev/null

# A referenced local file outside the actual keep selection is not silently lost.
printf 'synthetic omitted path\n' >/root/p0-unlisted-dae.conf
uci set dae.config.config_file=/root/p0-unlisted-dae.conf
uci commit dae
if sysupgrade -b /tmp/p0-incomplete-backup.tgz >/tmp/p0-incomplete-backup.log 2>&1; then
    echo 'P0 omitted custom configuration unexpectedly backed up'; exit 1
fi
grep -F 'P0: local config/data coverage incomplete' /tmp/p0-incomplete-backup.log
uci set dae.config.config_file=/etc/dae/config.dae
uci commit dae
rm -f /root/p0-unlisted-dae.conf
uci set honk.config.store=db
uci commit honk
if sysupgrade -b /tmp/p0-missing-db-backup.tgz >/tmp/p0-missing-db-backup.log 2>&1; then
    echo 'P0 missing active DB unexpectedly backed up'; exit 1
fi
grep -F 'P0: local config/data coverage incomplete' /tmp/p0-missing-db-backup.log
uci set honk.config.store=file
uci commit honk

# Real Docker runtime and volume creation on the verified extra ext4 partition.
# No image pull, no external network, no container execution.
/etc/init.d/dockerd uciadd
/etc/init.d/dockerd enable
/etc/init.d/dockerd start
tries=0
while ! docker info >/dev/null 2>&1; do
    tries=$((tries+1)); [ "$tries" -lt 60 ] || exit 1; sleep 1
done
[ "$(docker info --format '{{.DockerRootDir}}')" = "$DATA/docker" ] ||
[ "$(docker info --format '{{.DockerRootDir}}')" = "$DATA/docker/" ]
docker volume create p0_fixture >/dev/null
vol="$(docker volume inspect --format '{{.Mountpoint}}' p0_fixture)"
case "$vol" in "$DATA/docker/volumes/"*) ;; *) echo 'volume not on p3'; exit 1;; esac
printf 'p0-volume-persistence\n' > "$vol/p0-marker.txt"
/etc/init.d/dockerd stop
tries=0
while pidof dockerd >/dev/null; do
    tries=$((tries+1)); [ "$tries" -lt 45 ] || exit 1; sleep 1
done
/etc/init.d/dockerd enabled
jrccp_x86_capture_docker_data "" >/dev/null

# Actual pinned Argon user data and immutable stock README distinction.
mkdir -p /www/luci-static/argon/background /www/luci-static/argon/branding
printf '%s' "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAF0lEQVR4nGP4z8BAEiJN9aiGUQ1DSgMAkPn/Afnh+ngAAAAASUVORK5CYII=" | base64 -d >/www/luci-static/argon/background/p0-fixture.png
brand_hash="$(sha256sum /www/luci-static/argon/background/p0-fixture.png)"
brand_hash="${brand_hash%% *}"
cp /www/luci-static/argon/background/p0-fixture.png "/www/luci-static/argon/branding/image-$brand_hash.png"
printf '{"name":"OpenWrt","display":"standalone","icons":[{"src":"image-%s.png","sizes":"16x16","type":"image/png"}]}\n' "$brand_hash" >"/www/luci-static/argon/branding/image-$brand_hash.webmanifest"
printf '{"favicon":"image-%s.png","logo":""}\n' "$brand_hash" >/www/luci-static/argon/branding/current.json
chmod 644 /www/luci-static/argon/background/p0-fixture.png /www/luci-static/argon/branding/*
uci set dhcp.@dnsmasq[0].noresolv=1
uci -q delete dhcp.@dnsmasq[0].server || :
uci add_list dhcp.@dnsmasq[0].server=127.0.0.1#1856
uci commit dhcp
# Actual standard config archive and future manifest coverage.
sysupgrade -l > /tmp/p0-list.txt
sysupgrade -b /tmp/p0-backup.tgz
tar tzf /tmp/p0-backup.tgz > /tmp/p0-archive-list.txt
for p in etc/config/network etc/config/firewall etc/config/dhcp etc/config/system \
         etc/config/luci etc/config/dockerd etc/config/fstab \
         etc/dae/config.dae etc/dae/subscriptions/p0-fixture.sub \
         etc/daed/p0-legacy-sentinel etc/honk/config.dae etc/honk/data/p0-state \
         etc/adguardhome/adguardhome.yaml \
         etc/jrccp-retention/service-intent.v1 etc/jrccp-retention/docker-data-intent.v1 \
         www/luci-static/argon/background/p0-fixture.png www/luci-static/argon/branding/current.json \
         "www/luci-static/argon/branding/image-$brand_hash.png" "www/luci-static/argon/branding/image-$brand_hash.webmanifest"; do
    sed -e 's,^\./,,' -e 's,^/,,' /tmp/p0-archive-list.txt | grep -Fx "$p" >/dev/null
done
! grep -Eq '(^|/)etc/(rc.d|init.d)/' /tmp/p0-archive-list.txt
! grep -Fxq 'www/luci-static/argon/background/README.md' /tmp/p0-archive-list.txt
# The preceding grep must not accept recursive backup of Docker volumes.
! grep -q 'mnt/p0-data/docker/volumes' /tmp/p0-archive-list.txt
# Hash actual retained files as evidence. Old backend UI config text retained;
# daemon settings/other UCI semantic assertions checked after restart.
sha256sum /etc/dae/config.dae /etc/dae/subscriptions/p0-fixture.sub \
    /etc/daed/p0-legacy-sentinel /etc/honk/config.dae /etc/honk/data/p0-state \
    /etc/adguardhome/adguardhome.yaml \
    /www/luci-static/argon/background/p0-fixture.png /www/luci-static/argon/branding/current.json \
    "/www/luci-static/argon/branding/image-$brand_hash.png" "/www/luci-static/argon/branding/image-$brand_hash.webmanifest" \
    > "$DATA/retained-data.sha256"
# Same-device core UCI should need no generic migration.
for c in network firewall dhcp system fstab wireless; do
    [ -f "/etc/config/$c" ] || continue
    uci -q export "$c" | sha256sum | sed "s/  -/  $c/"
done > "$DATA/core-uci-semantic.sha256"
for c in network firewall dhcp system fstab wireless; do [ ! -f "/etc/config/$c" ] || sha256sum "/etc/config/$c"; done > "$DATA/core-uci-byte.sha256"
printf 'configured-before-upgrade\n' > "$DATA/p0-setup-complete"
sysupgrade -T "$IMG"
sync
echo 'P0_SETUP_AND_BACKUP_PASS'
