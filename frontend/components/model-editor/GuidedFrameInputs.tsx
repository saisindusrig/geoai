"use client";

import { useState, type ReactNode } from "react";
import { Check, ChevronDown } from "lucide-react";
import type { FrameGraph, FrameInputs } from "./PhysicalFramePanel";
import FrameLoadCasesEditor from "./FrameLoadCasesEditor";

const hasSource = (value?: string | null) => (value?.trim().length ?? 0) >= 5;

export function frameInputProgress(value: Partial<FrameInputs>, graph: FrameGraph) {
  return {
    materials: graph.members.length === 3 && graph.members.every(member => {
      const section = value.sections?.find(item => item.component_id === member.component_id);
      return Boolean(section && section.elastic_modulus_pa > 0 && section.area_m2 > 0 && section.inertia_m4 > 0
        && section.material_name?.trim() && hasSource(section.material_source) && hasSource(section.section_source));
    }),
    supports: Boolean(value.supports && hasSource(value.support_source) && value.connections?.length === 2
      && value.connections.every(joint => (joint.behavior === "rigid" || joint.idealization_approved) && hasSource(joint.source))),
    loads: Boolean(value.load_cases || (Number(value.load_n) > 0 && hasSource(value.load_source))),
  };
}

const groups = [
  { id: "materials", label: "Materials and sections" },
  { id: "supports", label: "Supports and joints" },
  { id: "loads", label: "Applied loads" },
] as const;

type GroupId = (typeof groups)[number]["id"];

