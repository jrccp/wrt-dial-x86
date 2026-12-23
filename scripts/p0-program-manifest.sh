#!/bin/sh
# CI-only: typed, permission-aware hash manifest of programs and packaged data.
# Optional test root is synthetic. Never export production secrets.
set -eu
r="${1:-}"
list="$(mktemp /tmp/p0-program-list.XXXXXX)"
trap 'rm -f "$list"' EXIT
for p in /bin /sbin /lib /lib64 /usr/bin /usr/sbin /usr/lib /usr/libexec /usr/share /etc/init.d /etc/board.d /etc/hotplug.d /etc/rc.button /etc/uci-defaults /etc/profile.d /www /etc/ppp/ip-up /etc/ppp/ip-down /etc/ppp/ipv6-up /etc/ppp/ipv6-down; do
  if [ -e "$r$p" ] || [ -L "$r$p" ]; then find "$r$p" \( -type f -o -type l \) -print; fi
done >"$list"
LC_ALL=C sort -u "$list" | while IFS= read -r file; do
  path="${file#$r}"
  case "$path" in
    /www/luci-static/argon/background/README.md) ;; # packaged immutable text
    /www/luci-static/argon/background/*|/www/luci-static/argon/branding/*) continue;;
  esac
  meta="$(stat -c '%a:%u:%g:%s' "$file")" || exit 1
  if [ -L "$file" ]; then
    target="$(readlink "$file")" || exit 1
    printf '%s\t%s\t%s\t%s\n' link "$meta" "$path" "$target"
  else
    h="$(sha256sum "$file")" || exit 1; h="${h%% *}"
    printf '%s\t%s\t%s\t%s\n' file "$meta" "$path" "$h"
  fi
done
