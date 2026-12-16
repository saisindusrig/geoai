# Universal Component Library CAD and BIM

## Using the library

Open **Catalog** and select a collection, item and variant. The inspector shows a preview while the native solid is built. **Detailed** and **Lightweight** change the displayed tessellation. Neither setting changes the underlying solid or certifies an achieved BIM LOD. The **STEP** and **IFC4** buttons export a single definition at the local origin, at unit scale and count one.

After placement, edit the feature dimensions under **Properties**. Apply the changes and save the project revision. The **File** menu exports visible instances in that saved revision. The single-part download excludes unsaved instance placement. Project downloads carry the saved revision ID and document and file SHA-256 headers. Unsupported geometry or an invalid solid stops the native export. Check the component ID in the error before retrying.

Both web and Windows use the local service API for geometry. The web client needs access to its backend. The Windows package runs the backend and the two native libraries on the same computer. The catalog, geometry and CAD/BIM downloads do not require a cloud credential or an external geometry service.

## What is measured

* The `universal-cad/1` recipe is derived from the catalog ID, variant, effective profile, validated geometric parameters, size, scale and applicable datum. Catalog dimensions ending in `_mm` are millimetres. Paths and placements ending in `_m` are metres. The kernel works in millimetres. API and BIM quantities use SI units.
* Local X, Y and Z correspond to east, north and up at zero site heading. Catalog rotations apply X, then Y, then Z. Legacy supervised beams are converted from their original intrinsic XYZ convention. Scale is applied once to the native solid. A rigid placement is applied to each occurrence.
* Open CASCADE checks the solid topology and integrates volume, face area, centre of volume and inertia. Mass equals volume times material density times count. The centre is geometric and component-local. Face area across a compound includes mating faces. Compound volumes sum the solids and can include joint overlaps where stated. The quantities use a bulk material density for a mixed-material item.
* For a constant section of length L, area is V/L. Transverse second moments are obtained by removing the longitudinal contribution V L²/12 from the centroidal volume inertia and dividing the remainder by L. The rolled I-section calculation includes the centroidal and parallel-axis terms of the four root fillets. A rounded rectangular hollow section deducts the outer and restores the inner corner terms. Tapered, perforated and stiffened members have no single constant section.
* Detailed meshes must reproduce the integrated volume to within 0.5 percent. This is a volume consistency test. It gives no dimensional tolerance on an individual edge. GLB and DXF consume the local triangulation. STEP AP242 carries boundary representation geometry, names, placements and repeated part definitions. STEP importers can edit the resulting solids. The application recipe and feature history stay in the editable document.
* IFC4 uses swept solids for supported uniform sections and welded indexed face sets for more complex geometry. It includes product identity, origin, containment, assembly membership, materials, quantities, host relationships, applicable ports and source properties. A concrete IFC class is used where available. Unsupported or abstract classes use a proxy carrying the requested class. Each file is checked with IfcOpenShell before delivery. The regression suite also executes EXPRESS rules on a multi-product sample.

## Dimension sources and limits

The supplied catalogs in `backend/app/core/*_catalog.json` are the source for nominal sizes. An item may have catalog, manufacturer or custom input. The inspector and IFC properties report dimension source and additional generic assumptions. The source for the generic rules below is the application model in `backend/app/services/design/native_catalog.py`. These are reproducible design assumptions, without manufacturer approval. A grade or a reference standard is insufficient to establish product conformity.

| Collection | Geometry and examples of generic assumptions |
| --- | --- |
| Hardware | Pitched threads with trapezoidal flanks, 14% pitch crest and nominal root, tapped nuts at minor diameter, head recesses, plate bores and washers. A missing bolt thread length defaults to the lesser of shaft length and 2d + 6 mm for a partial thread. |
| Reinforcement and detailing | Tangent arc bends on the bar centreline, closed links, windings, ducts and bundles. Missing bend radius uses the mandrel factor or 2.5d. Bundles use parallel strands in a square layout. |
| Geotechnical | Ruled sections for elevation grids, stepped or tapered pads, shafts, hollow caissons and retaining elements. Soil strata are geometric regions. |
| Structural | Rolled roots, web holes, ribs, hollow profiles, lofted depths and slab voids. The default hollow-section outside radius is the smaller of twice wall thickness and a quarter of either section size. |
| Architecture | Layered walls and through-cuts, framed panels, doors and windows. Generic curtain grids use 50 mm framing and glazing up to 24 mm thick. Wall openings are located along the host axis. |
| MEP | Circular and rectangular hollow routes, swept bends, flanges and vented equipment casings. The default bend radius is 1.5 times the section size. Internal machinery is excluded. |
| Transport | Deck cells and girders, pavement layers, tunnel rings and track. Generic track uses a 140 mm rail foot and nominal 600 mm sleeper spacing. |
| Special infrastructure | Tapered and revolved shells, hydraulic sections, armor, lattice members and solar frames. Cooling towers use a fitted meridian with the throat at 72% height. |
| Temporary works | Braced bays, ribbed panels, shoring and plant assemblies. Generic panel skins are limited to 12 mm or 12% of the overall depth. |
| Master Structure additions | Generated parts use the same catalog recipes. Supplementary templates include the generic canopy, entrance gate, 5.5 m opening, prismatic mats and the 4 by 4 anchor cage. |

Use verified drawings and review interfaces, clearances, loading, fabrication tolerances and material data before procurement or construction. The library does not perform engineering sign-off. The coverage test enumerates default template parameters. Arbitrary custom combinations remain subject to validation and worker limits.

## Verification and deployment

Install `backend/requirements.txt` for both service environments. Windows packaging follows [the desktop build instructions](../desktop/README.md). The web image includes the headless runtime libraries. CAD and IFC execute in separate children to isolate their native dependencies. The default supervisor allows two concurrent jobs with a 120 second wall deadline per child, 2 GiB memory limit, 96 MB input limit and 32 MB output limit. Mesh batches can split and retry. An oversized exchange must be split into smaller selections or visible groups.

* Run `python -m pytest tests/test_native_catalog.py` from the backend test environment to check every catalog variant, all default Master Structure recipes, analytical checks, invalid bores and exchange round trips.
* Run `npm test -- lib/native-catalog.test.ts lib/universal-precision-all-catalogs.test.ts` from the frontend directory for cache, quantities, host and preview checks.
* Run `node scripts/test-backend.cjs --compiled` and `node scripts/test-desktop.cjs --compiled` after both Windows builds. These use disposable projects. The desktop test blocks external browser requests while viewing and downloading a part.
* The Linux CAD workflow builds the web image and runs the catalog suite in a container without network access.
