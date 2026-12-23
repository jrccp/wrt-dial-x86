#!/bin/sh
# Exact BIOS QEMU image only; the VM is explicitly disconnected from networks.
set -eu
probe_theme() {
    theme="$1"
    uci set "luci.main.mediaurlbase=/luci-static/$theme"
    uci commit luci
    rm -f /tmp/luci-indexcache*
    /etc/init.d/uhttpd reload
    for i in 1 2 3 4 5; do
        curl -sS --max-time 3 -L -o /tmp/jrccp-luci.html http://127.0.0.1/cgi-bin/luci/ &&
        grep -Fq 'build by jrccp' /tmp/jrccp-luci.html &&
        grep -Fq "/luci-static/$theme" /tmp/jrccp-luci.html &&
        grep -qi 'luci_password' /tmp/jrccp-luci.html && break
        sleep 1
    done
    grep -Fq 'build by jrccp' /tmp/jrccp-luci.html
    grep -Fq "/luci-static/$theme" /tmp/jrccp-luci.html
    grep -qi 'luci_password' /tmp/jrccp-luci.html
    if grep -Fiq 'unhandled exception' /tmp/jrccp-luci.html; then echo 'LuCI runtime exception'; return 1; fi
    echo "Rendered LuCI login: $theme"
}
for theme in argon vantage bootstrap argon; do probe_theme "$theme"; done
uci set dae.config.enabled=1
if /etc/init.d/mwan3 start; then echo "mwan3 allowed starting with DAE requested"; exit 1; fi
uci revert dae
# Exercise the exact MWAN3 nft compatibility and policy generator in its own namespace.
ip netns add md-ci
trap 'ip netns del md-ci 2>/dev/null || true' EXIT
ip netns exec md-ci sh -e <<'GUEST'
. /lib/functions.sh
. /lib/mwan3/mwan3.sh
config_load mwan3
mwan3_init
test "$((MMX_MASK))" -eq "$((0x3f00))"
ipset create jrccp_ci hash:net
ipset add jrccp_ci 192.0.2.0/24
iptables -t mangle -N JRCCP_CI
iptables -t mangle -A JRCCP_CI -m set --match-set jrccp_ci dst -j MARK --set-xmark 0x0100/0x3f00
iptables -t mangle -A JRCCP_CI -j CONNMARK --save-mark --nfmask 0x3f00 --ctmask 0x3f00
ip6tables -t mangle -N JRCCP_V6CI
iptables -t mangle -C JRCCP_CI -m set --match-set jrccp_ci dst -j MARK --set-xmark 0x0100/0x3f00
# Synthetic online states only; use the exact upstream rule generator and nft backend.
mwan3_get_iface_hotplug_state() {
    case " $ONLINE " in *" $1 "*) echo online;; *) echo offline;; esac
}
network_get_device() { export "$1=$2"; }
mwan3_update_iface_to_table
mkdir -p "$MWAN3_STATUS_IPTABLES_LOG_DIR"
policy_show() {
    export ONLINE="$1"
    mwan3_create_policies_iptables wired_wifi
    iptables -t mangle -S mwan3_policy_wired_wifi
}
a="$(policy_show 'wan jrccp_md_w2 wan_wifi')"
printf '%s\n' "$a" | grep -F -- '--probability 0.5'
printf '%s\n' "$a" | grep -F 'wan 1 1'
if printf '%s\n' "$a" | grep -F 'wan_wifi 1 '; then echo 'WiFi wrongly included'; exit 1; fi
b="$(policy_show 'wan_wifi')"
printf '%s\n' "$b" | grep -F 'wan_wifi 1 1'
if printf '%s\n' "$b" | grep -F -- '--probability'; then echo 'Unexpected probabilistic rule'; exit 1; fi
c="$(policy_show '')"
printf '%s\n' "$c" | grep -F 'default'
echo 'MWAN3 IPv4/IPv6 nft compatibility, connection marks, weighted paths and WiFi-only failover PASS.'
GUEST

# Native backup semantics against a synthetic owner value. This does not invoke sysupgrade flashing.
uci set system.@system[0].hostname=jrccp-stock-fixture
uci commit system
sysupgrade -l > /tmp/stock-backup-list
for config in network firewall dhcp system; do grep -Eq "^/?etc/config/$config$" /tmp/stock-backup-list; done
sysupgrade --create-backup /tmp/stock-synthetic-backup.tar.gz
tar -tzf /tmp/stock-synthetic-backup.tar.gz > /tmp/stock-backup-members
for config in network firewall dhcp system; do grep -Eq "^/?etc/config/$config$" /tmp/stock-backup-members; done
if grep -Eq '^/?(bin|sbin|lib/modules|usr/bin|usr/libexec)/' /tmp/stock-backup-members; then echo 'Unexpected system program in native backup'; exit 1; fi
tar -xOzf /tmp/stock-synthetic-backup.tar.gz etc/config/system > /tmp/stock-system-content
grep -Fq jrccp-stock-fixture /tmp/stock-system-content
rm -f /tmp/stock-synthetic-backup.tar.gz /tmp/stock-backup-list /tmp/stock-backup-members /tmp/stock-system-content
echo 'Native sysupgrade backup includes synthetic core UCI; exact retained reboot pending.'
