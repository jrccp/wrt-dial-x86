#!/bin/sh
# x86-64 generic retained-config gate. No private settings. Root="" in image.
# Non-empty root argument is only supplied by isolated regression harness.
jrccp_services='network firewall dnsmasq odhcpd dropbear rpcd uhttpd cron sysntpd log urngd wpad fstab blockd ttyd containerd dockerd dae daed honk adguardhome mwan3'
jrccp_sensitive='ttyd containerd dockerd dae daed honk adguardhome mwan3'
jrccp_x86_core='network firewall dnsmasq odhcpd dropbear rpcd uhttpd cron sysntpd log urngd wpad fstab blockd'

jrccp_preinit_class() {
    local r="$1" found
    if [ -e "$r/sysupgrade.tgz" ] || [ -L "$r/sysupgrade.tgz" ] ||
       [ -e "$r/tmp/sysupgrade.tar" ] || [ -L "$r/tmp/sysupgrade.tar" ]; then
        printf '%s\n' archive
    elif [ -d "$r/overlay/upper" ] &&
         [ ! -e "$r/etc/jrccp-retention/boot-state.v1" ] &&
         [ ! -L "$r/etc/jrccp-retention/boot-state.v1" ]; then
        if [ -d "$r/overlay/upper/etc" ]; then
            found="$(find "$r/overlay/upper/etc" \( -type f -o -type l \) -print 2>/dev/null)" || { printf '%s\n' unknown; return; }
        else
            found=
        fi
        if [ -z "$found" ]; then printf '%s\n' clean; else printf '%s\n' unknown; fi
    else
        printf '%s\n' unknown
    fi
}

jrccp_atomic() {
    local target="$1" value="$2" tmp
    umask 077
    [ ! -L "${target%/*}" ] && [ ! -d "$target" ] || return 1
    [ ! -L "$target" ] || rm -f -- "$target" || return 1
    mkdir -p "${target%/*}" || return 1
    tmp="$(mktemp "${target}.XXXXXX")" || return 1
    if printf '%s\n' "$value" >"$tmp" && mv -f "$tmp" "$target"; then
        return 0
    fi
    rm -f "$tmp"
    return 1
}

jrccp_preinit_note() {
    local r="$1" kind="$2"
    case "$kind" in clean|archive|unknown|rejected) ;; *) kind=unknown;; esac
    # This runs after extracting the archive; an imported marker cannot override the observation.
    jrccp_atomic "$r/tmp/jrccp-preinit-class.v1" "$kind"
}

jrccp_boot_prepare() {
    local r="$1" kind state
    kind=unknown
    if [ -f "$r/tmp/jrccp-preinit-class.v1" ] && [ ! -L "$r/tmp/jrccp-preinit-class.v1" ]; then kind="$(cat "$r/tmp/jrccp-preinit-class.v1" 2>/dev/null)" || kind=unknown; fi
    state=missing
    if [ -L "$r/etc/jrccp-retention/boot-state.v1" ]; then state=invalid; elif [ -f "$r/etc/jrccp-retention/boot-state.v1" ]; then state="$(cat "$r/etc/jrccp-retention/boot-state.v1" 2>/dev/null)" || state=invalid; fi
    JRCCP_BOOT_MODE=retained
    if [ "$kind" = rejected ] || [ "$state" = restore-rejected ]; then
        JRCCP_BOOT_MODE=rejected
        jrccp_atomic "$r/etc/jrccp-retention/boot-state.v1" restore-rejected || return 1
        jrccp_atomic "$r/tmp/jrccp-boot-mode.v1" rejected
        return $?
    fi
    # A legacy generated archive script is positive *restore* evidence even if LAN equals factory default.
    if [ -e "$r/etc/uci-defaults/10_disable_services" ] || [ -L "$r/etc/uci-defaults/10_disable_services" ] ||
       [ "$kind" = archive ]; then
        JRCCP_BOOT_MODE=retained
    elif [ "$state" = completed ]; then
        JRCCP_BOOT_MODE=normal
    elif [ "$kind" = clean ] && [ "$state" = missing ] &&
         [ ! -L "$r/etc/jrccp-retention/boot-state.v1" ]; then
        JRCCP_BOOT_MODE=fresh
    fi
    if [ "$JRCCP_BOOT_MODE" != normal ]; then
        jrccp_atomic "$r/etc/jrccp-retention/boot-state.v1" "begun-$JRCCP_BOOT_MODE" || JRCCP_BOOT_MODE=retained
    fi
    # Work must fail closed if we cannot record the boot disposition.
    jrccp_atomic "$r/tmp/jrccp-boot-mode.v1" "$JRCCP_BOOT_MODE" || { JRCCP_BOOT_MODE=retained; return 1; }
}

jrccp_boot_finish() {
    local r="$1"; shift
    [ "${JRCCP_BOOT_MODE:-retained}" != normal ] || return 0
    # Remaining defaults mean their operation did not complete; next boot remains retained.
    [ "$#" -eq 0 ] || return 1
    jrccp_atomic "$r/etc/jrccp-retention/boot-state.v1" completed
}



jrccp_factory_only() {
    case "$1" in
      991_custom_settings|994_disable_plugin_services.sh|99-default-settings-chinese|99-default-settings|15_odhcpd|21-wireless-radio-slots|90-luci-app-daede-init|adguardhome|mwan3-migrate-flush_conntrack)
        return 0 ;;
    esac
    return 1
}
jrccp_default_action() {
    # legacy script is parsed as data, never executed here; normal/fresh never needs it either.
    [ "$1" != 10_disable_services ] || { printf '%s\n' parse; return; }
    if jrccp_factory_only "$1" && [ "${JRCCP_BOOT_MODE:-retained}" != fresh ]; then
        printf '%s\n' skip
    else
        printf '%s\n' run
    fi
}

