Implement the Python repository from scratch in `/workspace/clusterscope` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

`clusterscope` is a Python package and command-line tool for inspecting HPC execution environments, with a primary focus on Slurm-managed clusters. It gives users a single interface for answering practical questions such as: what cluster am I on, which partitions and GPU types are available, how much CPU and memory does a node provide, and what job metadata is available inside the current runtime. When Slurm is not present, it falls back to local machine inspection so the same API can still report host-level CPU, memory, GPU, and temporary-directory information.

The repository is organized around two main user-facing surfaces: the `clusterscope` Python API and the `cscope` CLI. Both are backed by a shared introspection layer that queries local system tools and Slurm commands such as `sinfo` and `scontrol`, normalizes the results, and exposes them as cluster, node, and job-level information. It also includes resource-planning helpers for turning per-task CPU or GPU requests into Slurm-ready job shapes, plus runtime helpers for distributed jobs that derive ranks, world size, master address, and related torch environment variables from Slurm.

Major workflows include:
- **Cluster and node discovery** for cluster name, Slurm version, partitions, CPU counts, memory, GPU models, and temporary directories.
- **Job environment inspection** for local, Slurm, and torch distributed contexts.
- **Slurm resource generation** that emits task requirements as JSON, SBATCH directives, `srun` flags, or Submitit-style parameters.
- **Platform-specific tuning hints** such as AWS detection and recommended NCCL/EFA environment settings.

## Unified cluster introspection

`clusterscope.cluster_info.UnifiedInfo` is the Python-facing environment facade: one object snapshots whether the process is on Slurm, records local GPU availability, and dispatches identity, version, CPU, memory, GPU, temporary-directory, and task-sizing queries to the appropriate backend.

### Component: Unified environment facade

**Import Path**: `from clusterscope.cluster_info import UnifiedInfo`

#### Class: `clusterscope.cluster_info.UnifiedInfo`

```python
class UnifiedInfo:
    def __init__(self, partition: Optional[str] = None): ...
```

Construction stores these observable attributes:
- `partition`: the constructor argument.
- `local_node_info`: local-machine inspector.
- `slurm_cluster_info`: Slurm inspector constructed with the same `partition`.
- `is_slurm_cluster`, `has_nvidia_gpus`, `has_amd_gpus`: booleans computed once during initialization and reused by later dispatch.
- `aws_cluster_info`: an `AWSClusterInfo` instance attached for AWS-related callers.

Minimal data schemas exposed through this facade are `CPUInfo(cpu_count: int, partition: Optional[str] = None)`, `MemInfo(mem_total_MB: int, mem_total_GB: int, partition: Optional[str] = None)`, and `GPUInfo(gpu_gen: str, gpu_count: int, vendor: str, partition: Optional[str] = None)`.

### Component: Environment-dispatch methods

```python
def get_cluster_name(self) -> str: ...
def get_slurm_version(self) -> str: ...
def get_cpus_per_node(self) -> list[CPUInfo] | CPUInfo: ...
def get_mem_per_node_MB(self) -> list[MemInfo] | MemInfo: ...
def get_tmp_dir(self) -> str: ...
def get_gpu_generation_and_count(self) -> list[GPUInfo]: ...
def has_gpu_type(self, gpu_type: str) -> bool: ...
```

- `clusterscope.cluster_info.UnifiedInfo.get_cluster_name` delegates to Slurm when `is_slurm_cluster` is true. Otherwise it returns, in precedence order: `"mast"` when `MAST_HPC_JOB_NAME` exists, `"github"` when `GITHUB_ACTIONS` exists, `"macos"` on Darwin, and `"local-node"` otherwise.
- `get_slurm_version()` delegates to Slurm when available; outside Slurm it returns the string `"0"`.
- `get_cpus_per_node()` returns the Slurm backend result on Slurm, normally a `list[CPUInfo]`; otherwise it returns one local `CPUInfo`.
- `get_mem_per_node_MB()` returns the Slurm backend result on Slurm, normally a `list[MemInfo]`; otherwise it returns one local `MemInfo`.
- `get_tmp_dir()` returns the Slurm temporary directory only when both `is_slurm_cluster` is true and `SLURM_JOB_ID` is present in `os.environ`; the Slurm form is `/scratch/slurm_tmpdir/{SLURM_JOB_ID}/`. Otherwise it returns the local temporary directory, `/tmp`.
- `clusterscope.cluster_info.UnifiedInfo.get_gpu_generation_and_count` delegates to Slurm on Slurm. Outside Slurm, it delegates to the local GPU inventory only if either constructor-snapshotted local GPU boolean is true; if neither is true it returns `[]`. The delegated local return value is forwarded unchanged rather than coerced, although the intended normal shape is `list[GPUInfo]`.
- `clusterscope.cluster_info.UnifiedInfo.has_gpu_type(gpu_type)` delegates to Slurm or local GPU matching according to `is_slurm_cluster`; matching behavior is case-insensitive in the backends.

### Component: Derived task resource sizing

```python
def get_total_gpus_per_node(self) -> int: ...

def get_task_resource_requirements(
    self,
    partition: str,
    cpus_per_task: Optional[int] = None,
    gpus_per_task: Optional[int] = None,
    tasks_per_node: int = 1,
    nodes: int = 1,
) -> ResourceShape: ...
```

`clusterscope.cluster_info.UnifiedInfo.get_total_gpus_per_node` sums `gpu_count` across `get_gpu_generation_and_count()`. Empty inventory returns the fallback `8`; non-empty inventory returns at least `1`.

`clusterscope.cluster_info.UnifiedInfo.get_task_resource_requirements` returns a `ResourceShape` with fields `cpus_per_task: int`, `memory: str`, `tasks_per_node: int`, `slurm_partition: str`, `nodes: int`, and `gpus_per_task: Optional[int] = None`. It raises `AssertionError` with exact message `gpus_per_task, and cpus_per_task are mutually exclusive, at least 1 required` when both resource modes are `None`, and raises `ValueError("tasks_per_node must be at least 1")` when `tasks_per_node < 1`.

Behavioral contract:
- The method sets `self.partition = partition` before reading capacity, but does not synchronize `self.slurm_cluster_info.partition`.
- `get_cpus_per_node()` and `get_mem_per_node_MB()` may return a list or a single record; when a list is returned, only the first element is used for sizing.
- If `cpus_per_task is not None`, CPU mode wins even when `gpus_per_task=0`; that `gpus_per_task` value is still carried into the returned `ResourceShape`.
- CPU mode computes memory proportionally from node memory per CPU and scales by `cpus_per_task * tasks_per_node`.
- GPU mode computes CPU and memory proportionally from node resources per GPU, scales by `gpus_per_task`, then divides CPU by `tasks_per_node`; CPU values and intermediate memory MB are floored.
- Memory is emitted as an integer gigabyte string such as `"225G"`, `"512G"`, or `"8192G"` using `total_required_ram_mb // 1024`.

Representative outputs: 192 CPUs, 1800 GB RAM, 8 GPUs gives `cpus_per_task=24`, `memory="225G"` for `gpus_per_task=1`; `cpus_per_task=96`, `memory="900G"` for `gpus_per_task=4`; and with `gpus_per_task=4, tasks_per_node=2`, `cpus_per_task=48`, `memory="1800G"`. A CPU-only request of `cpus_per_task=96` on a 192-CPU, 512 GB node gives `memory="256G"`.

### Component: Library convenience entry points

**Import Path**: `from clusterscope.lib import get_unified_info, cluster`

`get_unified_info(partition: Optional[str] = None) -> UnifiedInfo` stores module-level `_unified_info` and `_current_partition`: repeated calls with the same partition return the same object, while a changed partition constructs and stores a replacement `UnifiedInfo`. `cluster(partition: Optional[str] = None) -> str` returns `get_unified_info(partition).get_cluster_name()`.

The same cached facade also underlies public library helpers for Slurm version, CPU, memory, and temporary-directory queries, so the corresponding `UnifiedInfo` methods above must remain present and compatible. Formatting methods on `ResourceShape` and backend-specific local/Slurm discovery are documented in their own ability sections.

## Local node hardware discovery

