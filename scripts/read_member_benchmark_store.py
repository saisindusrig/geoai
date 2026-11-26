"""Independent exact-row readback of only the newly disposable PostgreSQL trial."""
import json,sys,hashlib,os,uuid
from pathlib import Path
repo=Path(__file__).resolve().parents[1]
root=repo/'.local-development/synthetic_20261027b0000001'
site=repo/'backend/.venv/Lib/site-packages'
sys.path.insert(0,str(site))
cantilever='--cantilever' in sys.argv
trial=root/('cantilever-benchmark' if cantilever else 'member-benchmark')
f=json.loads((trial/'fixture.json').read_text(encoding='utf-8-sig'))
configuration=json.loads((root/'postgres-runtime.json').read_text())
url=configuration['database_url']
import re
if not re.fullmatch(r'postgresql\+psycopg2://struvocivil_app_20261027b0000001:[a-f0-9]{64}@127\.0\.0\.1:5547/struvocivil_20261027b0000001',url):raise RuntimeError('Exact disposable PostgreSQL target required')
def audit(event,args):
 if event=='sqlite3.connect' or event in ('subprocess.Popen','os.system'):raise PermissionError('No SQLite or native child')
 if event=='open' and not isinstance(args[0],int):
  p=Path(args[0]).resolve();writing=bool(args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
  if p.name.startswith('.env') or not (p.is_relative_to(root) or not writing and (p.is_relative_to(site) or p.is_relative_to(Path(sys.base_prefix)))):raise PermissionError('Non-trial file access denied')
sys.addaudithook(audit)
import psycopg2
with psycopg2.connect(url.replace('postgresql+psycopg2:','postgresql:',1),connect_timeout=5) as connection:
 connection.set_session(readonly=True)
 with connection.cursor() as cursor:
  cursor.execute('SELECT current_database(),current_user,host(inet_server_addr()),inet_server_port()')
  if cursor.fetchone()!=('struvocivil_20261027b0000001','struvocivil_app_20261027b0000001','127.0.0.1',5547):raise RuntimeError('Wrong SQL server/role')
  cursor.execute('SELECT project_id,model_revision_id,status,result_json FROM engineering_analyses WHERE id=%s AND project_id=%s',(f['analysisId'],f['projectId']))
  row=cursor.fetchone()
  if not row or row[:3]!=(f['projectId'],f['revisionId'],'VERIFIED'):raise RuntimeError('Saved analysis identity/status mismatch')
  body=row[3]
  cursor.execute('SELECT document_json FROM model_revisions WHERE id=%s AND project_id=%s AND design_scenario_id=%s',(f['revisionId'],f['projectId'],f['scenarioId']))
  document=cursor.fetchone()[0]
digest=lambda v:hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
if digest(document)!=body['model_document_sha256'] or body['scenario_id']!=f['scenarioId']:raise RuntimeError('Saved document/scenario digest mismatch')
actual=json.loads((trial/'saved-frame-report-raw.json').read_text())
# Preserve raw HTTP bytes: JavaScript JSON reserialization can round large
# prerequisite stiffness coefficients, so it is not a lossless evidence receipt.
if body!=actual['evidence'] or digest(body)!=actual['result_sha256']:raise RuntimeError('Raw HTTP report and SQL record differ')
run=str(uuid.UUID(body['run_id']))
folder=root/'member-benchmark/artifacts/opensees-benchmark'/run
def rows(name):return {int(parts[0]):[float(v) for v in parts[1:]] for parts in (line.split() for line in (folder/name).read_text().splitlines())}
nodes=rows('nodes.tsv');reactions=rows('reactions.tsv')
if any(nodes[n['id']]!=n['displacement_m'] for n in body['nodes']):raise RuntimeError('Raw solver node output differs from persisted SI result')
if any(reactions[r['node']]!=[r['fx_n'],r['fy_n'],r['moment_nm']] for r in body['reactions']):raise RuntimeError('Raw solver reactions differ from persisted result')
native_manifest=json.loads((folder/'manifest.json').read_text())
if digest(native_manifest)!=digest(body):raise RuntimeError('Immutable run manifest and SQL evidence disagree')
if cantilever:
 E=200e9;I=.2*.2**3/12;L=3.;P=1000.;checks=[]
 def check_value(name,actual,expected,absolute):checks.append(dict(name=name,actual=actual,expected=expected,absolute_error=abs(actual-expected),absolute_tolerance=absolute,relative_tolerance=1e-7,passed=abs(actual-expected)<=absolute+1e-7*abs(expected)))
 for n in body['nodes']:
  x=n['position_m'][0]
  for name,a,b in [('East m',n['displacement_m'][0],0),('Up m',n['displacement_m'][1],-P*x*x*(3*L-x)/(6*E*I)),('rotation rad',n['displacement_m'][2],-P*x*(2*L-x)/(2*E*I))]:check_value(f"node {n['id']} {name}",a,b,1e-10)
 for r in body['reactions']:
  for name,expected in [('fx_n',0),('fy_n',P),('moment_nm',P*L)]:check_value(name,r[name],expected,1e-6)
 for element in body['elements']:
  if element['component_id']!=f['componentId']:raise RuntimeError('Stored beam identity mismatch')
  for index,s in enumerate(element['samples']):
   x=s['position_m'][0]
   for name,a,b,tol in [('East m',s['displacement_m'][0],0,1e-10),('Up m',s['displacement_m'][1],-P*x*x*(3*L-x)/(6*E*I),1e-10),('moment Nm',s['moment_nm'],-P*(L-x),1e-6),('shear N',s['shear_n'],P,1e-6),('axial N',s['axial_n'],0,1e-6)]:check_value(f"element {element['id']} sample {index} {name}",a,b,tol)
 analytical=dict(method='Closed-form cantilever mechanics, independent of production FE assembly',comparisons=checks,passed=all(c['passed'] for c in checks))
 (trial/'analytical-comparison-python.json').write_text(json.dumps(analytical,indent=2))
 if not analytical['passed']:raise RuntimeError('Stored cantilever response differs from closed form')
 receipt=dict(status='PASS',project_id=f['projectId'],scenario_id=f['scenarioId'],model_revision_id=f['revisionId'],analysis_id=f['analysisId'],run_id=run,document_sha256=digest(document),result_sha256=digest(body),checks=['Exact disposable PostgreSQL/runtime role','SQL/HTTP/native manifest complete equality','Raw solver nodes and reactions match persisted SI values','Exact beam/scenario/revision/document binding','All stored values independently checked against closed-form mechanics'])
 (trial/'store-readback.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt,indent=2));raise SystemExit(0)
# Separate closed-form slope-deflection reference, not production FE assembly.
E=200e9;A=.2*.2;I=.2*.2**3/12;L=4.;H=3.;P=20000.;EI=E*I
kv=E*A/H+24*EI/L**3;kb=6*EI/L-(12*EI/L**2)**2/kv
ratio=-(6*EI/H**2)/(4*EI/H+kb)
delta=(P/2)/(12*EI/H**3+6*EI/H**2*ratio);theta=ratio*delta;v=-(12*EI/L**2)*theta/kv
mb=6*EI/H**2*delta+2*EI/H*theta;mt=6*EI/H**2*delta+4*EI/H*theta
by_node={n['id']:n['displacement_m'] for n in body['nodes']};by_support={r['node']:r for r in body['reactions']}
checks=[]
def compare(name,actual,expected,absolute):
 checks.append(dict(name=name,actual=actual,expected=expected,absolute_tolerance=absolute,relative_tolerance=1e-7,absolute_error=abs(actual-expected),passed=abs(actual-expected)<=absolute+1e-7*abs(expected)))
for node,vertical in [(2,v),(3,-v)]:
 compare(f'Node {node} East m',by_node[node][0],delta,1e-10)
 compare(f'Node {node} Up m',by_node[node][1],vertical,1e-10)
 compare(f'Node {node} rotation rad',by_node[node][2],theta,1e-10)
for node,vertical in [(1,-E*A/H*v),(4,E*A/H*v)]:
 for key,expected in [('fx_n',-P/2),('fy_n',vertical),('moment_nm',mb)]:compare(f'Base {node} {key}',by_support[node][key],expected,1e-6)
column=[e for e in body['elements'] if e['component_id']==f['inputs']['component_ids'][0]]
beam=[e for e in body['elements'] if e['component_id']==f['inputs']['component_ids'][1]]
for name,actual,expected in [('Column base internal moment Nm',column[0]['samples'][0]['moment_nm'],-mb),('Column top internal moment Nm',column[-1]['samples'][-1]['moment_nm'],mt),('Column shear N',column[0]['samples'][0]['shear_n'],P/2),('Column axial tension N',column[0]['samples'][0]['axial_n'],E*A/H*v),('Beam left internal moment Nm',beam[0]['samples'][0]['moment_nm'],-kb*theta),('Beam right internal moment Nm',beam[-1]['samples'][-1]['moment_nm'],kb*theta),('Beam shear N',beam[0]['samples'][0]['shear_n'],2*kb*theta/L),('Beam axial N',beam[0]['samples'][0]['axial_n'],0)]:compare(name,actual,expected,1e-6)
analytical=dict(method='Independent symmetry, slope-deflection and finite column axial compatibility; no FE assembly',comparisons=checks,passed=all(c['passed'] for c in checks))
(root/'member-benchmark/analytical-comparison-python.json').write_text(json.dumps(analytical,indent=2))
if not analytical['passed']:raise RuntimeError('Independent stored-result analytical comparison failed')
receipt=dict(status='PASS',project_id=f['projectId'],scenario_id=f['scenarioId'],model_revision_id=f['revisionId'],analysis_id=f['analysisId'],run_id=run,document_sha256=digest(document),result_sha256=digest(body),checks=['Exact disposable database/server/runtime role','Exact saved analysis row','Exact saved revision and scenario','Stored document digest','SQL/HTTP complete result identity','Raw OpenSees nodes/reactions versus persisted values','Run manifest versus complete SQL evidence'],scope='Actual read-only PostgreSQL and new solver outputs only; no protected original records')
(root/'member-benchmark/store-readback.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps(receipt,indent=2))
