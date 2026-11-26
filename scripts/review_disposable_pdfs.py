"""Offline text review of two exact admitted synthetic PDFs. No app/DB/API."""
import json,hashlib,re
from pathlib import Path
from pypdf import PdfReader
ROOT=Path(__file__).resolve().parents[1]/'.local-development/synthetic_20261027b0000001_restore_20261027203523_749b47/private-publication-1d7c9336c83b46adb6caae1e31c45963'
out=ROOT/'pdf-review'
expected=json.loads((out/'expected.json').read_text())
results=[]
for index,item in enumerate(expected,1):
    p=Path(item['path'])
    if not p.is_relative_to(ROOT/'projects/16/private') or p.name!='model.pdf' or p.is_symlink():raise RuntimeError('Unexpected PDF source')
    raw=p.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=item['sha256']:raise RuntimeError('PDF byte mismatch')
    reader=PdfReader(p);texts=[page.extract_text() for page in reader.pages];text='\n'.join(texts)
    compact=re.sub(r'\s+','',text)
    checks={
        'document_digest':item['document_sha256'] in compact,
        'project_identity':f"project_id{item['project_id']}" in compact,
        'scenario_identity':f"scenario_id{item['scenario_id']}" in compact,
        'revision_identity':f"revision_id{item['revision_id']}" in compact,
        'units':'metres' in text and 'rotations degrees' in text,
        'scope':'LIMITED MODEL RECORD' in text and 'certification are not included' in text,
        'provenance':'Saved document provenance' in text and 'digest_format' in text,
        'no_encryption':not reader.is_encrypted,
        'pages_nonempty':all(t.strip() for t in texts),
    }
    (out/f'pdf-{index}-text.txt').write_text(text,encoding='utf-8')
    results.append({**item,'pages':len(reader.pages),'checks':checks,'visual_status':'PENDING IMAGE INSPECTION'})
(out/'text-results.json').write_text(json.dumps(results,indent=2))
print(json.dumps(results,indent=2))
if any(not all(r['checks'].values()) for r in results):raise SystemExit(1)
