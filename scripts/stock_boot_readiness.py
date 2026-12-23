#!/usr/bin/env python3
"""Bounded readiness for stock OpenWrt boot; no custom retention marker."""
import shlex, re
def boot_command(root='', attempts=120, sleep_s=1):
    paths=['/etc/uci-defaults/30_luci-theme-argon','/etc/uci-defaults/30_luci-theme-vantage','/sysupgrade.tgz','/tmp/sysupgrade.tar']
    absent=' && '.join(f'test ! -e {shlex.quote(root+p)} && test ! -L {shlex.quote(root+p)}' for p in paths)
    return (f'i=0; while ! {{ {absent} && '
            'rpc="$(ubus -t 2 list 2>/dev/null)" && printf "%s\\n" "$rpc" | grep -Fxq luci.vantage && printf "%s\\n" "$rpc" | grep -Fxq jrccp.multidial; }; '
            f'do i=$((i+1)); test "$i" -lt {int(attempts)} || break; sleep {sleep_s}; done; test "$i" -lt {int(attempts)}')
def wait_ready(vm,tag):
    assert re.fullmatch('[A-Za-z0-9_]+',tag)
    vm.sendline(f'{boot_command()}; rc=$?; printf "\\n__JRCCP_READY_{tag}_RC_%s__\\n" "$rc"')
    vm.expect(rf'\r*\n__JRCCP_READY_{tag}_RC_(\d+)__\r*\n',timeout=420)
    assert vm.match.group(1)=='0',(tag,'native boot defaults/RPC readiness timeout')
    print('Native defaults and actual RPC ready:',tag,flush=True)