This ability provides host-local hardware inspection for non-Slurm execution: platform-specific CPU and memory totals, a local temporary-directory fallback, NVIDIA/AMD GPU availability probes, and normalized GPU inventory records for higher-level APIs such as `UnifiedInfo` and `clusterscope.lib`.

### Component: Shared local hardware record shapes

The direct interfaces in this section return these named tuple-style records:

- `CPUInfo(cpu_count: int, partition: Optional[str] = None)`
- `MemInfo(mem_total_MB: int, mem_total_GB: int, partition: Optional[str] = None)`
- `GPUInfo(gpu_gen: str, gpu_count: int, vendor: str, partition: Optional[str] = None)`

### Component: OS-specific CPU and memory readers

**Import Path**: `from clusterscope.cluster_info import DarwinInfo, LinuxInfo`

#### Class: `clusterscope.cluster_info.DarwinInfo`

macOS-specific CPU and memory reader used by `clusterscope.cluster_info.LocalNodeInfo`.

**Signature:**
```python
class DarwinInfo:
    def get_cpu_count(self, timeout: int = 60) -> CPUInfo: ...
    def get_mem_MB(self, timeout: int = 60) -> MemInfo: ...
```

- `clusterscope.cluster_info.DarwinInfo.get_cpu_count` executes `sysctl -n hw.ncpu`, strips the output, converts it to `int`, and returns `CPUInfo(cpu_count=<value>)`.
- `clusterscope.cluster_info.DarwinInfo.get_mem_MB` executes `sysctl -n hw.memsize`, treats the output as bytes, converts to MiB using integer division, and returns `MemInfo(mem_total_MB=<MiB>, mem_total_GB=mem_total_MB // 1024)`.
- Both methods pass through the `timeout` value and default it to `60`.
- If command execution raises `RuntimeError`, `get_cpu_count` raises `RuntimeError("Failed to get CPU information: ...")`; `get_mem_MB` raises `RuntimeError("Failed to get memory information: ...")`.
- Example normalized results: output `"10"` becomes `CPUInfo(cpu_count=10)`; output `"34359738368"` becomes `MemInfo(mem_total_MB=32768, mem_total_GB=32)`.

#### Class: `clusterscope.cluster_info.LinuxInfo`

Linux-specific CPU and memory reader used by `clusterscope.cluster_info.LocalNodeInfo`.

**Signature:**
```python
class LinuxInfo:
    def get_cpu_count(self, timeout: int = 60) -> CPUInfo: ...
    def get_mem_MB(self, timeout: int = 60) -> MemInfo: ...
```

- `clusterscope.cluster_info.LinuxInfo.get_cpu_count` executes `nproc --all`, strips the output, converts it to `int`, and returns `CPUInfo(cpu_count=<value>)`.
- `clusterscope.cluster_info.LinuxInfo.get_mem_MB` executes `free -m`, scans output lines for one containing `"Mem:"`, takes the second whitespace-separated field as total MB, and returns `MemInfo(mem_total_MB=<MB>, mem_total_GB=mem_total_MB // 1024)`.
- If no memory line is found, the observable raised error is `RuntimeError("Failed to get memory information: Could not find memory information in free output")`.
- Other command-execution `RuntimeError`s are wrapped with the same prefixes used by `DarwinInfo`: `"Failed to get CPU information: ..."` or `"Failed to get memory information: ..."`.

### Component: Local node dispatcher and temporary directory

**Import Path**: `from clusterscope.cluster_info import LocalNodeInfo`

#### Class: `clusterscope.cluster_info.LocalNodeInfo`

`clusterscope.cluster_info.LocalNodeInfo` is the public local-machine inspector. It dispatches CPU and memory calls to the current platform backend, exposes the local temp-dir fallback, and aggregates local GPU information.

**Signature:**
```python
class LocalNodeInfo:
    def get_cpu_count(self, timeout: int = 60) -> CPUInfo: ...
    def get_mem_MB(self, timeout: int = 60) -> MemInfo: ...
    def get_tmp_dir(self) -> str: ...
    def has_nvidia_gpus(self) -> bool: ...
    def has_amd_gpus(self) -> bool: ...
    def get_nvidia_gpu_info(self, timeout: int = 60) -> list[GPUInfo]: ...
    def get_amd_gpu_info(self, timeout: int = 60) -> list[GPUInfo]: ...
    def get_gpu_generation_and_count(self, timeout: int = 60) -> list[GPUInfo]: ...
    def has_gpu_type(self, gpu_type: str) -> bool: ...
```

**CPU, memory, and temp-dir behavior:**
- `get_cpu_count(timeout=60)` dispatches by `platform.system()`: `"Linux"` uses `LinuxInfo.get_cpu_count(timeout)`, `"Darwin"` uses `DarwinInfo.get_cpu_count(timeout)`, and any other value raises `RuntimeError(f"Unsupported system: {system}")`.
- `get_mem_MB(timeout=60)` dispatches similarly. After reading memory, it asserts `0 < mem.mem_total_MB <= 10**12`; assertion failures use the message `Likely invalid memory: {mem}`. Unsupported systems raise `RuntimeError(f"Unsupported system: {system}")`.
- `get_tmp_dir()` returns the literal string `"/tmp"` for the local-node path.

### Component: Local GPU availability and inventory

**Presence checks:**
- `clusterscope.cluster_info.LocalNodeInfo.has_nvidia_gpus` attempts to run `nvidia-smi` with stdout/stderr captured and returns `True` when the command succeeds. It returns `False` for `FileNotFoundError` and `subprocess.CalledProcessError`. The result may be memoized for repeated calls.
- `clusterscope.cluster_info.LocalNodeInfo.has_amd_gpus` has the same contract for `rocm-smi`.

**Vendor-specific inventory:**
- `clusterscope.cluster_info.LocalNodeInfo.get_nvidia_gpu_info(timeout=60)` returns `list[GPUInfo]` with `vendor="nvidia"`. It reads `nvidia-smi --query-gpu=gpu_name,count --format=csv,noheader`, ignores duplicate identical output lines, skips lines that do not contain `", "`, and aggregates counts by normalized generation in first-seen order.
  - Common NVIDIA names are normalized to canonical generations such as `A100`, `A40`, `A30`, `A10`, `V100`, `P100`, `T4`, `H100`, and `H200`; aliases such as Volta/Ampere normalize to the corresponding generation.
  - Unknown NVIDIA names fall back to the first uppercase token containing a digit and having length greater than `2`; if none is found, the full uppercased GPU name is used.
  - If `has_nvidia_gpus()` is false, the method still attempts a direct `nvidia-smi --query-gpu=gpu_name --format=csv,noheader` probe before deciding no GPU is present. If that probe fails, it raises `RuntimeError("No NVIDIA GPUs found")`. Failures of the full inventory query are wrapped as `RuntimeError("Failed to get NVIDIA GPU information: ...")`.

- `clusterscope.cluster_info.LocalNodeInfo.get_amd_gpu_info(timeout=60)` returns `list[GPUInfo]` with `vendor="amd"`. It reads `rocm-smi --showproductname`, parses lines containing both `"GPU"` and `":"`, and counts one GPU per parsed product line in first-seen normalized generation order.
  - Common AMD names are normalized to canonical generations such as `MI300X`, `MI300A`, `MI300`, `MI250X`, `MI210`, `MI100`, `RX7900XTX`, and `RX6900XT`.
  - Unknown AMD names fall back to the first uppercase token containing a digit and having length greater than `2`; for example `AMD Radeon RX 6800 XT` normalizes to `6800`.
  - Output with no parseable GPU product lines returns `[]`.
  - If `has_amd_gpus()` is false, the method still attempts a direct `rocm-smi --showproductname` probe before deciding no GPU is present. If that probe fails, it raises `RuntimeError("No AMD GPUs found")`. Failures of the full inventory query are wrapped as `RuntimeError("Failed to get AMD GPU information: ...")`.

