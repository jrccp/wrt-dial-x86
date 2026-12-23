#!/usr/bin/env python3
from stock_boot_readiness import boot_command
import pathlib,tempfile,os,subprocess,threading,time,shlex
with tempfile.TemporaryDirectory() as t:
    root=pathlib.Path(t); defaults=root/'etc/uci-defaults'; defaults.mkdir(parents=True); (root/'tmp').mkdir()
    argon=defaults/'30_luci-theme-argon'; vantage=defaults/'30_luci-theme-vantage'
    argon.touch(); vantage.touch()
    stub=root/'bin'; stub.mkdir()
    ubus=stub/'ubus'; ubus.write_text('#!/bin/sh\ntest -f "$STOCK_RPC" || exit 1\ncat "$STOCK_RPC"\nif [ -f "$STOCK_RPC.fail" ]; then exit 1; fi\n'); ubus.chmod(0o755)
    rpc=root/'rpc'; env={**os.environ,'PATH':str(stub)+':'+os.environ['PATH'],'STOCK_RPC':str(rpc)}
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
    rpc.unlink()
    def delayed(): time.sleep(.08); rpc.write_text('luci.vantage\njrccp.multidial\n')
    th=threading.Thread(target=delayed); th.start(); run(0); th.join()
    print('PASS 8 stock readiness scenarios')
