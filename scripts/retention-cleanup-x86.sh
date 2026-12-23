#!/bin/sh
# One-use private operator tool, not installed in firmware and never run automatically.
# Explicit post-migration attestation, no production action by build/CI.
jrccp_x86_cleanup_verified() {
    local r="$1" proof="$2" dir latest archive format digest expected file actual marker
    dir="$r/etc/jrccp-retention/recovery"
    [ -d "$dir" ] && [ ! -L "$dir" ] || return 1
    [ -f "$proof" ] && [ ! -L "$proof" ] || return 1
    latest="$(cat "$dir/latest-archive.v1" 2>/dev/null)" || return 1
    case "$latest" in restore-*.tgz) format=gzip;; restore-*.tar) format=plain;; *) return 1;; esac
    case "$latest" in */*|*..*|*[!A-Za-z0-9_.-]*) return 1;; esac
    archive="$dir/$latest"
    [ -f "$archive" ] && [ ! -L "$archive" ] || return 1
    digest="$(sha256sum "$archive")" || return 1; digest="${digest%% *}"
    expected="$(printf '%s\n' jrccp-p0-cleanup-v1 "archive_sha256=$digest" config=verified data=verified dns=verified services=verified docker=verified reboots=2)"
    [ "$(cat "$proof")" = "$expected" ] || return 1
    [ "$(cat "$r/etc/jrccp-retention/boot-state.v1" 2>/dev/null)" = completed ] || return 1
    [ "$(cat "$r/tmp/jrccp-boot-mode.v1" 2>/dev/null)" = normal ] || return 1
    jrccp_validate_archive "$archive" "$format" || return 1
    marker="$(jrccp_argon_member "$archive" "$format" etc/uci-defaults/10_disable_services | sha256sum)" || return 1
    actual="${marker%% *}"
    file="$dir/legacy-default-$actual.txt"
    [ -f "$file" ] && [ ! -L "$file" ] || return 1
    marker="$(sha256sum "$file")" || return 1
    [ "${marker%% *}" = "$actual" ] && jrccp_parse_legacy "$file" >/dev/null || return 1
    # Append audited completion marker atomically before cleanup. Does not contain credentials.
    jrccp_atomic "$dir/cleanup-audit-$actual.v1" "verified_duplicate_cleanup_pending=$actual
retained_archive_sha256=$digest" || return 1
    rm -f "$file" || return 1
    jrccp_atomic "$dir/cleanup-audit-$actual.v1" "verified_duplicate_removed=$actual
retained_archive_sha256=$digest" || return 1
    sync
}

jrccp_x86_cleanup_offloaded_archive() {
    local r="$1" proof="$2" dir latest file digest expected
    dir="$r/etc/jrccp-retention/recovery"
    [ -d "$dir" ] && [ ! -L "$dir" ] || return 1
    [ -f "$proof" ] && [ ! -L "$proof" ] || return 1
    latest="$(cat "$dir/latest-archive.v1" 2>/dev/null)" || return 1
    case "$latest" in restore-*.tgz|restore-*.tar) ;; *) return 1;; esac
    case "$latest" in */*|*..*|*[!A-Za-z0-9_.-]*) return 1;; esac
    file="$dir/$latest"
    [ -f "$file" ] && [ ! -L "$file" ] || return 1
    digest="$(sha256sum "$file")";digest="${digest%% *}"
    expected="$(printf '%s\n' jrccp-p0-cleanup-v1 "archive_sha256=$digest" config=verified data=verified dns=verified services=verified docker=verified reboots=2)"
    [ "$(cat "$proof")" = "$expected" ] || return 1
    [ "$(cat "$r/etc/jrccp-retention/boot-state.v1" 2>/dev/null)" = completed ] || return 1
    [ "$(cat "$r/tmp/jrccp-boot-mode.v1" 2>/dev/null)" = normal ] || return 1
    jrccp_x86_verify_recovery_offload "$r" || return 1
    jrccp_atomic "$dir/offload-cleanup-$digest.v1" "local_duplicate_cleanup_pending=$digest" || return 1
    rm -f "$file" || return 1
    jrccp_atomic "$dir/offload-cleanup-$digest.v1" "local_duplicate_removed=$digest" || return 1
    # Marker refers solely to the removed local duplicate; external archive is never touched.
    rm -f "$dir/latest-archive.v1" || return 1
    sync
}
if [ "${JRCCP_CLEANUP_SOURCE:-}" != 1 ]; then
    set -eu
    umask 077
    . /usr/libexec/jrccp-retention.sh
    [ "$#" = 2 ] || { echo 'Usage: retention-cleanup-x86.sh stale-script|offloaded-duplicate LOCAL_PROOF' >&2; exit 1; }
    case "$1" in
        stale-script) jrccp_x86_cleanup_verified "" "$2";;
        offloaded-duplicate) jrccp_x86_cleanup_offloaded_archive "" "$2";;
        *) exit 1;;
    esac
fi