**Combined inventory and lookup:**
- `clusterscope.cluster_info.LocalNodeInfo.get_gpu_generation_and_count(timeout=60)` combines vendor inventories into one list. It only calls a vendor-specific inventory method when the corresponding `has_*_gpus()` method is true. NVIDIA entries are appended before AMD entries, and each vendor preserves the inventory order described above.
- If a vendor inventory method raises `RuntimeError`, the combined method logs a warning and continues: `Failed to get NVIDIA GPU info: {e}` or `Failed to get AMD GPU info: {e}`.
- If no GPU entries are collected, it logs `No GPUs found or unable to retrieve GPU information` and returns `[]`; it does not raise for the empty combined inventory case.
- `clusterscope.cluster_info.LocalNodeInfo.has_gpu_type(gpu_type: str) -> bool` uppercases the requested `gpu_type` and checks membership against the normalized `GPUInfo.gpu_gen` values returned by `get_gpu_generation_and_count()`. It returns `False` if the inventory call raises `RuntimeError`, and otherwise supports case-insensitive queries such as `"a100"` and `"mi300x"` for canonical local generations.

`UnifiedInfo` and `clusterscope.lib` consume these `LocalNodeInfo` methods for local CPU, memory, GPU, and temp-directory behavior when Slurm-backed discovery is not active.

## Slurm cluster resource queries

This ability provides the Slurm-backed resource inspection surface: it queries Slurm commands for cluster identity, version, partition-scoped CPU and memory capacity, GPU inventory, GPU availability checks, temporary-job directory paths, and the configured maximum job lifetime.

### Component: Slurm-backed cluster inspection

**Import Path**: `from clusterscope.cluster_info import SlurmClusterInfo`

#### Class: `clusterscope.cluster_info.SlurmClusterInfo`

```python
class SlurmClusterInfo:
    def __init__(self, partition: Optional[str] = None): ...
```

`clusterscope.cluster_info.SlurmClusterInfo` stores the optional `partition` filter on `self.partition`. Construction also initializes `self.is_slurm_cluster = False`; it only probes Slurm availability during construction when `sinfo` is present on `PATH`, in which case `self.is_slurm_cluster` is set from `verify_slurm_available()`.

Returned records use these public tuple schemas:

```python
class CPUInfo(NamedTuple):
    cpu_count: int
    partition: Optional[str] = None

class MemInfo(NamedTuple):
    mem_total_MB: int
    mem_total_GB: int
    partition: Optional[str] = None

class GPUInfo(NamedTuple):
    gpu_gen: str
    gpu_count: int
    vendor: str
    partition: Optional[str] = None
```

#### Availability, identity, and temp-directory methods

```python
def verify_slurm_available(self) -> bool: ...
def get_cluster_name(self) -> str: ...
def get_slurm_version(self, timeout: int = 60) -> str: ...
def get_tmp_dir(self) -> str: ...
```

- `verify_slurm_available()` runs `sinfo --version` and returns `True` on success. It returns `False` on `subprocess.SubprocessError` or `FileNotFoundError`; it does not raise for unavailable Slurm.
- `get_cluster_name()` is cached through the filesystem cache key `SLURM_CLUSTER_NAME`. On a cache miss it runs `scontrol show config`, scans lines for the substring `ClusterName`, and returns the stripped text after `=` from the first matching line. If no matching line is found, it raises `RuntimeError("Could not find cluster name in scontrol output")`. Subprocess lookup/execution failures are wrapped as `RuntimeError("Failed to get cluster name: ...")`.
- `get_slurm_version(timeout=60)` is cached through the filesystem cache key `SLURM_VERSION`. On a cache miss it runs `sinfo -V` through the repository command wrapper and returns the second whitespace-separated token, e.g. output `"slurm 24.11.4"` returns `"24.11.4"`. Command-wrapper failures are re-raised as `RuntimeError("Failed to get slurm version: ...")`.
- `get_tmp_dir()` returns `f"/scratch/slurm_tmpdir/{os.environ['SLURM_JOB_ID']}/"`. Calling it without `SLURM_JOB_ID` in the environment raises the normal `KeyError` from environment indexing; higher-level code only delegates here for Slurm jobs.

#### Method: `clusterscope.cluster_info.SlurmClusterInfo.get_cpus_per_node`

```python
def get_cpus_per_node(self) -> list[CPUInfo]: ...
```

Runs `sinfo -o %100c,%100P --noheader`, appending `-p <partition>` when `self.partition` is set. It returns one `CPUInfo` per `stdout.splitlines()` line, preserving Slurm output order. Each line is split on `,`; the CPU field is converted with trailing `+` and spaces ignored, and the partition field is normalized by stripping `*` and spaces.

If no CPU rows are parsed, it raises `RuntimeError(f"No CPU information found in: {result.stdout}")`. `subprocess.SubprocessError` and `FileNotFoundError` are wrapped as `RuntimeError("Failed to get CPU information: ...")`.

#### Method: `clusterscope.cluster_info.SlurmClusterInfo.get_mem_per_node_MB`

```python
def get_mem_per_node_MB(self) -> list[MemInfo]: ...
```

Runs `sinfo -o %100m,%100P --noconvert --noheader`, appending `-p <partition>` when set. It returns a list in Slurm output order. Each memory field strips trailing `+` and spaces before integer conversion; `mem_total_GB` is `mem_total_MB // 1024`; partition names strip `*` and spaces. Empty stdout returns `[]`.

`subprocess.SubprocessError` and `FileNotFoundError` are wrapped as `RuntimeError("Failed to get Slurm memory information: ...")`.

#### Method: `clusterscope.cluster_info.SlurmClusterInfo.get_gpu_generation_and_count`

```python
def get_gpu_generation_and_count(self) -> list[GPUInfo]: ...
```

Runs `sinfo -o %G,%P`, appending `-p <partition>` when set. It parses comma-separated GRES/partition lines such as `gpu:a100:4(S:0-1), test_partition`. For GRES entries with at least three colon-separated fields, `gpu_gen` is the second field and `gpu_count` is the third field after removing any parenthesized suffix. Partition names strip `*` and spaces.

The method returns `GPUInfo` rows in first-seen order after collapsing duplicate rows for the same GPU generation/count within the same raw partition. Known NVIDIA generations such as `a100`/`v100` report `vendor="nvidia"`; known AMD generations report `vendor="amd"`; unknown generations are still returned with `vendor="Vendor Not Found"`. Non-GRES rows that do not contain enough GRES fields are ignored after the comma split.

`subprocess.SubprocessError` and `FileNotFoundError` are wrapped as `RuntimeError("Failed to get GPU information: ...")`.

#### Method: `clusterscope.cluster_info.SlurmClusterInfo.get_gpu_generations`

```python
def get_gpu_generations(self) -> Set[str]: ...
```

Runs `sinfo -o %G`, appending `-p <partition>` when set. For each non-empty GRES-style line, the GPU generation is the third colon-separated token when that token is not all digits; it is returned uppercased. For example, `gres:gpu:a100:4` contributes `"A100"`, while header/noise lines and entries whose third token is numeric do not contribute a generation. If nothing qualifies, it returns `set()`.

`subprocess.SubprocessError` and `FileNotFoundError` are wrapped as `RuntimeError("Failed to get GPU information: ...")`.

#### Method: `clusterscope.cluster_info.SlurmClusterInfo.has_gpu_type`

```python
def has_gpu_type(self, gpu_type: str) -> bool: ...
```

Returns `True` when `gpu_type.upper()` matches the uppercased `gpu_gen` of any entry returned by `clusterscope.cluster_info.SlurmClusterInfo.get_gpu_generation_and_count`; otherwise returns `False`. Runtime errors from the underlying GPU query propagate.

#### Method: `clusterscope.cluster_info.SlurmClusterInfo.get_max_job_lifetime`

```python
def get_max_job_lifetime(self) -> str: ...
```

Runs `scontrol show config`, scans lines for the substring `MaxJobTime`, and returns the stripped value after `=` from the first matching line, e.g. `"1-00:00:00"`. This is a global Slurm configuration query and is not partition-filtered.

If no matching line is found, it raises `RuntimeError("Could not find MaxJobTime in scontrol output")`. `subprocess.SubprocessError` and `FileNotFoundError` are wrapped as `RuntimeError("Failed to get maximum job lifetime: ...")`.

### Component: Slurm-style memory string parser

