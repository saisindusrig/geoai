"""Reproducibly derive a new frontend archive from immutable admission v1.

Refuses to replace any output. No installs, network or website startup.
"""
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V1 = ROOT / "docs/release-phase-c/batch-1-application-admission-v1/frontend-source-v1.tar.gz"
V1_SHA256 = "d12bcbcce6dec0ebdd57dd80088fea67271fdf8d2b07e9109569d8032c7962dd"
V1_MANIFEST_SHA256 = "047b1edd61fe96ac071ccde54ef9a413765ad6f97d52d4bf843a4796f1a96536"
NODE = "24.12.0"
NPM = "11.6.2"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def row(name, data):
    return {"path": name, "bytes": len(data), "sha256": sha(data)}


def derive():
    if sha(V1.read_bytes()) != V1_SHA256:
        raise RuntimeError("Admission v1 frontend archive changed")
    source = {}
    with tarfile.open(V1, "r:gz") as archive:
        names = archive.getnames()
        if len(names) != len(set(names)) or len(names) != 777:
            raise RuntimeError("Unexpected admission v1 archive set")
        manifest_bytes = archive.extractfile("frontend/ADMISSION-MANIFEST.json").read()
        if sha(manifest_bytes) != V1_MANIFEST_SHA256:
            raise RuntimeError("Admission v1 manifest changed")
        rows = json.loads(manifest_bytes)
        if len(rows) != 776:
            raise RuntimeError("Admission v1 source count changed")
        for entry in rows:
            name = entry["path"]
            member = archive.getmember(name)
            if not member.isfile() or not name.startswith("frontend/") or ".." in Path(name).parts:
                raise RuntimeError("Unsafe admission v1 source")
            data = archive.extractfile(member).read()
            if row(name, data) != entry:
                raise RuntimeError("Admission v1 member changed")
            source[name] = data
    package = json.loads(source["frontend/package.json"])
    lock = json.loads(source["frontend/package-lock.json"])
    if package["dependencies"]["cesium"] != "^1.142.0" or lock["packages"]["node_modules/cesium"]["version"] != "1.142.0":
        raise RuntimeError("Cesium input changed")
    package["engines"] = {"node": NODE, "npm": NPM}
    package["packageManager"] = "npm@" + NPM
    source["frontend/package.json"] = (json.dumps(package, indent=2, ensure_ascii=False) + "\n").encode()
    source["frontend/.node-version"] = (NODE + "\n").encode()
    source["frontend/.npmrc"] = b"engine-strict=true\n"
    source["frontend/scripts/copy-cesium.js"] = (HERE / "copy-cesium-v2.js").read_bytes()
    if len(source) != 778:
        raise RuntimeError("Unexpected candidate source count")
    manifest = (json.dumps([row(name, data) for name, data in sorted(source.items())], indent=2) + "\n").encode()
    source["frontend/ADMISSION-MANIFEST.json"] = manifest
    return source, manifest


def write_archive(files):
    target = HERE / "frontend-source-v2.tar.gz"
    if target.exists():
        raise RuntimeError("Candidate archive already exists")
    with target.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as zipped:
            with tarfile.open(fileobj=zipped, mode="w", format=tarfile.PAX_FORMAT) as archive:
                for name, data in sorted(files.items()):
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    info.mode = 0o644
                    info.uid = info.gid = info.mtime = 0
                    info.uname = info.gname = ""
                    archive.addfile(info, io.BytesIO(data))
    return target


def write_ci_candidate():
    original = ROOT / ".github/workflows/ci.yml"
    current = original.read_bytes()
    before = current.decode().replace("\r\n", "\n")
    if before.count('node-version: "20"') != 2:
        raise RuntimeError("Unexpected CI source")
    after = before.replace('node-version: "20"', 'node-version: "24.12.0"')
    after = after.replace('      - name: Install dependencies\n        run: npm ci',
        '      - name: Verify pinned frontend toolchain\n        run: test "$(node --version)" = "v24.12.0" && test "$(npm --version)" = "11.6.2"\n      - name: Install dependencies\n        run: npm ci')
    after = after.replace('      - name: Install frontend dependencies\n        run: npm ci',
        '      - name: Verify pinned frontend toolchain\n        run: test "$(node --version)" = "v24.12.0" && test "$(npm --version)" = "11.6.2"\n      - name: Install frontend dependencies\n        run: npm ci')
    if after.count('name: Verify pinned frontend toolchain') != 2:
        raise RuntimeError("CI assertion injection failed")
    path = HERE / "ci-frontend-v2.yml"
    if path.exists():
        raise RuntimeError("CI candidate exists")
    path.write_text("# Review-only candidate; not active under .github/workflows.\n" + after)
    return {"original_ci_sha256": sha(current), "candidate_ci_sha256": sha(path.read_bytes())}


if __name__ == "__main__":
    files, manifest = derive()
    ci = write_ci_candidate()
    archive = write_archive(files)
    admission = {"version": "batch1-frontend-admission-v2", "status": "LOCAL_STATIC_ONLY",
                 "source_v1_sha256": V1_SHA256, "source_v1_manifest_sha256": V1_MANIFEST_SHA256,
                 "source_v2_sha256": sha(archive.read_bytes()), "source_v2_manifest_sha256": sha(manifest),
                 "source_v2_rows": 778, "node": NODE, "npm": NPM,
                 "lock_sha256": sha(files["frontend/package-lock.json"]), **ci,
                 "linux_build": "PENDING", "browser": "PENDING",
                 "archived_inrelease_signature_recheck": "5/5_PASS_CRYPTOGRAPHIC_SIGNATURES",
                 "publisher_key_provenance": "REDIS_PENDING_PRIMARY_FINGERPRINT",
                 "target_signed_apt_freshness": "PENDING_GENUINE_UBUNTU"}
    path = HERE / "ADMISSION-v2.json"
    if path.exists():
        raise RuntimeError("Admission record exists")
    path.write_text(json.dumps(admission, indent=2) + "\n")
