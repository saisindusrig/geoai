# Autonomous 3D engineering for StruvoCivil

An owner should be able to describe a project in everyday language and receive a detailed, editable 3D model with coordinated calculations, drawings, and quantities. The assistant should carry changes through the whole design and explain what still needs confirmation or professional review.

## In scope

- **Cover all structure types from the start.** Apply one engineering standard across all 17 structure categories. Account for all 775 registry entries and preserve their roles, including alternate names, components and site references. Use examples from several disciplines to judge the result.
- **Design the whole facility.** Coordinate buildings, access roads, grading, drainage, utilities and fire protection on one site. Keep surveyed locations and confirmed site constraints fixed.
- **Integrate equipment using verified manufacturer specifications.** Position each machine and coordinate its foundations, anchors, service connections and maintenance space. The manufacturer supplies the machine design. StruvoCivil designs the works needed to install and support it.
- **Recommend equipment automatically.** If the owner has yet to choose a machine, suggest a suitable model from a verified manufacturer catalog. Explain the fit, continue preliminary planning and recheck affected work when the owner confirms the selection.
- **Understand the request.** Interpret prompts and supported reference files. Ask plain questions about missing choices, keep confirmed dimensions and loads fixed, and identify assumed site data.
- **Work autonomously with owner checkpoints.** Calculate, redesign, check and save working revisions automatically. Ask before changing a confirmed requirement, the budget, the intended use or a major layout decision. Keep required project reviews and licensed sign-off with authorized people.
- **Continue complete preliminary design during review.** Let every affected discipline work from the latest checked draft. Label dependent models, sheets and quantities as preliminary. Recalculate affected work after review and keep issued versions available as history.
- **Build editable parts.** Let the owner inspect and change one physical part, its entire assembly or all matching copies in a chosen area or across the project. Include structural members, connections, foundations, reinforcement, architectural finishes and building services, down to individual bolts, welds, plates and holes where applicable.
- **Check and correct the design.** Use deterministic solvers and independent checks. Limit automatic repair attempts. Explain unresolved failures and the choices available to the owner.
- **Find missing parts.** Derive what each assembly needs from the project requirements before building it. Highlight missing, duplicated or misplaced parts in the model and identify the exact work they block.
- **Finish the 23 missing structure types.** Require each named facility to pass generation, editing, calculation, coordination and export tests. Keep every outstanding type visible until its evidence is complete.
- **Suggest better designs automatically.** Compare the current design with alternatives that cost less, provide more capacity under the same loads or are easier to build. Show the tradeoffs and evidence behind each claim. Keep confirmed choices fixed.
- **Check each construction stage.** Show the sequence, temporary supports, access and installation constraints. Identify the first stage that fails or lacks evidence and explain what must change.
- **Keep changes coordinated.** Recalculate affected parts across disciplines after an edit, check for clashes, and update drawings, quantities and exports to match the saved revision.
- **Match calculations, models and drawings.** Trace each required part from its calculation to the saved geometry, dimensions, schedules and reopened files. Check every supported viewer and export format against the same design.
- **Keep large projects responsive.** Measure interaction times on detailed sites. Preserve every part, including hidden items and those crossing zone boundaries.
- **Protect current work from failures.** Reject late results, preserve the last passing model and test corrupt files, interrupted jobs, conflicting edits and failed exports. Never approve an incomplete or unverified design.
- **Deliver results for both audiences.** Give the owner a plain summary and the engineer traceable calculations, drawings, schedules, 3D exchange files and applicable fabrication files.

The [StruvoCivil engineering standards](../AGENTS.md) govern every step. Report each revision’s readiness, flag unconfirmed inputs as `ASSUMED`, and reserve professional approval for a recorded licensed engineer’s sign-off.

## Proposed implementation order