**Import Path**: `from clusterscope.parser import parse_memory_to_gb`

#### Function: `clusterscope.parser.parse_memory_to_gb`

```python
def parse_memory_to_gb(memory) -> int: ...
```

`clusterscope.parser.parse_memory_to_gb` is a public helper for Slurm-style memory strings used by downstream resource-shape formatting.

- Strings ending in uppercase `G` are parsed as integer gigabytes: `"1G" -> 1`, `"225G" -> 225`.
- Strings ending in uppercase `T` are parsed as tebibytes converted to GB by multiplying by `1024`: `"1T" -> 1024`, `"16T" -> 16384`.
- Unsupported suffixes raise `RuntimeError(f"Invalid memory format: {memory}")`.
- The accepted contract is narrow: callers should pass strings with an integer value followed immediately by uppercase `G` or `T`; lowercase units, `GB`/`TB`, whitespace-decorated units, or other unit suffixes are not supported.

## Partition metadata and validation

This ability supplies the Slurm partition guardrails used before task-resource generation: it checks that a requested partition exists, verifies CPU/GPU request modes and per-node limits, and then lets higher-level CLI/library workflows compute the final resource shape.

### Component: Direct Slurm task request validator

#### Function: `clusterscope.validate.job_gen_task_slurm_validator`

**Import Path**: `from clusterscope.validate import job_gen_task_slurm_validator`

**Signature:**
```python
def job_gen_task_slurm_validator(
    partition: str,
    tasks_per_node: int = 1,
    gpus_per_task: Optional[int] = None,
    cpus_per_task: Optional[int] = None,
    exit_on_error: bool = False,
) -> None: ...
```

**Purpose:** validates a Slurm job-generation request before resource-shape computation. A request must be either GPU-based or CPU-based, must target an existing partition, and must fit within that partition's maximum per-node capacity.

**Parameters:**
- `partition`: exact Slurm partition name to look up.
- `tasks_per_node`: number of tasks placed on each node; default `1`.
- `gpus_per_task`: positive GPU count per task for GPU-mode requests.
- `cpus_per_task`: positive CPU count per task for CPU-mode requests.
- `exit_on_error`: when `False`, validation failures raise `ValueError`; when `True`, the same message is sent to `logging.error(...)` and the process exits with status code `1` via `sys.exit(1)`.

**Returns:** `None` on success.

**Validation order and exact failure messages:**
When `exit_on_error=False`, each failure below raises `ValueError(<message>)`; when `exit_on_error=True`, it logs exactly the same string and exits with code `1`.

1. If neither resource mode is supplied:
   - `Either gpus_per_task or cpus_per_task must be specified.`
2. If both `gpus_per_task` and `cpus_per_task` are supplied:
   - `Only one of gpus_per_task or cpus_per_task can be specified. For GPU requests, use gpus_per_task and cpus_per_task will be generated automatically. For CPU requests, use cpus_per_task only.`
3. If `cpus_per_task is not None and cpus_per_task <= 0`:
   - `cpus_per_task has to be > 0.`
4. If `gpus_per_task is not None and gpus_per_task <= 0`:
   - `gpus_per_task has to be > 0.`
5. If `tasks_per_node <= 0`:
   - `tasks_per_node has to be > 0.`
6. If the partition lookup fails, the message is produced by `validate_partition_exists(...)`:
   - `Partition <partition> not found. Available partitions: <names>`
   - `<names>` is the Python list representation of the available partition names, e.g. `['debug', 'gpu']`.
7. If the GPU request exceeds per-node capacity with a strict `>` comparison:
   - `Requested gpus_per_task=<value> GPUs with tasks_per_node=<value> exceeds the maximum <max> GPUs per node available in partition '<partition>'`
8. If the CPU request exceeds per-node capacity with a strict `>` comparison:
   - `Requested cpus_per_task=<value> CPUs with tasks_per_node=<value> exceeds the maximum <max> CPUs per node available in partition '<partition>'`

**Notes (Logic & Behavior):**
- CPU and GPU request modes are mutually exclusive.
- Positive zero-boundary behavior is strict: a total request exactly equal to `max_gpus_per_node` or `max_cpus_per_node` is valid; only totals greater than the maximum fail.
- Capacity is checked per node as `per_task_value * tasks_per_node`, not as a cluster-wide total.
- Partition matching is exact on the partition name; no case normalization or fuzzy matching is applied.

### Component: Partition existence and metadata contract

The validator depends on a partition metadata object with dataclass-like construction and public attributes:

```python
@dataclass
class PartitionInfo:
    name: str
    max_gpus_per_node: int
    max_cpus_per_node: int
```

`PartitionInfo(name=..., max_gpus_per_node=..., max_cpus_per_node=...)` must be supported, and validators read those three attributes directly. The maxima are integer per-node capacities.

The same validation module provides `validate_partition_exists(partition: str, exit_on_error: bool = False) -> PartitionInfo`. It obtains the current partition list, returns the first entry whose `name` equals `partition`, and otherwise fails with exactly:

```text
Partition <partition> not found. Available partitions: <names>
```

where `<names>` is generated from `[p.name for p in partitions]` and therefore uses normal Python list `repr` formatting. With `exit_on_error=True`, this string is logged with `logging.error(...)` before `sys.exit(1)`.

### Component: Slurm partition discovery behavior

The partition discovery layer builds the `PartitionInfo` list from Slurm metadata. It queries Slurm partition records, reads `PartitionName` as the partition name, and falls back to `"Unknown"` if that key is absent. If a partition has no `Nodes` value or has `Nodes=(null)`, it is still represented, but both per-node maxima are `0`.

For partitions with a non-empty, non-`(null)` `Nodes` value, discovery derives per-node capacity from Slurm `sinfo` output for that partition. The exposed resource summary uses integer values:

- `max_gpus`: GPU count parsed from Slurm GRES strings; empty or `(null)` GRES means `0`, and common forms such as `gpu:4`, `gpu:a100:2`, and `gpu:volta:8(S:0-1)` yield the numeric count.
- `max_cpus`: integer CPU count parsed from the same first output row.

Slurm command failures and malformed command output are not silently converted to empty partition data; errors from the command wrapper or parsing propagate to callers.

### Component: Integration with job-generation workflows

The CLI path `cscope job-gen task slurm` calls `clusterscope.validate.job_gen_task_slurm_validator(..., exit_on_error=True)` before constructing a `UnifiedInfo` resource shape. On validation failure, the CLI path therefore logs the exact validation message and exits with status `1` rather than continuing to resource computation.

The public Python wrapper is available as both `clusterscope.job_gen_task_slurm(...)` and `from clusterscope.lib import job_gen_task_slurm`:

```python
def job_gen_task_slurm(
    partition: str,
    gpus_per_task: Optional[int] = None,
    cpus_per_task: Optional[int] = None,
    tasks_per_node: int = 1,
) -> dict: ...
```

It validates first with `job_gen_task_slurm_validator(...)`, then calls `UnifiedInfo(partition=partition).get_task_resource_requirements(...)`, and returns the resulting `ResourceShape.to_dict()` dictionary. This preserves the same partition and per-node validation rules for library callers as for CLI callers.

## Task resource shape generation

This ability converts CPU- or GPU-oriented task requests into a normalized Slurm resource shape, then renders that shape as structured data, JSON, SBATCH directives, `srun` flags, or Submitit-style parameters.

### Component: Resource shape container and formatters

**Import Path**: `from clusterscope.cluster_info import ResourceShape`

#### Class: `clusterscope.cluster_info.ResourceShape`

**Signature:**
```python
class ResourceShape(NamedTuple):
    cpus_per_task: int
    memory: str
    tasks_per_node: int
    slurm_partition: str
    nodes: int
    gpus_per_task: Optional[int] = None
```

`clusterscope.cluster_info.ResourceShape` is an immutable `NamedTuple`; assigning to a field raises `AttributeError`. Its fields represent the effective per-task/per-node Slurm request: CPU cores per task, a Slurm memory string, tasks per node, target partition, node count, and optional GPUs per task.

A manually constructed shape may use memory strings accepted by `parse_memory_to_gb(...)` (`"<n>G"` or `"<n>T"`) for serialization. The producer described below always emits integer-gigabyte strings ending in `G`, including very large values such as `"8192G"`.

