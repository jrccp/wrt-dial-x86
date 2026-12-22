# jrccp x86_64 路由固件

此仓库只保存公开、通用、可复现构建配方，不收集、写入或提交任何设备的配置、密码、网络地址、订阅、备份、磁盘标识或凭据。

- 基座：ImmortalWrt 78eb1c4aeb24ef3f48676a682255beb7fa31bc8b，目标 x86/64。
- Linux 6.18.70 来自 kernel.org；锁定官方 tarball SHA256。使用实际内核 BTF，并强制同构建模块 ABI及 APK 验签。
- 官方 DAE v2.1.3、Daede 1.18.0、Honk beta7 stock-full、AGH 1.0.2，Docker、Compose、Dockerman 和 PPPoE；输入锁定提交及官方 SHA。全新镜像代理、AGH、Docker 均不默认启动；DAE/Honk 共用寿命文件锁。
- 实际 BIOS+GPT 混合引导镜像，独立验证分区几何和 i440FX BIOS QEMU 启动；同批匹配的 AX211 Intel 固件数据，仅物理网卡可完成实机无线验收。
- 仅交付一个 sysupgrade .img.gz 和 SHA256SUMS。CI 或 QEMU 不能证明现网旧机可无损升级；备份和回退需另验。不要安装别的内核的模块。