The [seven-phase implementation plan](./autonomous-3d-implementation.md) maps each responsibility to existing code, defines what the next module needs and specifies a test for each handoff. Start all 17 categories together. Track the [23 types awaiting a verified generator](./autonomous-3d-coverage.md#entries-awaiting-a-verified-generator) separately so the team can see which facilities still need work.

| Work | Why it comes here |
| --- | --- |
| 1. Establish coverage and readiness | A plausible model can still lack required parts, calculations or checks. First make those gaps visible and prevent false approval. |
| 2–3. Capture inputs and identify parts | Build both in parallel. The assistant needs a reliable source for each value and a stable target for each edit. |
| 4–5. Complete discipline builders and coordinate changes | Connect each builder to actual solver results, independent checks and the work that depends on it. Compare edits with a full rebuild. |
| 6–7. Review, export and qualify | Prove that reviews follow the correct revision, reopened files agree and older projects survive the change. |

**A working draft and an approved design have different requirements.** A draft can continue with assumptions clearly marked. Before professional sign-off, require complete computational verification for the reviewed scope and a licensed reviewer’s explicit decision on that revision. A partial review can never approve a whole facility. A pending review never transfers automatically to later edits.

### Twelve checks for acceptance

These are completion criteria. Each test needs recorded results before the team can claim it passes.

| Requirement | Demonstration |
| --- | --- |
| 1. Complete assemblies | Remove a required part from both the model and its parts list. The source requirements still reveal the omission and its location. |
| 2. Matching calculations, geometry and sheets | Change a solved bolt size. Detect an old hole diameter or drawing callout even if every file has the same revision number. |
| 3. Automatic updates | Compare an incremental edit with a clean rebuild. All affected results agree within declared tolerances. Unrelated items stay fixed. |
| 4. Individual editing | Select one bolt in a copied hall, edit it and reopen the project. Its matching copy stays intact. |
| 5. All 23 missing types | Each named type passes through the assistant, Studio, API and site builder. No substitutions or missing checks count as completion. |
| 6. Viewer and export accuracy | Reopen every applicable format. Compare identity, position, scale, orientation, dimensions, quantities and supported properties. |
| 7. Better alternatives | Show evidenced [cost, capacity and construction comparisons](./autonomous-3d-implementation.md#compare-design-alternatives) and exclude a cheaper option that fails a required check. |
| 8. Construction feasibility | Detect a [failed intermediate stage](./autonomous-3d-implementation.md#check-each-construction-stage) even when the final model passes. |
| 9. Large projects | Meet declared response and memory targets on the reference workload with zero missing or duplicated occurrences. |
| 10. Current calculations | Start two calculations and finish the older one last. The newer model, report, files and approval history remain current. |
| 11. Failure recovery | Interrupt a save and retry it. Preserve the last passing revision and create no duplicates or mixed file sets. |
| 12. Approval integrity | Try to approve a design with a required result missing, failed or stale through each supported route. Every attempt must fail. |

## How the assistant handles a change

Suppose the owner confirms a machine that needs a larger base and a different power connection. The assistant should recalculate the supports, coordinate the services and check the effect on the rest of the site.

| What happens | Assistant behavior |
| --- | --- |
| The work fits the confirmed requirements, layout and budget | Check the affected parts, save the passing working revision and summarize the changes. |
| The proposed base would narrow a required aisle, move a production line or require a larger budget | Keep the existing decision in force. Show the owner the affected area, explain the tradeoff and ask for a choice before applying it. |
| The checks still fail after the allowed repair attempts | Preserve the last passing revision. Show what failed and which alternatives are available. Keep the affected work blocked. |
| A technical review or professional sign-off is due | Show the exact revision to the authorized reviewer. The assistant can prepare the evidence. Only the reviewer can record the decision. |

### Proposed controls for working revisions

- **Keep decisions tied to the revision.** Record the selected option and its source revision. If another editor changes the affected area, check the new design before applying the answer. Preserve unrelated edits and earlier approved versions.
- **Make owner questions available during automatic work.** The [autonomous tool filter](../backend/app/api/routes/site_assistant.py#L843) currently removes the clarification tool. Keep plain-language questions available and require explicit human action for approval. A repair should leave human review comments open for their reviewers.
- **Save passing work.** Apply the six pre-save checks with strict catalog identity. Store failed attempts separately so the last usable model stays available. The [existing repair path](../backend/app/services/assistant/site_tools.py#L4651) can save changes in warning mode.

### While a review is pending

The owner can explore the complete preliminary design while the reviewer checks a particular revision. For example, a duct can be routed around a beam while the frame awaits review. If the reviewer requests a deeper beam, the assistant must recheck the space below it before showing the duct route as current.

| Event | What the owner sees | What happens to the work |
| --- | --- | --- |
| Frame submitted for review | The frame, ceilings, ducts, pipework and cable routes appear together. The draft identifies the pending frame review. | Use the latest checked frame geometry for the preliminary layout. Record the source version for each dependent result. |
| Reviewer changes the beam | Affected routes and sheets show “Updating” until checked again. | Recalculate the affected structure, supports, clearances and routes. Refresh the quantities and sheets. Preserve unrelated edits. |
| A reroute would reduce the confirmed ceiling height | A plain explanation with alternatives. | Keep the height fixed and pause the conflicting change for the owner. Continue other work. |
| Reviewer accepts the frame | The frame’s review status changes. Other items show their own pending checks. | Confirm the reviewed version still matches its inputs. Recheck affected results. Release requires the applicable checks, approvals and current files. |
| Reviewer rejects the frame | The last usable design and a clear reason for the block. | Retire dependent results based on the rejected version. Rebuild from a valid alternative, or explain what decision is needed. |

**Proposed design.** Give working revisions their own history alongside the [approved project workflow](../backend/app/services/pipeline/command_service.py#L1605). The current [preview](../backend/app/services/pipeline/command_service.py#L1450) shows an approximate area. Use the [site compiler](../backend/app/services/design/mega_project_composer.py#L313) to build real draft components and check them together. Reuse the [source and dependency checks](../backend/app/services/assistant/draft_preview.py#L25) to detect changed inputs before saving or accepting a result. Keep downstream drafts tied to their source so an earlier approval cannot silently apply to a changed design.

## Editing from site to part

The owner opens the site, enters a hall, selects a roof joint and inspects a single bolt. The viewer can load an overview first and refine visible areas using the [existing geometry cache](../frontend/lib/native-catalog.ts#L58). Zooming out or temporarily hiding a layer should have no effect on calculations, quantities or the contents of a full export.

The [steel builder](../backend/app/services/design/steel_archetypes.py#L499) groups several fasteners in one component. The [viewer](../frontend/components/viewport/PrecisionCadViewport.tsx#L272) selects that component as a unit. Repeated parts need distinct identities if an owner is to target one of them. Reuse identical geometry for display while keeping the location and ownership of each copy explicit.

**The owner chooses the scope.** Recalculate every dependency automatically, even when the owner selects just one part. Show which parts will change, which only need a check and which are locked or excluded. Preserve unrelated copies. If the requested change requires a broader edit, explain why and offer choices before widening the scope.

| Owner’s request | Direct targets | What the assistant checks |
| --- | --- | --- |
| “Replace just this bolt in Hall A.” | One selected bolt | Check its hole, washers, nut, plate, clearances and joint capacity. Keep the matching joint in Hall B unchanged. |
| “Update this whole joint.” | The selected joint and its attached parts | Regenerate the joint together. Recheck connected members, loads and any affected supports and services. |
| “Update every joint like this in both halls.” | Compatible copies in the two halls | Highlight matching joints and count exceptions. Check each joint in its own position and under its own loads. |

### Who does what

| Responsibility | Proposed behavior |
| --- | --- |
| 3D model builders | Give each physical copy a persistent identity linked to its type, assembly, host and zone. Preserve those links through regeneration. Split older groups only where placement and count can be recovered reliably. Flag ambiguous groups and avoid counting both the group and its parts. |
| Viewer and assistant | Use the same edit request for a click or plain language. Include the source revision, selected IDs, intended scope, area and change. Default to the selected copy. Show its specification, source, assumptions and linked checks. |
| Project service | Resolve targets from the saved model. Match by role, catalog variant, grade, dimensions, host pattern and local overrides where applicable. Preserve exceptions. The current [assembly rebuild](../backend/app/services/design/hardware_assemblies.py#L474) indexes plates by assembly ID alone, which can merge copies if IDs repeat. |
| Solvers and independent verifiers | Follow the dependency graph, recompute affected results, check them independently and run all six BIM checks. Explain any failure and retain the last passing revision. |
| Revision and export services | Recheck permissions, target IDs and dependent inputs under the [project lock](../backend/app/services/pipeline/command_service.py#L1681). Refresh a stale preview. Save the passing change as one revision. Regenerate linked files and prevent outdated sheets, quantities or exports from appearing current. |

**Proposed acceptance test.** Load two halls where the rotated copy shares a legacy assembly ID with the original. Verify the system distinguishes their joints before editing. Change one bolt, reopen the project and compare both halls in the viewer, GLB, IFC, drawings and parts list. Confirm the selected part kept its identity and the other hall stayed intact. Repeat for the whole joint and all matches. During the bulk preview, have another editor change one plate’s hole layout. Verify the preview refreshes, the edited plate is preserved, retries create no duplicates and undo reverses only the bulk change.

## What the current system covers

The [registry](../backend/app/core/coverage_registry.py) includes 476 master structure entries, 197 asset types, 87 component groups and 15 reusable design templates. The [generation rules](../backend/app/core/generator_capabilities.py#L800) assign each entry a role. These counts describe routing coverage. Detailed geometry and engineering checks need separate evidence.

| Current role | Entries | Proposed evidence |
| --- | ---: | --- |
| Routes to a generator, including alternate names | 482 | Build and revise each distinct type. Check the resulting parts, calculations, drawings and exports. Confirm that alternate names select the right type. |
| Provides site context | 183 | Keep location, scale and source information. Route requests to design new works through the matching structure type. |
| Adds components to a larger assembly | 87 | Check fit, position, quantities and exported geometry in the host assembly. |
| Needs a verified generator | 23 | Define what each facility contains, add the missing generation and checking paths, and make remaining limitations visible. |

The existing [site composer](../backend/app/services/design/mega_project_composer.py#L108) accepts up to 12 zones and [3,500 components](../backend/app/services/design/mega_project_composer.py#L70). Test the limits with a detailed facility. Each zone needs the same support check as a standalone request. Today the [standalone router](../backend/app/services/design/unified_router.py#L266) rejects entries without a generator, while the [site composer](../backend/app/services/design/mega_project_composer.py#L343) can call the catalog builder directly.

## Equipment integration

For a textile mill, the owner should be able to trace a machine from its supplier drawing to its position in the production hall, its mountings and the services that reach it. The [file intake service](../backend/app/services/ingestion/gateway.py#L297) records a file fingerprint. The [services coordinator](../backend/app/services/design/mep_routing.py#L472) already checks connection points and maintenance space.

### From recommendation to confirmed equipment

1. **Recommend a candidate.** Match the owner’s needs against documented models. Explain why the candidate fits, which requirements it meets and what still needs confirmation. Show the source specifications.
2. **Continue preliminary design.** Mark the choice as `ASSUMED` while it awaits confirmation. A verified datasheet establishes a model’s properties. The owner decides which model the project will use.
3. **Recheck the confirmed model.** Compare the exact configuration and supplier document with the preliminary choice. Recalculate affected supports, anchors, utilities and clearances. Refresh the linked drawings, quantities and exports. Final equipment foundations and connections require verified inputs for the selected model.

### Proposed safeguards

- **Handle missing matches explicitly.** The current [services catalog](../backend/app/services/design/mep_catalog.py#L543) can return the first variant for an unknown model. If there is no suitable verified match, explain what is missing, ask for a supplier document and continue independent work. Keep affected details pending.
- **Preserve the evidence.** The [temporary upload store](../backend/app/services/ingestion/store.py#L21) expires files after seven days by default and can remove them sooner. Keep accepted supplier records with the project, including the exact model, document issue, file fingerprint and source of each value. A replacement issue should flag affected results for rechecking and preserve prior signed versions as history.
- **Check the physical connections.** Place identical machines in separate halls and rotate one hall. Verify that each service reaches the correct machine and connection point, with the correct position, direction and service type. The [site composer](../backend/app/services/design/mega_project_composer.py#L195) updates placement and host references. The behavior of individual connection points needs a test.

## Proposed checks across disciplines

The [coverage examples for all 17 categories](./autonomous-3d-coverage.md) give one named change per category and the evidence to inspect. These four cases exercise shared behavior across several disciplines.

| Owner’s change | What to verify |
| --- | --- |
| Increase a warehouse crane’s lifting capacity while keeping the clear height | Recheck the frame, connections, foundations and clearances. Trace a changed bolt through its plate holes, drawing, parts list and reopened 3D files. |
| Move a stair opening in a concrete building | Update affected slabs, beams and reinforcement. Recheck adjacent ducts and pipes, then refresh plans and quantities. |
| Move a road crossing | Recheck the road profile, drainage, crossing structure and earthwork quantities. Preserve confirmed site boundaries. |
| Confirm a different machine with the same outside dimensions | Check that changed operating loads, anchor positions or service outlets trigger fresh calculations and drawings even when the machine looks identical. |

Two code findings show why these checks matter. The [connection designer](../backend/app/services/design/steel_archetypes.py#L761) can select a 24 mm bolt while the [plate generator](../backend/app/services/design/steel_archetypes.py#L1205) still specifies a 22 mm hole. The [assistant’s change tool](../backend/app/services/assistant/site_tools.py#L2011) records affected work without calling the [recalculation functions](../backend/app/services/governance/dependency_graph.py#L125). Generated examples should confirm the impact on saved revisions and exports.

