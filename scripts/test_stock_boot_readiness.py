#!/usr/bin/env python3
from stock_boot_readiness import boot_command, run_script
import pathlib,tempfile,os,subprocess,threading,time,shlex
with tempfile.TemporaryDirectory() as t:
    root=pathlib.Path(t); defaults=root/'etc/uci-defaults'; defaults.mkdir(parents=True); (root/'tmp').mkdir()
    argon=defaults/'30_luci-theme-argon'; vantage=defaults/'30_luci-theme-vantage'
    argon.touch(); vantage.touch()
    stub=root/'bin'; stub.mkdir()
    ubus=stub/'ubus'; ubus.write_text('#!/bin/sh\ntest -f "$STOCK_RPC" || exit 1\ncat "$STOCK_RPC"\nif [ -f "$STOCK_RPC.fail" ]; then exit 1; fi\n'); ubus.chmod(0o755)
    rpc=root/'rpc'; env={**os.environ,'PATH':str(stub)+':'+os.environ['PATH'],'STOCK_RPC':str(rpc)}
    for name,body in [('pidof','test "$1" = uhttpd && test ! -e "$STOCK_RPC.nohttp"'),
                      ('ip','test -e "$STOCK_RPC.nolo" || echo "1: lo: <LOOPBACK,UP,LOWER_UP>"')]:
        stub_cmd=stub/name; stub_cmd.write_text('#!/bin/sh\n'+body+'\n'); stub_cmd.chmod(0o755)
    def run(want):
        shell=shlex.split(os.getenv('STOCK_TEST_SHELL','sh')); attempts=int(os.getenv('STOCK_TEST_ATTEMPTS','4')); pause=float(os.getenv('STOCK_TEST_SLEEP','.05')); pause=int(pause) if pause.is_integer() else pause
        rc=subprocess.run([*shell,'-c',boot_command(str(root),attempts,pause)],env=env).returncode
        assert rc==want,(want,rc)
    run(1)
    rpc.write_text('luci.vantage\njrccp.multidial\n'); run(1) # RPC alone insufficient
    argon.unlink(); vantage.unlink(); (root/'sysupgrade.tgz').touch(); run(1); (root/'sysupgrade.tgz').unlink()
    rpc.unlink(); run(1)
    rpc.write_text('luci.vantage\n'); run(1)
    rpc.write_text('luci.vantage\njrccp.multidial\n'); fail=pathlib.Path(str(rpc)+'.fail'); fail.touch(); run(1); fail.unlink()
    argon.symlink_to(root/'missing'); run(1); argon.unlink()
    for suffix in ['.nolo','.nohttp']:
        missing=pathlib.Path(str(rpc)+suffix); missing.touch(); run(1); missing.unlink()
    rpc.unlink()
    def delayed(): time.sleep(.08); rpc.write_text('luci.vantage\njrccp.multidial\n')
    th=threading.Thread(target=delayed); th.start(); run(0); th.join()
    print('PASS 10 stock readiness scenarios')

    # Reproduce the actual transmitted bytes through a shell. A damaged transfer
    # must never execute even the first valid line of the partial script.
    class Wire:
        def __init__(self):
            self.commands=[]
        def sendline(self,line):
            assert len(line.encode('ascii'))<=400 and '\n' not in line
            self.commands.append(line)
        def expect(self,pattern,timeout):
            import re
            self.match=re.match('(0)','0')
    def check_wire(payload,expected,damage=False):
        wire=Wire()
        run_script(wire,'READY_VIRTIO_scsi',payload,420)
        if damage:
            wire.commands.pop(-2)
        wire.commands[0]=wire.commands[0].replace('/tmp/jrccp-ci.', './jrccp-ci.')
        proc=subprocess.run([*shlex.split(os.getenv('STOCK_TEST_SHELL','sh')),'-s'],
                            input='\n'.join(wire.commands)+'\n',cwd=root,
                            text=True,capture_output=True,timeout=20)
        assert proc.stdout.splitlines()[-1]==f'__JRCCP_READY_VIRTIO_scsi_RC_{expected}__',proc
        assert not list(root.glob('jrccp-ci.*'))
    marker=root/'should-never-run'
    check_wire(b': > should-never-run\n#'+b'x'*1024+b'\n',1,True)
    assert not marker.exists()
    check_wire(b"printf '%s\\n' 'test $ & \" \\ bytes'\n#"+bytes(range(128,256))+b'\n',0)
    check_wire(b'exit 7\n',7)
    print('PASS 3 serial transfer scenarios')
