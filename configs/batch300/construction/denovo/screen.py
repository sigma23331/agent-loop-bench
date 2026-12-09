"""Apply the documented DeNovoSWE review to source records and verify trusted test material."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from build import HERE, dump, exclusion, normalized, old_and_training, source_rows, trusted_archive


FIELDS = ("category", "difficulty", "anchor_id", "goal", "difficulty_basis", "anchor_basis")


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--training", type=Path, required=True)
    parser.add_argument("--old-index", type=Path, required=True)
    parser.add_argument("--manifests", type=Path, required=True)
    parser.add_argument("--manifest-evidence", type=Path, required=True)
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    args = parser.parse_args()
    training, aliases = old_and_training(args.training, args.old_index)
    training_rows = {row["task_id"]: row for row in training}
    digests = json.loads(args.manifests.read_text())
    manifests = json.loads(args.manifest_evidence.read_text())
    judgements = {}
    for line in (HERE / "reviews.tsv").read_text().splitlines():
        source_line, *values = line.split("\t")
        assert len(values) == len(FIELDS)
        judgements[int(source_line)] = dict(zip(FIELDS, values))
    exclusions = {}
    for line in (HERE / "exclusions.tsv").read_text().splitlines():
        source_line, reason = line.split("\t", 1)
        exclusions[int(source_line)] = reason
    selected = {}
    ledger = []
    repos = set()
    package_aliases = set()
    with tempfile.TemporaryDirectory(prefix="denovo-screen-") as scratch:
        audit_archive = Path(scratch) / "audit.tar.gz"
        for line, offset, raw, row in source_rows(args.dataset):
            identifier = row["instance_id"]
            entry = {"source_line": line, "source_byte_offset": offset,
                     "source_row_sha256": hashlib.sha256(raw).hexdigest(),
                     "instance_id": identifier, "repository": f'{row["user"]}/{row["repo"]}'}
            reason = exclusion(row, aliases)
            judgement = judgements.get(line)
            if line in exclusions:
                reason = exclusions[line]
            elif reason is None and judgement is None:
                reason = "outside_reviewed_candidates"
            if judgement is not None:
                entry.update(judgement)
            if identifier in manifests:
                entry["image_manifest_head"] = manifests[identifier]
            if reason is None and identifier not in digests:
                reason = "official_image_digest_unavailable"
            if reason is None:
                row_aliases = {normalized(row["pypi_name"]), *map(normalized, row["import_names"])}
                if row_aliases & aliases[1]:
                    reason = "target_package_alias_overlap_with_old_or_training"
                elif row_aliases & package_aliases or normalized(row["repo"]) in repos:
                    reason = "target_package_alias_overlap_with_selected_candidate"
            if reason is None:
                assert row["image"] == "aweaiteam/denovoswe:" + identifier
                try:
                    files = trusted_archive(row["test_patch"].encode(), row, audit_archive)
                except (AssertionError, subprocess.CalledProcessError, ValueError) as error:
                    reason = "original_test_material_failed_static_validation"
                    entry["static_validation_error"] = str(error)
            if reason is None:
                review = dict(judgement)
                review["category_ids"] = [review.pop("category")]
                review["difficulty_confidence"] = "high" if line in {3, 4} else "medium"
                review["anchor_evidence"] = "frozen_cloud_task_locator_and_repository_identity"
                review["test_provenance"] = "exact_add_only_official_test_patch"
                review["deduplication"] = "source_id_repository_and_package_identity_fingerprints_with_manual_near_neighbor_review"
                assert review["anchor_id"] in training_rows, review["anchor_id"]
                repos.add(normalized(row["repo"]))
                package_aliases.update(row_aliases)
                selected[identifier] = review
                entry["status"] = "selected_static"
                entry["trusted_file_count"] = len(files)
            else:
                entry["status"] = "excluded"
                entry["reason"] = reason
            ledger.append(entry)
    dump(args.selection, selected)
    dump(args.ledger, ledger)
    print("selected", len(selected), dict(Counter(review["difficulty"] for review in selected.values())))
    print("static archive checks", Counter(entry.get("reason") for entry in ledger if entry["source_line"] in judgements))
    for entry in ledger:
        if entry.get("static_validation_error"):
            print(entry["source_line"], entry["instance_id"], entry["reason"])


if __name__ == "__main__":
    main()
