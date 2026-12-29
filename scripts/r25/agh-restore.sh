#!/bin/sh
# Consume a deliberately staged, private copy from a user's old Docker AGH.
# No staged file: preserve ordinary upstream defaults and the owner's choices.
set -eu
umask 077
src=/etc/jrccp/agh-migrate.yaml
dst=/etc/adguardhome/adguardhome.yaml
work=/opt/adguardhome/work
[ -f "$src" ] && [ ! -L "$src" ] || exit 0
resume=0
if [ -e "$dst" ] || [ -L "$dst" ]; then
	if [ -f "$dst" ] && [ ! -L "$dst" ] && cmp -s "$src" "$dst"; then
		resume=1
	else
		logger -t jrccp-agh 'Native configuration already exists; left staged copy untouched.'
		exit 0
	fi
fi
if { [ "$resume" = 0 ] && [ "$(uci -q get adguardhome.config.enabled || true)" = 1 ]; } ||
   [ "$(uci -q get adguardhome.config.config_file || true)" != "$dst" ] ||
   [ -n "$(uci -q get adguardhome.config.config || true)" ] ||
   [ -n "$(uci -q get adguardhome.config.workdir || true)" ]; then
	logger -t jrccp-agh 'Existing non-default native configuration; no automatic overwrite.'
	exit 0
fi
tmp=$(mktemp -d /tmp/jrccp-agh.XXXXXX)
staged=
created=0
ok=0
cleanup() {
	[ -z "$staged" ] || rm -f "$staged"
	rm -rf "$tmp"
	if [ "$created" = 1 ] && [ "$ok" = 0 ]; then
		rm -f "$dst"
		uci -q revert adguardhome || true
	fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
cp "$src" "$tmp/config.yaml"
mkdir "$tmp/work"
/usr/bin/AdGuardHome --no-check-update --check-config --config "$tmp/config.yaml" --work-dir "$tmp/work" >/dev/null 2>&1 || {
	logger -t jrccp-agh 'Staged AGH configuration did not validate; retained original private copy.'
	exit 1
}
if [ "$resume" = 0 ]; then
	mkdir -m 0700 -p /etc/adguardhome
	staged=$(mktemp /etc/adguardhome/.jrccp-agh.XXXXXX)
	cp "$src" "$staged"
	chmod 0600 "$staged"
	ln "$staged" "$dst" # fail, never replace if another config appeared
	created=1
fi
uci set adguardhome.config.enabled=1
uci set adguardhome.config.work_dir="$work"
uci commit adguardhome
ok=1
# Same normal OpenWrt procd services; no container AGH, no custom DNS rewrite.
/etc/init.d/adguardhome enable
/etc/init.d/dockerd enable
rm -f "$src"
logger -t jrccp-agh 'Private AGH configuration restored for native service.'
exit 0