#### Method: `clusterscope.cluster_info.ResourceShape.to_dict`

**Signature:**
```python
def to_dict(self) -> dict: ...
```

**Returns:** a dictionary suitable for Python library callers, including a derived `mem_gb` integer. The mapping starts from the shape fields in this insertion order:
`cpus_per_task`, `memory`, `tasks_per_node`, `slurm_partition`, `nodes`, `gpus_per_task`.

**Inclusion and ordering rules:**
- Fields whose value is `None` are omitted.
- `mem_gb` is appended after the shape fields and is computed from `memory` via `parse_memory_to_gb(...)`.
- If `gpus_per_task == 0`, `gpus_per_task` is removed; `mem_gb` remains the final key.
- Thus a GPU shape with a positive GPU count has key order `cpus_per_task`, `memory`, `tasks_per_node`, `slurm_partition`, `nodes`, `gpus_per_task`, `mem_gb`; a CPU-only or zero-GPU shape omits `gpus_per_task`.

`clusterscope.lib.job_gen_task_slurm(...)` returns this dictionary form.

#### Method: `clusterscope.cluster_info.ResourceShape.to_json`

**Signature:**
```python
def to_json(self) -> str: ...
```

Returns `json.dumps(self.to_dict(), indent=2)`. It preserves the `to_dict()` key order and omission rules, including omission of `gpus_per_task` when it is `None` or exactly `0`, and inclusion of `nodes` whenever the field is not `None`.

#### Method: `clusterscope.cluster_info.ResourceShape.to_sbatch`

**Signature:**
```python
def to_sbatch(self) -> str: ...
```

Returns newline-joined SBATCH directive lines in this exact order:
1. `#SBATCH --cpus-per-task=<cpus_per_task>`
2. `#SBATCH --mem=<memory>`
3. `#SBATCH --ntasks-per-node=<tasks_per_node>`
4. `#SBATCH --partition=<slurm_partition>`
5. `#SBATCH --nodes=<nodes>`
6. `#SBATCH --gpus-per-task=<gpus_per_task>` only when `gpus_per_task` is strictly greater than `0`.

`clusterscope.cluster_info.ResourceShape.to_sbatch` is also used for the CLI’s `slurm_directives` output mode.

#### Method: `clusterscope.cluster_info.ResourceShape.to_srun`

**Signature:**
```python
def to_srun(self) -> str: ...
```

Returns a space-joined string of Slurm CLI flags in this exact order:
`--cpus-per-task=...`, `--mem=...`, `--ntasks-per-node=...`, `--partition=...`, `--nodes=...`, followed by `--gpus-per-task=...` only when `gpus_per_task` is strictly greater than `0`.

#### Method: `clusterscope.cluster_info.ResourceShape.to_submitit`

**Signature:**
```python
def to_submitit(self) -> str: ...
```

Returns `json.dumps(params, indent=2)` for a Submitit-oriented parameter mapping. The key order is:
1. `cpus_per_task`
2. `mem_gb`, derived from `memory`
3. `slurm_partition`, when not `None`
4. `tasks_per_node`, when not `None`
5. `nodes`, when not `None`
6. `gpus_per_task`, only when strictly greater than `0`

This output does not include the raw `memory` string.

### Component: Shape generation workflow

The primary producer is `UnifiedInfo.get_task_resource_requirements(...)`, which returns a `clusterscope.cluster_info.ResourceShape` consumed by the formatters above.

**Signature:**
```python
def get_task_resource_requirements(
    self,
    partition: str,
    cpus_per_task: Optional[int] = None,
    gpus_per_task: Optional[int] = None,
    tasks_per_node: int = 1,
    nodes: int = 1,
) -> ResourceShape: ...
```

**Behavior contract:**
- At least one of `cpus_per_task` or `gpus_per_task` must be provided. When both are `None`, the method raises `AssertionError` with message `gpus_per_task, and cpus_per_task are mutually exclusive, at least 1 required`.
- If `tasks_per_node < 1`, it raises `ValueError("tasks_per_node must be at least 1")`.
- The method assigns `self.partition = partition` before sizing resources.
- It reads CPU and memory capacity through `get_cpus_per_node()` and `get_mem_per_node_MB()`. If either result is a list, only the first entry is used for sizing.
- The returned shape always carries through `partition` as `slurm_partition`, the input `tasks_per_node`, the input `nodes`, and the original `gpus_per_task` value.
- Direct calls may pass `gpus_per_task=0` together with a non-`None` `cpus_per_task`; the CPU branch is selected whenever `cpus_per_task is not None`.

**Sizing rules:**
- CPU request path: memory is proportional to CPU share: `(node_memory_MB / node_cpu_count) * cpus_per_task * tasks_per_node`, floored to integer MB before converting to GB.
- GPU request path: total GPUs per node comes from `get_total_gpus_per_node()`. CPU cores are computed as `floor((node_cpu_count / total_gpus_per_node) * gpus_per_task)`, then divided by `tasks_per_node`, then floored again for returned `cpus_per_task`. Memory is `floor((node_memory_MB / total_gpus_per_node) * gpus_per_task * tasks_per_node)`.
- Final memory formatting is always integer GB using `total_required_ram_mb // 1024`, formatted as `"<n>G"`.

For a 192-CPU, 1800-GB, 8-GPU node, `gpus_per_task=1` yields `cpus_per_task=24` and `memory="225G"`; `gpus_per_task=4` yields `cpus_per_task=96` and `memory="900G"`; `gpus_per_task=4, tasks_per_node=2` yields `cpus_per_task=48` and `memory="1800G"`. For a 192-CPU, 512-GB node, `cpus_per_task=96` yields `memory="256G"`.

The required formatter methods are `clusterscope.cluster_info.ResourceShape.to_json`, `clusterscope.cluster_info.ResourceShape.to_sbatch`, `clusterscope.cluster_info.ResourceShape.to_srun`, and `clusterscope.cluster_info.ResourceShape.to_submitit`.

## Job runtime environment inspection

This ability exposes the current process/job runtime context: local defaults, Slurm job identity, torch-distributed rank variables, rendezvous address/port, and a Slurm-to-torch environment bridge.

### Component: Job runtime context

**Import Path**: `from clusterscope.job_info import JobInfo`
**Constants Import Path**: `from clusterscope.job_info import MIN_MASTER_PORT, MAX_MASTER_PORT`

#### Class: `JobInfo`

```python
class JobInfo:
    def __init__(self): ...
```

`MIN_MASTER_PORT == 20_000` and `MAX_MASTER_PORT == 60_000`; they bound the generated master-port fallback.

Construction installs three zero-argument probe callables on the instance:
- `is_torch_run()` returns whether `LOCAL_RANK` is present in `os.environ`.
- `is_torchelastic_run()` returns whether `TORCHELASTIC_RUN_ID` is present.
- `is_slurm_job()` returns whether `SLURM_JOB_ID` is present.

`__init__` eagerly computes and stores these public attributes by calling the corresponding getters during construction: `job_id`, `job_name`, `global_rank`, `local_rank`, `world_size`, and `is_rank_zero`. Therefore malformed or incomplete environment variables can fail object construction, not only later method calls. All `get_*` methods listed below are cached per instance with max size 1; `set_torch_distributed_env_from_slurm()` is not cached. The probe callables read the current environment when called, but cached getter results and eagerly stored attributes do not automatically follow later environment changes.

#### Getter methods

```python
def get_job_id(self) -> int: ...
def get_job_name(self) -> str: ...
def get_global_rank(self) -> int: ...
def get_local_rank(self) -> int: ...
def get_world_size(self) -> int: ...
def get_is_rank_zero(self) -> bool: ...
def get_master_port(self) -> int: ...
def get_master_addr(self) -> str: ...
```