jrccp_safe_default_name() {
    case "$1" in
      [A-Za-z0-9]*) case "$1" in *[!A-Za-z0-9._-]*) return 1;; esac;;
      *) return 1 ;;
    esac
}
jrccp_default_provenance() {
    local r="$1" name="$2" live rom
    jrccp_safe_default_name "$name" || return 1
    live="$r/etc/uci-defaults/$name"
    rom="$r/rom/etc/uci-defaults/$name"
    [ -f "$live" ] && [ ! -L "$live" ] &&
    [ -f "$rom" ] && [ ! -L "$rom" ] &&
    cmp -s "$live" "$rom"
}
jrccp_quarantine_default() {
    local r="$1" name="$2" dir src
    # Name must be a basename (can contain spaces/unsafe punctuation but never traverse).
    case "$name" in ''|.|..|*/*) return 1;; esac
    src="$r/etc/uci-defaults/$name"
    umask 077
    mkdir -p "$r/etc/jrccp-retention/quarantine" || return 1
    dir="$(mktemp -d "$r/etc/jrccp-retention/quarantine/default.XXXXXX")" || return 1
    printf '%s\n' "$name" > "$dir/name" || return 1
    mv -f -- "$src" "$dir/entry" || return 1
    [ -L "$dir/entry" ] || chmod go-rwx "$dir/entry" || return 1
}

jrccp_known_service() {
    case " $jrccp_services " in *" $1 "*) return 0;; esac
    # For legacy explicit disabled names, allow only exact installed firmware init scripts,
    # not arbitrary executable paths. This candidate restricts to the explicit AP whitelist.
    return 1
}

jrccp_capture_manifest() {
    local r="$1" board="$2" svc state rc
    [ "$board" = x86-64-generic ] || return 1
    printf '%s\n' jrccp-service-intent-v1 "board=$board"
    for svc in $jrccp_services; do
        if [ ! -f "$r/etc/init.d/$svc" ] || [ ! -x "$r/etc/init.d/$svc" ]; then state=absent
        else
            "$r/etc/init.d/$svc" enabled >/dev/null 2>&1
            rc=$?
            case "$rc" in 0) state=enabled;; 1) state=disabled;; *) return 1;; esac
        fi
        printf '%s=%s\n' "$svc" "$state"
    done
}

jrccp_validate_manifest() {
    local file="$1" board="$2"
    [ -f "$file" ] && [ ! -L "$file" ] || return 1
    awk -v board="$board" -v names="$jrccp_services" '
      BEGIN { n=split(names,a," "); ok=1 }
      NR==1 {if($0!="jrccp-service-intent-v1") ok=0; next}
      NR==2 {if($0!="board=" board) ok=0; next}
      NR>2 { if(NR-2>n || split($0,v,"=")!=2 || v[1]!=a[NR-2] || v[2]!~/^(enabled|disabled|absent)$/) ok=0 }
      END {exit !(ok && NR==n+2)}
    ' "$file"
}

jrccp_parse_legacy() {
    local file="$1" out
    [ -f "$file" ] && [ ! -L "$file" ] || return 1
    # Parse the stock generated grammar in full. No source/eval, no partial results on failure.
    out="$(awk '
       /^[[:space:]]*$/ {next}
       $0=="exit 0" {if(done)bad=1;done=1;next}
       done {bad=1;next}
       NF!=2 || $1!~/^\/etc\/init\.d\/[A-Za-z0-9_.+\-]+$/ || $2!="disable" {bad=1;next}
       {sub(/^\/etc\/init\.d\//,"",$1); if(seen[$1]++)bad=1; else print $1}
       END {exit (bad||!done)?1:0}
    ' "$file")" || return 1
    printf '%s\n' "$out"
}

jrccp_plan_service_intent() {
    local r="$1" board="$2" svc state manifest legacy legacy_ok=0 manifest_ok=0
    manifest="$r/etc/jrccp-retention/service-intent.v1"
    legacy="$r/etc/uci-defaults/10_disable_services"
    local neg
    neg="$(jrccp_parse_legacy "$legacy")" && legacy_ok=1
    jrccp_validate_manifest "$manifest" "$board" && manifest_ok=1
    # If the two explicit records conflict, trust neither positive claim.
    if [ "$manifest_ok" = 1 ] && [ "$legacy_ok" = 1 ]; then
        for svc in $jrccp_services; do
            state="$(sed -n "s/^$svc=//p" "$manifest")"
            if printf '%s\n' "$neg" | grep -Fxq "$svc" && [ "$state" != disabled ]; then manifest_ok=0; break; fi
        done
    fi
    for svc in $jrccp_services; do
        state=unknown
        if [ "$manifest_ok" = 1 ]; then state="$(sed -n "s/^$svc=//p" "$manifest")"
        elif [ "$legacy_ok" = 1 ] && printf '%s\n' "$neg" | grep -Fxq "$svc"; then state=disabled
        fi
        case "$state" in
          disabled) printf '%s %s %s\n' "$svc" "$state" disable ;;
          enabled)  case " $jrccp_sensitive " in
                      *" $svc "*) printf '%s %s %s\n' "$svc" "$state" pending-verified-restore-off ;;
                      *) printf '%s %s %s\n' "$svc" "$state" restore-link ;;
                    esac ;;
          *)        case " $jrccp_sensitive " in
                      *" $svc "*) printf '%s %s %s\n' "$svc" "$state" restricted-off ;;
                      *) printf '%s %s %s\n' "$svc" "$state" no-positive-inference ;;
                    esac ;;
        esac
    done
}



jrccp_filter_backup_list() {
    # Standard current-data backup: never export prior init scripts/start links/binaries or stale generated state.
    # Paths may be relative or absolute, filter at the file-selection stage before tar.
    awk '
      function argon_leaf(p, b,n) {
        if (p=="www/luci-static/argon/branding/current.json") return 1
        if(p~/^www\/luci-static\/argon\/branding\/image-[0-9a-f]+\.(png|webmanifest)$/) {
          b=p; sub(/^.*\/image-/,"",b); sub(/\.[^.]+$/,"",b); return length(b)==64
        }
        if(p~/^www\/luci-static\/argon\/background\/[^\/]+$/) {
          b=tolower(p); return b~/\.(jpg|jpeg|png|gif|webp|mp4|webm)$/
        }
        return 0
      }
      function normalized(p){sub(/^\//,"",p);return p}
      { p=normalized($0);
        if(p=="" || p=="." || p~/^\// || p~/(^|\/)\.\.(\/|$)/ || p~/[[:cntrl:]]/) {bad=1;next}
        if(p=="www/luci-static/argon/background/README.md") next;
        if(argon_leaf(p)) {print $0;next}
        if(p~/^www\/luci-static\/argon\/(background|branding)(\/|$)/) {bad=1;next}
        if(p~/^(bin|sbin|lib|www|tmp|run|proc|sys|dev|overlay|rom)(\/|$)|^var\/(run|lock|tmp)(\/|$)|^usr\/(bin|sbin|lib|libexec)(\/|$)|^usr\/share\/(rpcd|ucode|luci|dae|daed|v2ray|xray)(\/|$)|^etc\/(uci-defaults|init\.d|rc\.d|board\.d|hotplug\.d|rc\.button)(\/|$)/) next;
        if(p~/^etc\/jrccp-retention\/(service-intent\.v1|docker-data-intent\.v1|boot-state\.v1|last-service-plan\.v1|service-plan-applied\.v1|restore-rejected\.v1|recovery(\/.*)?|quarantine(\/.*)?)$/)next;
        if(p~/^etc\/apk\/(world|repositories\.d\/distfeeds\.list(\.bak)?)$/)next;
        print $0;
      } END{exit !!bad}'
}
# x86 board-specific positive restoration gates. This does not start services.
jrccp_x86_uci() {
    local root="$1"; shift
    if [ -n "$root" ]; then "$root/sbin/uci" -q get "$@"; else uci -q get "$@"; fi
}

jrccp_x86_bool() {
    case "$1" in 1|yes|on|true|enabled) printf 1;; 0|no|off|false|disabled) printf 0;; *) return 1;; esac
}

jrccp_x86_path_ok() {
    # Configuration/volume paths in the manifest are data, not shell fragments.
    case "$1" in /*) ;; *) return 1;; esac
    case "$1" in *[!A-Za-z0-9_./-]*|*/../*|*/..|*/./*|*/.|*//*) return 1;; esac
    [ "$1" != / ]
}

