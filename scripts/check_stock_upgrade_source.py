#!/usr/bin/env python3
"""Ensure pinned upstream upgrade implementation was not modified by local staging."""
import subprocess,pathlib
root=pathlib.Path('upstream')
def git(*args):return subprocess.check_output(['git','-C',str(root),*args])
assert git('rev-parse','HEAD').decode().strip()=='78eb1c4aeb24ef3f48676a682255beb7fa31bc8b'
paths=['package/base-files/files/sbin/sysupgrade','package/base-files/files/lib/preinit/80_mount_root','package/base-files/files/etc/init.d/boot','package/base-files/files/etc/init.d/done','target/linux/x86/base-files/lib/upgrade/platform.sh']
for p in paths:
    assert (root/p).read_bytes()==git('show','HEAD:'+p),p
    print('UNCHANGED pinned upgrade source:',p)
dirs=['package/base-files/files/lib/upgrade','target/linux/x86/base-files/lib/upgrade','package/base-files/files/lib/preinit']
assert not git('status','--porcelain','--untracked-files=all','--',*dirs).strip(), 'new or modified upgrade/preinit files'
print('UNCHANGED pinned upgrade/preinit directories:', ', '.join(dirs))
for p in ('files/usr/libexec/jrccp-retention.sh','files/lib/upgrade/keep.d/98-jrccp-retention','files/etc/init.d/jrccp-retention'):
    assert not (root/p).exists() and not (root/p).is_symlink(),p
print('No custom retention helper introduced.')
