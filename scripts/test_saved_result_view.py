"""Pure display-admission regressions; manufactured values, no SQL or solver."""
import copy
import runpy
from pathlib import Path
import unittest
import ast
from types import SimpleNamespace
from unittest.mock import Mock

project_records=runpy.run_path(str(Path(__file__).resolve().parents[1]/'backend/app/services/design/saved_result_view.py'))['project_records']
def fixture():
    body=dict(status='VERIFIED',run_id='SYNTHETIC_NOT_EXECUTED',solver_version='DISPLAY_ONLY',engineering_approval='DISABLED',code_checks='DISABLED',scenario_id=12,model_document_sha256='a'*64,inputs={'units':'SI'},physical_to_analytical_graph={'component_ids':['column-display'],'coordinate_mapping':'X East / Y Up'},elements=[{'component_id':'column-display','samples':[dict(position_m=[0,0],displacement_m=[0,0],moment_nm=-2000,shear_n=3000,axial_n=4000)]}])
    body.update(verified=True,convergence_code=0,comparisons={'synthetic_display_assertion':{'passed':True}})
    return dict(id=1,model_revision_id=103,status='VERIFIED',result=body)
class DisplayAdmission(unittest.TestCase):
    def check_row(self,row,accepted):
        before=copy.deepcopy(row)
        yes,no=project_records([row],revision_id=103,scenario_id=12,document_sha256='a'*64,component_ids={'column-display'})
        self.assertEqual(len(yes),int(accepted));self.assertEqual(len(no),int(not accepted));self.assertEqual(row,before)
    def test_admitted_si(self):self.check_row(fixture(),True)
    def test_admitted_nmm_normalized_output(self):
        r=fixture();r['result']['inputs']['units']='N-mm';self.check_row(r,True)
    def test_revision(self):
        r=fixture();r['model_revision_id']=99;self.check_row(r,False)
    def test_scenario(self):
        r=fixture();r['result']['scenario_id']=99;self.check_row(r,False)
    def test_digest(self):
        r=fixture();r['result']['model_document_sha256']='b'*64;self.check_row(r,False)
    def test_stale(self):
        r=fixture();r['status']='STALE';self.check_row(r,False)
    def test_units(self):
        r=fixture();r['result']['inputs']['units']='kN-mm';self.check_row(r,False)
    def test_foreign_component(self):
        r=fixture();r['result']['elements'][0]['component_id']='foreign';self.check_row(r,False)
    def test_nonfinite(self):
        r=fixture();r['result']['elements'][0]['samples'][0]['shear_n']=float('inf');self.check_row(r,False)
    def test_missing_axis(self):
        r=fixture();r['result']['physical_to_analytical_graph'].pop('coordinate_mapping');self.check_row(r,False)
    def test_missing_limits(self):
        r=fixture();r['result'].pop('engineering_approval');self.check_row(r,False)
    def test_missing_independent_comparisons(self):
        r=fixture();r['result'].pop('comparisons');self.check_row(r,False)
    def test_failed_independent_comparisons(self):
        r=fixture();r['result']['comparisons']['synthetic_display_assertion']['passed']=False;self.check_row(r,False)
    def test_nonconvergence(self):
        r=fixture();r['result']['convergence_code']=1;self.check_row(r,False)
    def test_nested_case_invalid(self):
        r=fixture();r['result']['load_case_results']=[copy.deepcopy(r['result'])];r['result']['load_case_results'][0]['status']='FAILED';self.check_row(r,False)
    def test_slab_support_frame_invalid(self):
        r=fixture();r['result']['frames']=[{'result':copy.deepcopy(r['result'])}];r['result']['frames'][0]['result']['inputs']['units']='unknown';self.check_row(r,False)
    def test_slab_valid_support_frame(self):
        r=fixture();r['result']['frames']=[{'result':copy.deepcopy(r['result'])}];self.check_row(r,True)
    def test_input_record_not_result(self):
        yes,no=project_records([{'id':4,'result':{'inputs':{}}}],revision_id=103,scenario_id=12,document_sha256='a'*64,component_ids=set());self.assertEqual((yes,no),([],[]))
class RouteContract(unittest.TestCase):
    def setUp(self):
        source=Path(__file__).resolve().parents[1]/'backend/app/api/routes/analysis_capabilities.py'
        node=next(n for n in ast.parse(source.read_text(encoding='utf-8')).body if isinstance(n,ast.FunctionDef) and n.name=='saved_structural_results')
        node.decorator_list=[];node.body=[n for n in node.body if not isinstance(n,ast.ImportFrom)]
        for arg in node.args.args:arg.annotation=None
        node.args.defaults=[ast.Constant(None) for _ in node.args.defaults]
        class Denied(Exception):
            def __init__(self,status,detail):self.status_code=status
        self.Denied=Denied;self.context=Mock(return_value=(SimpleNamespace(id=103,design_scenario_id=12,document_json={'components':[{'id':'column-display'}]}),None))
        self.frame=Mock(return_value={'records':[fixture()]});self.slab=Mock(return_value={'records':[]})
        scope=dict(project_records=project_records,context=self.context,common=SimpleNamespace(digest=lambda _: 'a'*64),physical_frames=SimpleNamespace(history=self.frame),slab_transfers=SimpleNamespace(history=self.slab),HTTPException=Denied)
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),str(source),'exec'),scope)
        self.route=scope['saved_structural_results']
    def test_exact_receipt(self):
        r=self.route(793,103,12,'SYNTHETIC_SESSION',7)
        self.context.assert_called_once_with(793,103,'SYNTHETIC_SESSION',7)
        self.assertEqual((r['project_id'],r['scenario_id'],r['model_revision_id']),(793,12,103));self.assertEqual(len(r['frame']),1)
        self.assertEqual(r['output_units']['moment'],'N·m');self.assertEqual(r['engineering_approval'],'DISABLED')
    def test_foreign_ownership_stops_history_reads(self):
        self.context.side_effect=self.Denied(404,'Hidden')
        with self.assertRaises(self.Denied):self.route(793,103,12,None,9)
        self.frame.assert_not_called();self.slab.assert_not_called()
    def test_wrong_scenario_stops_history_reads(self):
        with self.assertRaises(self.Denied) as caught:self.route(793,103,99,None,7)
        self.assertEqual(caught.exception.status_code,404);self.frame.assert_not_called()
    def test_old_revision_stops_history_reads(self):
        self.context.side_effect=self.Denied(409,'Stale')
        with self.assertRaises(self.Denied):self.route(793,102,12,None,7)
        self.frame.assert_not_called()
    def test_unqualified_record_not_substituted(self):
        row=fixture();row['result']['inputs']['units']='UNKNOWN';self.frame.return_value={'records':[row]}
        r=self.route(793,103,12,None,7);self.assertEqual(r['frame'],[]);self.assertEqual(r['rejected'][0]['id'],1)
if __name__=='__main__':unittest.main()