jrccp_x86_docker_root() {
    local r="$1" alt p
    alt="$(jrccp_x86_uci "$r" dockerd.globals.alt_config_file 2>/dev/null)" || alt=
    # Alternate daemon.json can override data-root; require explicit migration instead of guessing.
    [ -z "$alt" ] || return 1
    p="$(jrccp_x86_uci "$r" dockerd.globals.data_root 2>/dev/null)" || return 1
    p="${p%/}"
    jrccp_x86_path_ok "$p" || return 1
    printf '%s\n' "$p"
}

jrccp_x86_capture_docker_data() {
    local r="$1" p m dev fs uuid out extra
    p="$(jrccp_x86_docker_root "$r")" || return 1
    [ -d "$r$p" ] && [ ! -L "$r$p" ] && [ "$(readlink -f "$r$p")" = "$r$p" ] || return 1
    # A longest-prefix real mount must be separate from / and overlay. Reject escape sequences.
    out="$(awk -v path="$p" '
      { m=$5; if(m!="/" && (path==m||index(path,m"/")==1) && length(m)>best) {
        for(i=6;i<=NF;i++)if($i=="-"){best=length(m);mp=m;fstype=$(i+1);dev=$(i+2);break}
      }}
      END{ if(best>0)print mp,dev,fstype;else exit 1 }
    ' "$r/proc/self/mountinfo")" || return 1
    IFS=' ' read -r m dev fs extra <<EOF
$out
EOF
    [ -z "$extra" ] && [ -n "$m" ] && [ -n "$dev" ] && [ -n "$fs" ] || return 1
    jrccp_x86_path_ok "$m" || return 1
    case "$m" in /overlay|/overlay/*|/tmp|/tmp/*|/proc|/sys|/run|/run/*) return 1;; esac
    case "$dev" in /dev/*) jrccp_x86_path_ok "$dev" || return 1;; *) return 1;; esac
    case "$fs" in ext4|xfs|btrfs|f2fs) ;; *) return 1;; esac
    if [ -n "$r" ]; then out="$("$r/sbin/block" info "$dev" 2>/dev/null)" || return 1
    else out="$(block info "$dev" 2>/dev/null)" || return 1; fi
    uuid="$(printf '%s\n' "$out" | sed -n 's/.* UUID="\([^"]*\)".*/\1/p')" || return 1
    case "$uuid" in ''|*[!A-Za-z0-9-]*) return 1;; esac
    printf '%s\n' jrccp-x86-docker-data-v1 "data_root=$p" "mount_point=$m" "uuid=$uuid"
}

