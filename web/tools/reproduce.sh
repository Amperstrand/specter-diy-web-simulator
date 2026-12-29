#!/usr/bin/env bash
# Is the browser runtime byte-reproducible here? Build it twice from the same
# inputs and record, per artifact, whether the two builds are identical.
#
#   web/tools/reproduce.sh                 # firmware revision: the default branch, as run-local.sh picks it
#   SPECTER_REF=<sha> web/tools/reproduce.sh
#
# Writes repro.json beside the artifacts (web/builds/<owner>/<repo>/<sha>/):
# the simulator and firmware commits, the sha256 of micropython.{js,wasm,data}
# after the first and after the second build, and `identical` per artifact and
# for the set. The second build is warm (same tree, same toolchain, nothing
# cleaned in between), so a difference names a nondeterminism in the packaging
# or the toolchain, not a change of input. Nothing in the build directory is
# edited besides that one file. Exit 0 when the set is identical, 1 otherwise.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"   # web/
ROOT="$(cd "$HERE/.." && pwd)"

step() { printf '\n==> %s\n' "$*"; }

step "First build"
BUILD_ONLY=1 "$ROOT/run-local.sh"
current="$HERE/browser/current.json"
[[ -f "$current" ]] || { echo "no build: $current missing" >&2; exit 2; }
build_rel="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["build"])' "$current")"
build_dir="$HERE/$build_rel"
first="$(mktemp -d)"
trap 'rm -rf "$first"' EXIT
for artifact in micropython.js micropython.wasm micropython.data; do
  cp "$build_dir/$artifact" "$first/$artifact"
done

step "Second build (warm, same inputs)"
BUILD_ONLY=1 "$ROOT/run-local.sh"

step "Comparing the two builds"
python3 - "$first" "$build_dir" "$build_dir/repro.json" <<'PY'
import hashlib, json, pathlib, sys
first, second, out = (pathlib.Path(p) for p in sys.argv[1:4])
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
info = json.loads((second / "build-info.json").read_text())
artifacts = {}
for name in ("micropython.js", "micropython.wasm", "micropython.data"):
    a, b = sha(first / name), sha(second / name)
    artifacts[name] = {"first_sha256": a, "second_sha256": b, "bytes": (second / name).stat().st_size,
                       "identical": a == b}
record = {"schema": "specter-diy-web-simulator/repro/v1",
          "source": info.get("source"), "simulator": info.get("simulator"),
          "toolchain": info.get("toolchain"), "artifacts": artifacts,
          "identical": all(v["identical"] for v in artifacts.values())}
out.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
for name, v in artifacts.items():
    print(f"{name:18s} {'identical' if v['identical'] else 'DIFFERENT'}  {v['first_sha256'][:16]}  {v['second_sha256'][:16]}")
print(f"artifact set: {'identical' if record['identical'] else 'DIFFERENT'}  ({out})")
sys.exit(0 if record["identical"] else 1)
PY
