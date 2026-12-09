import os
from pathlib import Path
import sys


def main():
    name = os.environ["JF_JOB"]
    output = Path(os.environ["JF_OUTPUT"])
    output_dir = Path(os.environ["JF_OUTPUT_DIR"])
    with open(os.environ["FIXTURE_LOG"], "a", encoding="utf-8") as log:
        log.write(name + "\n")
    if output.exists():
        print(f"{name}: output already present", file=sys.stderr)
        return 8

    mode, *args = sys.argv[1:]
    if mode == "copy":
        data = Path(args[0]).read_bytes()
        if data == b"fail":
            output.write_bytes(b"partial")
            return 7
        if data == b"skip":
            return 0
    elif mode == "join":
        data = b"".join((output_dir / f"{dep}.txt").read_bytes() for dep in args)
    elif mode == "gated":
        if Path(args[0]).exists():
            output.write_bytes(b"partial")
            return 7
        data = (output_dir / f"{args[1]}.txt").read_bytes()
    elif mode == "literal":
        data = args[0].encode("utf-8")
    else:
        raise ValueError(f"unknown verifier action: {mode}")
    output.write_bytes(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
