# 2D CAD Engines & Runtime License Notices

This notice documents the licensing, attribution, isolation, and feature-gating
obligations for all built-in Python libraries, font assets, WASM components, and
optional bring-your-own (BYO) external 2D CAD engines used by StruvoCivil's
Architecture Studio 2D CAD workspace.

> **Important:** Presence of these notices does not constitute legal advice or
> waive corresponding-source / redistribution obligations if you bundle optional
> third-party binaries or WASM artifacts into a commercial distribution.

---

## 1. Built-In Permissive Python Kernel Dependencies (Enabled by Default)

| Package | License | Scope & Obligations |
| :--- | :--- | :--- |
| **`ezdxf`** | MIT | In-process AC1015/AC1032 DXF read/write codec. Retain copyright and MIT permission notice in distributions. |
| **`reportlab`** | BSD-3-Clause | In-process vector PDF sheet & CTB plotter. Retain BSD copyright notice and disclaimer. |
| **`shapely`** | BSD-3-Clause | In-process 2D computational geometry, polygonization, and `STRtree` spatial indexing (see `README.md` for GEOS native notice). |
| **`scipy`** / **`numpy`** | BSD-3-Clause | In-process numerical linear algebra & bounded `least_squares` 2D geometric constraint solving. |

---

## 2. ISO 3098 Technical Lettering Font (`Osifont`)

- **Asset:** `Osifont.ttf` (when optionally bundled under `backend/app/services/exports/assets/fonts/Osifont.ttf`).
- **License:** **LGPLv3 / GPL-3.0 with Font Exception** (GPL-3.0-or-later WITH Font-exception-2.0).
- **Obligations:**
  - Embedding `Osifont` as a subset in generated PDF documents does not trigger GPL copyleft over the document itself under the GNU Font Exception.
  - Any redistribution of `Osifont.ttf` itself must retain the upstream `Osifont` copyright notice, license text, and source/font provenance.
  - When `Osifont.ttf` is not present offline (e.g., stripped or air-gapped environments), `plot_styles.py` gracefully falls back to ReportLab Base-14 `Helvetica` without external downloads.

---

## 3. CADCraft (`storytold/cadcraft`) & Transitive `acadrust` (`MPL-2.0`)

- **Upstream Project:** `storytold/cadcraft` (pinned compatibility spec `>=0.18,<1.0`, target `v0.22.1`).
- **CADCraft License:** Dual-licensed under **`MIT OR Apache-2.0`**.
- **Transitive Dependency Copyleft Notice — `acadrust` (`MPL-2.0`):**
  - `CADCraft` depends transitively on **`acadrust`**, which is licensed under the **Mozilla Public License 2.0 (`MPL-2.0`)**.
  - **File-Level Copyleft & Source Attribution Obligations:**
    1. Any unmodified or modified `acadrust` source files (and any compiled binary or **WebAssembly / Web Worker** bundle incorporating `acadrust`) remain covered by `MPL-2.0`.
    2. Redistributions of binaries or WASM/JS worker bundles that include `acadrust` must preserve `MPL-2.0` license notices, inform recipients where the `acadrust` source code (and any modifications to `acadrust` files) can be obtained, and make modified `acadrust` source files available under `MPL-2.0`.
    3. Larger works combining `MPL-2.0` files with proprietary or MIT/Apache-2.0 files may be distributed under their own terms provided `MPL-2.0` requirements are satisfied for the `acadrust`-covered files.
- **Execution Mode:**
  - Server-side: Optional BYO subprocess `cadcraft-cli` (`CADCRAFT_CLI_PATH`) with scrubbed child environment and strict version qualification (`CADCRAFT_PINNED_VERSION_SPEC`).
  - Client-side (optional): Self-hosted Web-Worker-hosted WASM (`<canvas>` + `Worker.postMessage`, zero `<iframe>`), exchanging DXF/XDATA snapshots with the authoritative backend kernel.

---

## 4. Optional BYO Subprocess Copyleft Engines (Never Bundled or Auto-Installed)

All external desktop CAD engines below are strictly **user-supplied (BYO)**,
auto-discovered solely via `PATH` (`shutil.which`) or explicit `Settings` paths,
and executed only as **process-isolated OS subprocesses** (`shell=False`) with
scrubbed child environments (secrets such as `GEMINI_API_KEY`, `DATABASE_URL`,
and `APP_SECRET` are never passed). They are **never** linked in-process with
StruvoCivil's Python runtime (`cadquery-ocp` / `ifcopenshell`), preventing
dual-OCCT ABI conflicts and license contamination.

| Engine | Version / Binary | License | Subprocess & Capability Rules |
| :--- | :--- | :--- | :--- |
| **FreeCAD** | `1.0+` (`freecadcmd`) | **LGPLv2+** (`LGPL-2.0-or-later`) | Runs headless `freecadcmd` scripts using `TechDraw.projectEx` (10-group HLR projection; FreeCAD 1.0 removed legacy `Drawing` module) and `.FCStd`/`.STEP` projection. Never mixed in-process with `cadquery-ocp` or `ifcopenshell`. |
| **LibreCAD** | `2.2.x` (`librecad` / `dxf2pdf` / `dxf2svg` / `dxf2png`) | **GPLv2** (`GPL-2.0-only`) | Runs strictly out-of-process (`dxf2pdf`, `dxf2svg`, `dxf2png`). Subcommands and `DWGSUPPORT` are probed individually at qualification time. |
| **QCAD Community Edition** | `3.x` (`qcad` / `qcadcmd`) | **GPLv3** (with GPLv3 add-on exceptions) | Runs headless (`-no-gui -autostart`) using a temp JSON config script. Strictly limited to Community Edition capabilities unless QCAD Pro is explicitly licensed below. |

---

## 5. QCAD Professional Proprietary Feature Gate (`QCAD_PRO_LICENSED`)

- **QCAD Professional** (`dwg2pdf`, `dwg2svg`, `dwg2bmp`, and ODA `.dwg` conversion add-ons) is **proprietary commercial software** and is **NOT** covered by GPLv3.
- By default, **`QCAD_PRO_LICENSED = False`** in `backend/app/core/config.py`.
- QCAD Pro commands and ODA `.dwg` export/conversion capabilities remain **hard-disabled** unless the operator explicitly installs a licensed QCAD Pro binary **and** sets `QCAD_PRO_LICENSED=true`.
- When an unavailable or unlicensed engine/format (`.dwg`, `.fcstd`) is requested, StruvoCivil returns an honest **HTTP `503`** with structured `available_engines` guidance—never stub files or silent format swaps.
