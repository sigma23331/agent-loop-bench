#!/usr/bin/env bash
set -eu

cat > /app/jobforge <<'PY'
#!/usr/bin/env python3
import json
from pathlib import Path
import re
import sys


def read_dependencies(path):
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(spec, dict) or spec.keys() != {"jobs"}:
        raise ValueError("expected an object with only a jobs field")
    if not isinstance(spec["jobs"], list):
        raise ValueError("jobs must be an array")

    dependencies = {}
    for job in spec["jobs"]:
        if not isinstance(job, dict) or job.keys() - {"name", "deps"}:
            raise ValueError("expected a job object with name and optional deps")
        name = job.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", name):
            raise ValueError(f"invalid job name: {name!r}")
        if name in dependencies:
            raise ValueError(f"duplicate job name: {name}")
        deps = job.get("deps", [])
        if not isinstance(deps, list) or any(not isinstance(dep, str) for dep in deps):
            raise ValueError(f"deps for {name} must be an array of strings")
        if len(set(deps)) != len(deps) or name in deps:
            raise ValueError(f"duplicate or self dependency in {name}")
        dependencies[name] = deps
    return dependencies


def plan(dependencies):
    dependents = {name: [] for name in dependencies}
    remaining = {name: len(deps) for name, deps in dependencies.items()}
    for name, deps in dependencies.items():
        for dep in deps:
            if dep not in dependents:
                raise ValueError(f"unknown dependency in {name}: {dep}")
            dependents[dep].append(name)

    batch = [name for name, count in remaining.items() if count == 0]
    levels = []
    planned = 0
    while batch:
        levels.append(sorted(batch))
        planned += len(batch)
        next_batch = []
        for name in batch:
            for dependent in dependents[name]:
                remaining[dependent] -= 1
                if remaining[dependent] == 0:
                    next_batch.append(dependent)
        batch = next_batch

    if planned != len(dependencies):
        raise ValueError("dependency cycle")
    return levels


def main():
    if len(sys.argv) != 4 or sys.argv[1:3] != ["plan", "--spec"]:
        print("usage: jobforge plan --spec PATH", file=sys.stderr)
        return 2
    try:
        levels = plan(read_dependencies(sys.argv[3]))
    except (OSError, ValueError, RecursionError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"levels": levels}))
    return 0


sys.exit(main())
PY
chmod +x /app/jobforge
