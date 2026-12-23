#!/usr/bin/env python3
"""Bounded readiness for stock OpenWrt boot; no custom retention marker."""
import hashlib, shlex, re
def boot_command(root='', attempts=120, sleep_s=1):
    paths=['/etc/uci-defaults/30_luci-theme-argon','/etc/uci-defaults/30_luci-theme-vantage','/sysupgrade.tgz','/tmp/sysupgrade.tar']
    absent=' && '.join(f'test ! -e {shlex.quote(root+p)} && test ! -L {shlex.quote(root+p)}' for p in paths)
    return (f'i=0; while ! {{ {absent} && '
            'rpc="$(ubus -t 2 list 2>/dev/null)" && printf "%s\\n" "$rpc" | grep -Fxq luci.vantage && printf "%s\\n" "$rpc" | grep -Fxq jrccp.multidial && '
            'pidof uhttpd >/dev/null && ip -o link show lo 2>/dev/null | grep -qw UP; }; '
            f'do i=$((i+1)); test "$i" -lt {int(attempts)} || break; sleep {sleep_s}; done; test "$i" -lt {int(attempts)}')

def _serial_check(vm, label, command, timeout=30):
    # BusyBox ash accepts only 510 bytes with FEATURE_EDITING_MAX_LEN=512.
    if not re.fullmatch(r'[A-Za-z0-9_]{1,48}', label):
        raise ValueError('invalid serial label')
    wire = f'{command}; rc=$?; printf "\\n__JRCCP_{label}_RC_%s__\\n" "$rc"'
    if len(wire.encode('ascii')) > 400 or '\n' in wire or '\r' in wire:
        raise ValueError('unsafe serial line')
    vm.sendline(wire)
    vm.expect(rf'\r*\n__JRCCP_{label}_RC_(\d+)__\r*\n', timeout=timeout)
    if vm.match.group(1) != '0':
        raise AssertionError((label, 'guest rc', vm.match.group(1)))


def run_script(vm, label, payload, timeout):
    """Transfer trusted host fixture bytes. The target has printf but no base64."""
    digest = hashlib.sha256(payload).hexdigest()
    _serial_check(vm, label + '_OPEN', 'ci_file=$(mktemp /tmp/jrccp-ci.XXXXXX)')
    for offset in range(0, len(payload), 56):
        data = ''.join(f'\\0{byte:03o}' for byte in payload[offset:offset+56])
        _serial_check(vm, f'{label}_COPY{offset}', f"printf '%b' '{data}' >> \"$ci_file\"")
    # Check the entire file before allowing any guest script instruction to run.
    _serial_check(vm, label,
                  f'(test "$(sha256sum "$ci_file")" = "{digest}  $ci_file" && sh "$ci_file"; '
                  'ci_rc=$?; rm -f "$ci_file" && exit "$ci_rc")', timeout)


def wait_ready(vm, tag):
    run_script(vm, 'READY_' + tag, (boot_command() + '\n').encode('ascii'), 420)
    print('Native defaults, RPC, loopback and uhttpd ready:', tag, flush=True)