- `get_job_id()` returns `int(SLURM_JOB_ID)` in Slurm mode, else `0`. If parsing `SLURM_JOB_ID` fails, it raises `RuntimeError("Slurm job ID cannot be parsed. {job_id=}")`, e.g. `job_id='abc'` in the formatted message. If the variable disappears after `is_slurm_job()` is true, an `AssertionError("SLURM_JOB_ID is not set")` can propagate.
- `get_job_name()` returns `SLURM_JOB_NAME` in Slurm mode, defaulting to `""` when absent; outside Slurm it returns `"local"`.
- `get_global_rank()` uses `RANK` first, then `SLURM_PROCID` in Slurm mode, then `0`. Missing `SLURM_PROCID` in Slurm mode propagates `KeyError`; a non-integer Slurm value propagates `ValueError`. A non-integer `RANK` raises the current CPython `UnboundLocalError` for local variable `global_rank`.
- `get_local_rank()` uses `LOCAL_RANK`, then `SLURM_LOCALID`, then `0`, with the same Slurm `KeyError`/`ValueError` behavior. A non-integer `LOCAL_RANK` raises `UnboundLocalError` for local variable `local_rank`.
- `get_world_size()` uses `WORLD_SIZE`, then `SLURM_NTASKS`, then `1`, with the same Slurm `KeyError`/`ValueError` behavior. A non-integer `WORLD_SIZE` raises `UnboundLocalError` for local variable `world_size`.
- `get_is_rank_zero()` returns `get_global_rank() == 0`.
- `get_master_port()` returns `int(MASTER_PORT)` when set. A non-integer `MASTER_PORT` raises `UnboundLocalError` for local variable `master_port`. Otherwise it deterministically generates an inclusive-range port with Python `random.Random(int(os.environ.get("SLURM_JOB_ID", -1))).randint(MIN_MASTER_PORT, MAX_MASTER_PORT)`; a malformed `SLURM_JOB_ID` in this fallback path propagates `ValueError`.
- `get_master_addr()` returns `MASTER_ADDR` when set. In Slurm mode it runs `scontrol show hostnames <SLURM_JOB_NODELIST>` with captured text output; missing `SLURM_JOB_NODELIST` propagates `KeyError`. On return code `0`, it returns the first element of `stdout.split("\n")` verbatim, so empty stdout yields `""`. Nonzero return code raises `RuntimeError("`scontrol show hostnames` failed: {result.returncode=}, {result.stdout=}, {result.stderr=}")`. Outside Slurm it returns `"127.0.0.1"`.

Distributed environment variables (`RANK`, `LOCAL_RANK`, `WORLD_SIZE`, `MASTER_ADDR`, `MASTER_PORT`) take precedence over Slurm-derived fallbacks only for their corresponding distributed fields; job ID and job name remain Slurm-only concepts.

### Component: Slurm-to-torch environment bridge

**Import Path**: `from clusterscope.job_info import JobInfo`

```python
def set_torch_distributed_env_from_slurm(self) -> None: ...
```

When `SLURM_JOB_ID` is absent, this method is a no-op. When Slurm is active, it overwrites these keys in `os.environ` regardless of existing values:
- `WORLD_SIZE = str(os.environ.get("SLURM_NTASKS"))`
- `RANK = str(os.environ.get("SLURM_PROCID"))`
- `LOCAL_WORLD_SIZE = os.environ.get("SLURM_NTASKS_PER_NODE", "1")`
- `LOCAL_RANK = str(os.environ.get("SLURM_LOCALID"))`
- `MASTER_ADDR = self.get_master_addr()`
- `MASTER_PORT = str(self.get_master_port())`
- `CUDA_VISIBLE_DEVICES = str(os.environ.get("SLURM_LOCALID"))`

Thus missing Slurm rank variables are written as the string `"None"` for the `str(os.environ.get(...))` assignments, except `LOCAL_WORLD_SIZE`, which defaults to `"1"`. `MASTER_ADDR` and `MASTER_PORT` follow the getter contracts above, including cached values and exceptions.

### Component: Process-wide job accessor

**Import Paths**: primary `from clusterscope.lib import get_job`; package-root access `import clusterscope; clusterscope.get_job()`; `from clusterscope import get_job` is also exported.

```python
def get_job() -> JobInfo: ...
```

`get_job()` returns a process-global cached `JobInfo` instance, creating it only when the module-global cache is empty. Repeated calls return the same object until that cache is reset, so the object’s eager attributes and cached getter results continue to reflect the environment as observed on first construction/first getter call rather than later environment mutations.

## Torch distributed environment setup

This ability bridges Slurm-launched jobs into the standard environment variables expected by `torch.distributed`: rank/world-size variables, local-rank variables, rendezvous address/port, and `CUDA_VISIBLE_DEVICES`.

### Component: JobInfo-based environment bootstrap

**Import Path:** `from clusterscope.job_info import JobInfo, MIN_MASTER_PORT, MAX_MASTER_PORT`

#### Class: `clusterscope.job_info.JobInfo`

**Signature:**
```python
class JobInfo:
    def __init__(self): ...
    def get_master_port(self) -> int: ...
    def get_master_addr(self) -> str: ...
    def set_torch_distributed_env_from_slurm(self) -> None: ...
```

`JobInfo` is the runtime context object used for local, Slurm, `torchrun`, and torchelastic-style launches. For distributed setup, it detects Slurm by the presence of `SLURM_JOB_ID`, torchrun by `LOCAL_RANK`, and torchelastic by `TORCHELASTIC_RUN_ID`.

During `__init__`, the object eagerly computes and exposes these public attributes from the corresponding getters:
- `job_id: int`
- `job_name: str`
- `global_rank: int`
- `local_rank: int`
- `world_size: int`
- `is_rank_zero: bool`

Getter results are cached per `JobInfo` instance, so these attributes and any previously called cached getter values reflect the environment visible when they were first computed.

#### Method: `JobInfo.get_master_port`

**Signature:**
```python
def get_master_port(self) -> int: ...
```

Returns the rendezvous port. If `MASTER_PORT` is present, it is parsed as an integer and returned. Otherwise, the fallback is a deterministic pseudo-random integer in the inclusive range defined by:
- `MIN_MASTER_PORT = 20_000`
- `MAX_MASTER_PORT = 60_000`

The fallback is seeded from `int(os.environ.get("SLURM_JOB_ID", -1))`, making it stable for a given Slurm job; because the getter is cached, repeated calls on the same instance do not regenerate a different port. If `MASTER_PORT` exists but is not parseable as an integer, the intended public error is `RuntimeError` with message prefix `"master port cannot be parsed."`.

#### Method: `JobInfo.get_master_addr`

**Signature:**
```python
def get_master_addr(self) -> str: ...
```

Returns the rendezvous address. Resolution order:
1. Return `MASTER_ADDR` unchanged if it is already set.
2. In a Slurm job, run `scontrol show hostnames <SLURM_JOB_NODELIST>` and return the first line/hostname from stdout when the command succeeds.
3. Outside Slurm, return `"127.0.0.1"`.

If the Slurm `scontrol show hostnames` command exits nonzero, raise `RuntimeError`; the message includes `result.returncode`, `result.stdout`, and `result.stderr`.

#### Method: `JobInfo.set_torch_distributed_env_from_slurm`

**Signature:**
```python
def set_torch_distributed_env_from_slurm(self) -> None: ...
```

If `SLURM_JOB_ID` is absent, this method returns `None` and leaves existing environment variables untouched. If `SLURM_JOB_ID` is present, it unconditionally overwrites the following keys in `os.environ`:

| Torch/distributed variable | Assigned value |
| --- | --- |
| `WORLD_SIZE` | `str(os.environ.get("SLURM_NTASKS"))` |
| `RANK` | `str(os.environ.get("SLURM_PROCID"))` |
| `LOCAL_WORLD_SIZE` | `os.environ.get("SLURM_NTASKS_PER_NODE", "1")` |
| `LOCAL_RANK` | `str(os.environ.get("SLURM_LOCALID"))` |
| `MASTER_ADDR` | `self.get_master_addr()` |
| `MASTER_PORT` | `str(self.get_master_port())` |
| `CUDA_VISIBLE_DEVICES` | `str(os.environ.get("SLURM_LOCALID"))` |

Only `LOCAL_WORLD_SIZE` has a default of `"1"`. For the other direct Slurm mappings, a missing source variable becomes the literal string `"None"`. `MASTER_ADDR` and `MASTER_PORT` inherit the precedence, caching, and error behavior of `get_master_addr()` and `get_master_port()`.

