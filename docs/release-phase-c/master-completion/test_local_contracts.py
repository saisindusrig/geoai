import importlib.util
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import sqlalchemy as sa
from app.services.design import beam_demand as beam
from test_demand_provenance import source, doc

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('readiness_under_test', ROOT/'backend/app/db/readiness.py')
readiness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(readiness)

class Inspector:
    def __init__(self):
        self.pk = ['id']
        self.unique = [{'column_names':['owner_id', 'name']}]
        self.indexes = []
        self.fks = [dict(constrained_columns=['owner_id'], referred_schema=None,
                         referred_table='owners', referred_columns=['id'], options={})]
    def get_pk_constraint(self, name): return {'constrained_columns': self.pk}
    def get_unique_constraints(self, name): return self.unique
    def get_indexes(self, name): return self.indexes
    def get_foreign_keys(self, name): return self.fks
    def has_table(self, name): return True
    def get_columns(self, name):
        return [dict(name='id', type=sa.Integer(), nullable=False),
                dict(name='owner_id', type=sa.Integer(), nullable=False),
                dict(name='name', type=sa.String(30), nullable=False)]

class SchemaTests(unittest.TestCase):
    def setUp(self):
        self.metadata = sa.MetaData()
        sa.Table('owners', self.metadata, sa.Column('id',sa.Integer,primary_key=True))
        self.table = sa.Table('items',self.metadata,sa.Column('id',sa.Integer,primary_key=True),
            sa.Column('owner_id',sa.Integer,sa.ForeignKey('owners.id'),nullable=False),
            sa.Column('name',sa.String(30),nullable=False),sa.UniqueConstraint('owner_id','name'))
        self.inspector = Inspector()
    def check(self): return readiness.relational_contract_errors(self.inspector,self.table)
    def test_exact_relational_contract(self): self.assertEqual(self.check(),[])
    def test_missing_or_wrong_primary_key(self):
        for pk in ([],['owner_id'],['id','owner_id']):
            self.inspector.pk = pk
            self.assertIn('APPLICATION_PRIMARY_KEY_MISMATCH',self.check())
    def test_missing_or_partial_uniqueness(self):
        for unique in ([],[{'column_names':['name']}],[{'column_names':['owner_id']} ]):
            self.inspector.unique=unique
            self.assertIn('APPLICATION_UNIQUE_CONSTRAINT_MISMATCH',self.check())
    def test_unordered_unique_columns_and_names(self):
        self.inspector.unique=[{'name':'renamed','column_names':['name','owner_id']}]
        self.assertEqual(self.check(),[])
    def test_full_unique_index_can_supply_equivalent_guarantee(self):
        self.inspector.unique=[]
        self.inspector.indexes=[dict(unique=True,column_names=['owner_id','name'])]
        self.assertEqual(self.check(),[])
    def test_partial_expression_or_nonunique_index_cannot_substitute(self):
        self.inspector.unique=[]
        for extra in (dict(dialect_options={'postgresql_where':'owner_id > 10'}),
                      dict(expressions=['lower(name)']),dict(unique=False),dict(column_names=['owner_id',None])):
            self.inspector.indexes=[{**dict(unique=True,column_names=['owner_id','name']),**extra}]
            self.assertIn('APPLICATION_UNIQUE_CONSTRAINT_MISMATCH',self.check())
    def test_model_unique_index_is_checked(self):
        sa.Index('synthetic_unique_owner',self.table.c.owner_id,unique=True)
        self.assertIn('APPLICATION_UNIQUE_CONSTRAINT_MISMATCH',self.check())
        self.inspector.indexes=[dict(unique=True,column_names=['owner_id'])]
        self.assertEqual(self.check(),[])
    def test_missing_foreign_key(self):
        self.inspector.fks=[]
        self.assertIn('APPLICATION_FOREIGN_KEY_MISMATCH',self.check())
    def test_wrong_target_schema_columns_and_actions(self):
        original=deepcopy(self.inspector.fks[0])
        for key,value in [('referred_table','other'),('referred_schema','public'),
            ('referred_columns',['email']),('constrained_columns',['id']),
            ('options',{'ondelete':'CASCADE'}),('options',{'onupdate':'CASCADE'}),
            ('options',{'deferrable':True}),('options',{'initially':'DEFERRED'})]:
            self.inspector.fks=[{**original,key:value}]
            self.assertIn('APPLICATION_FOREIGN_KEY_MISMATCH',self.check())
    def test_explicit_default_actions(self):
        self.inspector.fks[0]['options']={'ondelete':'NO ACTION','onupdate':'NO ACTION','deferrable':False,'initially':'IMMEDIATE'}
        self.assertEqual(self.check(),[])
    def test_secure_contract_integrates_relational_failures(self):
        # Only the items metadata is iterated; owners stays available for FK resolution.
        class Metadata:
            sorted_tables=[self.table]
        class Connection:
            dialect=SimpleNamespace(name='postgresql')
            statements=[]
            def execute(self, statement):
                text=str(statement);self.statements.append(text)
                return SimpleNamespace(scalar=lambda:'synthetic' if 'current_database' in text else True,
                                       scalars=lambda:['011'])
        c=Connection();self.inspector.fks=[]
        with patch.object(readiness.sa,'inspect',return_value=self.inspector):
            self.assertIn('APPLICATION_FOREIGN_KEY_MISMATCH',readiness.schema_contract_errors(c,Metadata(),'synthetic',{'011'}))
        self.assertTrue(all(s.startswith('SELECT ') for s in c.statements))
    def test_sqlite_rejected_before_inspection(self):
        with patch.object(readiness.sa,'inspect',side_effect=AssertionError('No connection inspection')):
            self.assertEqual(readiness.schema_contract_errors(SimpleNamespace(dialect=SimpleNamespace(name='sqlite')),None,None,None),['POSTGRESQL_REQUIRED'])
    def test_isolation_rejects_synthetic_database_before_open(self):
        import sqlite3
        with self.assertRaisesRegex(RuntimeError,'ALL_DATABASE_CONNECTIONS_FORBIDDEN'):
            sqlite3.connect(':memory:')
        with self.assertRaisesRegex(RuntimeError,'DATABASE_ENGINE_CREATION_FORBIDDEN'):
            sa.create_engine('sqlite://')

