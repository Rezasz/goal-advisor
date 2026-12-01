#!/usr/bin/env python3
"""Measure a repository for a goal-advisor snapshot. Prints the `metrics` JSON block.

  python3 measure.py /abs/path/to/repo [--since REF] [--threshold 400] [--include GLOB ...] [--exclude GLOB ...]

What it reports, and why it is shaped this way:
- Lines per tracked source file as a distribution (p50 / p90 / max, count over --threshold,
  the five largest files). Never a bare total: a total hides its own outlier.
- Dependency names from the manifests it recognises, compared with the same manifests at
  --since REF (the goal-revision commit): total, added, removed.
- Commits since REF.
Only tracked files count (git ls-files), so untracked or ignored code is not mistaken for the
repository. Generated, vendored, dependency and build paths are excluded. Uses `git -C`; never cd.
Stdlib only, Python 3.8+.
"""
import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys

VERSION = "3.0.0"
SOURCE_EXT = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs", ".swift", ".kt", ".kts", ".java", ".rb", ".php",
              ".cs", ".c", ".cc", ".cpp", ".h", ".hpp", ".m", ".mm", ".sh", ".sql", ".vue", ".svelte", ".scala", ".ex", ".exs", ".dart", ".lua"}
EXCLUDE = ["node_modules/*", "*/node_modules/*", "vendor/*", "*/vendor/*", "dist/*", "*/dist/*", "build/*", "*/build/*", ".next/*", "*/.next/*",
           "out/*", "target/*", "coverage/*", "*/coverage/*", "*__pycache__*", ".venv/*", "venv/*", "*/generated/*", "*generated*", "*.min.js",
           "*.min.css", "*.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "*.pb.go", "*_pb2.py", "*.d.ts", "Pods/*", "*.xcodeproj/*", "DerivedData/*"]
MANIFESTS = ["package.json", "requirements.txt", "requirements/*.txt", "pyproject.toml", "go.mod", "Cargo.toml", "Package.swift", "Gemfile", "composer.json"]


def git(repo, *args, text=True):
    r = subprocess.run(["git", "-C", repo] + list(args), capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip() or "git %s failed" % " ".join(args))
    return r.stdout.decode("utf-8", "replace") if text else r.stdout


def excluded(path, patterns):
    return any(fnmatch.fnmatch(path, p) for p in patterns)


def percentile(sorted_vals, q):
    if not sorted_vals:
        return None
    k = (len(sorted_vals) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(sorted_vals) - 1)
    return int(round(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)))


def count_lines(repo, rel):
    try:
        with open(os.path.join(repo, rel), "rb") as f:
            data = f.read()
    except OSError:
        return None
    if b"\0" in data[:4096]:
        return None
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


# ---------------------------------------------------------------- dependencies
def deps_from(name, text):
    names = set()
    base = os.path.basename(name)
    try:
        if base == "package.json":
            d = json.loads(text)
            for k in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                names |= set((d.get(k) or {}).keys())
        elif base.endswith(".txt"):
            for line in text.splitlines():
                line = line.split("#", 1)[0].strip()
                if not line or line.startswith(("-", "git+", "http")):
                    continue
                m = re.match(r"^([A-Za-z0-9_.\-\[\]]+)", line)
                if m:
                    names.add(m.group(1).split("[")[0].lower())
        elif base == "pyproject.toml":
            try:
                import tomllib  # py3.11+
                d = tomllib.loads(text)
                for dep in (d.get("project") or {}).get("dependencies") or []:
                    names.add(re.split(r"[<>=!~;\[ ]", dep, 1)[0].lower())
                for grp in ((d.get("project") or {}).get("optional-dependencies") or {}).values():
                    for dep in grp:
                        names.add(re.split(r"[<>=!~;\[ ]", dep, 1)[0].lower())
                poetry = ((d.get("tool") or {}).get("poetry") or {})
                for k in ("dependencies", "dev-dependencies"):
                    names |= {x.lower() for x in (poetry.get(k) or {}) if x.lower() != "python"}
            except ImportError:
                in_deps = False
                for line in text.splitlines():
                    s = line.strip()
                    if s.startswith("dependencies") and "[" in s:
                        in_deps = True
                        continue
                    if in_deps:
                        if s.startswith("]"):
                            in_deps = False
                            continue
                        m = re.match(r"^[\"']([A-Za-z0-9_.\-]+)", s)
                        if m:
                            names.add(m.group(1).lower())
        elif base == "go.mod":
            for m in re.finditer(r"^\s*([A-Za-z0-9./\-_]+)\s+v[0-9]", text, re.M):
                names.add(m.group(1))
        elif base == "Cargo.toml":
            sect = None
            for line in text.splitlines():
                s = line.strip()
                if s.startswith("["):
                    sect = s
                    continue
                if sect and "dependencies" in sect:
                    m = re.match(r"^([A-Za-z0-9_\-]+)\s*=", s)
                    if m:
                        names.add(m.group(1))
        elif base == "Package.swift":
            for m in re.finditer(r"\.package\([^)]*?(?:url|name):\s*\"([^\"]+)\"", text):
                names.add(m.group(1).rstrip("/").split("/")[-1].replace(".git", ""))
        elif base == "Gemfile":
            for m in re.finditer(r"^\s*gem\s+[\"']([^\"']+)[\"']", text, re.M):
                names.add(m.group(1))
        elif base == "composer.json":
            d = json.loads(text)
            for k in ("require", "require-dev"):
                names |= {x for x in (d.get(k) or {}) if x != "php" and not x.startswith("ext-")}
    except (ValueError, AttributeError):
        pass
    return names


def dependencies(repo, tracked, since):
    manifests = [p for p in tracked if any(fnmatch.fnmatch(p, m) or os.path.basename(p) == m for m in MANIFESTS) and not excluded(p, EXCLUDE)]
    now, then = set(), set()
    for p in manifests:
        try:
            with open(os.path.join(repo, p), "r", encoding="utf-8", errors="replace") as f:
                now |= deps_from(p, f.read())
        except OSError:
            pass
        if since:
            try:
                then |= deps_from(p, git(repo, "show", "%s:%s" % (since, p)))
            except RuntimeError:
                pass  # manifest did not exist at REF
    out = {"manifests": manifests, "total": len(now)}
    if since:
        out["since"] = since
        out["added"] = sorted(now - then)
        out["removed"] = sorted(then - now)
    return out


# ---------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repo")
    ap.add_argument("--since", help="goal-revision commit, tag or ref for dependency and commit deltas")
    ap.add_argument("--threshold", type=int, default=400, help="lines-per-file bound reported beside the distribution (default 400)")
    ap.add_argument("--include", action="append", default=[], help="extra glob(s) to count as source, e.g. 'src/**/*.html'")
    ap.add_argument("--exclude", action="append", default=[], help="extra glob(s) to exclude")
    a = ap.parse_args(argv)
    repo = os.path.abspath(a.repo)
    try:
        tracked = [p for p in git(repo, "ls-files", "-z", text=False).decode("utf-8", "replace").split("\0") if p]
    except RuntimeError as ex:
        print("error: %s" % ex, file=sys.stderr)
        return 2
    patterns = EXCLUDE + a.exclude
    files = [p for p in tracked if (os.path.splitext(p)[1] in SOURCE_EXT or any(fnmatch.fnmatch(p, g) for g in a.include)) and not excluded(p, patterns)]
    sizes = []
    for p in files:
        n = count_lines(repo, p)
        if n is not None:
            sizes.append((n, p))
    vals = sorted(n for n, _ in sizes)
    loc = {"files": len(sizes), "threshold": a.threshold, "p50": percentile(vals, 0.5), "p90": percentile(vals, 0.9), "max": vals[-1] if vals else None,
           "over_threshold": sum(1 for n in vals if n > a.threshold),
           "largest": [{"path": p, "lines": n} for n, p in sorted(sizes, key=lambda t: (-t[0], t[1]))[:5]],
           "excluded_patterns": patterns if a.exclude else "defaults"}
    metrics = {"measured_by": "goal-advisor measure.py v%s" % VERSION, "source_root": repo, "loc": loc, "dependencies": dependencies(repo, tracked, a.since)}
    if a.since:
        try:
            metrics["commits_since"] = int(git(repo, "rev-list", "--count", "%s..HEAD" % a.since).strip())
        except RuntimeError as ex:
            metrics["commits_since_error"] = str(ex)
    try:
        ign = git(repo, "status", "--porcelain", "--ignored=matching", "--", *sorted({p.split("/")[0] for p in files}))
        metrics["ignored_under_source_dirs"] = sum(1 for line in ign.splitlines() if line.startswith("!!"))
    except RuntimeError:
        pass
    json.dump(metrics, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
