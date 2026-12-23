#!/usr/bin/env python3
from pathlib import Path
import sqlite3,tempfile,subprocess,sys,hashlib,os
HERE=Path(__file__).resolve().parent
DAE=Path(sys.argv[1]).resolve()
EXPORT=HERE/'legacy-daed-export.py'
def fixture(db,bad=''):
 c=sqlite3.connect(db)
 c.executescript('''
CREATE TABLE systems(running_config_id INT,running_config_version INT,running_dns_id INT,running_dns_version INT,running_routing_id INT,running_routing_version INT,running_group_version_sum INT,running_group_ids TEXT);
INSERT INTO systems VALUES(1,3,1,4,1,5,0,'');
CREATE TABLE configs(id INT,version INT,selected INT,global TEXT);
CREATE TABLE dns(id INT,version INT,selected INT,dns TEXT);
CREATE TABLE routings(id INT,version INT,selected INT,routing TEXT);
CREATE TABLE groups(id INT,name TEXT,policy TEXT,version INT);
CREATE TABLE group_nodes(group_id INT,node_id INT);
CREATE TABLE group_subscriptions(group_id INT,subscription_id INT,name_filter_regex TEXT);
CREATE TABLE group_policy_params(group_id INT,key TEXT,value TEXT);
CREATE TABLE nodes(id INT,name TEXT,link TEXT,subscription_id INT);
CREATE TABLE subscriptions(id INT,link TEXT,tag TEXT,cron_exp TEXT,cron_enable INT);
''')
 c.execute('INSERT INTO configs VALUES(1,3,1,?)',("global {\n auto_config_kernel_parameter: false\n wan_interface: lo\n fallback_resolver: '127.0.0.1:19953'\n}",))
 c.execute('INSERT INTO dns VALUES(1,4,1,?)',("dns {\n bind: '127.0.0.1:19053'\n upstream {\n local: 'udp://127.0.0.1:19953'\n }\n routing {\n request {\n fallback: local\n }\n }\n}",))
 c.execute('INSERT INTO routings VALUES(1,5,1,?)',('routing {\n fallback: no_such_group\n}' if bad=='parser' else 'routing {\n fallback: block\n}',))
 if bad=='version':c.execute('UPDATE configs SET version=4')
 if bad=='duplicate':c.execute('INSERT INTO configs SELECT 2,version,selected,global FROM configs')
 if bad=='group':c.execute("UPDATE systems SET running_group_ids='a',running_group_version_sum=4")
 if bad=='schema':c.execute('DROP TABLE group_nodes')
 c.commit();c.close()
for bad in ('','version','duplicate','group','parser','schema'):
 with tempfile.TemporaryDirectory(prefix='legacy-schema-',dir=HERE) as d:
  root=Path(d);db=root/'wing.db';fixture(db,bad)
  gs=root/'reviewed.dae';gs.write_text('group {}\nnode {}\nsubscription {}\n')
  digest=hashlib.sha256(db.read_bytes()).digest();out=root/'out'
  p=subprocess.run([sys.executable,str(EXPORT),'--stopped-snapshot','--db',str(db),'--out',str(out),'--dae',str(DAE),'--reviewed-groups-nodes',str(gs)],capture_output=True,text=True)
  assert (p.returncode==0)==(not bad),(bad,p.stdout,p.stderr)
  assert hashlib.sha256(db.read_bytes()).digest()==digest
  assert (out/'snapshot'/'wing.db').is_file()
  if not bad:
   for part in ['global.dae','dns.dae','routing.dae','private-mapping.json','candidate-not-activated.dae','private-parser.log']:
    f=out/part;assert f.is_file() and f.stat().st_mode&0o777==0o600
  if bad=='parser':assert 'outbound' in (out/'private-parser.log').read_text()
  print('PASS legacy extraction:',bad or 'schema-exact, version-match, actual DAE parser')
