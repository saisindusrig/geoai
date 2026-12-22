# Implementation plan for autonomous 3D engineering

This is the proposed build order for [Autonomous 3D engineering for StruvoCivil](./detailed-3d-model-builders.md). Every phase covers all 17 categories. The order follows shared dependencies. The tests below describe work to run during implementation. They do not certify the present software.

## Build order and proof of completion

| Phase | Start when | Result the owner can see | Evidence needed to finish |
| --- | --- | --- | --- |
| 1. Coverage and readiness | First | The same request shows the same capabilities, gaps and review limits in every entry point. | Reconcile all 775 contracts. Block false verification and sign-off. Run the first failure cases below. |
| 2. Inputs and project records | Phase 1 defines required data | The owner sees where each dimension came from, what is assumed and which decisions are fixed. | Import each supported format. Change a source, check the affected list and reopen an older project without losing data. |
| 3. Identity and editing | Phase 1 defines the component and revision fields | Clicking or naming a part selects the same physical copy. | Pass all three edit scopes in two copied halls, including repeated IDs, concurrent changes and undo. |
| 4. Discipline builders and equipment | Start checklists during phase 1. Integrate against phases 2 and 3. | Each supported facility has its required parts, equipment interfaces and calculations. | Meet the type checklist for each distinct design. Verify missing work stays visible and blocked. |
| 5. Coordinated changes | Start with the contracts in phases 2 and 3. Connect each builder when ready. | One change updates every affected discipline. The owner sees exceptions and choices. | Compare an incremental edit with a clean rebuild. Exercise failed, repeated and interrupted repairs. |
| 6. Review and deliverables | Use checked results from phases 4 and 5 | Complete preliminary work continues during review. Drawings, quantities and files show which revision they describe. | Exercise approval, rejection, changed inputs and export failure. Reopen files and compare them with saved parts. |
| 7. Qualification and rollout | Run checks throughout. Decide release after phase 6. | A project shows exactly which work was checked and which parts still need review. | Reconcile coverage by ID and applicable check, run full regression and size tests, and rehearse recovery from a failed upgrade. |

Phases 2 and 3 can run together. Different disciplines can develop in parallel against the same saved examples. Every builder change includes its assistant tools, Studio controls, intake, repair path and tests. Phase 6 checks the combined experience across disciplines.

## 1. Establish coverage and prevent false readiness

**First working change.** Show an accurate result for “Design a textile mill” in the assistant, Studio, direct API and a site containing a mill. Until its own builder is qualified, explain what is missing, let unrelated site work continue and keep the mill pending. A generic hall cannot satisfy the mill request. Repeat this check across the [17 category examples](./autonomous-3d-coverage.md) and every unbound type.

