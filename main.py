"""Build, diagnose and verify a host firmware candidate."""
import argparse
import difflib
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from advisor import propose

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "firmware/dma.cpp"
INCLUSIVE = "bytes <= kMaxBytes"
EXCLUSIVE = "bytes < kMaxBytes"


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def change_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f"expected one source match for {before!r}")
    return source.replace(before, after)


def verify(folder, source, limit):
    folder.mkdir()
    cpp, binary = folder / "dma.cpp", folder / "dma-sim"
    cpp.write_text(source, encoding="utf-8")
    build = subprocess.run(["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O2",
                            str(cpp), "-o", str(binary)], capture_output=True, text=True, timeout=60)
    (folder / "compiler.log").write_text(build.stdout + build.stderr, encoding="utf-8")
    if build.returncode:
        return {"stage": "compile", "exit_code": build.returncode}
    # Sweep every legal request, both immediate boundaries and distant invalid values.
    lengths = [-1, *range(limit + 2), 2147483647]
    probe = subprocess.run([str(binary)], input="".join(f"{size}\n" for size in lengths),
                           capture_output=True, text=True, timeout=15)
    raw = probe.stdout.splitlines()
    if probe.returncode or len(raw) != len(lengths):
        return {"stage": "probe", "exit_code": probe.returncode, "rows": len(raw)}
    mismatches = []
    for size, line in zip(lengths, raw):
        expected = size if 0 < size <= limit else 0
        if line != str(expected):
            actual = int(line) if line.lstrip("-").isdecimal() else line
            mismatches.append({"bytes": size, "expected": expected, "actual": actual})
    return {"stage": "test" if mismatches else "pass", "patterns": len(lengths),
            "mismatch_count": len(mismatches), "examples": mismatches[:10]}


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(out, handoff, scenario, model=None, retry=True):
    inputs = json.loads(handoff.read_text(encoding="utf-8"))
    scope = inputs["dma"]
    old, target = scope["baseline_bytes"], scope["target_bytes"]
    if (scope["controller"] != "SIM-A" or scope["requirement"] != "R2" or
            type(old) is not int or type(target) is not int or not 0 < old < target <= 65536):
        raise ValueError("unsupported DMA handoff")
    original = SOURCE.read_text(encoding="utf-8")
    candidate = change_once(original, f"kMaxBytes = {old};", f"kMaxBytes = {target};")
    if scenario == "boundary":
        candidate = change_once(candidate, INCLUSIVE, EXCLUSIVE)
    elif scenario == "compile-error":
        candidate = change_once(candidate, "return bytes > 0", "return missing_symbol > 0")

    out.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(dir=out, prefix="run-")).resolve()
    trace = {"scope": scope, "upstream": inputs, "scenario": scenario, "advisor": model or "mock",
             "status": "baseline_failed", "attempts": []}
    baseline = run / "baseline"
    trace["baseline"] = verify(baseline, original, old)
    if trace["baseline"]["stage"] == "pass":
        selected = baseline / "dma-sim"
        trace["status"] = "rolled_back"
        for attempt in range(1, 3 if retry else 2):
            folder = run / f"attempt-{attempt}"
            result = verify(folder, candidate, target)
            trace["attempts"].append(result)
            if result["stage"] == "pass":
                selected = folder / "dma-sim"
                trace["status"] = "ready_for_review"
                patch = difflib.unified_diff(original.splitlines(True), candidate.splitlines(True),
                                             "a/firmware/dma.cpp", "b/firmware/dma.cpp")
                (run / "candidate.patch").write_text("".join(patch), encoding="utf-8")
                break
            if not retry or attempt == 2:
                break
            try:
                action = propose(result, target, model)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                result["advisor_error"] = str(exc)
                action = "review"
            result["decision"] = action
            if action != "include_limit" or candidate.count(EXCLUSIVE) != 1:
                break
            candidate = change_once(candidate, EXCLUSIVE, INCLUSIVE)
        shutil.copy2(selected, run / "selected.bin")
        trace["selected_from"] = selected.parent.name
        trace["sha256"] = checksum(run / "selected.bin")
    write_json(run / "trace.json", trace)
    return run, trace


def approve(run, digest):
    trace = json.loads((run / "trace.json").read_text(encoding="utf-8"))
    binary = run / "selected.bin"
    if trace["status"] != "ready_for_review":
        raise ValueError("only a passing candidate can be approved")
    if checksum(binary) != digest or trace["sha256"] != digest:
        raise ValueError("digest differs from the reviewed candidate")
    path = run / "approved-dma-sim.tar.gz"
    with tempfile.TemporaryDirectory(dir=run) as temp:
        archive = Path(temp) / "bundle.tar.gz"
        with tarfile.open(archive, "w:gz") as bundle:
            for name in ("selected.bin", "trace.json", "candidate.patch"):
                bundle.add(run / name, arcname=name)
        archive.replace(path)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    b = commands.add_parser("build")
    b.add_argument("--out", type=Path, default=Path("output"))
    b.add_argument("--handoff", type=Path, default=ROOT / "examples/handoff.json")
    b.add_argument("--scenario", choices=["boundary", "clean", "compile-error"], default="boundary")
    b.add_argument("--model", nargs="?", const="gpt-4.1-mini", metavar="MODEL",
                   help="use OpenAI for repair advice (default model: gpt-4.1-mini)")
    b.add_argument("--no-retry", action="store_true")
    a = commands.add_parser("approve")
    a.add_argument("run", type=Path)
    a.add_argument("--sha256", required=True)
    args = parser.parse_args()
    if args.command == "approve":
        print(approve(args.run, args.sha256))
        return 0
    run, trace = build(args.out, args.handoff, args.scenario, args.model, not args.no_retry)
    for i, attempt in enumerate(trace["attempts"], 1):
        print(f"Attempt {i}: {attempt['stage']}", attempt.get("examples", []))
    print(trace["status"], run)
    if "sha256" in trace:
        print("SHA-256:", trace["sha256"])
    return 0 if trace["status"] == "ready_for_review" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"PJ10: {exc}")
