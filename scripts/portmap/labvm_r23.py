import pathlib, pexpect, re
base=pathlib.Path(__file__).resolve().parent
def args(disk, ext, net):
    return ['-M','pc','-accel','tcg','-smp','2','-m','2048','-display','none','-serial','stdio','-monitor','none','-no-reboot','-drive',disk,*ext,*net]
def start(tag, argv):
    vm=pexpect.spawn('qemu-system-x86_64',argv,encoding='utf8',codec_errors='replace',timeout=240,echo=False)
    vm.logfile_read=(base/(tag+'.log')).open('w')
    try:
        vm.expect('Please press Enter to activate this console')
        vm.sendline('');vm.expect(r'root@[^:]*:[^\r\n]*#\s*')
    except Exception:
        end(vm);raise
    return vm
def cmd(vm,tag,command,timeout=120):
    def wire(c):
        return c+'; rc=$?; printf "\\n__R23_'+tag+'_%s__\\n" "$rc"'
    if len(wire(command))>500:
        from stock_boot_readiness import run_script
        run_script(vm,tag,command.encode('ascii'),timeout)
        return ''
    vm.sendline(wire(command))
    vm.expect(r'\r*\n__R23_'+tag+r'_(\d+)__\r*\n',timeout=timeout)
    assert vm.match.group(1)=='0',(tag,command,vm.before[-3000:])
    out=vm.before.replace('\r','')
    print(tag,'PASS',flush=True)
    return out
def end(vm):
    if vm.isalive():vm.terminate(force=True)
    vm.logfile_read.close()
