import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


cases = [
    (
        "documented-example",
        'name,code\n"Lee, Sam",007\n',
        [{"name": "Lee, Sam", "code": "007"}],
    ),
    (
        "different-columns-and-rows",
        'city,note,id\n"新加坡","She said ""hi""",0009\nParis,,10\n',
        [
            {"city": "新加坡", "note": 'She said "hi"', "id": "0009"},
            {"city": "Paris", "note": "", "id": "10"},
        ],
    ),
    (
        "header-only",
        "item,count\n",
        [],
    ),
]

failed = False
with TemporaryDirectory() as directory:
    for name, csv_text, expected in cases:
        input_path = Path(directory) / f"{name}.csv"
        input_path.write_text(csv_text, encoding="utf-8")

        try:
            result = subprocess.run(
                [sys.executable, "/app/csv_to_json.py", str(input_path)],
                capture_output=True,
                encoding="utf-8",
                timeout=10,
            )
            if result.returncode:
                raise ValueError(
                    f"exit status {result.returncode}, stderr={result.stderr.strip()!r}"
                )
            actual = json.loads(result.stdout)
            if actual != expected:
                raise ValueError(f"expected {expected!r}, got {actual!r}")
        except (ValueError, OSError, subprocess.TimeoutExpired) as error:
            print(f"FAIL {name}: {error}")
            failed = True
        else:
            print(f"PASS {name}")

sys.exit(1 if failed else 0)
