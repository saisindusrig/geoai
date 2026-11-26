"""Memory-only migration contracts; never imports settings or opens a file DB."""
import runpy,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
import sqlalchemy as sa
from alembic.operations import Operations
from alembic.migration import MigrationContext
from app.db.recovery_schema import tables
m=runpy.run_path(str(ROOT/'backend/alembic/versions/013_durable_recovery.py'))
class Migration(unittest.TestCase):
    def setUp(self):self.e=sa.create_engine('sqlite://')
    def tearDown(self):self.e.dispose()
    def upgrade(self,c):
        with Operations.context(MigrationContext.configure(c)):m['upgrade']()
    def test_fresh(self):
        with self.e.begin() as c:self.upgrade(c);self.assertEqual(len(sa.inspect(c).get_table_names()),4)
    def test_existing_data_is_retained(self):
        with self.e.begin() as c:
            self.upgrade(c)
            c.execute(sa.text("INSERT INTO assistant_sql_tasks VALUES('synthetic','one',1,1,1,'RUNNING','x',0.1,1,'{}')"))
            self.upgrade(c);self.assertEqual(c.execute(sa.text('SELECT count(*) FROM assistant_sql_tasks')).scalar_one(),1)
    def test_extra_column_rejected(self):
        with self.e.begin() as c:
            self.upgrade(c);c.execute(sa.text('ALTER TABLE assistant_sql_tasks ADD COLUMN unexpected INTEGER'))
            with self.assertRaisesRegex(RuntimeError,'column mismatch'):self.upgrade(c)
    def test_wrong_primary_key_rejected(self):
        with self.e.begin() as c:
            self.upgrade(c);c.execute(sa.text('DROP TABLE assistant_sql_settlements'))
            table=tables()[-1];c.execute(sa.text('CREATE TABLE assistant_sql_settlements(namespace VARCHAR(64) NOT NULL,task_id VARCHAR(128) NOT NULL,request_index INTEGER NOT NULL,state VARCHAR(32) NOT NULL,accounted_usd NUMERIC(24,12) NOT NULL,accounted_tokens BIGINT NOT NULL,created FLOAT NOT NULL)'))
            with self.assertRaisesRegex(RuntimeError,'primary-key mismatch'):self.upgrade(c)
    def test_downgrade_rejected(self):
        with self.assertRaisesRegex(RuntimeError,'retention'):m['downgrade']()
if __name__=='__main__':unittest.main(verbosity=2)
