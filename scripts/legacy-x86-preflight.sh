#!/bin/sh
# Run ONLY on an isolated old x86 clone. check is read-only (temporary listing only).
# export is explicit and writes root-only local snapshot files into an existing mounted volume.
# Never stops services, enables a backend, changes config/partitions, or flashes an image.
set -eu
umask 077
here="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
. "$here/jrccp-retention-x86.sh"
mode="${1:-check}"
fail() { echo "P0 BLOCKED: $*" >&2; exit 1; }
grep -Fxq "DISTRIB_TARGET='x86/64'" /etc/openwrt_release || fail 'unsupported firmware target'
[ "$mode" = check ] || [ "$mode" = export ] || fail 'mode must be check or export'
# Old firmware itself cannot enforce a new image's pre-upgrade code.
legacy=0; blocker=0; jrccp_x86_legacy_backend_ok "" || { legacy=1; blocker=1; }
if [ "$legacy" = 1 ]; then echo 'P0: old DAED selector/run state requires private migration; DO NOT flash.'; fi
if [ -x /etc/init.d/dockerd ]; then
 if jrccp_x86_capture_docker_data "" >/dev/null; then
  echo 'Docker independent data-root mount identity verified; separate volume backup and geometry check still required.'
 else
  echo 'P0: Docker external data identity not proven; DO NOT flash with active/retained containers.'; blocker=1
 fi
fi
if [ "$mode" = check ]; then
  listing="$(mktemp /tmp/jrccp-legacy-list.XXXXXX)" || exit 1
  trap 'rm -f "$listing"' EXIT
  sysupgrade -l >"$listing" || fail 'old firmware backup listing failed'
  if jrccp_x86_check_backup_coverage "" "$listing"; then echo 'Configured-file selection checks passed (not an authorization to upgrade).'
  else echo 'P0: old backup list or running mutable data needs explicit review.'; blocker=1; fi
  echo 'Before any upgrade verify PVE snapshot, disk geometry and actual new runtime/DNS path on an isolated clone.'
  # A snapshot/check alone can never authorize the real upgrade.
  exit "$blocker"
fi
[ "$#" = 2 ] || fail 'export requires a dedicated locally mounted existing directory'
dest="$(readlink -f "$2")" || fail 'invalid output directory'
[ -d "$dest" ] && [ ! -L "$2" ] || fail 'output directory must already exist'
jrccp_x86_path_ok "$dest" || fail 'unsafe local output path'
# Require an actual non-root, non-volatile mount; reject accidental writes to system overlay.
mount_point="$(awk -v path="$dest" '$5!="/" && (path==$5||index(path,$5"/")==1) && length($5)>n {n=length($5);m=$5} END {if(n)print m;else exit 1}' /proc/self/mountinfo)" || fail 'output must be on a separate local mount'
case "$mount_point" in /overlay|/overlay/*|/tmp|/tmp/*|/run|/run/*|/proc|/sys|/rom) fail 'output is volatile/system volume';; esac
case "$mount_point" in /mnt/*|/media/*) ;; *) fail 'choose a private mounted volume under /mnt or /media';; esac
pidof dae daed daed-guard honk-core AdGuardHome dockerd containerd >/dev/null 2>&1 && fail 'stop mutable application processes manually on the isolated clone; no services stopped by this script'
out="$(mktemp -d "$dest/jrccp-legacy-export.XXXXXX")" || fail 'cannot create private export directory'
echo "Local root-only backup directory: $out"
sysupgrade -l >"$out/stock-paths.txt" || fail 'backup list failed'
if jrccp_filter_backup_list < "$out/stock-paths.txt" > "$out/data-selection-filtered.txt" && jrccp_x86_select_current_data < "$out/data-selection-filtered.txt" > "$out/data-selection-reviewed.txt"; then
 echo 'Private candidate data selection prepared, but backend/new runtime still requires validation.'
else
 echo 'P0: custom/unsafe file selection requires manual local data mapping. Historical archive remains separate.'
fi
docker_root="$(jrccp_x86_docker_root "" 2>/dev/null || :)"
if [ -n "$docker_root" ] && grep -Fq "$docker_root/" "$out/stock-paths.txt"; then
 fail 'stock list includes Docker data; backup external Docker volume separately'
fi
sysupgrade -b "$out/original-stock.tgz" || fail 'stock backup command failed; any partial files kept locally'
gzip -t "$out/original-stock.tgz" || fail 'stock backup invalid; retained for diagnosis'
# Stock archive is historical evidence only; it must not be imported unchecked into new system.
chmod 600 "$out/original-stock.tgz"
if [ -d /etc/daed ] && [ ! -L /etc/daed ]; then
 mkdir -m 700 "$out/daed-snapshot"
 for src in /etc/daed/wing.db /etc/daed/wing.db-wal /etc/daed/wing.db-shm; do
  if [ -e "$src" ] || [ -L "$src" ]; then
   [ -f "$src" ] && [ ! -L "$src" ] || fail 'unsafe legacy SQLite component'
   old="$(sha256sum "$src")"; old="${old%% *}"
   copy="$out/daed-snapshot/${src##*/}"
   cp "$src" "$copy" && chmod 600 "$copy" || fail 'SQLite component copy failed'
   now="$(sha256sum "$src")"; now="${now%% *}"
   current="$(sha256sum "$copy")"; current="${current%% *}"
   [ "$old" = "$now" ] && [ "$old" = "$current" ] || fail 'SQLite snapshot changed; no migration permitted'
  fi
 done
 [ ! -e "$out/daed-snapshot/wing.db-wal" ] || [ -f "$out/daed-snapshot/wing.db" ] || fail 'WAL missing primary DB'
 (cd "$out/daed-snapshot" && for f in *; do [ ! -f "$f" ] || sha256sum "$f"; done) >"$out/daed-snapshot.sha256"
fi
# Additional fixed backend data omitted by older keep.d versions, without executing or exporting to third parties.
paths=''
for dir in /etc/dae /etc/daed /etc/honk /etc/adguardhome /etc/docker; do
 [ -e "$dir" ] || continue
 [ -d "$dir" ] && [ ! -L "$dir" ] || fail 'unexpected backend data directory type'
 [ -z "$(find "$dir" -type l -print)" ] || fail 'backend contains symlinks; requires private manual export'
 paths="$paths ${dir#/}"
done
[ -z "$paths" ] || tar czf "$out/backend-data.tgz" -C / $paths || fail 'backend data export failed'
pidof dae daed daed-guard honk-core AdGuardHome dockerd containerd >/dev/null 2>&1 && fail 'a service restarted during export; do not trust consistency'
if jrccp_x86_capture_docker_data "" >"$out/docker-mount-intent.v1"; then
 echo 'Docker mount identity captured, not Docker data. Back up actual volume independently.'
else rm -f "$out/docker-mount-intent.v1"
fi
(cd "$out" && for f in original-stock.tgz stock-paths.txt backend-data.tgz daed-snapshot.sha256 docker-mount-intent.v1; do [ ! -f "$f" ] || sha256sum "$f"; done) >"$out/SHA256SUMS.txt"
(cd "$out" && sha256sum -c SHA256SUMS.txt) >/dev/null || fail 'private export hash readback failed'
echo 'Private export prepared. No upgrade/activation performed. Transfer only to your own isolated local conversion environment.'