jrccp_x86_validate_docker_data() {
    local f="$1" p m uuid
    [ -f "$f" ] && [ ! -L "$f" ] || return 1
    [ "$(awk 'END{print NR}' "$f")" -eq 4 ] || return 1
    [ "$(sed -n '1p' "$f")" = jrccp-x86-docker-data-v1 ] || return 1
    [ "$(sed -n '2p' "$f" | cut -d= -f1)" = data_root ] || return 1
    [ "$(sed -n '3p' "$f" | cut -d= -f1)" = mount_point ] || return 1
    [ "$(sed -n '4p' "$f" | cut -d= -f1)" = uuid ] || return 1
    p="$(sed -n '2s/^data_root=//p' "$f")"
    m="$(sed -n '3s/^mount_point=//p' "$f")"
    uuid="$(sed -n '4s/^uuid=//p' "$f")"
    jrccp_x86_path_ok "$p" && jrccp_x86_path_ok "$m" || return 1
    case "$m" in /overlay|/overlay/*|/tmp|/tmp/*|/run|/run/*) return 1;; esac
    case "$p" in "$m"|"$m"/*) ;; *) return 1;; esac
    case "$uuid" in ''|*[!A-Za-z0-9-]*) return 1;; esac
}

jrccp_x86_docker_guard() {
    local r="$1" f current plan
    f="$r/etc/jrccp-retention/docker-data-intent.v1"
    plan="$r/etc/jrccp-retention/last-service-plan.v1"
    if [ -f "$f" ] || [ -L "$f" ]; then
        jrccp_x86_validate_docker_data "$f" || return 1
        current="$(jrccp_x86_capture_docker_data "$r")" || return 1
        [ "$current" = "$(cat "$f")" ] || return 1
        return 0
    fi
    # Legacy or unknown retained data has no mount identity. Do not auto-create an empty root.
    if [ -f "$plan" ] && grep -Eq '^dockerd (unknown|enabled|disabled|absent) ' "$plan"; then return 1; fi
    return 0
}

jrccp_x86_archive_core_ok() {
    local list="$1" name
    for name in network firewall dhcp system; do
        printf '%s\n' "$list" | sed -e 's,^\./,,' -e 's,^/,,' | grep -Fxq "etc/config/$name" || return 1
    done
}

jrccp_x86_standby_ok() {
    local r="$1" svc="$2" v
    case "$svc" in dae|honk|adguardhome) ;; *) return 1;; esac
    v="$(jrccp_x86_uci "$r" "$svc.config.enabled" 2>/dev/null)" || return 1
    [ "$(jrccp_x86_bool "$v")" = 0 ]
}

jrccp_x86_apply_plan() {
    local r="$1" board="$2" phase="${3:-final}" plan svc state action core_ok=0 status='' f
    if [ -f "$r/etc/jrccp-retention/service-plan-applied.v1" ] &&
       [ ! -L "$r/etc/jrccp-retention/service-plan-applied.v1" ] &&
       [ "$(cat "$r/etc/jrccp-retention/service-plan-applied.v1" 2>/dev/null)" = applied ]; then return 0; fi
    plan="$(jrccp_plan_service_intent "$r" "$board")" || return 1
    if [ -f "$r/tmp/jrccp-core-archive-ok.v1" ] && [ ! -L "$r/tmp/jrccp-core-archive-ok.v1" ] &&
       [ "$(cat "$r/tmp/jrccp-core-archive-ok.v1" 2>/dev/null)" = 1 ]; then core_ok=1; fi
    # An absence from the legacy list never implies enabled. Only explicit manifest positives are considered.
    while read -r svc state action; do
        jrccp_known_service "$svc" || return 1
        case "$action" in
         restore-link)
            action=pending-verified-restore
            if [ "$core_ok" = 1 ] && [ -x "$r/etc/init.d/$svc" ]; then
               case " $jrccp_x86_core " in *" $svc "*) action=restore-enabled;; esac
            fi;;
         pending-verified-restore-off)
            if [ "$core_ok" = 1 ] && [ -x "$r/etc/init.d/$svc" ]; then
                if jrccp_x86_standby_ok "$r" "$svc"; then
                    # Retain the enable link while the explicit old UCI disabled flag prevents daemon start.
                    action=restore-enabled-standby
                elif [ "$svc" = dockerd ]; then
                    f="$r/etc/jrccp-retention/docker-data-intent.v1"
                    if jrccp_x86_validate_docker_data "$f" &&
                       [ "$(jrccp_x86_docker_root "$r")" = "$(sed -n '2s/^data_root=//p' "$f")" ]; then
                        # Actual mount UUID is checked at boot/start, not before mounts exist.
                        action=restore-enabled-docker-guarded
                    fi
                fi
            fi;;
        esac
        case "$action" in
          restore-enabled|restore-enabled-standby|restore-enabled-docker-guarded)
            "$r/etc/init.d/$svc" enable >/dev/null 2>&1 || return 1;;
          disable|restricted-off|pending-verified-restore-off)
            [ ! -x "$r/etc/init.d/$svc" ] || "$r/etc/init.d/$svc" disable >/dev/null 2>&1 || return 1;;
        esac
        status="$status$svc $state $action
"
    done <<EOF
$plan
EOF
    jrccp_atomic "$r/etc/jrccp-retention/last-service-plan.v1" "$status" || return 1
    [ "$phase" != final ] || jrccp_atomic "$r/etc/jrccp-retention/service-plan-applied.v1" applied
}

jrccp_x86_legacy_backend_ok() {
    local r="$1" active legacy val
    active="$(jrccp_x86_uci "$r" daede.config.active_backend 2>/dev/null)" || active=
    legacy="$(jrccp_x86_uci "$r" daed_luci.config.active_backend 2>/dev/null)" || legacy=
    val="$(jrccp_x86_uci "$r" daed.config.enabled 2>/dev/null)" || val=
    case "$active" in ''|dae) ;; *) return 1;; esac
    case "$legacy" in ''|dae) ;; *) return 1;; esac
    [ -z "$val" ] || [ "$(jrccp_x86_bool "$val")" = 0 ] || return 1
    if [ -z "$r" ]; then ! pidof daed >/dev/null 2>&1 || return 1; fi
}

# A P0 retained upgrade may not take the stock full-disk write branch.
jrccp_x86_pre_upgrade() {
    local image="$1" diskdev mode data backend store
    [ "$SAVE_PARTITIONS" = 1 ] || { echo "P0: retaining configuration requires partition-preserving upgrade." >&2; return 1; }
    export_bootdevice && export_partdevice diskdev 0 || { echo "P0: cannot identify prior boot disk." >&2; return 1; }
    mode="$(UPGRADE_OPT_SAVE_PARTITIONS=1 legacy_sdcard_upgrade_mode "$image" "$diskdev")" || return 1
    [ "$mode" = partitions ] || { echo "P0: partition geometry is not verified; upgrade refused." >&2; return 1; }
    jrccp_x86_verify_recovery_offload "" || { echo "P0: retain independently verified copies of all prior restore archives before another upgrade." >&2; return 1; }
    if ! jrccp_x86_legacy_backend_ok ""; then
        echo "P0: legacy DAED is not a compatible backend of this target; migrate and validate DAE before upgrading." >&2; return 1
    fi
    store="$(jrccp_x86_uci "" honk.config.store 2>/dev/null)" || store=file
    if [ "$store" = db ] && pidof honk-core >/dev/null 2>&1; then
        echo "P0: stop Honk DB before consistent backup (leave boot intent unchanged)." >&2; return 1
    fi
    if pidof AdGuardHome >/dev/null 2>&1; then
        echo "P0: stop AdGuard Home before consistent YAML backup (leave boot intent unchanged)." >&2; return 1
    fi
    if pidof dockerd >/dev/null 2>&1; then
        echo "P0: stop Docker before upgrade and back up the external volumes." >&2; return 1
    fi
    if [ -x /etc/init.d/dockerd ]; then
        data="$(jrccp_x86_docker_root "")" || { echo "P0: Docker data-root needs explicit local migration." >&2; return 1; }
        if /etc/init.d/dockerd enabled >/dev/null 2>&1 ||
           { [ -d "$data" ] && find "$data" -mindepth 1 -maxdepth 1 -print 2>/dev/null | grep -q .; }; then
            jrccp_x86_capture_docker_data "" >/dev/null || { echo "P0: Docker data is not on a proven persistent volume." >&2; return 1; }
        fi
    fi
    return 0
}
# Check that real configured local application files have been selected before tar.
# This is on-device metadata only; no content is printed or sent to the build.
jrccp_x86_backup_has_file() {
    local r="$1" list="$2" p="$3"
    jrccp_x86_path_ok "$p" || return 1
    [ -e "$r$p" ] || [ -L "$r$p" ] || return 1
    [ -f "$r$p" ] && [ ! -L "$r$p" ] || return 1
    [ "$(readlink -f "$r$p")" = "$r$p" ] || return 1
    grep -Fxq "$p" "$list" || grep -Fxq "${p#/}" "$list"
}
jrccp_x86_backup_has_tree() {
    local r="$1" list="$2" p="$3" files f
    jrccp_x86_path_ok "$p" || return 1
    [ -d "$r$p" ] && [ ! -L "$r$p" ] || return 1
    [ "$(readlink -f "$r$p")" = "$r$p" ] || return 1
    files="$(find "$r$p" \( -type f -o -type l \) -print)" || return 1
    while IFS= read -r f; do
        [ -z "$f" ] || jrccp_x86_backup_has_file "$r" "$list" "${f#$r}" || return 1
    done <<EOF
$files
EOF
}
jrccp_x86_check_backup_coverage() {
    local r="$1" list="$2" cfg svc val k p dir old
    for cfg in network firewall dhcp system; do
       jrccp_x86_backup_has_file "$r" "$list" "/etc/config/$cfg" || return 1
    done
    for svc in dae honk adguardhome; do
        cfg="$(jrccp_x86_uci "$r" "$svc.config.config_file" 2>/dev/null)" || cfg=
        if [ "$svc" = adguardhome ]; then
            old="$(jrccp_x86_uci "$r" adguardhome.config.config 2>/dev/null)" || old=
            [ -z "$old" ] || cfg="$old"
        fi
        if [ -n "$cfg" ]; then
            jrccp_x86_path_ok "$cfg" || return 1
            if [ -e "$r$cfg" ] || [ -L "$r$cfg" ]; then
                jrccp_x86_backup_has_file "$r" "$list" "$cfg" || return 1
            elif [ "$(jrccp_x86_bool "$(jrccp_x86_uci "$r" "$svc.config.enabled" 2>/dev/null)")" = 1 ]; then
                return 1
            fi
        fi
    done
    dir="$(jrccp_x86_uci "$r" honk.config.data_dir 2>/dev/null)" || dir=
    if [ "$(jrccp_x86_uci "$r" honk.config.store 2>/dev/null)" = db ] &&
       [ "$(jrccp_x86_bool "$(jrccp_x86_uci "$r" honk.config.enabled 2>/dev/null)")" = 1 ]; then
        [ -n "$dir" ] && jrccp_x86_backup_has_file "$r" "$list" "${dir%/}/state/honk.db" || return 1
    fi
    [ -z "$dir" ] || {
        dir="${dir%/}"; jrccp_x86_path_ok "$dir" || return 1
        if [ -d "$r$dir" ] || [ -L "$r$dir" ]; then jrccp_x86_backup_has_tree "$r" "$list" "$dir" || return 1; fi
    }
    dir="$(jrccp_x86_uci "$r" adguardhome.config.work_dir 2>/dev/null)" || dir=
    # The stock /var/lib path is volatile in OpenWrt; nondefault persistent history needs an explicit local backup.
    dir="${dir%/}"
    [ -z "$dir" ] || [ "$dir" = /var/lib/adguardhome ] || {
        jrccp_x86_path_ok "$dir" || return 1
        if [ -d "$r$dir" ] || [ -L "$r$dir" ]; then jrccp_x86_backup_has_tree "$r" "$list" "$dir" || return 1; fi
    }
    for k in jail_mount jail_mount_rw; do
        val="$(jrccp_x86_uci "$r" "adguardhome.config.$k" 2>/dev/null)" || val=
        # UCI returns whitespace-separated list items; unusual paths require manual review.
        case "$val" in *\**|*\?*|*\[*) return 1;; esac
        for p in $val; do
            jrccp_x86_path_ok "$p" || return 1
            if [ -d "$r$p" ]; then jrccp_x86_backup_has_tree "$r" "$list" "$p" || return 1
            else jrccp_x86_backup_has_file "$r" "$list" "$p" || return 1; fi
        done
    done
    val="$(jrccp_x86_uci "$r" dockerd.globals.alt_config_file 2>/dev/null)" || val=
    [ -z "$val" ] || jrccp_x86_backup_has_file "$r" "$list" "$val" || return 1
    if [ -z "$r" ]; then
       [ "$(jrccp_x86_uci "" honk.config.store 2>/dev/null)" != db ] || ! pidof honk-core >/dev/null 2>&1 || return 1
       ! pidof daed AdGuardHome >/dev/null 2>&1 || return 1
    fi
    return 0
}

# Validate archive before writing restored files. No execution or extraction.
# Require regular files/directories, normalized member paths, no critical firmware code.
jrccp_validate_archive() (
    local archive="$1" format="$2" d
    [ -f "$archive" ] && [ ! -L "$archive" ] || return 1
    umask 077
    d="$(mktemp -d /tmp/jrccp-archive.XXXXXX)" || return 1
    trap 'rm -rf -- "$d"' EXIT
    case "$format" in
      gzip) gzip -t "$archive" >/dev/null 2>&1 || return 1
            tar -tzf "$archive" > "$d/names" 2>"$d/names.err" || return 1
            tar -tvzf "$archive" > "$d/types" 2>"$d/types.err" || return 1 ;;
      plain) tar -tf "$archive" > "$d/names" 2>"$d/names.err" || return 1
             tar -tvf "$archive" > "$d/types" 2>"$d/types.err" || return 1 ;;
      *) return 1;;
    esac
    [ ! -s "$d/names.err" ] && [ ! -s "$d/types.err" ] || return 1
    # Reject unsafe legacy archives rather than restoring old boot/init executables.
    # Standard generated 10_disable_services is the sole exception and is parsed as data.
    # Duplicate *directories* are allowed by upstream tar construction; duplicate files are not.
    awk '
      function argon_leaf(p, b,n) {
        if (p=="www/luci-static/argon/branding/current.json") return 1
        if(p~/^www\/luci-static\/argon\/branding\/image-[0-9a-f]+\.(png|webmanifest)$/) {
          b=p; sub(/^.*\/image-/,"",b); sub(/\.[^.]+$/,"",b); return length(b)==64
        }
        if(p~/^www\/luci-static\/argon\/background\/[^\/]+$/) {
          b=tolower(p); return b~/\.(jpg|jpeg|png|gif|webp|mp4|webm)$/
        }
        return 0
      }
      NR==FNR {
        ty[++n]=substr($0,1,1); detail[n]=$0;
        if(ty[n]!="-" && ty[n]!="d") bad=1;
        if(ty[n]!="l" && (index($0," -> ") || index($0," link to "))) bad=1;
        next
      }
      {
        k=FNR; p=$0; while(sub(/^\.\//,"",p)){}
        sub(/\/+$/,"",p);
        if(p=="" || p=="." || p~/^\// || p~/(^|\/)\.\.?($|\/)/ || p~/[[:cntrl:]\\]/ || index(p,"?") || k>n) {bad=1;next}
        if(p~/^www(\/|$)/) {
          if(ty[k]=="d" && p~/^www(\/luci-static(\/argon(\/(background|branding))?)?)?$/) {if(substr(detail[k],4,1)!="x" || substr(detail[k],6,1)=="w" || substr(detail[k],9,1)=="w") bad=1;}
          else if(ty[k]=="-" && p=="www/luci-static/argon/background/README.md") {}
          else if(ty[k]=="-" && argon_leaf(p)) {if(substr(detail[k],4,1)!="-" || substr(detail[k],7,1)!="-" || substr(detail[k],10,1)!="-") bad=1;else print $0;}
          else bad=1;
        }
        if (p~/^(bin|sbin|lib|tmp|run|proc|sys|dev|overlay|rom)(\/|$)|^var\/(run|lock|tmp)(\/|$)|^usr\/(bin|sbin|lib|libexec)(\/|$)|^usr\/share\/(rpcd|ucode|luci|dae|daed|v2ray|xray)(\/|$)|^etc\/(init\.d|rc\.d|board\.d|hotplug\.d|rc\.button)(\/|$)/) bad=1;
        if(p~/^etc\/apk\/(world|repositories\.d\/distfeeds\.list(\.bak)?)$/) bad=1;
        if(p~/^etc\/ppp\/(ip-up|ip-down|ipv6-up|ipv6-down)$/ || p~/^etc\/profile\.d\/[^\/]+$/) bad=1;
        if(p~/^etc\/uci-defaults(\/|$)/ && !(p=="etc/uci-defaults"&&ty[k]=="d") && !(p=="etc/uci-defaults/10_disable_services"&&ty[k]=="-")) bad=1;
        if(p~/^etc\/jrccp-retention\/(boot-state\.v1|last-service-plan\.v1|service-plan-applied\.v1|recovery|quarantine)(\/|$)/) bad=1;
        if(ty[k]!="d" && seen[p]++) bad=1;
        # Prevent parent/child collision even if tar extraction order differs.
        if(p in types && types[p]!=ty[k]) bad=1;
        types[p]=ty[k]; count++;
        if(p~/^etc\/config\/(network|firewall|dhcp|system)$/&&ty[k]=="-") core++;
      }
      END {
        for(p in types) {
            m=split(p,parts,"/"); q=parts[1]; for(i=2;i<=m;i++) { if((q in types) && types[q]!="d") bad=1; q=q "/" parts[i] }
        }
        exit !(n>0 && count==n && !bad && core==4)
      }' "$d/types" "$d/names" > "$d/media" || return 1
    while IFS= read -r member; do
        jrccp_argon_verify_member "$archive" "$format" "$member" || return 1
    done < "$d/media"
)




# No factory defaults and no WAN/DNS startup when archive validation failed.
# This recovery state persists, and does not destroy the rejected archive.
jrccp_x86_reject_restore() {
    local r="$1" svc
    jrccp_atomic "$r/etc/jrccp-retention/boot-state.v1" restore-rejected || return 1
    jrccp_preinit_note "$r" rejected || return 1
    for svc in network dnsmasq odhcpd dae daed honk adguardhome mwan3 dockerd containerd; do
        [ ! -x "$r/etc/init.d/$svc" ] || "$r/etc/init.d/$svc" disable >/dev/null 2>&1 || return 1
    done
}
jrccp_x86_select_current_data() {
    local p full
    while IFS= read -r p; do
        [ -n "$p" ] || return 1
        full="/${p#/}"
        [ -f "$full" ] && [ ! -L "$full" ] && [ "$(readlink -f "$full")" = "$full" ] || return 1
        case "$full" in
           /etc/ppp/ip-up|/etc/ppp/ip-down|/etc/ppp/ipv6-up|/etc/ppp/ipv6-down|/etc/profile.d/*)
              # Stock program identical to source ROM is redundant; modified hooks
              # must be privately reviewed/adapted to the new release, never silently copied.
              [ -f "/rom$full" ] && cmp -s "$full" "/rom$full" || return 1
              continue;;
        esac
        printf '%s\n' "$full"
    done
}

# Access only archive members already proven to be single regular theme data files.
jrccp_argon_member() {
    case "$2" in gzip) tar xOzf "$1" "$3" 2>/dev/null;; plain) tar xOf "$1" "$3" 2>/dev/null;; *) return 1;; esac
}
jrccp_argon_hex() {
    if command -v hexdump >/dev/null 2>&1; then hexdump -v -e '1/1 "%02x"'; else od -An -v -tx1 | tr -d ' \n'; fi
}
jrccp_argon_verify_member() {
    local archive="$1" format="$2" member="$3" path kind name header content digest hash
    path="$member"; while [ "${path#./}" != "$path" ]; do path="${path#./}"; done
    name="${path##*/}"
    case "$path" in
       www/luci-static/argon/branding/current.json)
          content="$(jrccp_argon_member "$archive" "$format" "$member" | head -c 1025)" || return 1
          [ "${#content}" -le 1024 ] || return 1
          printf '%s' "$content" | tr -d ' \t\r\n' | grep -Eq '^\{"favicon":"(image-[0-9a-f]{64}\.png)?","logo":"(image-[0-9a-f]{64}\.png)?"\}$'
          return $?;;
       www/luci-static/argon/branding/image-*.webmanifest)
          content="$(jrccp_argon_member "$archive" "$format" "$member" | head -c 1025)" || return 1
          [ "${#content}" -le 1024 ] || return 1
          digest="${name%.webmanifest}"
          printf '%s\n' "$content" | grep -Eq '^\{"name":"OpenWrt","display":"standalone","icons":\[\{"src":"'"$digest"'\.png","sizes":"[0-9]{2,4}x[0-9]{2,4}","type":"image/png"\}\]\}$'
          return $?;;
       www/luci-static/argon/branding/image-*.png)
          hash="$(jrccp_argon_member "$archive" "$format" "$member" | sha256sum)" || return 1
          digest="${name#image-}"; digest="${digest%.png}"
          [ "${hash%% *}" = "$digest" ] || return 1;;
    esac
    kind="$(printf '%s' "${name##*.}" | tr 'A-Z' 'a-z')"
    header="$(jrccp_argon_member "$archive" "$format" "$member" | head -c 16 | jrccp_argon_hex)" || return 1
    case "$kind:$header" in
      png:89504e470d0a1a0a0000000d49484452*) return 0;;
      jpg:ffd8ff*|jpeg:ffd8ff*|gif:474946383761*|gif:474946383961*|webp:52494646????????57454250*|mp4:????????66747970*|webm:1a45dfa3*) return 0;;
      *) return 1;;
    esac
}
# Skip immutable upstream README from legacy archives; the rest are validated user data.
jrccp_extract_restore() {
    local archive="$1" format="$2" target="$3" exclusion rc=0
    exclusion="$(mktemp /tmp/jrccp-exclude.XXXXXX)" || return 1
    printf '%s\n' 'www/luci-static/argon/background/README.md' './www/luci-static/argon/background/README.md' > "$exclusion" || { rm -f "$exclusion";return 1; }
    case "$format" in gzip) tar xzf "$archive" -C "$target" -X "$exclusion" || rc=1;; plain) tar xf "$archive" -C "$target" -X "$exclusion" || rc=1;; *) rc=1;; esac
    rm -f "$exclusion"
    return "$rc"
}

