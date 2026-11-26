"""Pure existing-route contract tests: no app import, SQL, or original data."""
import ast
from copy import deepcopy
import math
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

REPO=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(REPO/'backend/.venv/Lib/site-packages'))
from fastapi import HTTPException


class Column:
    def __init__(self,name): self.name=name
    def __eq__(self,value): return (self.name,value)


def route(estimate):
    source=ast.parse((REPO/'backend/app/api/routes/estimates.py').read_text())
    function=next(n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=='update_line_items')
    function.decorator_list=[]
    function.args.defaults=[ast.Constant(None) for _ in function.args.defaults]
    query=Mock();query.join.return_value=query;query.filter.return_value=query;query.first.return_value=estimate
    db=Mock();db.query.return_value=query
    namespace=dict(math=math,HTTPException=HTTPException,get_owned_project=Mock(),
        QuantityEstimate=SimpleNamespace(id=Column('estimate_id'),design_scenario_id=Column('scenario_id')),
        DesignScenario=SimpleNamespace(id=Column('scenario_id'),project_id=Column('project_id')),
        estimate_out=lambda value:value)
    tree=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),function],type_ignores=[])
    exec(compile(ast.fix_missing_locations(tree),'<existing BOQ route>','exec'),namespace)
    return namespace['update_line_items'],db,query


class BOQContract(unittest.TestCase):
    def reject(self,payload):
        saved=SimpleNamespace(line_items_json=[{'original':True}],total_cost_estimate=99)
        update,db,_=route(saved)
        with self.assertRaises(HTTPException) as error:update(31,7,payload,db,5)
        self.assertEqual(error.exception.status_code,422)
        self.assertEqual(saved.line_items_json,[{'original':True}]);self.assertEqual(saved.total_cost_estimate,99)
        db.commit.assert_not_called()

    def test_estimate_is_bound_to_requested_owned_project(self):
        update,db,query=route(None)
        with self.assertRaises(HTTPException) as error:update(31,999,{'line_items':[]},db,5)
        self.assertEqual(error.exception.status_code,404)
        self.assertIn(('project_id',31),query.filter.call_args.args)
        self.assertIn(('estimate_id',999),query.filter.call_args.args)
        db.get.assert_not_called();db.commit.assert_not_called()

    def test_invalid_shapes_reject_without_mutating_saved_estimate(self):
        for value in (None,'wrong',[None],[3],[{}],[{'quantity':1}]):
            with self.subTest(value=value):self.reject({'line_items':value})

    def test_invalid_values_reject_without_mutation(self):
        for value in (True,-1,'2',None,float('nan'),float('inf'),10**1000):
            for key in ('quantity','rate'):
                with self.subTest(field=key,type=type(value).__name__):self.reject({'line_items':[{**{'quantity':2,'rate':3},key:value}]})

    def test_overflow_rejected(self):
        self.reject({'line_items':[{'quantity':1e308,'rate':1e308}]})
        self.reject({'line_items':[{'quantity':1e308,'rate':1},{'quantity':1e308,'rate':1}]})

    def test_valid_update_preserves_existing_total_formula_and_does_not_mutate_request(self):
        body={'line_items':[{'item_name':'SYNTHETIC planning row','quantity':2,'rate':3.5,'unit':'m3'}]}
        original=deepcopy(body);saved=SimpleNamespace(line_items_json=None,total_cost_estimate=0)
        update,db,_=route(saved);self.assertIs(update(31,7,body,db,5),saved)
        self.assertEqual(saved.line_items_json[0]['amount'],7)
        self.assertEqual(saved.total_cost_estimate,8.12)
        self.assertEqual(body,original);db.commit.assert_called_once()

    def test_explicit_zero_is_supported(self):
        saved=SimpleNamespace(line_items_json=None,total_cost_estimate=99);update,db,_=route(saved)
        update(31,7,{'line_items':[{'quantity':0,'rate':25}]},db,5)
        self.assertEqual(saved.total_cost_estimate,0);db.commit.assert_called_once()


if __name__=='__main__':unittest.main()
