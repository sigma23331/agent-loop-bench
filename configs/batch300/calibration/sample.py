"""Reproduce the calibration draw from the frozen production manifests."""
import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

SEED = "calibration-2026-12-08-v1"
D_ALLOWED = set("""
addict base58 engineering_notation pytest-unordered python-sourcemap lazy_loader
memoize docrep lat_lon_parser rectangle-packer file_read_backwards columnar
flake8-tidy-imports pick pylint-to-ruff supermemo2 pretend currencyconverter text2num
finite-state-machine flatten lru-dict fuzzyfinder abcattrs eqassertions flake8_tuple
kneed astpretty cfgv classify-imports covdefaults dead flake8-2020 flake8-typing-imports
re-assert yesqa pandas-dataclasses xarray-dataclasses astropy-healpix ormsgpack k-format
pyspellchecker graphyte binpacking flake8-functions django-choices resampy pytomlpp
punq datetransform cacheing py-fortranformat flake8-absolute-import ordered-hash-set
xarray-schema text2digits pytest-pylint pyprojroot python-case-converter serpy
click-didyoumean click-help-colors json-flattener django-measurement python-measurement
pytest-schema dsalgo relint fscacher copier-template-extensions python-bibx
matplotlib-label-lines chip8assembler pyproject-flake8 rake-nltk ucumvert cachey
probablepeople jsonstreams retrie sparklines pandas-vet at-date calver babelfish pyfuncol dphon
hijridate typenames pyinstaller-versionfile flake8-mutable pylint-quotes pymaybe
setsimilaritysearch dnry-config html2docx conventional-precommit-linter hexbytes
python-nrt-pytest-soft-asserts murmurhash preshed pytorch_ema fairtally jsx-lexer
markdown_to_mrkdwn flake8-implicit-str-concat pickydict blend_modes polyline
findpython marshmallow-jsonschema jieba pyplugs markdown-blockdiag pyclipper
python-ansimarkup isodate boolean_parser flexible-polyline tomli-w rainflow flatten-dict
jaconv sparse_dot_topn python_ics numerizer
ml_dtypes pytest-random-order python-jamo tempenv pytest-deadfixtures python_sparse_list
anybadge pytest-snapshot markovify luddite permutation pytest-fail-slow no-optional kink
fpsample uplift-ble jstyleson asciietch objsize polars-config-meta choosealicense-cli
python-string-similarity xpinyin csv2md simple-pid distogram dataclass-cli manimpango
cligj pygeobuf pytest-test-groups marshmallow-oneofschema clustergram interface_meta
constantdict pkgconfig prince flake8-functions-names timeframe
flake8-spellcheck cmd-call-graph japan-mesh-tool jinja_partials pytest-xdist-worker-stats
argparse_dataclass overrides pyqrcode modern-di disjoint_set pytest-find-dependencies
rispy jenkspy docstrands delorean shconfparser humps crc tableprint markdown-to-json
keysort numpy-minmax pytest-codeblocks wquantiles fastnanoid turfpy
pytest-datafiles odd-models-package mkdocs-gen-files dicteval metaphone mkdocs-merge
fastcrc pathable alpha_shapes jaxfin pymorphy-spacy-disambiguation editables fastaframes
admonitions pgzip flake8-datetimez tueplots timeout-decorator magicalimport microdf fugashi
griffe-fieldz xopen cached-property dependency-groups pyproject-hooks pyper
""".split())

S_ALLOWED = set("""
langdetect flake8 yamllint exceptiongroup typeguard word_cloud cantools pdfminer
prettytable pyasn1 patsy astroid jsonschema python-docx line_profiler radon python-pptx
sqlfluff sunpy gpxpy flashtext grafanalib dominate arrow cloudpickle dask parso
django-money parsimonious hydra soupsieve pyquery nikola textfsm graphene tomli
charset_normalizer faker textdistance python-qrcode python-string-similarity boltons
glom webargs mido modin jinja pandas pypika apispec marshmallow python-pinyin pygments
iniconfig feedparser mistune python-json-logger click mypy sqlglot python-readability
cookiecutter inflect schema dataset environs chardet xmltodict isodate addict pyfiglet
alive-progress python-colorlog usaddress
""".split())

EXCLUDE = re.compile(
    r"\b(cve|xss|csrf|ssrf|exploit|vulnerab\w*|weapon\w*|pathogen\w*|"
    r"malware|ransomware|privilege escalation|injection|authentication|authorization|"
    r"directory traversal|path traversal|unsafe deserialization|virus|viral|bacteria\w*|"
    r"genom\w*|bioweapon\w*|bypass|arbitrary code|code execution|dos|ddos|"
    r"security|sandbox\w*|credential\w*|password\w*|cryptograph\w*|"
    r"untrusted|unsafe|malicious|malformed data|remote code|remote execution|overflow|hang\w*|"
    r"epidemic\w*|antibiotic\w*|infect\w*|rna|dna)\b",
    re.IGNORECASE,
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def rank(row):
    return digest("\0".join((SEED, row["batch"], row["source"], row["task_id"])).encode())


def review_fields(row):
    source = row["source"]
    result = {key: row[key] for key in ("batch", "line", "source", "repo", "task_id", "task")}
    result["rank_sha256"] = rank(row)
    if source == "D":
        result["passed_ptp_count"] = row["scoring"]["passed_ptp"]
    else:
        result["f2p_count"] = row["scoring"]["FAIL_TO_PASS"]["count"]
    return result


def draw(root):
    files = sorted(root.glob("batch-??.jsonl"))
    assert len(files) == 10
    selected = []
    strata = {}
    seen = set()
    for path in files:
        blob = path.read_bytes()
        summary = json.loads(path.with_name(f"{path.stem}-summary.json").read_text())
        assert summary["sha256"][path.name] == digest(blob)
        rows = [dict(json.loads(line), batch=path.stem, line=i)
                for i, line in enumerate(blob.splitlines(), 1)]
        assert Counter(row["source"] for row in rows) == {"D": 50, "S": 50}
        for row in rows:
            key = (row["source"], row["task_id"])
            assert key not in seen
            seen.add(key)
        for source, repositories in (("D", D_ALLOWED), ("S", S_ALLOWED)):
            eligible = [row for row in rows if row["source"] == source
                        and row["repo"].rsplit("/", 1)[-1] in repositories
                        and not EXCLUDE.search(row["title"])]
            assert len(eligible) >= 2, (path, source)
            strata[path.stem + "/" + source] = len(eligible)
            selected.extend(map(review_fields, sorted(eligible, key=rank)[:2]))
    return {"seed": SEED, "eligible_per_stratum": strata, "selected": selected}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("production", type=Path)
    args = parser.parse_args()
    print(json.dumps(draw(args.production), ensure_ascii=False, indent=2))
