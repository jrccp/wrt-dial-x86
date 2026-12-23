#!/usr/bin/env python3
"""Ensure enabling the tiny BusyBox stat applet preserves every default enabled applet."""
import re,sys
from pathlib import Path
def parse(text,prefix):
 out={}
 for line in text.splitlines():
  if line.startswith(prefix) and '=' in line:
   n,v=line.split('=',1);out[n[len(prefix):]]=v
  elif line.startswith('# '+prefix) and line.endswith(' is not set'):
   out[line[2+len(prefix):-11]]='n'
 return out
s=Path(sys.argv[1]).read_text();d=parse(s,'CONFIG_BUSYBOX_DEFAULT_');c=parse(s,'CONFIG_BUSYBOX_CONFIG_')
assert 'CONFIG_BUSYBOX_CUSTOM=y' in s and d and c
added={'STAT','FEATURE_STAT_FORMAT'}
assert all(c.get(k)=='y' for k in added)
# Exact upstream BusyBox oldconfig proof: USE_BB_CRYPT_SHA is inactive when
# the parent USE_BB_CRYPT is false in BOTH configurations. All other enabled
# defaults must remain enabled, including LOGIN_SESSION_AS_CHILD.
effective_hidden=set()
if d.get('USE_BB_CRYPT','n')=='n' and c.get('USE_BB_CRYPT','n')=='n':
 effective_hidden.add('USE_BB_CRYPT_SHA')
missing=[k for k,v in d.items() if v=='y' and c.get(k)!='y' and k not in effective_hidden]
assert c.get('LOGIN_SESSION_AS_CHILD')=='y' 
extra=[k for k,v in c.items() if v=='y' and d.get(k)!='y' and k not in added]
changed=[k for k,v in d.items() if v not in ('n','y') and k in c and c[k]!=v]
assert not (missing or extra or changed),{'missing_enabled_defaults':missing,'unexpected_enabled':extra,'changed_values':changed}
print('BusyBox custom P0: default enabled applets preserved; only STAT + FORMAT explicitly added.',sum(v=='y' for v in d.values()),'baseline enabled')