**Routing owner.** Apply the [generation contracts](../backend/app/core/generator_capabilities.py#L800) before the [standalone router](../backend/app/services/design/unified_router.py#L266), [site builder](../backend/app/services/design/mega_project_composer.py#L343), assistant, queued worker and legacy paths execute. Resolve aliases once. Validate units, dimensions and allowed use. Preserve all 775 IDs and nine catalogs. Keep host components, templates and site references in their intended roles.

**Evidence owner.** Record the required checks before generation. Index each by canonical type, zone, assembly or part, discipline, jurisdiction, standard, edition, amendment and check ID. Track support (`SUPPORTED`, `PARTIAL`, `UNSUPPORTED`) separately from execution, outcome and review. Require a reason for exclusions. A supported check without a current result is still pending.

| Code finding to address | Proposed change and first regression |
| --- | --- |
| The [pipeline snapshot](../backend/app/services/pipeline/command_service.py#L493) picks either steel or concrete, supplies empty solver data and sets convergence to true. | Select every required verifier by component and discipline. Give it real solver outputs. Remove the footing results from a steel frame on concrete bases. The steel result must not qualify the footing. |
| The [verifier aggregation](../backend/app/services/governance/independent_verifier.py#L130) can accept an empty set of comparisons. The [verifier selection](../backend/app/services/governance/multidiscipline_verifiers.py#L935) falls back to concrete for other structural disciplines. | Match every required comparison to actual values, units, tolerances and verifier version. Exercise an empty comparison, a changed load and an unregistered timber verifier. Each must prevent promotion. |
| The [Studio adapter](../backend/app/services/assistant/studio_intelligence_adapters.py#L314) derives solver success from audit entries and IFC validation from other checks. | Feed actual solver and IFC validation reports into one decision for each revision. Fail one applicable check, omit one, set one to partial and fail IFC validation separately. An unrelated standard outside the project scope must not block the project. |
| The [detail assessment](../backend/app/services/governance/readiness.py#L77) can award LOD 400 when only one part carries a fabrication mark and a detail exists. | Compare each required assembly with its expected parts and interfaces. Remove one required joint from an otherwise complete hall. Highlight that location and withhold the overall detail claim. |
| The [sign-off route](../backend/app/api/routes/engineering_audit.py#L684) accepts a minimum of DETAILED after specific checks. | Require current computational evidence and an explicit licensed reviewer decision for the exact revision. Test a failed verifier, a stale document fingerprint, an unresolved review and a missing required result. None may acquire professional approval. |

Reuse the [code coverage rules](../backend/app/services/governance/code_registry.py#L627) and [readiness evaluator](../backend/app/services/governance/readiness.py#L119). Require both applicable code support and a matching executed calculation. Present the same evidence in the editor, assistant, reports, approval and export routes.

### Prove completeness independently of the generated model

Before generation, derive the required roles, counts, locations, connections and permitted alternatives from each type’s requirements and confirmed design basis. Include supports, openings, fasteners, reinforcement, service endpoints, access space and temporary works where applicable. Record why an optional item can be absent. Keep this checklist independent of the builder’s output so a missing row in both the model and bill of materials still fails.

Compare expected and actual items by assembly and location. Detect missing, duplicate, misplaced, disconnected and wrongly substituted parts, even when totals balance. Report the expected role, actual finding, affected IDs and blocked checks. Test a missing washer, two anchors at the same point, an unsupported pipe and an omitted equipment connection. A repair must rerun the original checks.

## 2. Turn source files and decisions into a project record

**Intake.** Route all uploads through the [gateway](../backend/app/services/ingestion/gateway.py#L297). Check size, signature and SHA-256. Persist accepted sources with the project before temporary storage expires. Keep original and normalized values, units, coordinate system, location within the source, confidence and superseded versions. Reject malformed or conflicting data before it reaches a solver.

| Input | Required handling | Demonstration |
| --- | --- | --- |
| Text, location, survey and parcel | Separate intent and fixed choices from derived site values. Record sources for wind, climate, seismic and local rules. Mark unconfirmed soil, groundwater, utilities and local restrictions as assumed. | Change the site evidence. Only affected checks expire. A surveyed boundary stays fixed. |
| Photos, sketches and scanned PDFs | Correct orientation, skew and contrast. Show measured, estimated and missing dimensions separately. | An unclear dimension prompts a plain question. Conflicting scales block dependent calculations until resolved. |
| DXF, converted DWG and vector PDF | Read drawing units, layers, dimensions, grids and elevations. Preserve the conversion record. | Detect a metres versus millimetres conflict. Quarantine an unscaled or corrupt file. |
| IFC and STEP | Extract typed elements, placements, profiles and material data where present. Keep unknowns explicit. | Reopen a rotated assembly. Confirm transforms and flag missing material data. |
| GLB, glTF, OBJ and STL | Inspect scale, bounds and watertightness. Retain `GEOMETRY_REFERENCE_ONLY` until mapped to verified typed parts. | A detailed mesh supplies no automatic material grade, reinforcement or verification. |

**Assistant.** Extend the [discipline interface](../backend/app/services/assistant/discipline_intelligence.py#L204) and [Studio adapters](../backend/app/services/assistant/studio_intelligence_adapters.py#L2566). Keep the system prompt, tool permissions, planner, UI cards and server checks consistent. Ask two to four plain questions with defaults when several important choices are missing. Ask only for the unresolved choice if one remains. The owner determines use, budget, capacity and confirmed layout. Solvers choose technical parameters within those limits.

**Shared records proposed for phases 2 and 3**

| Record | Written by | Read by | Required information |
| --- | --- | --- | --- |
| Design basis | Intake and project service | Planner and solvers | Source revisions, normalized SI values, source tags, user locks, configured codes, assumptions and confirmations |
| Physical part | Builder | Viewer, checks and exports | Stable occurrence ID, catalog and variant, host, assembly, zone, placement, geometry, material, connection points, quantity rules and local overrides |
| Change request | Assistant or editor | Project service | Project and base revision, unique command ID, scope, targets, requested change and fingerprints of dependent inputs |
| Calculation and independent check | Solver and separate verifier | Review and readiness service | Inputs, provenance, formula, substitution, SI units, clause, edition, assumptions, result, limits, comparison, tolerance, solver and verifier versions |
| Revision and files | Project and export services | Owner and licensed reviewer | Parent revision, affected IDs, changed inputs, check results, blockers, readiness, file fingerprints, approval history and current review target |

Keep strict Pydantic contracts with `ConfigDict(extra="forbid", allow_inf_nan=False)`. Version the data formats, reject unknown fields and nonfinite numbers, and retain read access to earlier revisions. Migrate by writing a new working copy. Preserve original signed files and their fingerprints.

## 3. Make each physical part editable

1. **Assign identity at creation.** Extend [component identity](../backend/app/domain/universal_component.py#L64) and [part IDs](../backend/app/services/pipeline/part_slicers.py#L75). Keep geometry reuse separate from physical ownership. Copying a zone creates new occurrence IDs and remaps hosts, openings, connection points and references. Moving it preserves those IDs.
2. **Expose the same selection in both interfaces.** The [viewer](../frontend/components/viewport/PrecisionCadViewport.tsx#L272) and assistant resolve the same saved IDs. Show the selected part, its parent and the impact preview. Refine visible regions on demand. Hidden or unloaded parts still participate in counts and checks.
3. **Protect local choices.** Match by type revision, role, specification, compatible host and requested area. Show direct changes, automatic rechecks, locked items and exceptions separately. Expand an old grouped component only when the mapping is unambiguous and its count reconciles.
4. **Commit once.** Use the [command service](../backend/app/services/pipeline/command_service.py#L1681) to recheck rights, revision and matching set before saving. Refresh if the request is stale. One retry returns the same result. Undo creates a checked revision that preserves later unrelated edits.

Run the [two-hall test](./detailed-3d-model-builders.md#editing-from-site-to-part) for each edit scope. Repeat with a repeated valve, window and reinforcing bar. Compare assistant and editor results. Ambiguous old groups must remain inspectable with a clear explanation of the edit limit.

## 4. Build the whole facility across disciplines

**Shared rule.** Each builder receives a checked design basis, stable IDs and current upstream results. It returns typed parts, interfaces, quantities, source links and the checks it still needs. Validated deterministic solvers own engineering values. Independent modules compare governing results with separately derived values and established benchmarks. The assistant schedules this work and explains it.

The following modules are starting points to inspect and extend. Each row defines proposed responsibilities and tests. Having a module on disk gives no guarantee of design support.

| Owner and starting point | Inputs and work | What to pass on and how to test it |
| --- | --- | --- |
| Site and survey · [site profiles](../backend/app/services/site_profiles/service.py), [site composer](../backend/app/services/design/mega_project_composer.py) | Establish coordinate frames, existing assets, terrain, boundaries, building positions, roads and service corridors. | Supply common coordinates, access limits and evidence. Rotate two zones and check every host, connection direction and boundary. Block automatic movement of fixed zones. |
| Architecture · [spatial engine](../backend/app/services/design/arch_spatial_engine.py), [building generator](../backend/app/services/design/arch_generator.py) | Convert uses, storeys and access requirements into rooms, openings, roofs, finishes, stairs and circulation. | Supply grids, openings and reserved clearances. Move a stair and reconcile slab holes, headroom, doors, finishes and schedules. |
| Analysis · [loads](../backend/app/services/design/frame_loads.py), [structural solver](../backend/app/services/design/structural_solver.py) | Translate approved geometry, applicable combinations and equipment actions into analysis members, connections and supports. | Map each case, force, displacement and reaction back to physical IDs. Compare an independent benchmark and fail a disconnected model. |
| Steel and fabrication · [steel design](../backend/app/services/design/steel_is800_design.py), [connections](../backend/app/services/design/steel_connections_design.py), [hardware](../backend/app/services/design/hardware_assemblies.py) | Size members and detail stiffeners, plates, bolts, washers, welds, holes, bases and anchors. | Derive plate and fastener geometry from the same solved joint. Force the bolt-size change in the brief. Compare the joint calculation, section view, parts list and machine file. |
| Concrete and reinforcement · [RCC design](../backend/app/services/design/rcc_design_engine.py), [bar generation](../backend/app/services/design/rebar_generator.py) | Translate member and foundation demands into concrete geometry, bars, bends, cover, laps, embedments and openings. | Pass bar marks and lengths to schedules. Move a penetration and check the changed cage, independent detailing checks and totals. |
| Timber and long spans · [structural frames](../backend/app/services/design/structural_frames.py#L669) | Use the verified material system, spans, panel layout, joint data and supports. Add missing dedicated solvers and verifiers. | Trace a span change to arches, panels, connectors and reactions. Withhold verification if a material or connection lacks a matching check. |
| Ground and foundations · [geotechnical calculations](../backend/app/services/design/geotech_calculations.py), [foundations](../backend/app/services/design/foundation_system.py) | Combine site evidence with reactions, equipment bases, anchor layouts and ground constraints. | Return support assumptions, settlement results, footing or pile geometry and interface forces. Replace assumed ground data and recheck supports and reinforcement. |
| Equipment integration · [catalog](../backend/app/services/design/mep_catalog.py), [routing](../backend/app/services/design/mep_routing.py) | Match the exact supplier configuration, service duties, loads, anchor layout, connection points and maintenance space. | Pass mountings to structures, connection points to services and access envelopes to architecture. Use the substitution test below. |
| Mechanical, electrical, plumbing and fire · [networks](../backend/app/services/design/mepf_network_solver.py), [electrical](../backend/app/services/design/mepf_electrical_etap.py), [routing](../backend/app/services/design/mep_routing.py) | Size and coordinate systems, fittings, supports, openings, electrical routes, drainage and fire protection against current loads and reserved space. | Return loads, routes, connections, clearances and schedules. Change beam depth and verify the new route, capacity and access. Expose missing fire or other specialist checks. |
| Roads, rail and aviation · [transport](../backend/app/services/design/transport_generator.py), [corridors](../backend/app/services/design/civil_corridor_and_hydrology.py) | Use survey, alignment, levels, traffic or operating requirements and constraints. | Supply profiles, pavement, crossings, drainage and earthwork quantities. Shift the alignment and compare affected stations and boundaries. |
| Bridges and underground works · [bridge and rail](../backend/app/services/design/civil_bridge_rail_engine.py), [transport calculations](../backend/app/services/design/transport_calculations.py) | Coordinate alignment, supports, bearings, deck or lining, ground interfaces, access and service openings. | Move a support or service opening. Check geometry, reactions, ground interfaces, clearances and specialist coverage for the actual type. |
| Water, marine, energy and special works · [special structures](../backend/app/services/design/special_infra_generator.py), [calculations](../backend/app/services/design/special_infra_calculations.py) | Define the actual type and its water, terrain, operating, support and equipment interfaces. Add specific adapters wherever a shared builder lacks coverage. | Change a water level, pump or equipment support. Compare affected interfaces and independent results. Keep unsupported specialist checks visible. |
| Construction, quantities and cost · [sequencing](../backend/app/services/design/lod_sequencing_reality.py), [cost](../backend/app/services/calculations/cost.py) | Use actual components, construction dependencies, temporary works, rate source and date. | Reconcile installed quantities, exclusions and temporary items. Test a sequence cycle, a duplicated item, unknown prices and a budget overrun. Never treat missing prices as zero. |

### Equipment substitution test

1. Use two documented configurations that share the same outside shape. One has a different operating load, anchor pattern and connection point. Retain the supplier issue, file fingerprint, units and model identifier for each value.
2. Filter by required duty and physical compatibility. Rank eligible choices against the owner’s stated priorities. Explain the choice and retain an assumed selection until confirmed. An unknown model must never silently select the first variant.
3. Put one copy in each hall. Confirm the replacement in the rotated hall only. Check that the selected equipment, loads, bases, foundations, anchors, service sizes, connection directions, access and quantities update together.
4. Delete one supplier value. Verify the affected detail stays pending and independent work continues. Restore the value from a revised document. Recheck only the affected scope and compare it with a fresh full calculation.

### Close every generation gap

Track the [23 missing bindings](./autonomous-3d-coverage.md#entries-awaiting-a-verified-generator) from phase 1. For each, define the required assemblies, specialist boundaries, accepted inputs, applicable checks and expected files. Add or extend its builder, solver, verifier, API, assistant and Studio paths together. Replace the blocked test with a positive case only after the named facility and a changed version pass. Keep negative tests for incomplete inputs and unsupported conditions. A shared template must demonstrate every type it serves.

### Check each construction stage

The [schedule builder](../backend/app/services/design/lod_sequencing_reality.py#L336) infers default stages from part names and categories. The [sequence gate](../backend/app/services/design/bim_qa_gate.py#L571) checks timing and dependencies. Keep inferred dates provisional. Extend the [steel access checks](../backend/app/services/design/steel_math_to_bim_gates.py#L124) and [reinforcement checks](../backend/tests/test_rebar_validation_and_constructability.py#L70) to the actual state at each stage.

1. Resolve task prerequisites to specific parts and operations. Include temporary works, installation, inspection, support removal and handover. Flag ambiguous or missing prerequisites.
2. Rebuild the active model before and after each change in support or loading. Include only installed parts and active temporary works. Run applicable stage calculations and independent checks against the documented construction method, loads and material state.
3. Check whether parts can reach their positions and be installed. Compare delivery and lifting paths, available equipment, workspace, access for tools and inspections, and any required waiting or release conditions with verified project data.
4. Show the first blocked step, affected parts, reason and evidence needed. A missing stage solver, lifting specification or method leaves the step unverified. Recheck all affected stages when geometry, sequence or equipment changes.

**Test.** Keep the final geometry identical in two cases. Remove a temporary support too soon in one and obstruct installation access in the other. Require distinct stage failures. Restore valid conditions and compare the staged results with the independent reference case. A completed schedule alone cannot establish feasibility.

## 5. Recalculate changes and stop failed repairs

**One change from request to saved result**

| Step | Work | Failure behavior |
| --- | --- | --- |
| Resolve | The project service reads the base revision, selected IDs and fixed choices. Preview changed parts, required rechecks and cost implications. | Refresh stale targets. Ask the owner before a wider edit, a major layout change or a change to confirmed requirements or budget. |
| Invalidate | Extend the [dependency graph](../backend/app/services/governance/dependency_graph.py#L149) with instance, equipment, site, review and output links. Mark affected results out of date immediately. | Missing edges or handlers block the affected result. Preserve the last passing revision. |
| Recompute | Register real functions for the [assistant change tool](../backend/app/services/assistant/site_tools.py#L2011). Run prerequisites first. Record input and result fingerprints for each step. | An affected item is current only after the handler returns validated evidence. Cancel or retry interrupted work against the same source. |
| Coordinate | Handle feedback such as heavier foundations changing support stiffness inside a bounded solve. Check fixed constraints after every attempt. | Stop on nonconvergence, a repeated failure, a broken constraint or the attempt limit. Report the cause and feasible alternatives. |
| Verify and save | Recheck governing values independently, run strict BIM checks, refresh the impact summary and save one consistent working revision. | Suppress stale files. Keep failed candidates outside the passing history. Continue unrelated work. |

Use the [existing repair controller](../backend/app/services/governance/self_healing.py#L239) with a proposed shared budget of four automatic repair attempts per change, or a stricter applicable limit. Count nested assistant retries against the same budget. Keep numerical solver iteration limits separate and record convergence explicitly.

**Proof.** Increase crane capacity while holding the hall height fixed. Trace the frame, joints, base reactions, anchors, pedestal, foundation, reinforcement, services and outputs. Compare each affected result with a clean rebuild under the same input and solver versions. Unchanged copies retain IDs and quantities. Repeat with a missing handler, a forced cycle, an exhausted retry budget, an interrupted job and a conflicting ceiling height.

### Prevent an older job from replacing current work

Apply the same rules to calculation workers, recommendations, quantities, sheets, cached geometry, viewer data and exported files. A later completion time says nothing about which inputs are current.

| Boundary | Existing behavior to address | Proposed control |
| --- | --- | --- |
| Queue and cache | [Generation caching](../backend/app/services/ai/orchestrator.py#L441) uses parameters and context. | At dispatch record project, scenario, base revision, command and attempt IDs, input and dependency fingerprints, source versions, solver, catalog and code versions. Reuse a result only when all inputs relevant to that result match. |
| Worker completion | The [finalizer](../backend/app/services/design/finalization_pipeline.py#L400) can reuse the newest scenario revision and [attach quantities and files](../backend/app/services/design/finalization_pipeline.py#L446). | Recheck expected project and scenario revisions under the [existing lock and preconditions](../backend/app/services/pipeline/command_service.py#L939). Stage files separately. Only the current, uncancelled attempt may publish its matching result and file list together. Discard or isolate obsolete results. |
| Cost and reports | [Estimates](../backend/app/api/routes/estimates.py#L15) are selected by creation time and [exports](../backend/app/api/routes/exports.py#L410) can select records separately. | Bind estimates, reports and files to the same model revision and source checks. Include that identity in [the client selection](../frontend/hooks/useProjectData.ts#L287). Reject an inconsistent package. |
| Viewer and sheets | The [viewer](../frontend/lib/model-url-resolution.ts#L77) can fall back to another scenario. The [sheet tool](../backend/app/services/assistant/site_tools.py#L2075) can substitute another view. | Resolve the exact revision, scenario, storey and view. Show pending or unavailable if absent. Keep previews and history clearly labelled. Ignore late responses when the user changes selection. |
| Restoring a session | The [editor](../frontend/hooks/useEditableModelEditor.ts#L278) can default missing verification and BIM results to a pass. | Apply [saved evidence checks](../backend/app/services/design/saved_result_view.py#L68) before display. Missing results are unknown. The server determines readiness and sign-off from current evidence. |

**Regression.** Queue A, change a machine load and complete B in the same scenario. Let A return last, retry it and reload the browser. Only B may supply current calculations, prices, drawings, model, files and review evidence. Repeat with a different scenario, cancellation and the same geometry under a changed supplier issue, solver version or code edition. Extend the [cache tests](../backend/tests/test_compositional_generation_e2e.py#L324). Test reopening B when only A has a GLB or sheet. B must show the missing item.

### Compare design alternatives

Extend the [existing comparison tool](../backend/app/services/assistant/tradeoff_studio.py#L226) and [its tests](../backend/tests/test_tradeoff_studio.py). It currently uses [concept estimates](../backend/app/services/assistant/tradeoff_studio.py#L16) and can rank by site fit. Keep those estimates clearly identified. After initial design and material changes, generate a bounded set of relevant alternatives in separate working copies. Do not trigger recursive comparisons from those copies.

Hold use, geometry constraints, site evidence, loads, code edition and required checks constant. Run the same solvers, independent checks, stage checks and coordination for each option. Exclude failures from recommendations. Show incomplete options only as pending studies. Report tradeoffs against the current design and limit any best-option claim to the tested set.

| Comparison | Evidence to show | When to withhold the claim |
| --- | --- | --- |
| Lower cost | Changed quantities, dated local rates, installation, transport, equipment, waste and temporary works on the same cost basis | Missing prices, inconsistent scope or uncertainty large enough to reverse the ranking |
| Greater capacity | Independently checked reserve for the same governing load cases, limiting component and any change in controlling failure mode | Incomparable loads, missing checks or a stronger member that only shifts the limit to its connection or foundation |
| Easier construction | Changes in distinct sizes, handling, access, lifts, temporary works, installation steps and verified sequence conflicts | Unverified methods or unavailable equipment that determine feasibility |

Show one option under several headings if it earns them. If objectives conflict, show the tradeoff without silently changing priorities. If no option improves the design, say so. Applying a suggestion follows the same owner checkpoints and revision checks as any other change.

**Test.** Include a low-price option that fails a required check, an option with missing rates, a higher-capacity option that costs more and an easier assembly with fewer unique components. Verify the explanation and ranking after a rate change. Confirm that comparison alone never overwrites the working design.

## 6. Keep preliminary work moving and control release

**Working history.** Keep the reviewed snapshot fixed while allowing a complete preliminary branch. Record the revision and input fingerprints used by each dependent item. Reconcile review changes by rebuilding the affected items against the latest valid inputs. A later edit never inherits an earlier signature. Exercise all [review outcomes](./detailed-3d-model-builders.md#while-a-review-is-pending).

**Save and release.** Apply [all six BIM gates](../backend/app/services/design/bim_qa_gate.py#L821) with `strict_catalog_identity=True`. Check identity, connectivity, clashes, rebar, construction sequence and evidence. Require zero floating parts and zero critical clashes. Enforce applicable steel calculation-to-geometry checks too. Test each gate with one deliberate failure. A passing draft with [review still required](../backend/app/services/design/bim_qa_gate.py#L875) cannot be released.

| Highest supported state | Evidence and owner experience |
| --- | --- |
| CONCEPTUAL | Show massing, a reference or unresolved dimensions. Explain what must be confirmed. |
| PRELIMINARY | Show the coordinated draft with all assumptions and pending technical reviews. Mark every dependent output preliminary. |
| DETAILED | Confirm required LOD 350–400 geometry and detailing by assembly. Show remaining calculation and review blockers. |
| COMPUTATIONALLY_VERIFIED | Require complete current solver, independent comparison, code coverage, BIM and actual IFC validation evidence. Show pending licensed review. |
| PROFESSIONALLY_APPROVED | An authorized licensed professional explicitly signs the matching revision. Record who, when, exact scope, fingerprint and evidence. Apply file completion and project release rules separately. |

**One set of files per revision.** Build from the [saved model and deliverables](../backend/app/services/design/deliverables_package.py#L45). Replace [fallback audit values](../backend/app/services/design/deliverables_package.py#L99) with real evidence or explicit gaps. Link the owner summary and engineering dossier to the same revision. List the intended files, status, fingerprints and applicable checks. A failed export may be retried without changing the design. Prevent mixed or partial packages from being marked complete.

| Output | Comparison after reopening |
| --- | --- |
| Three.js, Trimesh GLB, OpenCASCADE STEP and IFC4x3 | Compare occurrence identity or explicit mapping, world position, orientation, dimensions, openings, solids, watertightness where required, material, counts and quantities. Validate IFC semantics with [IDS](../backend/app/services/exports/ids_validator.py) on the actual artifact. |
| Plans, sections, elevations and details | Compare dimensions, levels, openings and marks with the revision. Exercise the [model DXF route](../backend/app/api/routes/exports.py#L318), the [legacy stub](../backend/app/api/routes/exports.py#L555) and [Studio sheet generation](../backend/app/services/assistant/studio_intelligence_adapters.py#L681). Expose only working downloads and make legacy behavior explicit. |
| Material lists, bar bending, quantities, services and cost | Reconcile each row to part IDs, quantities, units and source rates. Keep assemblies and their children from counting twice. |
| Fabrication and engineer report | Compare piece marks, profiles, holes, cuts and applicable STEP and DSTV files with solved parts. Preserve the [fabrication lock](../backend/app/api/routes/exports.py#L239). Link every governing value to its calculation, assumptions and reviewer evidence. |

### Reconcile calculations, geometry, sheets and reopened files

For each governed part, link the solved value and units to a model property, drawing view, dimension or callout, schedule row and applicable export entities. Map one calculation to multiple physical parts where appropriate. Record intentional simplifications by view and format. Use a stable mapping when a format cannot retain the original ID.

The [steel builder](../backend/app/services/design/steel_archetypes.py#L1228) can retain a fixed bolt diameter in plate metadata while the [cluster](../backend/app/services/design/steel_archetypes.py#L1250) uses the selected diameter. The [drawing routine](../backend/app/services/design/steel_sheet_generator.py#L417) draws fixed rows of symbols. Test whether every detailed view reflects the solved layout. Label illustrative views as schematic and keep them out of fabrication evidence.

Read actual dimensions, marks and quantities back from the generated artifacts. Compare projected geometry with the drawing scale and view transform. Check units, tolerances and rounding rules established before testing. Require exact identity mappings and counts. Text labels, visual similarity and matching revision numbers alone cannot establish agreement.

Record each supported viewer, version, format, importer and tested feature. Open a rotated, mirrored and offset assembly in each applicable reader. Test wrong units, lost holes, a stale annotation, an omitted bar and a duplicated bolt separately. Report the mismatched property and affected file. Block issue until a regenerated set passes. List untested readers explicitly.

## 7. Qualify the system and preserve existing projects

| Test area | Starting suites | Required evidence |
| --- | --- | --- |
| Contract and routing | [Registry](../backend/tests/test_generator_capabilities.py), [routing](../backend/tests/test_unified_3d_routing.py) | All 775 contracts, nine catalogs, 20 aliases and every supported entry point agree. Account for all 456 distinct structure types. |
| Inputs and site composition | [Gateway](../backend/tests/test_ingestion_gateway.py), [multi-zone projects](../backend/tests/test_mega_project_and_clarification.py) | Valid, corrupt, ambiguous, scaled, transformed and revised inputs produce traceable outcomes. |
| Calculations and review | [Governance](../backend/tests/test_multidiscipline_governance.py), [approval](../backend/tests/test_governance_architecture.py#L866), [BIM](../backend/tests/test_bim_qa_gate.py#L243) | Establish expected results and tolerances from independent references before running each case. Include boundary, failure and missing evidence cases. A raw builder passing BIM checks proves only that tested geometry. |
| Editing and interfaces | [Assistant](../frontend/components/ai/SiteAssistant.test.tsx), [editor](../frontend/hooks/useEditableModelEditor.workflow.test.tsx), [viewport](../frontend/components/viewport/StudioContractRegressions.test.tsx) | The same request through chat, editor and API yields the same changes, exclusions, checkpoints and review status. |
| Geometry and files | [Three engines](../backend/tests/test_steel_3engine_parity_and_exports.py), [Studio parity](../backend/tests/test_pipeline_ocp_and_studio_parity.py) | Extend comparison across all applicable types. Reopen actual generated binaries. Report missing dependencies and skipped checks as untested. |

**Scale.** Measure opening time, selection latency, memory, recalculation time and export time on the same reference machine before and after changes. Test below, at and above 12 zones and 3,500 components, including detailed repeated hardware. Use spatial loading, shared geometry and partitioned calculation jobs when needed. Reconcile boundary clashes, shared services and total quantities across partitions. A failed or oversized job must explain the limit and never drop parts silently.

**Proposed performance test.** Keep the design and camera path fixed. Record device, browser, worker capacity, network and cold versus warm cache. Compare median and 95th percentile times with a recorded baseline and declare the supported size and response targets before qualification. Exercise selection and navigation while recalculation and export run. Include a workload beyond both current limits that must finish successfully. Refusing every larger project cannot pass the expansion test. Count physical occurrences independently of render batches before save, after reload and after full export. Require zero omissions and duplicates.

**Failure tests.** For every case, capture the input revision, injected fault, expected block, observed message, retained result, retry outcome and active revision after reload.

| Deliberate fault | Required result |
| --- | --- |
| Wrong units, damaged upload, invalid number or missing supplier value | Quarantine unsafe input, explain the unresolved field and preserve independent work. |
| Missing part, changed drawing, failed solver, empty verification or skipped stage | Identify the affected item and block verification, release and sign-off. |
| Old job finishes last, user switches scenario or edits during export | Preserve current results. No file, quantity, calculation or approval crosses revisions. |
| Worker crash, timeout, lost connection, duplicate retry or storage failure midway through save | Recover the previous passing revision or the complete new one. No partial publication or duplicate command. |
| Missing approval evidence, fabricated status, invalid reviewer or changed document fingerprint | Reject approval on the server. Show the same blocked state in the assistant, editor and reopened report. |

**Recovery.** Start with copies of older projects. Compare old and new results in isolation, migrate only verified mappings and keep originals readable. Test interruption during migration and save, cancellation during export, a worker retry and restoration of the last passing revision. Roll back the affected capability if its evidence fails. Keep unrelated capabilities available.

**Completion.** Produce a local result table by registry ID, supported input range, revision, check, result and evidence location. Show passes, failures, unsupported cases and untested work separately. Require every applicable check and output for each promised capability. Keep the all-structure goal open while any required type lacks its own evidence. Record limitations in the owner summary and engineer dossier.
