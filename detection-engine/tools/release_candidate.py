"""Local RC builder and fresh offline verifier. Run from detection-engine."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

NAME = "fireguard-day02-rc1"
MODEL = "generated/lab/fit/forest.model.json"
PIN = "38afa172734722adbe66aba560c4f4f14d70fc1a254c46ba5ce735fca4c2434c"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def manifest(paths, root):
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(paths)}


def write(path, data):
    with path.open("x", encoding="utf8", newline="\n") as f:
        print(json.dumps(data, sort_keys=True, indent=2), file=f)


def check(condition, error):
    if not condition:
        raise ValueError(error)


def call(python, cwd, *args):
    env = dict(os.environ, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
               PYTHONNOUSERSITE="1", SOURCE_DATE_EPOCH="1797292800")
    env.pop("PYTHONPATH", None)
    result = subprocess.run([str(python), *map(str, args)], cwd=cwd, text=True,
                            capture_output=True, env=env)
    if result.returncode:
        print(result.stdout[-1400:], result.stderr[-1200:], file=sys.stderr)
        raise RuntimeError(f"verification command failed ({result.returncode})")
    return result.stdout.strip()


def build(out, wheels):
    out.mkdir(parents=True, exist_ok=False)
    check(digest(Path(MODEL)) == PIN, "model mismatch")
    allowed = ["README.md", "pyproject.toml", "requirements.lock", MODEL,
               "generated/lab/fit/metadata.json", "generated/lab/fit/selection.json",
               "tests/fixtures/telemetry.jsonl", "tests/fixtures/scheduled.jsonl",
               "tools/day2_summary.py", "tools/runtime_bench.py", "tools/release_candidate.py"]
    docs = ("comparison.svg contract.md day1-results.md day2-batch-a.md day2-batch-b.md "
            "day2-batch-c.md day2-protocol.md day2-results.json day2-review.svg "
            "day2-runtime-results.json evaluation-protocol.md experiments.md member-2.md "
            "proposal-examples.json proposal-v1.schema.json release.md runtime-recovery.md "
            "tradeoff.svg gateway.md session-template.json annotation-template.json "
            "firmware-readiness.md release-candidate.md")
    paths = [Path(s) for s in allowed] + [Path("docs")/s for s in docs.split()]
    paths += list(Path("src/detection_engine").glob("*.py")) + list(Path("tests").glob("test_*.py"))
    with TemporaryDirectory() as t:
        root = Path(t)
        for p in paths:
            check(p.is_file() and not p.is_symlink(), "invalid package input")
            (root/p).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(p, root/p)
        # Build from a disposable copy to avoid egg-info/build products in the workspace.
        call(sys.executable, root, "-m", "pip", "wheel", "--no-index", "--no-deps",
             "--no-build-isolation", "--no-cache-dir", "--wheel-dir", "dist", ".")
        wheel, = (root/"dist").glob("*.whl")
        lock = [s for s in Path("requirements.lock").read_text().splitlines()
                if s and not s.startswith("setuptools==")]
        deps = manifest(wheels.glob("*.whl"), wheels)
        check(len(deps) == len(lock), "check companion wheel set")
        (root/"requirements-installed.lock").write_text("\n".join(lock)+"\n", newline="\n")
        paths += [wheel.relative_to(root), Path("requirements-installed.lock")]
        inventory = dict(release=NAME, model_sha256=PIN, wheel=wheel.relative_to(root).as_posix(),
                         members=manifest([root/p for p in paths], root), dependencies=deps)
        write(root/"RELEASE.json", inventory)
        paths.append(Path("RELEASE.json"))
        archive = out/f"{NAME}.zip"
        with zipfile.ZipFile(archive, "x") as z:
            for p in sorted(paths):
                entry = zipfile.ZipInfo(p.as_posix(), (2026, 12, 15, 0, 0, 0))
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                z.writestr(entry, (root/p).read_bytes())
        write(out/"manifest.json", dict(archive=archive.name, sha256=digest(archive), **inventory))
        print(NAME, len(paths), digest(archive))


def verify(out, wheels, expected):
    archive = out/f"{NAME}.zip"
    check(digest(archive) == expected, "archive SHA-256 mismatch")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)/"rc"
        with zipfile.ZipFile(archive) as z:
            info = json.loads(z.read("RELEASE.json"))
            check(not z.testzip() and sorted(z.namelist()) == sorted([*info["members"], "RELEASE.json"]),
                  "bad archive contents")
            z.extractall(root)
        check(all(digest(root/k) == h for k, h in info["members"].items()), "restoration mismatch")
        check(digest(root/MODEL) == PIN, "restored model mismatch")
        check(manifest(wheels.glob("*.whl"), wheels) == info["dependencies"], "dependency mismatch")
        env = Path(tmp)/"env"
        call(sys.executable, root, "-m", "venv", env)
        py = env/("Scripts/python.exe" if os.name == "nt" else "bin/python")

        def run(*args):
            return call(py, root, *args)

        run("-m", "pip", "install", "--no-index", "--no-cache-dir", "--find-links",
            wheels, "-r", "requirements-installed.lock", info["wheel"])
        imports = run("-c", "import sys, sysconfig, detection_engine as d; from pathlib import Path; "
                      "assert sys.prefix != sys.base_prefix; "
                      "lib=Path(sysconfig.get_path('purelib')).resolve(); "
                      "assert lib.is_relative_to(Path(sys.prefix).resolve()); "
                      "assert Path(d.__file__).samefile(lib/'detection_engine/__init__.py'); "
                      "from detection_engine.advisory import load; "
                      f"m=load(Path('{MODEL}'),'{PIN}'); print(len(m.trees),m.threshold)")
        result = dict(release=NAME, archive_sha256=expected, restored=len(info["members"])+1,
                      dependencies=len(info["dependencies"]), model=imports,
                      pip_check=run("-m", "pip", "check"), packages=json.loads(run("-m", "pip", "list",
                                                                                  "--format=json")))
        for name, subset in (("tests", []), ("fixtures", ["-k", "TEL-F"])):
            result[name] = run("-m", "pytest", "-q", *subset).splitlines()[-1]
            print(result[name], flush=True)

        def cli(*args):
            return json.loads(run("-m", "detection_engine", *args))

        model = ("--model", MODEL, "--sha256", PIN)
        hybrid = ("--mode", "hybrid", *model)
        demo = cli("demo", "--out", "demo", *model)
        capture = cli("record-demo", "--db", "mock.sqlite", "--record", "session",
                      "--telemetry-every", "1", *hybrid)
        report = cli("session-check", "--session", "session")
        replay = cli("session-replay", "--session", "session", *hybrid)
        check(all(r["effective"] == "hybrid" and r["review_policy"] == "original"
                  and not r["inference_failures"] for r in (demo, capture, replay))
              and demo["mock_acknowledged"] > 0 and capture["delivery"]["acknowledged"] > 0
              and capture["pending"] == capture["dead"] == 0 and replay["equivalent"]
              and report["verified"], "offline demo mismatch")
        result.update(demo=demo, capture=capture, quality=report, replay=replay)
        write(out/"verification.json", result)
        print("Verified", NAME, imports, result["pip_check"], replay["identical_decisions"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "verify"))
    parser.add_argument("out", type=Path)
    parser.add_argument("wheels", type=Path)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    if args.action == "build":
        build(args.out, args.wheels.resolve())
    else:
        verify(args.out, args.wheels.resolve(), args.sha256)
