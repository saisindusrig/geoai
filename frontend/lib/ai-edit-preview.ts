import type { EditableModelDocument } from './types';
import { attachmentOf, validateAttachments } from './platform-attachments';

/** Validate the existing patch contract; never trust a second, unrelated candidate. */
export function validateAiEditPreview(value: unknown, source: EditableModelDocument, revisionId: number) {
  const fail = () => { throw Error('Malformed, unsupported or conflicting AI proposal. Nothing applied.'); };
  if (!value || typeof value !== 'object') return fail();
  const p = value as Record<string, unknown>;
  if (p.base_revision_id !== revisionId || !Array.isArray(p.patch) || !p.patch.length || p.patch.length > source.components.length ||
      !Array.isArray(p.warnings) || !p.warnings.every(v => typeof v === 'string') ||
      !Array.isArray(p.validation_errors) || !p.validation_errors.every(v => typeof v === 'string')) return fail();
  const expected = structuredClone(source), ids = new Set<string>();
  for (const item of p.patch) {
    if (!item || typeof item !== 'object') return fail();
    const c = expected.components.find(c => c.id === item.component_id);
    const changes = item.changes;
    if (!c || c.locked || !c.visible || attachmentOf(c) || c.geometry.kind === 'asset_instance' || ids.has(c.id) || !changes || typeof changes !== 'object' || Array.isArray(changes)) return fail();
    ids.add(c.id);
    // Reuse the inspector's editable field boundary. Engineering metadata,
    // quantities, approvals, source and identity are never AI-editable here.
    const keys = Object.keys(changes);
    if (!keys.length || keys.some(k => !['name', 'transform', 'geometry', 'material'].includes(k))) return fail();
    if (c.geometry.kind === 'cad_mesh' && keys.some(k => k !== 'name' && k !== 'transform')) return fail();
    Object.assign(c, changes);
    if (typeof c.name !== 'string' || !c.name.trim() || c.name.length > 500) return fail();
    const t = c.transform;
    if (!t || Object.keys(t).some(k => !['position', 'rotation_deg', 'scale'].includes(k)) ||
      ![t.position,t.rotation_deg,t.scale].every(v => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite)) || t.scale.some(v => v <= 0) ||
      (c.geometry.kind === 'cad_mesh' && t.scale.some(v => v !== 1))) return fail();
    if ('geometry' in changes) {
      const original = source.components.find(v => v.id === c.id)!;
      if (c.geometry?.kind !== original.geometry.kind || !['box','cylinder'].includes(c.geometry.kind)) return fail();
      const g = c.geometry;
      if (g.kind === 'box' && (!Array.isArray(g.size) || g.size.length !== 3 || !g.size.every(v => Number.isFinite(v) && v > 0))) return fail();
      if (g.kind === 'box' && Object.keys(g).some(k => !['kind','size'].includes(k))) return fail();
      if (g.kind === 'cylinder' && (Object.keys(g).some(k => !['kind','start','end','radius_m'].includes(k)) || !Number.isFinite(g.radius_m) || g.radius_m <= 0 || ![g.start,g.end].every(v => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite)) || g.start.every((v,i) => v === g.end[i]))) return fail();
    }
    if ('material' in changes) {
      const m = c.material;
      if (!m || Object.keys(m).some(k => !['name','color','roughness','metalness'].includes(k)) || typeof m.name !== 'string' || !/^#[\da-f]{6}$/i.test(m.color) || ![m.roughness,m.metalness].every(v => Number.isFinite(v) && v >= 0 && v <= 1)) return fail();
    }
  }
  // Canonical comparison ignores JSON property order, not values or extra fields.
  const canonical = (v: unknown): string => JSON.stringify(v, (_k, x) => x && typeof x === 'object' && !Array.isArray(x) ? Object.fromEntries(Object.keys(x).sort().map(k => [k,x[k]])) : x);
  if (canonical(expected) !== canonical(p.candidate_document) || validateAttachments(expected).length) return fail();
  return expected;
}
