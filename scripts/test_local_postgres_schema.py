"""Offline type-contract regression; no settings, engine, or SQL connection."""
import sys
from pathlib import Path
import unittest

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO/'backend'), str(REPO/'backend/.venv/Lib/site-packages')]
import sqlalchemy as sa
from geoalchemy2 import Geometry, Geography
from app.db.readiness import column_type_matches
from app.db.stage1_schema_v1 import CanonicalGeometry


class SpatialReflection(unittest.TestCase):
    def test_actual_postgres_canonical_geometry_representation(self):
        self.assertTrue(column_type_matches(CanonicalGeometry(), Geometry('GEOMETRY', srid=4326, dimension=2)))

    def test_wrong_spatial_contract_is_rejected(self):
        for value in (Geometry('GEOMETRY', srid=3857), Geometry('POINT', srid=4326),
                      Geometry('GEOMETRYZ', srid=4326, dimension=3),
                      Geography('GEOMETRY', srid=4326), sa.JSON(), sa.Text()):
            with self.subTest(type=str(value)):
                self.assertFalse(column_type_matches(CanonicalGeometry(), value))

    def test_other_spatial_columns_preserve_kind_srid_and_dimension(self):
        expected = Geometry('POLYGON', srid=4326)
        self.assertTrue(column_type_matches(expected, Geometry('POLYGON', srid=4326)))
        for value in (Geometry('POINT', srid=4326), Geometry('POLYGON', srid=0), sa.JSON()):
            self.assertFalse(column_type_matches(expected, value))

    def test_relational_type_and_size_checks_remain(self):
        self.assertTrue(column_type_matches(sa.String(128), sa.String(128)))
        self.assertFalse(column_type_matches(sa.String(128), sa.String(255)))
        self.assertFalse(column_type_matches(sa.Integer(), sa.String()))

    def test_unspecified_postgis_srid_reflection_preserves_unknown_crs(self):
        self.assertTrue(column_type_matches(Geometry('GEOMETRY', srid=0), Geometry('GEOMETRY', srid=-1)))
        self.assertFalse(column_type_matches(Geometry('GEOMETRY', srid=0), Geometry('GEOMETRY', srid=4326)))
        self.assertFalse(column_type_matches(CanonicalGeometry(), Geometry('GEOMETRY', srid=-1)))


if __name__ == '__main__':
    unittest.main()
