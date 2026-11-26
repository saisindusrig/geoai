export type FlexureEvidence = {
  method: string;
  neutral_axis_mm: number;
  neutral_axis_limit_mm: number;
  limiting_area_mm2: number;
  limiting_moment_knm: number;
  provided_domain: string;
  demand_domain: string;
};

export default function ISFlexureEvidence({layers, stale}: {
  layers: {direction: string; flexure_evidence?: FlexureEvidence}[];
  stale: boolean;
}) {
  return <section aria-label="IS rectangular flexure limits" className="space-y-2 rounded border border-border p-3 text-xs">
    <h4 className="font-semibold">IS rectangular-section flexure · bounded footing review</h4>
    <p>Legacy IS 456:2000 profile; later amendments and adoption remain unqualified. Es must be 200,000 MPa. Pure bending only: this is not beam/column design or engineering approval.</p>
    {stale ? <p role="status">STALE — review and explicitly recalculate before using these limits.</p> : layers.map(layer => {
      const e = layer.flexure_evidence;
      if (!e || e.method !== 'IS456_RECTANGULAR_FLEXURE_DOMAIN_V2' ||
        ![e.neutral_axis_mm, e.neutral_axis_limit_mm, e.limiting_area_mm2, e.limiting_moment_knm].every(Number.isFinite)) {
        return <p key={layer.direction}>{layer.direction}: limit evidence unavailable; existing saved results were not revalidated.</p>;
      }
      return <div key={layer.direction}>
        <b>{layer.direction}</b>
        <p>Provided section: {e.provided_domain}; action: {e.demand_domain}.</p>
        <p>Neutral axis {e.neutral_axis_mm.toFixed(3)} / limit {e.neutral_axis_limit_mm.toFixed(3)} mm.</p>
        <p>Limiting moment {e.limiting_moment_knm.toFixed(6)} kN·m; limiting tension steel {e.limiting_area_mm2.toFixed(3)} mm².</p>
        {(e.provided_domain !== 'SUPPORTED' || e.demand_domain !== 'SUPPORTED') && <p role="alert">Outside the supported singly reinforced domain. Review the section; do not extrapolate a design.</p>}
      </div>;
    })}
    <p>The footing minimum is 0.12% of gross section area; it is not the beam minimum. Shear, anchorage, serviceability, seismic detailing and whole-member adequacy require separate checks. Full inputs and equilibrium evidence remain under Reports.</p>
  </section>;
}
