"""Explicit synthetic display data for the new local PostgreSQL UI trial only."""
import json
from pathlib import Path
import runpy
import sys

REPO=Path(__file__).resolve().parents[1]
trial=runpy.run_path(str(REPO/'scripts/local_postgres_trial.py'))
trial['validate_paths']()
root=trial['ROOT']
fixture=json.loads((root/'stabilization/ui-fixture.json').read_text())
for key in ('projectId','scenarioA','scenarioB','foreignProject','foreignScenario'):
    if type(fixture[key]) is not int or fixture[key]<=0:raise RuntimeError('Invalid synthetic fixture identity')
config=json.loads((root/'postgres-admin.json').read_text())
trial['migration_environment'](config)
from app.core.config import settings
from app.db.models import QuantityEstimate,DesignScenario,Project,User
from sqlalchemy import create_engine,text
from sqlalchemy.orm import Session
engine=create_engine(settings.DATABASE_URL)
with engine.connect() as connection:
    if tuple(connection.execute(text('SELECT current_database(), current_user, host(inet_server_addr()), inet_server_port()')).one())!=(trial['DATABASE'],trial['MIGRATE'],'127.0.0.1',5547):raise RuntimeError('Wrong PostgreSQL fixture identity')
with Session(engine) as db:
    for label,scenario_id,project_id,email in (
        ('A',fixture['scenarioA'],fixture['projectId'],'synthetic-pg-owner@example.invalid'),
        ('B',fixture['scenarioB'],fixture['projectId'],'synthetic-pg-owner@example.invalid'),
        ('foreign',fixture['foreignScenario'],fixture['foreignProject'],'synthetic-pg-foreign@example.invalid')):
        scenario=db.get(DesignScenario,scenario_id);project=db.get(Project,project_id)
        if scenario is None or project is None or scenario.project_id!=project_id or db.get(User,project.user_id).email!=email or not project.name.startswith('SYNTHETIC '):raise RuntimeError('Only newly owned synthetic fixtures admitted')
        if db.query(QuantityEstimate).filter_by(design_scenario_id=scenario_id).first() is not None:raise RuntimeError('Existing fixture estimate will not be overwritten')
        row=QuantityEstimate(design_scenario_id=scenario_id,total_cost_estimate=23.2 if label=='A' else 58,
            line_items_json=[dict(item_code='DISPLAY_TEST',item_name=f'SYNTHETIC {label} row',category='structure',quantity=2 if label=='A' else 5,unit='m3',rate=10,amount=20 if label=='A' else 50,rate_source='Manufactured UI test data; not an engineering calculation')])
        db.add(row);db.flush();fixture['estimate'+label.capitalize() if label!='foreign' else 'foreignEstimate']=row.id
    db.commit()
(root/'stabilization/ui-fixture.json').write_text(json.dumps(fixture,indent=2))
engine.dispose()
print('PASS: three explicitly synthetic display-only BOQ fixtures; no solver or original data used.')