# Preserve the validated restore archive before ordinary boot completion; no old data is removed.
# Never put rollback archives into future sysupgrade archives.
jrccp_x86_preserve_archive() {
    local r="$1" old="$2" format="$3" dir digest suffix target check
    [ ! -e "$old" ] && [ ! -L "$old" ] && return 0
    jrccp_validate_archive "$old" "$format" || return 1
    dir="$r/etc/jrccp-retention/recovery"
    [ ! -L "$dir" ] || return 1
    umask 077
    mkdir -p "$dir" || return 1
    chmod 700 "$dir" || return 1
    digest="$(sha256sum "$old")" || return 1; digest="${digest%% *}"
    case "$format" in gzip) suffix=tgz;; plain) suffix=tar;; *) return 1;; esac
    target="$dir/restore-$digest.$suffix"
    if [ -e "$target" ] || [ -L "$target" ]; then
        # Never overwrite an existing backup. Preserve the additional archive by a unique name.
        target="$(mktemp "$dir/restore-$digest.$suffix.XXXXXX")" || return 1
    fi
    chmod 600 "$old" || return 1
    mv -f "$old" "$target" || return 1
    check="$(sha256sum "$target")" || return 1; check="${check%% *}"
    [ "$check" = "$digest" ] || return 1
    jrccp_atomic "$dir/latest-archive.v1" "${target##*/}" || return 1
    sync
}