class MalformedEvidenceTests(unittest.TestCase):
    def test_null_scalar_and_list_containers_are_explicit_rejections(self):
        paths=[('inputs',),('load_case_results',),('physical_to_analytical_graph',),
               ('applied_loads',),('elements',),('elements',0),('elements',0,'samples'),
               ('elements',0,'samples',0),('physical_to_analytical_graph','members')]
        for path in paths:
            for value in (None, 2, 'unsupported'):
                r=source();r['load_case_results']=[]
                cursor=r
                for key in path[:-1]: cursor=cursor[key]
                cursor[path[-1]]=value
                with self.subTest(path=path,value=value),self.assertRaises(ValueError):
                    beam.reference(r,'synthetic-beam','D',doc())
    def test_nonobject_root_and_document(self):
        for r,d in [(None,doc()),([],doc()),(source(),None)]:
            with self.assertRaises(ValueError):beam.reference(r,'synthetic-beam','D',d)
    def test_reference_remains_unqualified(self):
        r=source();before=deepcopy(r)
        ref=beam.reference(r,'synthetic-beam','D',doc())
        self.assertEqual(ref['version'],'BEAM_DEMAND_PROVENANCE_V2')
        self.assertFalse(ref['verified_saved_design_demand'])
        self.assertIsNone(ref['design_moment_knm'])
        self.assertEqual(r,before)
    def test_route_rejects_malformed_evidence_as_422(self):
        from test_demand_provenance import RouteTests
        from test_beam_flexure import HTTPError
        fixture=RouteTests();fixture.setUp()
        fixture.r['load_case_results']=[]
        fixture.r['elements'][0]['samples']=None
        with self.assertRaises(HTTPError) as error:fixture.call()
        self.assertEqual(error.exception.status_code,422)
