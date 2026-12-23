#!/usr/bin/env python3
"""Isolated x86 P0 helper fixtures. All init/UCI/block commands are stubs."""
from pathlib import Path
import tempfile, subprocess, os
HERE=Path(__file__).resolve().parent
HELPER=HERE/'jrccp-retention-x86.sh'

def run(root, command, want=0):
    p=subprocess.run(['/bin/sh','-c',f'. "{HELPER}"; JRCCP_CLEANUP_SOURCE=1; . "{HERE/"retention-cleanup-x86.sh"}"; {command}'],cwd=HERE,
                     env={**os.environ,'R':str(root)},capture_output=True,text=True)
    assert p.returncode==want,(command,p.returncode,p.stdout,p.stderr)
    return p.stdout.strip()

def init(root,name,enabled):
    (root/'etc/init.d').mkdir(parents=True,exist_ok=True)
    (root/'state').mkdir(exist_ok=True)
    status=root/'state'/name;status.write_text('enabled' if enabled else 'disabled')
    p=root/'etc/init.d'/name
    p.write_text(f"""#!/bin/sh
case "$1" in
enabled) [ "$(cat '{status}')" = enabled ];;
enable|disable) printf '%sd' "$1" > '{status}';;
start|boot) echo invoked >> '{root}/unexpected-start'; exit 99;;
*) exit 2;;
esac
""")
    # printf '%sd' enable=>enabled; disable=>disabled.
    p.chmod(0o755)

def environment(root,values,uuid="1234-abcd"):
    (root/'etc/jrccp-retention').mkdir(parents=True,exist_ok=True)
    (root/'etc/uci-defaults').mkdir(parents=True,exist_ok=True)
    (root/'tmp').mkdir(exist_ok=True)
    (root/'sbin').mkdir(exist_ok=True)
    (root/'proc/self').mkdir(parents=True,exist_ok=True)
    (root/'mnt/data/docker').mkdir(parents=True,exist_ok=True)
    (root/'proc/self/mountinfo').write_text(f"33 1 0:1 / / rw - overlay overlay rw\n34 33 8:3 / /mnt/data rw - ext4 /dev/vda3 rw\n")
    p=root/'sbin/uci'
    p.write_text("#!/bin/sh\n[ \"$1\" = -q ] && [ \"$2\" = get ] || exit 2\ncase \"$3\" in\n"+
      "".join(f"'{k}') printf '%s\\n' '{v}' ;;\n" for k,v in values.items())+"*) exit 1;;\nesac\n")
    p.chmod(0o755)
    p=root/'sbin/block'
    p.write_text(f"#!/bin/sh\n[ \"$1\" = info ] && [ \"$2\" = /dev/vda3 ] || exit 2\nprintf '%s\\n' '/dev/vda3: UUID=\"{uuid}\" TYPE=\"ext4\"'\n")
    p.chmod(0o755)

