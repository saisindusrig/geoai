import {cleanup, render, screen} from '@testing-library/react';
import {afterEach, expect, it} from 'vitest';
import Evidence, {type FlexureEvidence} from './ISFlexureEvidence';
import {buildFoundationOverlay, type FoundationData, type FoundationLayer} from '@/lib/foundation-visual';

afterEach(cleanup);
const evidence: FlexureEvidence = {method:'IS456_RECTANGULAR_FLEXURE_DOMAIN_V2', neutral_axis_mm:133.72222222222223, neutral_axis_limit_mm:216, limiting_area_mm2:1615.2887411715828, limiting_moment_knm:209.532096, provided_domain:'SUPPORTED', demand_domain:'SUPPORTED'};
it('displays scoped units and limits without design approval', () => {
  render(<Evidence stale={false} layers={[{direction:'EW',flexure_evidence:evidence}]}/>);
  expect(screen.getByText(/209.532096 kN·m/)).toBeInTheDocument();
  expect(screen.getByText(/later amendments and adoption remain unqualified/)).toBeInTheDocument();
  expect(screen.getByText(/not the beam minimum/)).toBeInTheDocument();
});
it('hides stale numerical values', () => {
  render(<Evidence stale layers={[{direction:'EW',flexure_evidence:evidence}]}/>);
  expect(screen.getByRole('status')).toHaveTextContent('STALE');
  expect(screen.queryByText(/209.532096/)).not.toBeInTheDocument();
});
it('does not revalidate historical or malformed evidence', () => {
  render(<Evidence stale={false} layers={[{direction:'EW'}, {direction:'NS', flexure_evidence:{...evidence, limiting_moment_knm:NaN}}]}/>);
  expect(screen.getAllByText(/evidence unavailable/)).toHaveLength(2);
});
it('shows a clear domain rejection without an apply control', () => {
  render(<Evidence stale={false} layers={[{direction:'EW',flexure_evidence:{...evidence,provided_domain:'OVER_REINFORCED', demand_domain:'ABOVE_LIMIT'}}]}/>);
  expect(screen.getByRole('alert')).toHaveTextContent('do not extrapolate');
  expect(screen.queryByRole('button')).not.toBeInTheDocument();
});
it('preserves synthetic 3D bar orientation and converts mm depth to ENU metres without writes', () => {
  const layer = (direction: string, depth: number): FoundationLayer => ({direction,effective_depth_mm:depth,steel_area_mm2:2513.2741228718346,bar_diameter_mm:20,bar_count:8,spacing_mm:147.142857,clear_spacing_mm:127.142857,one_way_section_from_center_mm:150+depth,one_way_demand_kn:0,flexure:{status:'WITHIN_IMPLEMENTED_CHECK'},flexure_evidence:evidence,one_way:{status:'DISABLED'},development:{status:'DISABLED'},nominal:{status:'DISABLED'}});
  const data: FoundationData = {
    geometry:{footing_id:'synthetic-footing',column_id:'synthetic-column',center_east_north_m:[10,20],footing_size_m:[1.2,1.2,.45],column_size_m:[.3,.3,3],column_face_up_m:2,bearing_up_m:1.55},
    actions:{service_column_kn:144,service_footing_weight_kn:16.2,service_gross_soil_kn:160.2,factored_column_kn:216,factored_net_pressure_kpa:150},
    contact:{pmin_pa:111250,pmax_pa:111250,delta_down_m:.0055625},factored_bending:{faces:[]},
    rc:{layers:[layer('EW',365),layer('NS',345)],punching:{status:'DISABLED',effective_depth_mm:345,perimeter_mm:2580,demand_kn:153.59625},quantities:{concrete_gross_m3:.648,steel_mass_kg:41.43}},limitations:['Synthetic fixture only'],
  };
  const before=JSON.stringify(data);
  const overlay=buildFoundationOverlay(data,{cover_mm:75},'reinforcement');
  expect(overlay.bars).toHaveLength(16);
  expect(overlay.bars[0].start[2]).toBeCloseTo(1.635,12);
  expect(overlay.bars[8].start[2]).toBeCloseTo(1.655,12);
  expect(overlay.bars[0].start[1]).toBe(overlay.bars[0].end[1]);
  expect(overlay.bars[8].start[0]).toBe(overlay.bars[8].end[0]);
  expect(overlay.bars[0].radius).toBe(.01);
  expect(JSON.stringify(data)).toBe(before);
});