# Moves only the legacy autogenerated disabled-only script out of live uci-defaults.
# Its copy is retained for explicit, audited cleanup; no stale executable stays in the live default path.
jrccp_x86_stash_legacy_default() {
    local r="$1" src dir digest dst
    src="$r/etc/uci-defaults/10_disable_services"
    [ -e "$src" ] || return 0
    [ -f "$src" ] && [ ! -L "$src" ] || return 1
    jrccp_parse_legacy "$src" >/dev/null || return 1
    dir="$r/etc/jrccp-retention/recovery"
    [ ! -L "$dir" ] || return 1
    umask 077
    mkdir -p "$dir" || return 1
    chmod 700 "$dir" || return 1
    digest="$(sha256sum "$src")" || return 1; digest="${digest%% *}"
    dst="$dir/legacy-default-$digest.txt"
    [ ! -e "$dst" ] && [ ! -L "$dst" ] || return 1
    chmod 600 "$src" && mv "$src" "$dst" || return 1
}

# Explicit local operator command only, never called on boot or by an unattended CI.
# An operator must first independently verify real data/config/DNS/services and two boots;
# proof record is an operator attestation, not automated evidence of those tests.
# Only removes a byte-identical generated stale script if its archived copy still exists.



# A later upgrade would replace rootfs/overlay. Require byte-identical independent
# copies of every retained recovery file, identified by explicit local attestation.
# Never transfer or delete these files automatically.
jrccp_x86_verify_recovery_offload() {
    local r="$1" dir file records digest path display actual point
    dir="$r/etc/jrccp-retention/recovery"
    [ -d "$dir" ] || return 0
    [ ! -L "$dir" ] || return 1
    records="$dir/offload.v1"
    for file in "$dir"/restore-*; do
        [ -e "$file" ] || [ -L "$file" ] || continue
        [ -f "$file" ] && [ ! -L "$file" ] || return 1
        [ -f "$records" ] && [ ! -L "$records" ] || return 1
        digest="$(sha256sum "$file")" || return 1; digest="${digest%% *}"
        path="$(awk -v d="$digest" '$1==d&&NF==2{p=$2;n++} END{if(n==1) print p;else exit 1}' "$records")" || return 1
        jrccp_x86_path_ok "$path" || return 1
        [ -f "$r$path" ] && [ ! -L "$r$path" ] && [ "$(readlink -f "$r$path")" = "$r$path" ] || return 1
        point="$(awk -v path="$path" '$5=="/"||$5=="/overlay"{baddev[$3]=1} $5!="/" && (path==$5||index(path,$5"/")==1)&&length($5)>n{n=length($5);m=$5;mid=$3;root=$4;for(i=6;i<=NF;i++)if($i=="-"){fs=$(i+1);dev=$(i+2);break}}END{if(n&&root=="/"&&!baddev[mid]&&dev!~/^\/dev\/loop/)print m,fs,dev;else exit 1}' "$r/proc/self/mountinfo")" || return 1
        case "$point" in /mnt/*|/media/*) ;; *) return 1;; esac
        case "$point" in *" ext4 /dev/"*|*" xfs /dev/"*|*" btrfs /dev/"*|*" f2fs /dev/"*) ;; *) return 1;; esac
        actual="$(sha256sum "$r$path")" || return 1
        [ "${actual%% *}" = "$digest" ] || return 1
    done
}


# After independent offload and explicit runtime verification only, remove the local redundant archive.
# Leave external backup intact, retain a small checksum audit, and never delete user configuration.