def test():
    count=0
    def ok(name):
        nonlocal count
        count+=1; print("PASS",name)
    with tempfile.TemporaryDirectory(prefix="p0-x86-fixture-",dir=HERE) as d:
        base=Path(d);old=base/'old';new=base/'new';old.mkdir();new.mkdir()
        vals={'dockerd.globals.data_root':'/mnt/data/docker/','dae.config.enabled':'0','honk.config.enabled':'1','adguardhome.config.enabled':'0'}
        environment(old,vals);environment(new,vals)
        for name,b in [('network',True),('firewall',False),('dae',True),('honk',True),('adguardhome',False),('dockerd',True),('mwan3',False)]:
            init(old,name,b);init(new,name,False if b else True)
        manifest=old/'etc/jrccp-retention/service-intent.v1'
        manifest.write_text(run(old,'jrccp_capture_manifest "$R" x86-64-generic')+'\n')
        run(old,'jrccp_validate_manifest "$R/etc/jrccp-retention/service-intent.v1" x86-64-generic')
        ok('strict x86 service manifest full whitelist')
        run(old,'jrccp_validate_manifest "$R/etc/jrccp-retention/service-intent.v1" wrong-board',1)
        ok('wrong board refused')
        data=old/'etc/jrccp-retention/docker-data-intent.v1'
        data.write_text(run(old,'jrccp_x86_capture_docker_data "$R"'))
        run(old,'jrccp_x86_validate_docker_data "$R/etc/jrccp-retention/docker-data-intent.v1"')
        ok('external mount identity captured')
        for f in (manifest,data):
            (new/'etc/jrccp-retention'/f.name).write_bytes(f.read_bytes())
        (new/'tmp/jrccp-core-archive-ok.v1').write_text('1\n')
        (new/'etc/uci-defaults/10_disable_services').write_text('/etc/init.d/firewall disable\n/etc/init.d/adguardhome disable\n/etc/init.d/mwan3 disable\nexit 0\n')
        run(new,'jrccp_x86_apply_plan "$R" x86-64-generic preinit')
        assert (new/'state/network').read_text()=='enabled'; assert (new/'state/firewall').read_text()=='disabled'
        ok('positive core + explicit negative restored before rcS')
        assert (new/'state/dae').read_text()=='enabled'
        ok('explicit standby DAE rc link restored with UCI disabled')
        assert (new/'state/honk').read_text()=='disabled'
        assert 'honk enabled pending-verified-restore-off' in (new/'etc/jrccp-retention/last-service-plan.v1').read_text()
        ok('active unvalidated Honk held off; intent retained')
        assert (new/'state/dockerd').read_text()=='enabled'
        ok('Docker enabled link conditional on valid data-identity record')
        assert (new/'state/adguardhome').read_text()=='disabled'
        assert (new/'state/mwan3').read_text()=='disabled'
        ok('explicit AGH + MWAN3 disabled restored')
        assert not (new/'unexpected-start').exists()
        ok('no service start by restore helper')
        run(new,'jrccp_x86_docker_guard "$R"')
        ok('Docker actual UUID and data path matched')
        environment(new,vals,uuid='DIFFERENT')
        run(new,'jrccp_x86_docker_guard "$R"',1)
        ok('wrong volume UUID refused')
        (new/'proc/self/mountinfo').write_text('33 1 0:1 / / rw - overlay overlay rw\n')
        run(new,'jrccp_x86_docker_guard "$R"',1)
        ok('disk absent and root fallback refused')
        environment(new,{**vals,'dockerd.globals.alt_config_file':'/etc/docker/daemon.json'})
        run(new,'jrccp_x86_docker_guard "$R"',1)
        ok('unvalidated alternate data-root refused')
        environment(new,vals)
        (new/'etc/jrccp-retention/docker-data-intent.v1').unlink()
        run(new,'jrccp_x86_docker_guard "$R"',1)
        ok('missing restored data identity refuses Docker start')
        (new/'etc/jrccp-retention/docker-data-intent.v1').write_bytes(data.read_bytes())
        run(new,'jrccp_x86_apply_plan "$R" x86-64-generic final')
        assert (new/'etc/jrccp-retention/service-plan-applied.v1').read_text().strip()=='applied'
        # User manual post-restore state change must not be overwritten next boot.
        (new/'state/dae').write_text('disabled')
        run(new,'jrccp_x86_apply_plan "$R" x86-64-generic final')
        assert (new/'state/dae').read_text()=='disabled'
        ok('second boot does not reapply stale intent')
        # The common parser cannot use negative-list absence as positive.
        (new/'etc/jrccp-retention/service-plan-applied.v1').unlink()
        (new/'etc/jrccp-retention/service-intent.v1').unlink()
        (new/'state/dae').write_text('enabled')
        run(new,'jrccp_x86_apply_plan "$R" x86-64-generic preinit')
        assert (new/'state/dae').read_text()=='disabled'
        ok('legacy disabled-only archive has no positive inference')
        # Archive evidence for exact required new core data paths.
        run(new,'''jrccp_x86_archive_core_ok 'etc/config/network
etc/config/firewall
etc/config/dhcp
etc/config/system' ''')
        run(new,'''jrccp_x86_archive_core_ok 'etc/config/network
etc/config/dhcp
etc/config/system' ''',1)
        ok('core archive incomplete refused')
        # Restore a complete manifest, but a stale symlink proof is never trusted.
        (new/'etc/jrccp-retention/service-intent.v1').write_bytes(manifest.read_bytes())
        stale=new/'tmp/jrccp-core-archive-ok.v1'
        stale.unlink()
        (new/'tmp/fake-proof').write_text('1\n')
        stale.symlink_to(new/'tmp/fake-proof')
        (new/'state/network').write_text('disabled')
        run(new,'jrccp_x86_apply_plan "$R" x86-64-generic preinit')
        assert (new/'state/network').read_text()=='disabled'
        ok('symlink core-evidence never grants positive restore')
        stale.unlink()
        stale.write_text('1\n')
        state_marker=new/'etc/jrccp-retention/service-plan-applied.v1'
        (new/'tmp/fake-applied').write_text('applied\n')
        state_marker.symlink_to(new/'tmp/fake-applied')
        (new/'state/firewall').write_text('enabled')
        run(new,'jrccp_x86_apply_plan "$R" x86-64-generic preinit')
        assert (new/'state/firewall').read_text()=='disabled'
        ok('symlink applied marker does not suppress explicit negative')
        state_marker.unlink()
        # Retained absent/disabled Docker is not allowed to silently make an empty datastore.
        (new/'etc/jrccp-retention/docker-data-intent.v1').unlink()
        (new/'etc/jrccp-retention/last-service-plan.v1').write_text('dockerd disabled disable\n')
        run(new,'jrccp_x86_docker_guard "$R"',1)
        ok('retained disabled Docker has no accidental empty-data start')
        # Docker state record must not be duplicated from a stale keep list.
        out=run(new,'''printf '%s\\n' /etc/config/network /etc/jrccp-retention/docker-data-intent.v1 /etc/rc.d/S99dockerd | jrccp_filter_backup_list''')
        assert out=='/etc/config/network',out
        ok('future backup excludes stale data identity and old startup links')
        # Backup coverage validates explicitly referenced custom paths, not just UCI.
        covered=['/etc/config/network','/etc/config/firewall','/etc/config/dhcp','/etc/config/system',
                 '/etc/custom/dae.conf','/etc/honk/config.dae','/etc/honk/data/state/honk.db',
                 '/etc/custom/agh.yaml','/etc/custom/agh.crt']
        for path in covered:
            f=new/path.lstrip('/');f.parent.mkdir(parents=True,exist_ok=True);f.write_text('synthetic')
        custom={**vals,'dae.config.config_file':'/etc/custom/dae.conf',
                'honk.config.config_file':'/etc/honk/config.dae','honk.config.store':'db',
                'honk.config.data_dir':'/etc/honk/data','adguardhome.config.config_file':'/etc/custom/agh.yaml',
                'adguardhome.config.jail_mount':'/etc/custom/agh.crt'}
        environment(new,custom)
        listing=new/'tmp/backup-list'
        def listed(items):listing.write_text('\n'.join(items)+'\n')
        listed(covered)
        run(new,'jrccp_x86_check_backup_coverage "$R" "$R/tmp/backup-list"')
        ok('complete local config/DB/cert backup coverage')
        for omitted in ('/etc/config/network','/etc/custom/dae.conf','/etc/honk/data/state/honk.db','/etc/custom/agh.crt'):
            listed([p for p in covered if p!=omitted])
            run(new,'jrccp_x86_check_backup_coverage "$R" "$R/tmp/backup-list"',1)
            ok('incomplete coverage refused: '+omitted)
        listed(covered)
        (new/'etc/honk/data/state/honk.db').unlink()
        run(new,'jrccp_x86_check_backup_coverage "$R" "$R/tmp/backup-list"',1)
        ok('missing active DB refused instead of importing empty')
        (new/'etc/honk/data/state/honk.db').write_text('synthetic')
        (new/'etc/custom/dae.conf').unlink()
        (new/'etc/custom/dae.conf').symlink_to(new/'etc/custom/agh.yaml')
        run(new,'jrccp_x86_check_backup_coverage "$R" "$R/tmp/backup-list"',1)
        ok('symlink config cannot claim direct backup coverage')
        import io, tarfile
        safe=[("etc/config/"+n,"file") for n in ("network","firewall","dhcp","system")]
        safe += [("etc","dir"),("etc/config","dir"),("etc/config","dir"),
                 ("etc/uci-defaults/10_disable_services","file"),
                 ("etc/jrccp-retention/service-intent.v1","file")]
        cases=[
            ("valid",safe,0),("old-init",safe+[("etc/init.d/boot","file")],1),
            ("old-uci",safe+[("etc/uci-defaults/99_fake","file")],1),
            ("old-rpcd",safe+[("usr/share/rpcd/old.uc","file")],1),
            ("old-state",safe+[("etc/jrccp-retention/boot-state.v1","file")],1),
            ("symlink",safe+[("etc/config/link","link")],1),
            ("hardlink",safe+[("etc/config/link","hard")],1),
            ("old-core",safe+[("usr/libexec/jrccp-retention.sh","file")],1),
            ("old-pkg-geo",safe+[("usr/share/v2ray/geosite.dat","file")],1),
            ("old-pkg-feed",safe+[("etc/apk/repositories.d/distfeeds.list","file")],1),
            ("old-pkg-ppp-hook",safe+[("etc/ppp/ip-up","file")],1),
            ("old-profile-hook",safe+[("etc/profile.d/old.sh","file")],1),
            ("duplicate",safe+[("etc/config/network","file")],1),
            ("missing-core",safe[1:],1),("path-escape",safe+[("../other","file")],1),
            ("parent-collision",safe+[("etc/config/network/child","file")],1),
            ("absolute",safe+[("/etc/invalid","file")],1),
            ("newline",safe+[("etc/config/bad\nname","file")],1)]
        archive=new/'archive.tar.gz'
        for label,members,want in cases:
            with tarfile.open(archive,'w:gz') as tar:
                for name,typ in members:
                    i=tarfile.TarInfo(name);i.mode=0o600
                    if typ=='file':
                        b=b'fixture\n';i.size=len(b);tar.addfile(i,io.BytesIO(b))
                    else:
                        i.type={"dir":tarfile.DIRTYPE,"link":tarfile.SYMTYPE,"hard":tarfile.LNKTYPE}[typ]
                        i.linkname='/etc/config/network' if typ!='dir' else ''
                        tar.addfile(i)
            run(new,'jrccp_validate_archive "$R/archive.tar.gz" gzip',want)
            ok('archive '+label)
        # persistent reject blocks both owner state changes and fresh factory detection
        run(new,'jrccp_x86_reject_restore "$R"')
        assert (new/'state/network').read_text()=='disabled'
        assert (new/'state/dockerd').read_text()=='disabled'
        assert run(new,'jrccp_boot_prepare "$R"; printf "%s" "$JRCCP_BOOT_MODE"')=='rejected'
        (new/'tmp/jrccp-preinit-class.v1').unlink()
        assert run(new,'jrccp_boot_prepare "$R"; printf "%s" "$JRCCP_BOOT_MODE"')=='rejected'
        ok('rejected archive survives new boot without default WAN/DNS')
        for legacy,expected in [({},0),({'daede.config.active_backend':'dae','daed.config.enabled':'0'},0),
            ({'daede.config.active_backend':'daed'},1),({'daed_luci.config.active_backend':'daed'},1),
            ({'daed.config.enabled':'true'},1),({'daede.config.active_backend':'unknown'},1)]:
            environment(new,legacy)
            run(new,'jrccp_x86_legacy_backend_ok "$R"',expected)
            ok('legacy backend gate '+str(legacy))
        # Actual pinned Argon theme stores user assets under wwW; allow exact data paths only.
        import hashlib, struct, zlib
        def chunk(tag,b):return struct.pack('!I',len(b))+tag+b+struct.pack('!I',zlib.crc32(tag+b)&0xffffffff)
        png=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',16,16,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+b'\xff\0\0'*16)*16))+chunk(b'IEND',b'')
        sha=hashlib.sha256(png).hexdigest()
        bg='www/luci-static/argon/background/'
        branding='www/luci-static/argon/branding/'
        def theme_archive(name,extra,expected):
            file=new/name
            with tarfile.open(file,'w:gz') as tar:
                for path,kind in safe:
                    i=tarfile.TarInfo(path);i.mode=0o600
                    if kind=='dir':i.type=tarfile.DIRTYPE;tar.addfile(i)
                    else:
                        data=b'/etc/init.d/honk disable\nexit 0\n' if path.endswith('10_disable_services') else b'synthetic\n'
                        i.size=len(data);tar.addfile(i,io.BytesIO(data))
                for path,data in extra:
                    i=tarfile.TarInfo(path);i.mode=0o644
                    if data is None:i.type=tarfile.DIRTYPE;i.mode=0o755;tar.addfile(i)
                    else:i.size=len(data);tar.addfile(i,io.BytesIO(data))
            run(new,f'jrccp_validate_archive "$R/{name}" gzip',expected)
            return file
        dirs=[(n,None) for n in ('www','www/luci-static','www/luci-static/argon',bg.rstrip('/'),branding.rstrip('/'))]
        image=branding+'image-'+sha+'.png'
        manifest=branding+'image-'+sha+'.webmanifest'
        state=branding+'current.json'
        manifest_data=('{"name":"OpenWrt","display":"standalone","icons":[{"src":"image-'+sha+'.png","sizes":"16x16","type":"image/png"}]}\n').encode()
        state_data=('{"favicon":"image-'+sha+'.png","logo":""}\n').encode()
        extra=dirs+[(bg+'fixture.PNG',png),(image,png),(manifest,manifest_data),(state,state_data),(bg+'README.md',b'old package docs')]
        valid_theme=theme_archive('argon.tgz',extra,0)
        ok('valid Argon real PNG, branded hash, current.json, webmanifest, stock dirs and legacy README')
        for label,path,data in [('arbitrary-www','www/index.html',b'old'),
          ('javascript',bg+'fixture.js',b'bad'),('svg',bg+'fixture.svg',b'bad'),
          ('nested',bg+'sub/fixture.png',png),('fake-png',bg+'fake.png',b'<html>'),
          ('wrong-brand-hash',branding+'image-'+'0'*64+'.png',png),
          ('malformed-json',state,b'{"logo":"https://invalid.example/"}\n'),
          ('malformed-manifest',manifest,b'{"start_url":"https://invalid.example/"}\n')]:
            theme_archive('badtheme.tgz',dirs+[(path,data)],1)
            ok('reject Argon '+label)
        dst=new/'theme-restore';dst.mkdir()
        run(new,'jrccp_extract_restore "$R/argon.tgz" gzip "$R/theme-restore"')
        assert (dst/bg/'fixture.PNG').read_bytes()==png and (dst/image).read_bytes()==png
        assert not (dst/bg/'README.md').exists()
        ok('old immutable README not extracted; media retained byte-identical')
        inputs=[bg+'fixture.PNG',image,manifest,state]
        listing='\n'.join('/'+p for p in inputs+[bg+'README.md','www/index.html','etc/init.d/boot'])
        out=run(new,'printf "%s\n" "'+listing+'" | jrccp_filter_backup_list')
        assert out.splitlines()==['/'+p for p in inputs],out
        ok('source backup selection retains only exact Argon data paths')
        # Archive is retained byte-identically; stale script kept until explicit operator evidence.
        recovery=new/'etc/jrccp-retention/recovery'
        (new/'etc/uci-defaults/10_disable_services').write_text('/etc/init.d/honk disable\nexit 0\n')
        run(new,'jrccp_x86_stash_legacy_default "$R"')
        assert not (new/'etc/uci-defaults/10_disable_services').exists()
        digest=hashlib.sha256(valid_theme.read_bytes()).hexdigest()
        run(new,'jrccp_x86_preserve_archive "$R" "$R/argon.tgz" gzip')
        archive=recovery/f'restore-{digest}.tgz'
        assert archive.exists() and hashlib.sha256(archive.read_bytes()).hexdigest()==digest
        assert not valid_theme.exists()
        stale=list(recovery.glob('legacy-default-*.txt'));assert len(stale)==1
        ok('validated restore archive moved to protected retained recovery, stale script not live')
        proof=new/'operator-proof'
        proof.write_text('synthetic incomplete attestation\n')
        run(new,'jrccp_x86_cleanup_verified "$R" "$R/operator-proof"',1)
        assert stale[0].exists() and archive.exists()
        ok('incomplete verification never cleans any rollback archive/stale script')
        proof.write_text('\n'.join(['jrccp-p0-cleanup-v1',f'archive_sha256={digest}','config=verified','data=verified','dns=verified','services=verified','docker=verified','reboots=2'])+'\n')
        (new/'etc/jrccp-retention/boot-state.v1').write_text('completed\n')
        (new/'tmp/jrccp-boot-mode.v1').write_text('retained\n')
        run(new,'jrccp_x86_cleanup_verified "$R" "$R/operator-proof"',1)
        assert stale[0].exists()
        ok('even synthetic complete operator proof requires second normal boot')
        (new/'tmp/jrccp-boot-mode.v1').write_text('normal\n')
        run(new,'jrccp_x86_cleanup_verified "$R" "$R/operator-proof"')
        assert not stale[0].exists() and archive.exists() and len(list(recovery.glob('cleanup-audit-*.v1')))==1
        assert hashlib.sha256(archive.read_bytes()).hexdigest()==digest
        ok('explicit mock proof cleans only archived duplicate generated script, keeps rollback archive')
        run(new,'jrccp_x86_verify_recovery_offload "$R"',1)
        ok('next upgrade refuses unique prior recovery archive')
        environment(new,{})
        external=new/'mnt/data/rollback.tgz';external.write_bytes(archive.read_bytes())
        (recovery/'offload.v1').write_text(f'{digest} /mnt/data/rollback.tgz\n')
        run(new,'jrccp_x86_verify_recovery_offload "$R"')
        ok('prior recovery archive verified byte-identical separate mounted volume')
        external.write_bytes(b'corrupt')
        run(new,'jrccp_x86_verify_recovery_offload "$R"',1)
        ok('offload checksum mismatch refuses next upgrade')
        run(new,'jrccp_x86_cleanup_offloaded_archive "$R" "$R/operator-proof"',1)
        assert archive.exists() and external.exists()
        ok('offload corruption forbids local duplicate cleanup')
        external.write_bytes(archive.read_bytes())
        run(new,'jrccp_x86_cleanup_offloaded_archive "$R" "$R/operator-proof"')
        assert not archive.exists() and hashlib.sha256(external.read_bytes()).hexdigest()==digest
        assert len(list(recovery.glob('offload-cleanup-*.v1')))==1
        ok('explicit verified cleanup drops local archive duplicate only, external rollback preserved')
    print(f'TOTAL {count} synthetic helper cases PASS; no actual VM/upgrade/service run.')
if __name__=='__main__': test()
