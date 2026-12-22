# Proposed checks for all 17 structure categories

These are example changes for the [autonomous engineering plan](./detailed-3d-model-builders.md). Each row gives the team a way to see whether a change reaches the right disciplines. The [implementation plan](./autonomous-3d-implementation.md) defines the proposed tests. Qualification still requires running them.

## How to read the examples

The [master list](../backend/app/core/coverage_registry.json) contains 476 entries, including 20 alternate names. The counts below include those names. The examples use permanent registry IDs. Each distinct type also needs its own applicable checks and evidence.

| Category | Entries | Example request | Changes to follow through the model |
| --- | ---: | --- | --- |
| Residential | 24 | Move the stair opening in a house (`STRUC-01-001`). | Check the stair, slab opening, supports and reinforcement. Update nearby services and floor plans. |
| Commercial and hospitality | 25 | Raise one office floor (`STRUC-02-001`). | Recheck columns, facade panels, stairs, shafts and vertical services. Compare elevations and quantities. |
| Institutional and civic | 39 | Change a school classroom layout (`STRUC-03-001`). | Recheck circulation, exits, ventilation, lighting and room schedules. Retain the confirmed occupancy. |
| Sports and recreation | 21 | Extend an arena roof (`STRUC-04-003`). | Follow load changes into trusses, connections and supports. Recheck drainage and the seating view. |
| Industry and logistics | 27 | Change a warehouse crane’s lifting capacity (`STRUC-05-005`). | Keep clear height fixed. Recheck rails, framing, joints, bases and foundations. Compare individual fasteners with the drawings. |
| Bridges and crossings | 32 | Move a girder bridge support (`STRUC-06-002`). | Check the affected spans, bearings, load transfer, foundations and deck joints. Update sections and schedules. |
| Roads and highways | 29 | Change the level of an arterial road (`STRUC-07-004`). | Update the profile, grading, drainage, crossings and earthwork quantities. Keep confirmed boundaries fixed. |
| Rail and transit | 21 | Extend a station platform (`STRUC-08-011`). | Recheck access, track clearances, canopy supports, drainage and service routes. |
| Tunnels and underground works | 23 | Move a service route inside a utility tunnel (`STRUC-09-004`). | Recheck penetrations, supports, maintenance access and clashes. Refresh sections and support quantities. |
| Aviation and aerospace | 20 | Revise an aircraft apron boundary (`STRUC-10-004`). | Recheck pavement areas, levels, drainage and nearby services. Show any missing equipment or aircraft data. |
| Dams and reservoirs | 36 | Revise the survey for a gravity dam (`STRUC-11-001`). | Trace the changed ground profile through the model, foundation checks, sections and quantities. Identify checks that need specialist review. |
| Water and sanitation | 46 | Replace a pump at a water station (`STRUC-12-004`). | Check new loads, anchors, inlet and outlet positions, pipe connections, power and access. |
| Marine and river works | 35 | Revise the deck level of a pier (`STRUC-13-010`). | Recheck the survey datum, supporting members, access, utilities and elevations. |
| Energy and telecom | 25 | Reposition a bank of solar panels (`STRUC-14-005`). | Update the supports, foundations, access paths and cable lengths. Confirm that separate rows keep distinct identities. |
| Geotechnical and foundations | 38 | Replace an assumed soil value for a pad footing (`STRUC-15-001`) with confirmed site data. | Recheck the footing, pedestal, anchors and reinforcement. Match the modeled dimensions to the calculation and bar schedule. |
| Agriculture and landscape | 19 | Widen a barn doorway (`STRUC-16-001`). | Recheck the opening, framing, bracing and cladding. Update elevation drawings and material counts. |
| Emergency and specialized facilities | 16 | Change a community shelter’s occupancy (`STRUC-17-010`). | Recheck exits, accessibility, structural loads, ventilation and water demand. Flag decisions that change the approved layout. |

## Entries awaiting a verified generator

These 23 distinct entries lack a standalone binding in the [generation contracts](../backend/app/core/generator_capabilities.py#L800) at the time of planning. Labels below are shortened. Use the registry ID for the exact facility. Keep each visible in the plan from the first phase.

| Registry ID | Facility |
| --- | --- |
| STRUC-05-012 | Cement plant |
| STRUC-05-013 | Chemical or petrochemical plant |
| STRUC-05-014 | Oil refinery |
| STRUC-05-015 | Paper and pulp mill |
| STRUC-05-016 | Textile mill |
| STRUC-05-017 | Food and beverage plant |
| STRUC-05-018 | Brewery or distillery |
| STRUC-05-019 | Pharmaceutical plant |
| STRUC-05-021 | Mining headframe or shaft tower |
| STRUC-05-022 | Ore processing plant |
| STRUC-09-022 | Deep geological waste repository |
| STRUC-09-023 | Underground research lab or accelerator tunnel |
| STRUC-10-016 | Spaceport |
| STRUC-10-017 | Launch pad and flame trench |
| STRUC-10-018 | Vehicle assembly building |
| STRUC-10-019 | Engine test stand |
| STRUC-12-044 | Waste-to-energy plant |
| STRUC-13-004 | Oil and LNG marine terminal |
| STRUC-13-032 | Offshore oil and gas platform |
| STRUC-14-003 | Thermal power plant |
| STRUC-14-004 | Nuclear power plant |
| STRUC-17-003 | Underground missile silo |
| STRUC-17-015 | Particle accelerator and synchrotron facility |

For each ID, first confirm that a direct request and a site zone report the same missing capability. Once the dedicated path is available, require the named facility, a changed version and an incomplete case. Retain specialist limitations until each applicable check has independent evidence.

## Evidence to collect for each applicable case

1. **Record the starting point.** Identify the source revision, confirmed constraints, assumptions, source file fingerprints, jurisdiction, code edition and supported checks. Include the generator, solver and independent verifier versions.
2. **Request the change in everyday language.** Verify which parts should change and which must stay fixed. Compare assistant, Studio and direct generation results wherever those routes apply.
3. **Exercise the review boundary.** Prepare a complete preliminary design while a prerequisite is under review. Test approval, a requested change, rejection and a concurrent edit. Confirm that only current evidence can advance a revision.
4. **Check the calculations and geometry.** Compare results with independent benchmarks using documented tolerances. Check catalog identity, connectivity, clashes, reinforcement, construction sequence and evidence. Require zero critical clashes and zero floating parts.
5. **Reopen the files.** Compare visible parts, positions, sizes and quantities across the 3D viewer, GLB mesh and applicable native CAD and IFC models. Trace each drawing and schedule to the same saved revision. Verify applicable fabrication geometry against its part record.
6. **Test an incomplete case.** Remove or contradict a critical input, or stop a required solver. Confirm that the owner sees what is missing, the last passing version remains recoverable, and affected outputs cannot be issued as current verified work.

Track each result by registry ID and by check. Record unsupported work explicitly with a reason. A successful example establishes evidence only for the covered case and conditions.
