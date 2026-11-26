"""Independent fresh read-only SQLite witness; no application imports/defaults."""
import sys
import json
import sqlite3
import hashlib
import re
import base64
import zlib
from pathlib import Path
repo=Path(__file__).resolve().parents[1]
root=repo/'.local-development/synthetic_2026102700010001'
if root.resolve()!=root or root.parent!=repo/'.local-development':raise RuntimeError('Linked or wrong namespace')
db=root/'application.sqlite'
uri=db.as_uri()+'?mode=ro'
assistant_uri=(root/'assistant.sqlite').as_uri()+'?mode=ro'
def audit(event,args):
 if event=='sqlite3.connect' and str(args[0]) not in {uri,assistant_uri}:raise PermissionError('Only exact new read-only stores')
 if event in {'socket.connect','subprocess.Popen'}:raise PermissionError('No network or children')
sys.addaudithook(audit)
with sqlite3.connect(uri,uri=True) as connection:
 rows=connection.execute('SELECT id,project_id,design_scenario_id,revision_number,document_json FROM model_revisions ORDER BY id').fetchall()
 revisions=[]
 for rid,pid,sid,number,raw in rows:
  document=json.loads(raw)
  digest=hashlib.sha256(json.dumps(document,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
  revisions.append({'id':rid,'project_id':pid,'scenario_id':sid,'revision_number':number,'document_sha256':digest,'components':[{'id':c['id'],'name':c['name'],'geometry':c['geometry'],'transform':c['transform']} for c in document['components']]})
 result={'scope':'Independent real read-only connection to new disposable SQLite only; no PostgreSQL/crash durability claim',
  'users':connection.execute('SELECT COUNT(*) FROM users').fetchone()[0],
  'projects':connection.execute('SELECT COUNT(*) FROM projects').fetchone()[0],
  'revisions':revisions,'foreign_key_check':connection.execute('PRAGMA foreign_key_check').fetchall()}
 fixture=json.loads((root/'connected-results.json').read_text())
 initial=next(r for r in revisions if r['id']==fixture['initialRevisionId'])
 result['pdf_header_agrees_with_independent_saved_snapshot']=initial['document_sha256']==fixture['pdfDigest']
 if not result['pdf_header_agrees_with_independent_saved_snapshot'] or result['foreign_key_check']:raise RuntimeError('Independent snapshot/integrity mismatch')
 pdf=(root/'exact-revision.pdf').read_bytes()
 decoded=[]
 for match in re.finditer(rb'stream\r?\n(.*?)endstream',pdf,re.S):
  content=match.group(1).strip()
  try:
   if content.endswith(b'~>'):content=base64.a85decode(content,adobe=True)
   content=zlib.decompressobj().decompress(content,1000000)
   decoded.append(content)
  except (ValueError,zlib.error):continue
 # ReportLab emits split paragraph lines as adjacent literal text operations.
 literals=b''.join(re.findall(rb'\(([^()]*)\)',b'\n'.join(decoded)))
 result['pdf_embedded_digest_matches_saved_document']=initial['document_sha256'].encode() in literals
 if not result['pdf_embedded_digest_matches_saved_document']:raise RuntimeError('PDF embedded digest not independently verified')
 if (root/'assistant.sqlite').exists():
  with sqlite3.connect(assistant_uri,uri=True) as assistant:
   count,tokens,reserved=assistant.execute('SELECT COUNT(*),COALESCE(SUM(tokens),0),COALESCE(SUM(reserved),0) FROM tasks').fetchone()
   result['synthetic_assistant_accounting']={'tasks':count,'tokens':tokens,'reserved':reserved}
   if count or tokens or reserved:raise RuntimeError('Unexpected synthetic inference/accounting activity')
 (root/'store-witness.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
 print(json.dumps({'users':result['users'],'projects':result['projects'],'savedRevisions':len(rows),'pdfDigestVerified':True,'embeddedPdfDigestVerified':result['pdf_embedded_digest_matches_saved_document'],'foreignKeyViolations':0}))