export default function GuidedFrameInputs({ value, graph, change }: {
  value: Partial<FrameInputs>;
  graph: FrameGraph;
  change: (updated: Partial<FrameInputs>) => void;
}) {
  const progress = frameInputProgress(value, graph);
  const [active, setActive] = useState<GroupId | null>(() => groups.find(group => !progress[group.id])?.id ?? null);
  const edit = (patch: Partial<FrameInputs>) => change({ ...value, ...patch });
  const updateSection = (id: string, patch: Partial<NonNullable<FrameInputs["sections"]>[number]>) =>
    edit({ sections: value.sections?.map(section => section.component_id === id ? { ...section, ...patch } : section) });
  const sectionsDeclared = graph.members.length > 0 && graph.members.every(member =>
    value.sections?.some(section => section.component_id === member.component_id && section.area_m2 > 0 && section.inertia_m4 > 0)
  );
  const jointsDeclared = Boolean(value.connections?.length && value.connections.every(joint => joint.behavior === "rigid" || joint.idealization_approved));
  const sectionsMatch = value.sections?.length === graph.members.length;
  const lead = value.sections?.find(section => section.component_id === graph.members[0]?.component_id);

  const content: Record<GroupId, ReactNode> = {
    materials: <>
      <label className="flex! items-start gap-2 space-y-0!">
        <input aria-label="Declare observed solid rectangular sections" className="mt-1 accent-primary" type="checkbox" checked={sectionsDeclared} onChange={event => {
          const checked = event.target.checked;
          edit({ sections: value.sections?.map(section => {
            const member = graph.members.find(item => item.component_id === section.component_id);
            if (!member) return section;
            return {
              ...section,
              area_m2: checked ? member.solid_rectangle_area_m2 : 0,
              inertia_m4: checked ? member.solid_rectangle_inertia_m4 : 0,
              section_source: checked ? "Engineer explicitly selected solid rectangular properties from observed saved geometry" : "",
            };
          }) });
        }} />
        <span>Use the observed solid rectangular sections for this analysis.</span>
      </label>
      {graph.members.map((member, index) => {
        const section = value.sections?.find(item => item.component_id === member.component_id);
        return <fieldset key={member.component_id} className="space-y-2 rounded-lg border border-border p-2.5">
          <legend className="px-1 font-semibold">{member.name}</legend>
          <div className="grid grid-cols-2 gap-2">
            <label>Material name<input value={section?.material_name ?? ""} onChange={event => updateSection(member.component_id, { material_name: event.target.value })} /></label>
            <label>Elastic modulus (GPa)<input aria-label={member.name + " elastic modulus GPa"} type="number" value={section?.elastic_modulus_pa ? section.elastic_modulus_pa / 1e9 : ""} onChange={event => updateSection(member.component_id, { elastic_modulus_pa: Number(event.target.value) * 1e9 })} /></label>
          </div>
          <label>Material source or assumption<input value={section?.material_source ?? ""} onChange={event => updateSection(member.component_id, { material_source: event.target.value })} /></label>
          {index === 0 && sectionsMatch && lead && lead.material_name.trim() && lead.elastic_modulus_pa > 0 && hasSource(lead.material_source) &&
            <button type="button" onClick={() => edit({ sections: value.sections?.map(item => ({
              ...item, material_name: lead.material_name, material_source: lead.material_source, elastic_modulus_pa: lead.elastic_modulus_pa,
            })) })}>Use this material for all three members</button>}
          <p className="text-xs text-muted-foreground">Observed area {member.solid_rectangle_area_m2.toPrecision(5)} m² · second moment {member.solid_rectangle_inertia_m4.toPrecision(5)} m⁴</p>
        </fieldset>;
      })}
    </>,
    supports: <>
      <label>Base restraints<select aria-label="Guided base restraints" value={value.supports ?? ""} onChange={event => edit({ supports: event.target.value })}>
        <option value="">Choose a restraint</option>
        <option value="both_column_bases_fixed">Both column bases fixed</option>
      </select></label>
      <label>Support evidence or assumption<input aria-label="Guided support source" value={value.support_source ?? ""} onChange={event => edit({ support_source: event.target.value })} /></label>
      <label className="flex! items-start gap-2 space-y-0!">
        <input aria-label="Declare analytical joints" className="mt-1 accent-primary" type="checkbox" checked={jointsDeclared} onChange={event => edit({
          connections: event.target.checked ? graph.candidate_joints.map(joint => ({
            ...joint, behavior: graph.beam_offsets_m ? "rigid_offset" : "rigid",
            offset_m: graph.beam_offsets_m ? graph.connection_offsets?.find(offset => offset.beam_endpoint === joint.beam_endpoint)?.offset_m : undefined,
            idealization_approved: Boolean(graph.beam_offsets_m),
            source: value.connections?.find(item => item.beam_endpoint === joint.beam_endpoint)?.source ?? "",
          })) : [],
        })} />
        <span>Use {graph.beam_offsets_m ? "short massless rigid offsets" : "rigid coincident joints"} in the analytical model.</span>
      </label>
      {jointsDeclared && <label>Joint evidence or assumption<input aria-label="Guided joint source" value={value.connections?.[0]?.source ?? ""} onChange={event => edit({ connections: value.connections?.map(joint => ({ ...joint, source: event.target.value })) })} /></label>}
      <p className="text-xs text-muted-foreground">Physical joint and foundation capacity require separate checks. {graph.connection_offsets?.map(offset => offset.beam_endpoint + " offset: " + offset.offset_m.join(", ") + " m").join(" · ")}</p>
    </>,
    loads: value.load_cases ? <FrameLoadCasesEditor members={graph.members} cases={value.load_cases} combination={value.combination} change={load_cases => edit({ load_cases })} combine={combination => edit({ combination })} /> : <>
      <p className="text-xs text-muted-foreground">The positive eastward load is shared equally between the two column heads. Include any other load cases explicitly in Advanced mode.</p>
      <label>Total horizontal load (kN)<input aria-label="Guided total horizontal kN" type="number" value={value.load_n === undefined ? "" : Number(value.load_n) / 1000} onChange={event => edit({ load_n: event.target.value === "" ? undefined : Number(event.target.value) * 1000, load_pattern: "equal_horizontal_column_head_loads" })} /></label>
      <label>Load evidence or assumption<input aria-label="Guided load source" value={value.load_source ?? ""} onChange={event => edit({ load_source: event.target.value })} /></label>
    </>,
  };

  return <section className="space-y-2" aria-label="Structural inputs">
    <p className="text-xs font-medium">Frame geometry checked · {graph.length_m.toFixed(3)} m span · {graph.members.length} members</p>
    <p className="text-xs text-muted-foreground">{groups.filter(group => progress[group.id]).length} of 3 input groups complete</p>
    {groups.map((group, index) => {
      const next = groups[index + 1];
      const open = active === group.id;
      return <div key={group.id} className="rounded-lg border border-border">
        <button type="button" aria-expanded={open} aria-controls={"frame-inputs-" + group.id} className="flex w-full items-center justify-between gap-2 border-0! text-left" onClick={() => setActive(open ? null : group.id)}>
          <span className="font-medium">{group.label}</span>
          <span className="flex shrink-0 items-center gap-1 text-xs text-muted-foreground">
            {progress[group.id] ? <><Check className="size-3 text-primary" aria-hidden="true" />Complete</> : "To do"}
            <ChevronDown className={open ? "size-3 rotate-180" : "size-3"} aria-hidden="true" />
          </span>
        </button>
        <div id={"frame-inputs-" + group.id} hidden={!open} className="space-y-2.5 border-t border-border px-3 py-2.5 text-xs">
          {content[group.id]}
          {next && <button type="button" disabled={!progress[group.id]} onClick={() => {
            setActive(next.id);
            document.querySelector<HTMLButtonElement>('[aria-controls="frame-inputs-' + next.id + '"]')?.focus();
          }}>Next: {next.label}</button>}
        </div>
      </div>;
    })}
    <details className="workspace-inspector-disclosure">
      <summary>Advanced settings and source IDs</summary>
      <p className="text-xs">Units: {value.units ?? "SI"} · {value.elements_per_member ?? 2} elements per member.</p>
      <p className="break-all pb-2 text-xs">Source components: {graph.component_ids.join(", ")}</p>
    </details>
  </section>;
}
