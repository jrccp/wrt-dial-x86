#!/usr/bin/env python3
"""Official exact Honk mock-eBPF control-plane + local synthetic DNS message test.
CI invocation is in isolated network namespace. No proof of real transparent interception.
"""
from pathlib import Path
import subprocess,sys,tempfile,time
from test_agh_no_fallback import Mock,port,query
HERE=Path(__file__).resolve().parent
BIN=Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='p0-honk-',dir=HERE) as tmp:
 d=Path(tmp);data=d/'data';data.mkdir();primary=Mock(True);listen=port();tproxy=port();http=port()
 cfg=f"""global {{
 wan_interface: lo
 log_level: info
 dial_mode: domain
 auto_config_kernel_parameter: false
 nfqueue_enable: false
 data_dir: '{data}'
 bootstrap_resolver: '127.0.0.1:{primary.port}'
 tproxy_port: {tproxy}
 tcp_check_url: 'http://127.0.0.1:{http}/'
 udp_check_dns: '127.0.0.1:{primary.port}'
}}
dns {{
 bind: '127.0.0.1:{listen}'
 upstream {{
  local: 'udp://127.0.0.1:{primary.port}'
 }}
 routing {{
  request {{
   fallback: local
  }}
  response {{
   fallback: accept
  }}
 }}
}}
routing {{
 dip(127.0.0.0/8) -> direct
 fallback: block
}}
experimental {{
 native_api {{
  enabled: false
 }}
}}
"""
 good=d/'good.dae';bad=d/'bad.dae';good.write_text(cfg);bad.write_text(cfg.replace('dip(127','ip(127'))
 try:
  fail=subprocess.run([str(BIN),'--mock-ebpf','-c',str(bad),'--data-dir',str(data)],capture_output=True,timeout=10)
  assert fail.returncode!=0 and b'unknown traffic predicate' in fail.stderr+fail.stdout
  log=d/'log'
  with log.open('w') as f:
   proc=subprocess.Popen([str(BIN),'--mock-ebpf','-c',str(good),'--data-dir',str(data)],stdout=f,stderr=subprocess.STDOUT)
   try:
    for _ in range(100):
     if 'Standalone DNS listener started' in log.read_text():break
     if proc.poll() is not None:raise RuntimeError(log.read_text())
     time.sleep(.1)
    result=[query(listen,f'p0-honk-{qt}.test',qt) for qt in (1,28)]
    assert result==[(0,1),(0,1)] and len(primary.calls)>=2,(result,log.read_text())
    print('Honk actual mock-control compiled route and local A/AAAA:',result,'mock DNS requests',len(primary.calls))
   finally:proc.terminate();proc.wait(10)
 finally:primary.close()
