# Batch 1 native dependency gaps — 31 October 2026

The 97-wheel lock and 357 ELF objects were inspected locally without installing or loading them. This file records **target-unresolved** dependencies, not proof they are absent from Ubuntu.

## ELF loader closure

All 357 objects are ELF64 little-endian x86-64. Their DT_NEEDED and DT_SONAME entries match `batch-1/native-library-audit.json`; internal wheel libraries resolve by recorded name/SONAME in the static inventory. The remaining target-provided SONAMEs and reference counts are:

| SONAME | ELF references | Native proof required |
|---|---:|---|
| `ld-linux-x86-64.so.2` | 43 | Target loader path and ABI. |
| `libc.so.6` | 349 | glibc versioned symbols. |
| `libdl.so.2` | 28 | Provider and symbol versions. |
| `libexpat.so.1` | 2 | Exact approved OS provider. |
| `libgcc_s.so.1` | 64 | Exact approved OS provider. |
| `libm.so.6` | 143 | Provider and symbol versions. |
| `libpthread.so.0` | 141 | Provider and symbol versions. |
| `libresolv.so.2` | 7 | Provider and symbol versions. |
| `librt.so.1` | 4 | Provider and symbol versions. |
| `libstdc++.so.6` | 54 | Exact C++ ABI / GLIBCXX symbol versions. |
| `libz.so.1` | 25 | Exact approved OS provider. |

An independent dynamic-section read also found an absolute RUNPATH in SciPy 1.17.1's `scipy/special/cython_special.cpython-312-x86_64-linux-gnu.so`: `/opt/_internal/cpython-3.12.11/lib/python3.12/site-packages/scipy_openblas32/lib`. That object needs `libstdc++.so.6`, `libm.so.6`, `libgcc_s.so.1`, `libc.so.6` and the loader; no matching OpenBLAS DT_NEEDED appears on this object. Its build-root path is a portability flag requiring target `readelf`/loader and import evidence, not an established load failure. Most other native paths use `$ORIGIN`-relative wheel libraries.

On an approved Ubuntu 24.04 amd64 target, record `readelf -d`/version-needs for all 357 selected objects, loader resolution and approved provider package identity, then import every native module under the locked CPython 3.12 venv. Reject missing libraries, unexpected `/opt` resolution, incompatible GLIBC/GLIBCXX symbols, unapproved package changes and imports that select host/user packages. Static wheel tags and CRCs alone cannot settle this.

## Service and data closure

| Facility | Static finding | Required genuine Ubuntu evidence |
|---|---|---|
| PostgreSQL | Runner requires server/client **17.11**, `/usr/lib/postgresql/17/bin`, TLS/SCRAM, fsync/full-page/synchronous commit. | Signed exact DEB revisions/dependency graph; `postgres --version`, `initdb` restricted-user execution, owned loopback cluster, config/query receipts, full 001→013 migration. |
| PostGIS | Runner requires PG17 extension **3.6.4**; migration 006 and chain require `postgis_raster`. | Signed PG17 PostGIS and scripts package identities; extension/raster availability, `postgis_lib_version()=3.6.4`, native spatial and raster checks. |
| Redis | Runner requires **7.4.8** TLS build, `WAITAOF` (≥7.2), no plaintext listener, ACL, AOF `appendfsync always`, `noeviction`. | Signed package identity, version/build feature, server-authenticated TLS and ACL denials, same-connection EVAL/WAITAOF, AOF readback across owned SIGKILL/restart. |
| GIS wheels/data | Fiona, pyogrio, rasterio, pyproj and Shapely bundle differently renamed GDAL/PROJ/GEOS versions; bundled bytes do not prove data lookup. | Exact wheel imports, GDAL/PROJ/GEOS runtime versions and data/grid paths, `PROJ_NETWORK=OFF`, representative CRS/vector/raster operations; reject accidental host data/network fallback. |
| Fonts/PDF | Pillow wheel includes Freetype; ReportLab and the application render PDF, while `fonts-dejavu-core` is only an unpinned required facility. | Signed font package/file identity, actual font lookup/embedding or documented fallback, rendered synthetic PDF content/readback. A `%PDF` header is insufficient. |
| Other OS tools | `python3.12`/venv, OpenSSL, CA certificates and `strace` are required. | Exact signed package revisions, offline dependency closure, child ptrace and `strace -yy` plus syscall injection, private nonroot paths and ≥8 GiB free scratch beyond installed assets. |

`batch-1/bundle/native-packages.required.json` is `PENDING_TARGET_INVENTORY`; `batch-1/linux-environment.candidate.json` is `PENDING_NATIVE_VALIDATION`. Neither may be relabelled `COMPLETE` by local inspection. The R4 169-DEB cache evidence is a narrower APT gate and does not close the application graph. The repository's `docker-compose.yml` uses PostGIS 16-3.4 and unpinned `redis:7-alpine`, so it cannot stand in for the target.

## Separate frontend admission

The Batch 1 source archive does **not** include `frontend/package.json` or `frontend/package-lock.json`. Current local `package.json` SHA-256 is `8e0eee78520e349a5e865be2ab68982cdcfdce66d2b84f5ea50d5502d50b2ba6`; lock SHA-256 is `e605d53157e892817a7d06837f33547a4202982ed5afd2b8c7b0373d07c98416`. Lockfile version 3 has 920 package entries; 919 non-root entries carry integrity values. Root name/version and direct/development dependencies match `package.json`. No Node `engines` pin is declared.

Before frontend qualification, seal a separate source/dependency manifest binding these two bytes and all build assets/scripts; approve exact Node/npm, browser and platform versions; validate package tarball integrity and complete offline dependency closure; run `npm ci` only in a separately approved isolated environment; capture `prebuild` asset-copy output, TypeScript/lint/unit results, `next build` exit and asset/SSR manifests; then exercise real browser GLB/PDF/ownership flows against qualified synthetic services. These are separate gates, not part of the seven Linux suites. No package installation or production build occurred in this preflight.