### Component: Public library entry points

**Import Paths:**
- `from clusterscope.lib import get_job`
- `import clusterscope; clusterscope.get_job()`

#### Function: `clusterscope.lib.get_job` / `clusterscope.get_job`

**Signature:**
```python
def get_job() -> JobInfo: ...
```

Returns a process-global `JobInfo` instance, constructing it on first use. `clusterscope.__init__` re-exports `clusterscope.lib.get_job`, so `clusterscope.get_job()` is a supported public access path. Because the same object is returned after the first call, later environment changes do not automatically refresh its eager attributes or cached getter results unless the module-level singleton is reset by the caller/runtime.

## CLI cluster and job utilities

The `cscope` command is the terminal-facing Click interface for cluster inspection, GPU checks, AWS hints, and Slurm task-resource generation. It delegates data collection to the unified cluster/job APIs and prints user-facing text or formatter output without adding a separate recovery layer around backend failures.

### Component: Public CLI entry points and command tree

**Import Path**: `import clusterscope.cli` or `from clusterscope.cli import cli, main, format_dict`

The package exposes the console script `cscope = "clusterscope.cli:main"`. `main()` is the console-script target and only delegates to the root Click group; it does not install custom exception handling.

```python
def main(): ...
def format_dict(data: Dict[str, Any]) -> str: ...
def cli(): ...
```

- `format_dict(...)` returns `json.dumps(data, indent=2)`; keys are not sorted or otherwise transformed.
- `cli` is the root Click group. Its registered top-level commands are `info`, `cpus`, `mem`, `gpus`, `check-gpu`, `aws`, `job-gen`, and `version`.
- The grouping callbacks `cli`, `job_gen`, and `task` have no work/output of their own beyond grouping subcommands.
- Python function names and CLI command names differ only where explicitly registered: `check_gpu` is the `check-gpu` command, `job_gen` is the `job-gen` group, and `slurm` is registered as the `slurm` command under `job-gen task`.

### Component: Cluster summary commands

**Import Path**: `from clusterscope.cli import version, info, cpus, mem`

```python
def version(): ...
def info(partition: str): ...
def cpus(partition: str): ...
def mem(partition: str): ...
```

- `cscope version` prints exactly `clusterscope version <version>`. It first asks package metadata for `clusterscope`; if that fails it falls back to `clusterscope.__version__`, whose in-package default is `"0.0.0"`.
- `cscope info [--partition TEXT]` pre-validates a supplied partition with `validate_partition_exists(partition=..., exit_on_error=True)`, then prints exactly two lines: `Cluster Name: <name>` and `Slurm Version: <version>`.
- `cscope cpus [--partition TEXT]` uses `UnifiedInfo(partition=partition).get_cpus_per_node()`, normalizes either a single CPU record or a list to iterable output, and always prints the header `CPU Count, Slurm Partition:`. Each printed row is `<cpu_count>, <partition>`, including `None` for local/non-partitioned records. If `--partition` is supplied, the partition is pre-validated and rows whose `cpu.partition` differs are skipped.
- `cscope mem [--partition TEXT]` behaves the same way for memory, with header `Mem total MB, Mem total GB, Slurm Partition:` and rows `<mem_total_MB>, <mem_total_GB>, <partition>`.
- Validation with `exit_on_error=True` terminates the CLI process with status `1` on validation failure. Backend exceptions from `UnifiedInfo` calls are not caught by these command functions.

### Component: GPU commands

**Import Path**: `from clusterscope.cli import gpus, check_gpu`

```python
def gpus(partition: str, generations: bool, counts: bool, vendor: bool): ...
def check_gpu(gpu_type: str, partition: str): ...
```

`cscope gpus [--partition TEXT] [--generations] [--counts] [--vendor]` pre-validates a supplied partition and queries `UnifiedInfo(partition=partition).get_gpu_generation_and_count()`. When multiple mode flags are supplied, only the highest-priority active mode is used: `--vendor` > `--counts` > `--generations` > default.

Output contracts:
- Default mode prints `GPU Gen, GPU Count, GPU Vendor, Slurm Partition:` followed by `<gpu_gen>, <gpu_count>, <vendor>, <partition>` rows, or `No GPUs found` when the returned GPU inventory is empty.
- `--generations` prints `GPU Gen, Slurm Partition:` followed by `<gpu_gen>, <partition>` rows, or `No GPUs found` for an empty inventory.
- `--counts` prints `GPU Gen, GPU Count, Slurm Partition:` followed by `<gpu_gen>, <gpu_count>, <partition>` rows, or `No GPUs found` for an empty inventory.
- `--vendor` emits each vendor at most once in first-occurrence order from the returned GPU list after partition-row filtering. It prints `GPU Vendors:` only when the returned GPU inventory is non-empty; if the inventory is empty it produces no output rather than `No GPUs found`.
- For all non-empty modes, row-level partition filtering is still applied in the CLI even though `UnifiedInfo` was constructed with the partition.

`cscope check-gpu GPU_TYPE [--partition TEXT]` does not pre-validate `--partition`. It calls `UnifiedInfo(partition=partition).has_gpu_type(gpu_type)` and prints one of:
- `GPU type <gpu_type> is available in the cluster.`
- `GPU type <gpu_type> is NOT available in the cluster.`

Errors raised by the underlying GPU query are allowed to propagate.

### Component: AWS command

**Import Path**: `from clusterscope.cli import aws`

```python
def aws(): ...
```

`cscope aws` constructs `AWSClusterInfo()` and calls `is_aws_cluster()`. If false, it prints exactly `This is NOT an AWS cluster.`. If true, it prints `This is an AWS cluster.`, then a blank line followed by `Recommended NCCL settings:`, then the `format_dict(...)` JSON for `get_aws_nccl_settings()`.

### Component: Job resource generation command family

**Import Path**: `from clusterscope.cli import job_gen, task, slurm`

```python
def job_gen(): ...
def task(): ...
def slurm(
    tasks_per_node: int,
    nodes: int,
    output_format: str,
    partition: str,
    gpus_per_task: Optional[int],
    cpus_per_task: Optional[int],
): ...
```

The nested CLI path is exactly `cscope job-gen task slurm`. The command options are:
- `--partition TEXT`, required.
- `--tasks-per-node INTEGER`, default `1`.
- `--nodes INTEGER`, default `1`.
- `--format`, exposed as `output_format`, is a Click parse-time choice among exactly `json`, `sbatch`, `slurm_directives`, `slurm_cli`, and `submitit`; default `json`.
- `--gpus-per-task` and `--cpus-per-task` are `click.IntRange(min=1)` options in a `click-option-group` `RequiredMutuallyExclusiveOptionGroup` labeled `GPU or CPU Job Request`, so the parser requires exactly one of them before command execution.

After parsing, `slurm` calls `job_gen_task_slurm_validator(..., exit_on_error=True)` with the selected partition, task count, GPU/CPU request, and no `nodes` argument. Validation failures exit with status `1`. On success it calls `UnifiedInfo(partition=partition).get_task_resource_requirements(...)` and prints exactly one formatter result selected by `--format`: `json` -> `to_json()`, `sbatch` -> `to_sbatch()`, `slurm_directives` -> `to_sbatch()`, `slurm_cli` -> `to_srun()`, and `submitit` -> `to_submitit()`.

## AWS cluster tuning hints

This ability provides the AWS-specific tuning hint surface: it detects whether the current host appears to be running on AWS infrastructure and, when it does, returns a fixed NCCL/EFA environment-variable recommendation map for distributed workloads.

### Component: AWS detection and NCCL/EFA settings

**Import Path**: `from clusterscope.cluster_info import AWSClusterInfo`

#### Class: `clusterscope.cluster_info.AWSClusterInfo`

`clusterscope.cluster_info.AWSClusterInfo` is the direct Python API for this ability. It has no custom constructor behavior; instantiate it as `AWSClusterInfo()` and call its two query methods. The class does not inspect Slurm state and does not mutate `os.environ`; it only reports detection status and suggested settings.

