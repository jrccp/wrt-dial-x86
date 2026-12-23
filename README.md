# jrccp x86_64 路由固件

此仓库只保存公开、通用、可复现构建配方，不收集、写入或提交任何设备的配置、密码、网络地址、订阅、备份、磁盘标识或凭据。

- 基座：ImmortalWrt 78eb1c4aeb24ef3f48676a682255beb7fa31bc8b，目标 x86/64。
- Linux 6.18.70 来自 kernel.org；锁定官方 tarball SHA256。使用实际内核 BTF，并强制同构建模块 ABI及 APK 验签。
- 官方 DAE v2.1.3、Daede 1.18.0、Honk beta7 stock-full、AGH 1.0.2，Docker、Compose、Dockerman 和 PPPoE；输入锁定提交及官方 SHA。全新镜像代理、AGH、Docker 均不默认启动；DAE/Honk 共用寿命文件锁。
- 实际 BIOS+GPT 混合引导镜像，独立验证分区几何和 i440FX BIOS QEMU 启动；同批匹配的 AX211 Intel 固件数据，仅物理网卡可完成实机无线验收。
- 仅交付一个 sysupgrade .img.gz 和 SHA256SUMS。CI 或 QEMU 不能证明现网旧机可无损升级；备份和回退需另验。不要安装别的内核的模块。

## LuCI and optional multi-WAN

- LuCI feed is pinned to ImmortalWrt master `5ee584a3bab1e8766c1adc9e0aae260ee766584d`; final package versions are recorded in CI. Argon 3.2.3 ships as the fresh-install default, with Vantage 1.4.1 (theme and dashboard; no updater) and original Bootstrap available in System → Language and Style. An existing backed-up LuCI preference remains user-owned. Upstream names and licenses remain visible alongside `build by jrccp`.
- On a supported standalone PPPoE Ethernet parent, Network → JRCCP Multi-Dial can explicitly request 1–8 total sessions. No automatic multi-dial. New sessions are IPv4 only and use route table 500, never adding default routes to the main table or taking the main PPPoE DNS. Check table 500 is not already allocated on a migrated system.
- Load balancing is a separate explicit **MWAN3** switch and policy action, not the same as creating dial sessions. The supplied policy uses equal priority for wired sessions (weights per member) and lower priority for an optional WAN-zone `wan_wifi`; the phone is not load-shared. Enable only the actually configured/working interfaces, supply track targets, and explicitly enable the service after verification. Policies distribute new IPv4 connections; a single transfer is not bonded and existing connections may reconnect at failover. Original IPv6 routing stays unchanged; no IPv6-PD multi-WAN is claimed. The ISP must permit multiple concurrent sessions.
- The firmware guards against simultaneously using MWAN3 and the DAE/Honk transparent proxy engines; that combination is not validated. Router and Docker traffic are not part of the default LAN balancing rule and connected/local destinations are exempted by the upstream engine. Existing live installs must still audit other policy routing, route table 500, Docker, restored mwan3 config and boot behaviour before activation. This image is not a backup or a live-configuration migration.

DAE/Honk cannot run alongside MWAN3 in this image: Honk beta.7 uses mark 0x100 by default and that overlaps MWAN3 mask 0x3f00. No routable services or AGH upstream configuration are imported. New systems keep the proxy engines and AGH off until the administrator explicitly configures an appropriate DNS path. A guest fixture tests the explicit refusal, not a production resolver or PPPoE line.

The signed packages share a single copy of each rule database. GeoSite uses Loyalsoldier tag 202612212203 and checked GFW (4,474 entries), CN and GEOLOCATION-!CN. GeoIP retains the original pinned v2fly 202611080027, with IPv4 and IPv6 CN/PRIVATE. Honk beta.7 finds the equivalent /usr/share/dae symlinks. Main DAE is managed via Daede; Honk remains an opt-in fallback. See the independent exact-engine audit before treating feature claims as deployment results.

## P0 retained-configuration release gate (x86 generic)

- Fresh vs restored installation is classified using the actual restore archive/overlay evidence, never an IP address. Retained configurations must not receive factory-only settings. Upgrade state records include explicit enabled/disabled/absent intent and Docker data-root mount identity. No actual user configuration is stored in the repository or build logs.
- The CI release gate must perform a real same-candidate retained sysupgrade in isolated QEMU, extra GPT data partition + real Docker volume persistence, synthetic PPPoE/VLAN/IPv6/UCI/DAE/Honk/AGH data, and two reboots. It also separately tests a legacy disabled-only restore archive. It does not establish compatibility with any particular older production image.
- Legacy DAED is **not** the new DAE backend; migrate and validate privately before an upgrade. Unknown or incompatible active protected services remain pending/off with the old intent preserved. A valid Docker restore requires a verified separate mounted data-root identity and data backup; no empty directory fallback.
- The retained upgrade preflight refuses non-partition-preserving modes, active legacy DAED, live mutable application state and unverified Docker data. A firmware without this newer preflight must be checked explicitly before migration. Never use `sysupgrade -p`, `-n` or `-F` to bypass P0. Fresh disk installation is separate and may replace existing data. Keep independent VM snapshots and private backups; the configuration tar is not a Docker volume backup.

Archive restore P0-v4: before extraction reject duplicates, non-regular files, traversal, old service/init executables and missing core configuration. The rejected archive is not deleted by ordinary init completion, and the recovery state holds normal network/DNS/proxy links disabled. Review on console; don't try to flash again to bypass the gate. The release gate additionally tests a synthetic rejected archive and repeat reboot. This is not proof of a real production DNS leak test. Older firmware has no candidate-side preflight: don't use this image on an unverified legacy DAED installation; privately migrate configuration and validate proxy/no-DNS-fallback behavior on an isolated clone first.
