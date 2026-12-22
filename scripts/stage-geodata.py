#!/usr/bin/env python3
"""Use the audited enhanced GeoSite and ordinary v2fly GeoIP; both via signed packages."""
from pathlib import Path
from shutil import copyfile
p=Path('upstream/feeds/packages/net/v2ray-geodata')
m=p/'Makefile'
s=m.read_text()
notice=Path('sources/geosite-notices')
assert (notice/'LICENSE').read_text().startswith('                    GNU GENERAL PUBLIC LICENSE')
copyfile(notice/'LICENSE',p/'LICENSE-geosite')
copyfile('scripts/geosite-sources.txt',p/'SOURCES-geosite')
for old,new in (
    ('GEOSITE_VER:=20261108011013','GEOSITE_VER:=202612212203'),
    ('GEOSITE_FILE:=dlc.dat.$(GEOSITE_VER)','GEOSITE_FILE:=geosite.dat.$(GEOSITE_VER)'),
    ('https://github.com/v2fly/domain-list-community/releases/download/$(GEOSITE_VER)/',
     'https://github.com/Loyalsoldier/v2ray-rules-dat/releases/download/$(GEOSITE_VER)/'),
    ('URL_FILE:=dlc.dat','URL_FILE:=geosite.dat'),
    ('dc4192dd1b644a38276ed06136d26e729fa674d25785adb38c87e040e92376b2',
     'a5cb3b92ad037a8dd2c7e92e6e73ee108113df53a31ef40dd1fbe4dacb84c376'),
    ('VERSION:=$(GEOSITE_VER)-r$(PKG_RELEASE)\n  LICENSE:=MIT',
     'VERSION:=$(GEOSITE_VER)-r$(PKG_RELEASE)\n  LICENSE:=GPL-3.0-only'),
    ('\t$(LN) ../v2ray/geoip.dat $(1)/usr/share/xray/geoip.dat',
     '\t$(LN) ../v2ray/geoip.dat $(1)/usr/share/xray/geoip.dat\n\t$(INSTALL_DIR) $(1)/usr/share/dae\n\t$(LN) ../v2ray/geoip.dat $(1)/usr/share/dae/geoip.dat'),
    ('\t$(LN) ../v2ray/geosite.dat $(1)/usr/share/xray/geosite.dat',
     '\t$(LN) ../v2ray/geosite.dat $(1)/usr/share/xray/geosite.dat\n\t$(INSTALL_DIR) $(1)/usr/share/dae $(1)/usr/share/licenses/v2ray-geosite\n\t$(LN) ../v2ray/geosite.dat $(1)/usr/share/dae/geosite.dat\n\t$(INSTALL_DATA) ./LICENSE-geosite $(1)/usr/share/licenses/v2ray-geosite/GPL-3.0\n\t$(INSTALL_DATA) ./SOURCES-geosite $(1)/usr/share/licenses/v2ray-geosite/SOURCES'),
):
    assert s.count(old)==1,old
    s=s.replace(old,new,1)
assert 'eedb24b3b9fcba27e06b92c0428dab90d9496083091ae4cf39e11387fd99d0e2' in s
m.write_text(s)