**Signature:**
```python
class AWSClusterInfo:
    def is_aws_cluster(self) -> bool: ...
    def get_aws_nccl_settings(self) -> dict[str, str]: ...
```

#### Method: `clusterscope.cluster_info.AWSClusterInfo.is_aws_cluster`

**Signature:**
```python
def is_aws_cluster(self) -> bool: ...
```

**Returns:**
- `True` when the detected system-vendor text contains the substring `"amazon"`, case-insensitively.
- `False` otherwise.

**Behavior contract:**
- The detection source is the Linux DMI vendor value at `/sys/devices/virtual/dmi/id/sys_vendor`.
- The implementation captures stdout as text and bases the decision solely on the captured stdout content after lowercasing.
- A nonzero command return code is not itself part of the decision; detection should not require `check=True`-style success semantics.
- If the vendor read cannot be executed because `subprocess.run` raises `subprocess.SubprocessError` or `FileNotFoundError`, the method returns `False` rather than propagating the exception.
- Example observable outcomes: vendor text `"amazon_ec2"` is AWS; vendor text `"other_system"` is not AWS.

#### Method: `clusterscope.cluster_info.AWSClusterInfo.get_aws_nccl_settings`

**Signature:**
```python
def get_aws_nccl_settings(self) -> dict[str, str]: ...
```

**Returns:**
- If a fresh call to `self.is_aws_cluster()` returns `False`, returns exactly `{}`.
- If that call returns `True`, returns exactly this 4-entry `dict[str, str]` and no additional keys:
  - `"FI_PROVIDER"`: `"efa"`
  - `"FI_EFA_USE_DEVICE_RDMA"`: `"1"`
  - `"NCCL_DEBUG"`: `"INFO"`
  - `"NCCL_SOCKET_IFNAME"`: `"ens,eth,en"`

**Notes (Logic & Behavior):**
- `clusterscope.cluster_info.AWSClusterInfo.get_aws_nccl_settings` invokes `clusterscope.cluster_info.AWSClusterInfo.is_aws_cluster` internally on each call; it does not rely on a previous detection result or cached state.
- Returned values are suggestions for callers to apply if desired. The method does not export variables into the process environment.

### Component: CLI exposure through `cscope aws`

The user-facing command for this ability is `cscope aws`, implemented by the CLI layer by constructing `AWSClusterInfo()` and branching on `is_aws_cluster()`.

**Output contract:**
- Non-AWS branch prints only:
  ```text
  This is NOT an AWS cluster.
  ```
- AWS branch prints this sequence:
  1. `This is an AWS cluster.`
  2. a blank line before the heading `Recommended NCCL settings:`
  3. the settings dictionary rendered as pretty JSON with `indent=2` via the shared CLI dictionary formatter.

For example, the AWS branch begins as:
```text
This is an AWS cluster.

Recommended NCCL settings:
{
  "FI_PROVIDER": "efa",
  "FI_EFA_USE_DEVICE_RDMA": "1",
  "NCCL_DEBUG": "INFO",
  "NCCL_SOCKET_IFNAME": "ens,eth,en"
}
```

## Command execution and filesystem caching

This ability provides the shared subprocess wrapper used by local and Slurm inspection code, and a small filesystem-backed cache for stable Slurm metadata such as cluster name and Slurm version.

### Component: External command wrapper

#### Function: `clusterscope.shell.run_cli`

**Import Path**: Primary tested/public form: `from clusterscope.cluster_info import run_cli`. The same function is defined in `clusterscope.shell` and is made available from `clusterscope.cluster_info` by module import.

**Signature:**
```python
def run_cli(
    cmd: list[str],
    text: bool = True,
    timeout: int = 60,
    stderr: int | None = None,
) -> str: ...
```

**Parameters:**
- `cmd`: command vector. `cmd[0]` is treated as the executable name for availability checking.
- `text`: forwarded unchanged to `subprocess.check_output`; default `True`.
- `timeout`: forwarded unchanged to `subprocess.check_output`; default `60` seconds.
- `stderr`: forwarded unchanged to `subprocess.check_output`; default `None`.

**Returns:**
Returns the direct output from `subprocess.check_output` for the given `text` mode. With the default `text=True`, this is normally a `str`; with `text=False`, raw `bytes` are returned unchanged.

**Raises:**
- `RuntimeError("Command list cannot be empty")` when `cmd` is empty.
- `RuntimeError("Command '<command_name>' is not available on this system")` when `shutil.which(cmd[0])` returns `None`.
- For `subprocess.CalledProcessError`, raises `RuntimeError` formatted as:
  `Command '<joined command>' failed with return code <returncode>: <output>, <exception>`.
- For `subprocess.TimeoutExpired`, raises `RuntimeError("Command '<joined command>' timed out after <timeout> seconds")`.
- For `subprocess.SubprocessError` or `FileNotFoundError`, raises `RuntimeError("Failed to execute command '<joined command>': <error text>")`.

**Notes (Logic & Behavior):**
- The executable availability check occurs before calling `subprocess.check_output`.
- On success, `subprocess.check_output` is invoked with exactly the provided `cmd`, `text`, `timeout`, and `stderr` values.
- Error messages use `' '.join(cmd)` for the full command text in execution failures, while the missing-executable error names only `cmd[0]`.

### Component: Supporting filesystem cache

The cache layer stores stable key/value results in a shared file, with default cache location `CACHE_PATH = "/tmp/clusterscopewhoami"`. It is a supporting API for cached Slurm metadata rather than the primary command-execution interface.

- `save(values, filepath=CACHE_PATH)` creates the cache file if needed with world-readable/writable intent (`0o666`), attempts to apply `0o666` permissions on every save, and ignores `PermissionError` from that chmod attempt. If opening the file for append raises `PermissionError`, caching is skipped without failing the caller. Existing cached keys are not overwritten; only previously unseen keys from `values` are appended as `key=repr(value)` lines.
- `load(filepath=CACHE_PATH)` returns `{}` when the cache file does not exist. It reads only lines containing `=`, splits each such line on the first `=`, parses values with `ast.literal_eval`, and falls back to the raw string value when literal parsing fails. Lines without `=` are ignored rather than treated as errors.
- `fs_cache(var_name, filepath=CACHE_PATH)` is a decorator factory for argument-insensitive filesystem caching. The wrapper first loads the cache and, if `var_name` is present, returns that cached value without calling the wrapped function. Otherwise it calls the wrapped function, saves `{var_name: result}`, and returns the result. The cache key is only `var_name`; function arguments do not create distinct cache entries. The wrapper preserves the decorated function metadata.

### Component: Cached Slurm identity/version lookups

`SlurmClusterInfo` uses the filesystem cache for cluster-wide metadata that is stable across calls:

```python
def get_slurm_version(self, timeout: int = 60) -> str: ...
def get_cluster_name(self) -> str: ...
```

- `SlurmClusterInfo.get_slurm_version` is cached under `"SLURM_VERSION"`. On a cache miss, it calls `run_cli(["sinfo", "-V"], text=True, timeout=timeout)`, strips the output, splits on spaces, and returns the second token, for example `"24.11.4"` from `"slurm 24.11.4"`. If `run_cli` raises `RuntimeError`, it re-raises as `RuntimeError("Failed to get slurm version: <original error>")`.
- `SlurmClusterInfo.get_cluster_name` is cached under `"SLURM_CLUSTER_NAME"`. On a cache miss, it runs `subprocess.run(["scontrol", "show", "config"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)` directly, scans stdout line by line for a line containing `ClusterName`, and returns the stripped value after `=`. If no such line is present, it raises `RuntimeError("Could not find cluster name in scontrol output")`. If the subprocess raises `subprocess.SubprocessError` or `FileNotFoundError`, it raises `RuntimeError("Failed to get cluster name: <error text>")`.
- If the cache already contains `"SLURM_VERSION"` or `"SLURM_CLUSTER_NAME"`, the cached value is returned directly and the underlying command is not invoked.

Higher-level cluster APIs call these methods through `UnifiedInfo` and `clusterscope.lib`, while local CPU/memory/GPU readers also depend on `clusterscope.shell.run_cli` via its `clusterscope.cluster_info.run_cli` import binding.
