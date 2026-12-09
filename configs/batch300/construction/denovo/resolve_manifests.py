"""Resolve official Docker image manifest digests without fetching image layers."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import time


ACCEPT = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--tags", type=Path, required=True)
    parser.add_argument("--token-file", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--digests", type=Path, required=True)
    args = parser.parse_args()
    token = json.loads(args.token_file.read_text())["token"]
    tags = args.tags.read_text().splitlines()
    assert all(re.fullmatch(r"[A-Za-z0-9_.-]+", tag) for tag in tags)
    previous = json.loads(args.evidence.read_text()) if args.evidence.exists() else {}

    def head(tag):
        if tag in previous and "digest" in previous[tag]:
            return tag, previous[tag]
        # Curl reads the authorization header from standard input. It never
        # appears in process arguments, logs, the evidence, or the workspace.
        config = f'header = "Authorization: Bearer {token}"\n'
        status = {}
        for attempt in range(3):
            result = subprocess.run([
                "curl", "--config", "-", "--silent", "--show-error", "--head",
                "--max-time", "18", "-H", "Accept: " + ACCEPT,
                "https://registry-1.docker.io/v2/aweaiteam/denovoswe/manifests/" + tag,
            ], input=config, capture_output=True, text=True)
            lines = result.stdout.splitlines()
            status = {"http_status_line": lines[0] if lines else "", "curl_status": result.returncode}
            if lines and re.match(r"HTTP/\S+ 200\b", lines[0]):
                for line in lines:
                    name, _, value = line.partition(":")
                    if name.lower() in {"date", "content-type", "docker-content-digest"}:
                        key = "digest" if name.lower() == "docker-content-digest" else name.lower()
                        status[key] = value.strip()
                if re.fullmatch(r"sha256:[a-f0-9]{64}", status.get("digest", "")):
                    break
            if lines and re.match(r"HTTP/\S+ 404\b", lines[0]):
                break
            time.sleep(attempt + 1)
        return tag, status

    with ThreadPoolExecutor(max_workers=10) as workers:
        evidence = dict(workers.map(head, tags))
    args.evidence.write_text(json.dumps(evidence, sort_keys=True, indent=2) + "\n")
    digests = {tag: status["digest"] for tag, status in evidence.items() if "digest" in status}
    args.digests.write_text(json.dumps(digests, sort_keys=True, indent=2) + "\n")
    print(f"Resolved {len(digests)}/{len(tags)} official image manifests by HEAD")


if __name__ == "__main__":
    main()
