"""Disposable in-memory inputs only. Never use backend pytest conftest."""
import math
import unittest
from decimal import Decimal as D, localcontext
from types import SimpleNamespace
from pydantic import ValidationError
from app.services.design import foundation_system as s


def section(**changes):
    values = dict(units='MM_MPA_KNM', width_mm=300., thickness_mm=500.,
                  effective_depth_mm=450., cube_strength_mpa=25, steel_yield_mpa=415,
                  steel_modulus_mpa=200000, provided_area_mm2=1000., moment_knm=100.)
    return s.ISFlexureSection(**{**values, **changes})


class FlexureTests(unittest.TestCase):
    def test_supported_material_grid_independent_limiting_moments(self):
        for fck in (20,25,30,35,40):
            for fy, ratio in ((415,D('.48')),(500,D('.46'))):
                with self.subTest(fck=fck,fy=fy):
                    r=s.is_rectangular_flexure(section(cube_strength_mpa=fck,steel_yield_mpa=fy))
                    x=ratio*D(450)
                    hand=D('.36')*D(fck)*D(300)*x*(D(450)-D('.42')*x)/D(1000000)
                    self.assertAlmostEqual(r['flexure_evidence']['limiting_moment_knm'],float(hand),places=10)

    def test_decimal_reference_and_independent_inverse(self):
        with localcontext() as ctx:
            ctx.prec = 50
            T = D('0.87') * D(415) * D(1000)
            x = T / (D('.36') * D(25) * D(300))
            moment = T * (D(450) - D('.42') * x) / D(1000000)
            # Independent quadratic solution in neutral-axis depth, not area bisection.
            K = D('.36') * D(25) * D(300)
            root = (D(450) - (D(450)**2 - D('1.68') * D(100000000) / K).sqrt()) / D('.84')
            required = K * root / (D('.87') * D(415))
        r = s.is_rectangular_flexure(section())
        self.assertAlmostEqual(r['flexure']['resistance'], float(moment), places=10)
        self.assertAlmostEqual(r['required_steel']['flexural_mm2'], float(required), places=9)
        self.assertAlmostEqual(r['flexure_evidence']['neutral_axis_mm'], float(x), places=10)
        self.assertLess(abs(r['required_steel']['moment_residual_knm']), 1e-10)

    def test_fe415_fe500_and_limiting_boundary(self):
        for fy, ratio in [(415, .48), (500, .46)]:
            base = s.is_rectangular_flexure(section(steel_yield_mpa=fy))['flexure_evidence']
            self.assertEqual(base['neutral_axis_limit_mm'], ratio * 450)
            limit = base['limiting_moment_knm']
            at = s.is_rectangular_flexure(section(steel_yield_mpa=fy, moment_knm=limit))
            self.assertNotEqual(at['required_steel']['status'], 'DISABLED')
            over = s.is_rectangular_flexure(section(steel_yield_mpa=fy, moment_knm=limit*(1+1e-8)))
            self.assertEqual(over['required_steel']['status'], 'DISABLED')
            self.assertNotIn('required_mm2', over['required_steel'])
            for factor, expected in [(1-1e-8, 'SUPPORTED'), (1+1e-8, 'OVER_REINFORCED')]:
                r = s.is_rectangular_flexure(section(steel_yield_mpa=fy, provided_area_mm2=base['limiting_area_mm2']*factor))
                self.assertEqual(r['flexure_evidence']['provided_domain'], expected)
                if factor > 1:
                    self.assertEqual(r['flexure']['status'], 'DISABLED')
                    self.assertNotIn('resistance', r['flexure'])

    def test_zero_and_small_moment_minimum_not_fabricated(self):
        zero = s.is_rectangular_flexure(section(moment_knm=0.))
        self.assertEqual(zero['required_steel']['flexural_mm2'], 0.)
        self.assertEqual(zero['required_steel']['minimum_mm2'], 180.)
        self.assertEqual(zero['required_steel']['required_mm2'], 180.)
        tiny = s.is_rectangular_flexure(section(moment_knm=1e-9))
        self.assertGreater(tiny['required_steel']['flexural_mm2'], 0)

    def test_independent_si_units_and_scaling(self):
        r = s.is_rectangular_flexure(section())
        # m / Pa / Nm equilibrium independent of the mm / MPa / kNm path.
        T = .87 * 415e6 * .001
        xu = T / (.36 * 25e6 * .3)
        self.assertAlmostEqual(T * (.45-.42*xu) / 1000, r['flexure']['resistance'], places=10)
        scaled = s.is_rectangular_flexure(section(width_mm=600., thickness_mm=1000., effective_depth_mm=900., provided_area_mm2=4000., moment_knm=800.))
        self.assertAlmostEqual(scaled['flexure']['resistance'], 8*r['flexure']['resistance'], places=9)
        self.assertAlmostEqual(scaled['required_steel']['flexural_mm2'], 4*r['required_steel']['flexural_mm2'], places=8)

    def test_invalid_missing_units_strength_and_dimensions(self):
        for change in [dict(width_mm=0), dict(effective_depth_mm=500.), dict(moment_knm=-1.),
                       dict(moment_knm=math.nan), dict(width_mm=math.inf), dict(provided_area_mm2=0),
                       dict(moment_knm='100'), dict(width_mm=True), dict(steel_yield_mpa=600),
                       dict(steel_modulus_mpa=180000), dict(cube_strength_mpa=24),
                       dict(units='M_PA_NM'), dict(units=None), dict(unknown=1)]:
            with self.subTest(change=change), self.assertRaises(ValidationError):
                section(**change)
        values = section().model_dump()
        for field in values:
            with self.subTest(missing=field), self.assertRaises(ValidationError):
                s.ISFlexureSection(**{k:v for k,v in values.items() if k!=field})

    def test_existing_two_layer_integration_and_nonmutation(self):
        # Pure rc_checks only: no soil/contact/structural solver, route or database.
        q = SimpleNamespace(profile='IS456-2000-A1A2', cover_mm=75.,
                            east_west=SimpleNamespace(diameter_mm=20., count=8),
                            north_south=SimpleNamespace(diameter_mm=20., count=8),
                            steel_yield_mpa=500, steel_modulus_mpa=200000,
                            concrete_cylinder_mpa=25., concrete_cube_mpa=25,
                            steel_density_kg_m3=7850., aggregate_mm=20.)
        r = s.rc_checks(q, 1200., 300., 450., 18.225, 150.)
        self.assertEqual([l['effective_depth_mm'] for l in r['layers']], [365., 345.])
        self.assertEqual(r['layers'][0]['required_steel']['minimum_mm2'], 648.)
        for layer in r['layers']:
            self.assertEqual(layer['flexure_evidence']['engineering_approval'], 'DISABLED')
            self.assertEqual(layer['one_way']['status'], 'DISABLED')
        self.assertEqual(q.cover_mm, 75.)
        self.assertEqual(q.east_west.count, 8)
        for moment in [-1., math.nan, math.inf]:
            with self.assertRaises(ValueError): s.rc_checks(q,1200.,300.,450.,moment,150.)

    def test_low_depth_minimum_cannot_exceed_domain(self):
        r = s.is_rectangular_flexure(section(effective_depth_mm=5., moment_knm=0.))
        self.assertEqual(r['required_steel']['status'], 'DISABLED')

    def test_material_modulus_gate_preserves_other_profiles(self):
        # Exercise the existing after-validator without importing API fixture code.
        validator = s.Input.materials
        for modulus in (180000,210000):
            with self.assertRaises(ValueError): validator(SimpleNamespace(profile='IS456-2000-A1A2', steel_yield_mpa=500, steel_modulus_mpa=modulus))
        validator(SimpleNamespace(profile='ACI318-14', steel_yield_mpa=500, steel_modulus_mpa=180000))

    def test_existing_aci_published_shear_regression(self):
        q = SimpleNamespace(profile='ACI318-14',cover_mm=76.2,
            east_west=SimpleNamespace(diameter_mm=25.4,count=13),
            north_south=SimpleNamespace(diameter_mm=25.4,count=13),
            concrete_cylinder_mpa=4000*.006894757293168,
            steel_yield_mpa=60000*.006894757293168,steel_modulus_mpa=200000,
            steel_density_kg_m3=7850.)
        r = s.rc_checks(q,3657.6,609.6,762.,1005*4.4482216152605*.3048,6.7*4.4482216152605/(.3048**2))
        self.assertAlmostEqual(r['layers'][1]['one_way']['resistance']/4.4482216152605,348.3565070441,places=7)
        self.assertNotIn('flexure_evidence',r['layers'][0])
