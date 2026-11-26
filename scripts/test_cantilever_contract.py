"""Synthetic-only cantilever identity/section admission; no application/SQL/solver."""
from pathlib import Path
import runpy,unittest,copy
repo=Path(__file__).resolve().parents[1]
bind=runpy.run_path(str(repo/'backend/app/services/design/saved_result_view.py'))['cantilever_binding']
Policy=runpy.run_path(str(repo/'scripts/member_benchmark_policy.py'))['MemberBenchmarkPolicy']
class CantileverContract(unittest.TestCase):
 def setUp(self):
  self.doc={'components':[{'id':'synthetic-beam','name':'Synthetic beam','category':'beam','geometry':{'kind':'box','size':[3,.2,.2]}}]};self.q={'kind':'cantilever','length_m':3,'area_m2':.04,'inertia_m4':.2*.2**3/12}
 def test_exact_component_mapping(self):
  original=copy.deepcopy(self.doc);g=bind(self.doc,self.q);self.assertEqual(g['component_ids'],['synthetic-beam']);self.assertEqual(g['members'][0]['node_ids'],[1,2]);self.assertEqual(self.doc,original)
 def test_wrong_area(self):
  self.q['area_m2']=.01
  with self.assertRaises(ValueError):bind(self.doc,self.q)
 def test_wrong_inertia(self):
  self.q['inertia_m4']=8e-6
  with self.assertRaises(ValueError):bind(self.doc,self.q)
 def test_wrong_length(self):
  self.q['length_m']=4
  with self.assertRaises(ValueError):bind(self.doc,self.q)
 def test_other_solver_kind_rejected(self):
  self.q['kind']='portal'
  with self.assertRaises(ValueError):bind(self.doc,self.q)
 def test_multiple_components_rejected(self):
  self.doc['components'].append(copy.deepcopy(self.doc['components'][0]))
  with self.assertRaises(ValueError):bind(self.doc,self.q)
 def test_no_column_mapping(self):
  self.doc['components'][0]['category']='column'
  with self.assertRaises(ValueError):bind(self.doc,self.q)
 def test_exact_elastic_permission(self):
  p=Policy.__new__(Policy);p.project=8;p.revision=13;p.route='elastic'
  self.assertTrue(p.permits_request('POST','/api/projects/8/engineering/elastic/inputs',{'model_revision_id':13,'units':'SI','kind':'cantilever'}))
  self.assertFalse(p.permits_request('POST','/api/projects/8/engineering/elastic/inputs',{'model_revision_id':13,'units':'SI','kind':'portal'}))
  self.assertFalse(p.permits_request('POST','/api/projects/6/engineering/assembly/authorize-run',{'authorize_solver':True}))
if __name__=='__main__':unittest.main()
