#!/usr/bin/env python3
"""Offline private migration export for source-era dae-wing schema.
Operate only on a stopped isolated copy, never the live DB. Writes 0600 files locally.
No network, no credential output, no automatic daemon/service or config mutation.
"""
import argparse, hashlib, json, os, re, shutil, sqlite3, stat, subprocess, sys
from pathlib import Path

def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def save(p,b):
 with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as f:
  f.write(b)
def export(src,out,dae=None,reviewed=None):
 if src.name!='wing.db' or not src.is_file() or src.is_symlink():raise ValueError('expected local stopped wing.db copy')
 os.umask(0o077)
 out.mkdir(mode=0o700)  # no overwrite; keeps original snapshot even on failure
 raw=out/'snapshot';raw.mkdir(mode=0o700)
 source_files=[src,Path(str(src)+'-wal'),Path(str(src)+'-shm')]
 present=[p for p in source_files if p.exists() or p.is_symlink()]
 if any(p.is_symlink() or not p.is_file() for p in present):raise ValueError('non-regular SQLite component')
 before={p.name:sha(p) for p in present}
 for p in present:shutil.copyfile(p,raw/p.name)
 after={p.name:sha(p) for p in source_files if p.exists()}
 if before!=after or before!={p.name:sha(p) for p in raw.iterdir()}:raise ValueError('snapshot changed; stop source and make a new copy')
 save(out/'snapshot.sha256',(''.join(f'{v}  {k}\n' for k,v in sorted(before.items()))).encode())
 # Query a separate disposable work copy; SQLite WAL/SHM handling may write in that directory.
 db=out/'query-copy';db.mkdir(mode=0o700)
 for p in raw.iterdir():shutil.copyfile(p,db/p.name)
 c=sqlite3.connect((db/'wing.db').as_uri()+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
 try:
  c.execute('PRAGMA query_only=ON')
  if c.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('SQLite integrity check failed')
  # Table/column names from pinned public dae-wing source, not inferred from private contents.
  sysrows=c.execute('SELECT running_config_id,running_config_version,running_dns_id,running_dns_version,running_routing_id,running_routing_version,running_group_version_sum,running_group_ids FROM systems').fetchall()
  if len(sysrows)!=1:raise ValueError('unknown/multiple system records')
  state=dict(sysrows[0]);sections=[]
  for typ,table,col in [('config','configs','global'),('dns','dns','dns'),('routing','routings','routing')]:
   selected=c.execute(f'SELECT id,version,{col} AS part FROM {table} WHERE selected=1').fetchall()
   if len(selected)!=1:raise ValueError('ambiguous selected sections')
   row=selected[0]
   if row['id']!=state[f'running_{typ}_id'] or row['version']!=state[f'running_{typ}_version']:
    raise ValueError('selected/running revision mismatch: requires owner decision')
   part=row['part']
   if not isinstance(part,str) or not re.match(r'^\s*'+col+r'\s*\{',part) or not part.strip().endswith('}'):
    raise ValueError('unexpected legacy section format')
   save(out/f'{col}.dae',part.encode())
   sections.append(part)
  groups=[dict(x) for x in c.execute('SELECT id,name,policy,version FROM groups')]
  group_ids=set()
  for v in state['running_group_ids'].split(','):
   if v:
    if not re.fullmatch('[0-9a-fA-F]+',v):raise ValueError('invalid recorded group id')
    group_ids.add(int(v,16))
  livegroups=[g for g in groups if g['id'] in group_ids]
  if len(livegroups)!=len(group_ids) or sum(g['version'] for g in livegroups)!=state['running_group_version_sum']:
   raise ValueError('group versions changed after last running configuration')
  # Records contain secrets; never print them. Export exact private local mapping.
  tables={}
  for table in ('group_nodes','group_subscriptions','group_policy_params','nodes','subscriptions'):
   tables[table]=[dict(x) for x in c.execute(f'SELECT * FROM {table}')]
  tables['groups']=groups
  save(out/'private-mapping.json',json.dumps(tables,ensure_ascii=False,indent=2,default=str).encode())
  save(out/'selected-versions.json',json.dumps(state,indent=2).encode())
  if reviewed is not None:
   if dae is None or reviewed.is_symlink() or not reviewed.is_file():raise ValueError('reviewed group/node mapping and DAE binary required')
   mapped=reviewed.read_text()
   # Do not claim automated conversion of old group/subscription policy semantics.
   # New verified config must be an operator-reviewed reconstruction, validated by actual new parser.
   candidate=out/'candidate-not-activated.dae'
   save(candidate,('\n'.join(sections)+'\n'+mapped+'\n').encode())
   result=subprocess.run([str(dae.resolve()),'validate','-c',str(candidate)],capture_output=True)
   save(out/'private-parser.log',result.stdout+result.stderr)
   if result.returncode:raise ValueError('new DAE parser rejected candidate; local diagnostic retained')
 finally:c.close()
 # No automatic cleanup: database copies and prior versions retained for privacy-safe review and rollback.
 print('Private export prepared. No activation; operator must verify new rules, DNS traffic, services, reboot and rollback.')
def main():
 p=argparse.ArgumentParser();p.add_argument('--stopped-snapshot',action='store_true',required=True);p.add_argument('--db',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--dae',type=Path);p.add_argument('--reviewed-groups-nodes',type=Path)
 a=p.parse_args()
 try:export(a.db.absolute(),a.out.absolute(),a.dae,a.reviewed_groups_nodes)
 except (ValueError,sqlite3.Error,OSError) as e:
  # sqlite error contains schema identifiers only; do not log raw row values.
  print('Blocked: '+str(e).splitlines()[0],file=sys.stderr);sys.exit(1)
if __name__=='__main__':main()
