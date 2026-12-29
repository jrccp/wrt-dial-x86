include $(TOPDIR)/rules.mk
PKG_NAME:=luci-app-jrccp-multidial
PKG_VERSION:=0.1.0
PKG_RELEASE:=3
PKG_LICENSE:=MIT
PKG_LICENSE_FILES:=LICENSE
PKG_MAINTAINER:=jrccp
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-$(PKG_VERSION)

include $(INCLUDE_DIR)/package.mk

define Package/luci-app-jrccp-multidial
  SECTION:=luci
  CATEGORY:=LuCI
  SUBMENU:=3. Applications
  TITLE:=JRCCP PPPoE multi-session manager
  DEPENDS:=+luci-base +rpcd +uci +ubus +jsonfilter +kmod-macvlan +ppp-mod-pppoe +luci-proto-ppp +luci-app-mwan3 +ip-full
  PKGARCH:=all
endef

define Build/Prepare
endef

define Build/Configure
endef

define Build/Compile
endef

define Package/luci-app-jrccp-multidial/install
	$(INSTALL_DIR) $(1)/www
	$(CP) ./htdocs/. $(1)/www/
	$(CP) ./root/. $(1)/
	chmod 0755 $(1)/usr/libexec/rpcd/jrccp.multidial
endef

$(eval $(call BuildPackage,luci-app-jrccp-multidial))

