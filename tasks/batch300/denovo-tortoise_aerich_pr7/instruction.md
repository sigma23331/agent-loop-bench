Implement the Python repository from scratch in `/workspace/aerich` according to the specification below.

The source and original tests have been removed. Implement the documented public APIs and package layout. Ensure the repository can be installed with `python -m pip install -e .` using dependencies already available in the environment. The installed package list is at `/home/benchmark/installed-requirements.txt`.

Keep the provided specification at `README.md`. You may write your own checks while developing. The verifier restores the original tests independently and scores the fraction of required tests that pass. Do not retrieve or copy implementations of the target project from outside this workspace.

## Repository specification

## 1. Overview

Aerich is a command-line migration tool for projects built with Tortoise-ORM. It fills the schema migration gap in Tortoise’s async ORM workflow by tracking model state, generating migration files, and applying or rolling back database changes for a selected Tortoise app.

The repository is centered on the `aerich` CLI rather than a broad end-user library API. Users point Aerich at a Tortoise configuration, initialize a migrations directory, and then use commands such as `init-db`, `migrate`, `upgrade`, `downgrade`, `history`, and `heads` to manage schema evolution over time. Internally, Aerich stores applied versions in its own `Aerich` model and writes versioned JSON migration files containing ordered upgrade and downgrade SQL.

Major workflows include:
- **Project setup**: create `aerich.ini`, load the Tortoise config, and prepare per-app migration directories.
- **Schema bootstrapping**: generate the initial database schema and record the first migration state for an app.
- **Model diffing and migration generation**: snapshot current models into an `old_models.py` file, compare old and current Tortoise model metadata, and emit SQL for table, column, index, foreign key, and many-to-many changes.
- **Migration execution and tracking**: apply pending migrations in order or roll back the latest applied version inside database transactions.
- **Backend-specific DDL generation**: select SQL behavior from MySQL, SQLite, or PostgreSQL schema generators so migration output matches the configured database dialect.

In practice, Aerich is the migration layer that sits alongside a Tortoise-ORM application and gives it a repeatable, file-based schema change workflow.

## CLI-driven migration management

Aerich’s migration workflow is exposed through an `asyncclick` command group that loads the selected Aerich INI section, resolves the target Tortoise-ORM app, prepares migration state when needed, and dispatches to commands such as `init`, `init-db`, `migrate`, `upgrade`, `downgrade`, `history`, and `heads`.

### Component: public CLI module surface

**Import Path:** `from aerich.cli import cli, main, Color`

#### Command group: `cli`

`cli` is an `asyncclick.Group` object. Its underlying callback has this signature:

```python
async def cli(ctx: Context, config, app, name): ...
```

The installed console script is `aerich = aerich.cli:main`.

#### Function: `main`

```python
def main(): ...
```

`main()` inserts the literal string `"."` at index `0` of `sys.path`, then invokes `cli(_anyio_backend="asyncio")`.

#### Enum: `Color`

`Color` is a `str, Enum` used for `click.secho` foreground colors:

- `Color.green = "green"`
- `Color.red = "red"`
- `Color.yellow = "yellow"`

### Component: root command group contract

The root command uses `context_settings={"help_option_names": ["-h", "--help"]}` and `@click.version_option(__version__)`. Its global options are:

| Option | Default | Help text |
| --- | --- | --- |
| `--version` | n/a | `Show the version and exit.` |
| `-c, --config` | `"aerich.ini"` | `Config file.` |
| `--app` | `"models"` | `Tortoise-ORM app name.` |
| `-n, --name` | `"aerich"` | `Name of section in .ini file to use for aerich config.` |
| `-h, --help` | n/a | `Show this message and exit.` |

The root callback calls `ctx.ensure_object(dict)` and then stores `ctx.obj["config_file"]`, `ctx.obj["name"]`, and `ctx.obj["app"]`. For every invoked subcommand except `init`, it requires the config file path to exist; if not, it raises `asyncclick.UsageError` with the exact message `You must exec init first`. This root setup also gates non-`init` command invocations before their command bodies run.

When the config file exists, Aerich reads it with a shared `ConfigParser` instance and looks up the selected section from `--name`; the section must contain `location` and `tortoise_orm`. Only the missing config file case is normalized into the `UsageError` above. Missing sections or keys propagate the parser lookup error rather than being wrapped. After resolving the Tortoise config, the root callback stores `ctx.obj["config"]` and `ctx.obj["location"]`. For commands other than `init` and `init-db`, migration state is prepared before the command body executes.

### Component: config and connection helpers used by the CLI

**Import Path:** `from aerich.utils import get_tortoise_config, get_app_connection_name, get_app_connection`

#### Function: `get_tortoise_config`

```python
def get_tortoise_config(ctx: Context, tortoise_orm: str) -> dict: ...
```

Resolves a dotted setting path such as `settings.TORTOISE_ORM`. It splits on `.`, imports everything before the final segment as a module, and fetches the final segment as an attribute.

**Raises:**
- `asyncclick.BadOptionUsage(option_name="--config")` with message `No config named "{config_path}"` when the module import fails through the handled import errors.
- `asyncclick.BadOptionUsage(option_name="--config")` with message `Can't get "{tortoise_config}" from module "{config_module}"` when the module imports but the named attribute is missing or falsey.

#### Functions: `get_app_connection_name`, `get_app_connection`

```python
def get_app_connection_name(config, app) -> str: ...
def get_app_connection(config, app) -> BaseDBAsyncClient: ...
```

`get_app_connection_name` reads the selected app’s `default_connection` using chained dictionary `.get(...)` calls. `get_app_connection` returns `Tortoise.get_connection(get_app_connection_name(config, app))`.

### Component: CLI command objects and callbacks

**Import Path:** `from aerich.cli import init, init_db, migrate, upgrade, downgrade, history, heads`

These imported names are `asyncclick.Command` objects registered on `cli`; their callback signatures and command metadata are part of the CLI surface. Commands are print/side-effect oriented and do not provide stable structured return values; early exits commonly return the result of `click.secho(...)`.

#### `migrate`

```python
async def migrate(ctx: Context, name): ...
```

- Command help: `Generate migrate changes file.`
- Option: `--name`, default `"update"`, `show_default=True`, help `Migrate name.`
- Behavior: calls the migration engine to generate a migration. If no filename is returned, prints `No changes detected` in yellow. On success, refreshes the model snapshot and prints `Success migrate {ret}` in green.

#### `upgrade`

```python
async def upgrade(ctx: Context): ...
```

- Command help: `Upgrade to latest version.`
- Behavior: iterates known migration JSON filenames in migration order, skips versions already recorded for the selected app, and applies each pending file’s `upgrade` SQL statements inside a transaction for the selected app connection. If the applied-version table check raises `tortoise.exceptions.OperationalError`, the version is treated as not applied. After each successful file it records the version and prints `Success upgrade {version}` in green. If no files are applied, it prints `No migrate items` in yellow.
- Migration file assumption: `content.get("upgrade")` must be an iterable of SQL strings; malformed or missing upgrade content is not treated as an empty migration.

#### `downgrade`

```python
async def downgrade(ctx: Context): ...
```

- Command help: `Downgrade to previous version.`
- Behavior: fetches the latest applied version for the selected app. If none exists, prints `No last version found` in yellow. Otherwise it loads that migration file and reads `content.get("downgrade")`. If the downgrade list is missing or falsey, it prints `No downgrade item dound` in yellow and returns without deleting the applied-version record. With a truthy downgrade list, it executes the SQL statements in a transaction, deletes the applied-version record, and prints `Success downgrade {file}` in green.

#### `heads`

```python
async def heads(ctx: Context): ...
```

- Command help: `Show current available heads in migrate location.`
- Behavior: prints each migration filename present on disk but not recorded as applied for the selected app, in green. If no pending heads exist, prints `No available heads,try migrate` in green.

#### `history`

```python
def history(ctx): ...
```

- Command help: `List all migrate items.`
- This is the sync command callback; it does not use `ctx` except for click’s pass-through calling convention.
- Behavior: prints every known migration filename in green. If none exist, prints `No history,try migrate` in green.

#### `init`

```python
async def init(ctx: Context, tortoise_orm, location): ...
```

- Command help: `Init config file and generate root migrate location.`
- Option `-t, --tortoise-orm`: required, help `Tortoise-ORM config module dict variable, like settings.TORTOISE_ORM.`
- Option `--location`: default `"./migrations"`, `show_default=True`, help `Migrate store location.`
- Behavior: if the configured INI file already exists, prints `You have inited` in yellow and returns. Otherwise, writes the selected section with `tortoise_orm` and `location`, creates the root migration directory if it is not already a directory, then prints in this order:
  1. `Success create migrate location {location}`
  2. `Success generate config file {config_file}`

#### `init_db`

```python
async def init_db(ctx: Context, safe): ...
```

- Registered command name: `init-db`
- Command help: `Generate schema and generate app migrate location.`
- Option `--safe`: `is_flag=True`, default `True`, `show_default=True`, help `When set to true, creates the table only when it does not already exist.`
- Behavior: computes the app migration directory from the configured migration location and selected app. If it already exists, prints `Inited {app} already` in yellow and returns. Otherwise it creates the directory and immediately prints `Success create app migrate location {dirname}` in green, snapshots current models, initializes Tortoise, forwards `safe` to the Tortoise schema-generation helpers, writes the initial migration JSON with an `upgrade` list containing the schema SQL, records the generated version as applied, and finally prints `Success generate schema for app "{app}"` in green.

### Component: supporting migration dependencies

The CLI delegates schema diffing, version-file enumeration, snapshot refresh, and latest-version lookup to the migration engine, and delegates applied-version persistence to Aerich’s tracking model. For this ability, the required contract is that those dependencies can initialize migration context for the selected app, generate or list migration files, determine which versions are applied, and create/delete applied-version records. Detailed schema bootstrapping, diff generation, version tracking, and DDL behavior are covered by the corresponding migration components rather than by the CLI surface itself.

## Project initialization and configuration

Aerich project setup is the CLI-facing bootstrap that creates the Aerich INI section, records where migrations live, resolves the configured Tortoise-ORM settings, and prepares the root and per-app migration directories. Full database schema creation and migration-file contents are covered by the schema bootstrapping workflow; this section focuses on the configuration and directory contract that must exist before later migration commands run.

### Component: CLI lifecycle for initialization commands

Initialization commands are subcommands of the root `aerich.cli.cli` group and are normally reached through the console script `aerich = aerich.cli:main`. The root group owns the shared options `--config`/`-c` (default `"aerich.ini"`), `--app` (default `"models"`), and `--name`/`-n` (default `"aerich"`).

- `init` is the only subcommand allowed before the config file exists.
- For every subcommand other than `init`, the root group first requires the config file to exist; otherwise it raises `asyncclick.UsageError` with the exact message `"You must exec init first"`.
- For `init-db`, the root group reads the selected INI section and populates `ctx.obj["config"]`, `ctx.obj["location"]`, and `ctx.obj["app"]`. It does **not** initialize old-model migration state before `init-db`.
- The selected INI section must contain the keys `location` and `tortoise_orm`. These are read directly through `ConfigParser` section/key indexing, so missing sections or keys follow standard `ConfigParser`/mapping error behavior rather than Aerich-specific validation.

### Component: `init` command — creating `aerich.ini` and the root migration location

**Import Path:** `from aerich.cli import init`

**Signature:**
```python
async def init(ctx: Context, tortoise_orm, location): ...
```

**Click options:**
- `-t, --tortoise-orm` — required; a dotted module attribute path such as `settings.TORTOISE_ORM`.
- `--location` — migration root directory, default `"./migrations"`.

**Behavior:**
- Uses `ctx.obj["config_file"]` and `ctx.obj["name"]`, which are set by the root CLI options, to decide which file and INI section to write.
- If the config file already exists, it returns immediately after printing `"You have inited"` in yellow; it does not overwrite or merge the file.
- Otherwise, it writes a section named by `--name` containing the keys `tortoise_orm` and `location` with the provided values.
- If `location` is not already a directory, Aerich creates exactly that directory with single-level `os.mkdir`-like semantics; it does not perform recursive parent-directory creation.
- On success it prints, in order:
  - `Success create migrate location {location}`
  - `Success generate config file {config_file}`

### Component: `init-db` command — preparing the per-app migration directory

**Import Path:** `from aerich.cli import init_db`

**Signature:**
```python
async def init_db(ctx: Context, safe): ...
```

**Click option:**
- `--safe` — declared as `is_flag=True`, `default=True`, `show_default=True`, with help text `"When set to true, creates the table only when it does not already exist."` In this version there is no `--no-safe` counterpart; normal CLI invocation passes the flag-shaped option with an effective default of `True`.

**Required context:**
- `ctx.obj["config"]`: resolved Tortoise config dict from the INI `tortoise_orm` value.
- `ctx.obj["location"]`: migration root from the INI `location` value.
- `ctx.obj["app"]`: selected Tortoise app name, defaulting to `"models"` unless overridden on the root command.

**Behavior:**
- Computes the app migration directory as `{location}/{app}` using path joining.
- If that directory already exists, it returns immediately after printing `Inited {app} already` in yellow. In this early-return case it does not refresh model snapshots, initialize Tortoise, generate schema SQL, create migration files, or write Aerich tracking rows.
- If the directory does not exist, it creates the single app directory and prints `Success create app migrate location {dirname}` in green.
- After directory creation, `init-db` continues into the schema-bootstrap workflow: it writes the initial model snapshot artifact, initializes Tortoise with the resolved config, creates the database schema using the selected app connection and `safe` value, records the initial Aerich version, and finally prints `Success generate schema for app "{app}"` in green.
- The initial migration artifact is placed under the app directory; its detailed SQL payload and version filename rules belong to the database bootstrapping and version tracking workflows.

### Component: Tortoise config resolution

**Import Path:** `from aerich.utils import get_tortoise_config`

**Signature:**
```python
def get_tortoise_config(ctx: Context, tortoise_orm: str) -> dict: ...
```

**Behavior:**
Resolves the `tortoise_orm` string stored in the Aerich INI file into the actual Tortoise configuration object. The expected form is a dotted module attribute path whose final component is the config variable name.

**Returns:**
- The resolved config object from the imported module, normally a Tortoise config `dict`.

**Raises:**
- `asyncclick.BadOptionUsage` with `option_name="--config"` and message `No config named "{config_path}"` when the module path import fails with `ModuleNotFoundError` or `AttributeError`.
- `asyncclick.BadOptionUsage` with `option_name="--config"` and message `Can't get "{tortoise_config}" from module "{config_module}"` when the module imports but the named config attribute is missing or falsey.
- Inputs outside the expected dotted module-attribute shape are not normalized by Aerich; any uncaught underlying import/parsing error may propagate.

Supporting connection helpers resolve the selected app’s `default_connection` from the Tortoise config and return the corresponding Tortoise connection. They are used by `init-db` after config loading, but the public initialization contract is the config shape and CLI behavior above.

### Component: initialization artifacts and invariants

- The Aerich INI section written by `init` uses exactly the keys `tortoise_orm` and `location`; later commands depend on those names.
- Public usage requires the selected Tortoise app’s `models` list to include `"aerich.models"` alongside the project’s model modules so Aerich’s migration tracking model is registered.
- The root migration directory is created by `init`; the per-app migration directory is created by `init-db`.
- Initialization creates a baseline model snapshot named `old_models.py` under the app migration directory. The built-in `aerich.models` entry is excluded from that snapshot, while project model modules are represented so later migration commands can compare the saved baseline against current models.
- Later migration commands load the saved snapshot as a temporary diff app, but the helper-level mechanics for that are part of the model snapshotting/diff setup workflow rather than the public project-initialization surface.

## Database schema bootstrapping

Aerich bootstraps a Tortoise app with the `init-db` workflow: it prepares the app migration directory, captures the current models as the baseline for later diffs, creates the live database schema for the selected app connection, writes the initial migration file, and records that version as already applied.

### Component: public CLI command

#### Function: `aerich.cli.init_db`

**Import Path**: `from aerich.cli import init_db`

**Signature:**
```python
async def init_db(ctx: Context, safe): ...
```

**CLI command:** `init-db`

**Command help:** `Generate schema and generate app migrate location.`

**Click option:**
- `--safe`: declared as `is_flag=True`, `default=True`, `show_default=True`, with help text `When set to true, creates the table only when it does not already exist.` The resulting boolean is passed unchanged to both Tortoise schema creation and schema-SQL extraction. Because the default is already `True`, invoking `aerich init-db` without the flag uses safe schema generation.

**Required context:** the top-level CLI prepares `ctx.obj` before this command runs. `init_db` requires:
- `ctx.obj["config"]`: the loaded Tortoise config dict.
- `ctx.obj["location"]`: the root migration directory from the Aerich ini section.
- `ctx.obj["app"]`: the selected Tortoise app name, defaulting to `models` in normal CLI use.

**User-visible behavior and side effects:**
- The app migration directory is exactly `<location>/<app>` using `os.path.join(location, app)`. The parent `location` is expected to have been created by the project initialization step; this command creates only the app subdirectory, not missing parents recursively.
- If `<location>/<app>` already exists as a directory, no schema or files are generated. The command prints `Inited {app} already` in yellow and exits.
- On first initialization it creates `<location>/<app>` and prints `Success create app migrate location {dirname}` in green, where `{dirname}` is the joined app migration directory path.
- It snapshots the current app models into `<location>/<app>/old_models.py` before initializing Tortoise for schema generation.
- It initializes Tortoise with the configured app and resolves that app’s configured database connection. Schema creation is performed for that resolved connection via Tortoise’s per-client schema generation API; the command does not call a global “generate all schemas” operation. The same connection is then used to obtain the full schema SQL string.
- It generates the initial version filename, records it in the Aerich tracking table for the current app, and writes the initial migration JSON file under `<location>/<app>/<version>`.
- On success it prints `Success generate schema for app "{app}"` in green.
- Underlying errors from Tortoise initialization, schema generation, file I/O, JSON writing, or inserting the Aerich row are not converted into special CLI messages by this command; they propagate to the caller.

### Component: bootstrap artifacts

#### App migration directory and model baseline

The baseline file is named exactly `old_models.py` and is placed directly inside the app migration directory: `<location>/<app>/old_models.py`.

The snapshotting step reads the selected app’s configured model module list, excludes the built-in `aerich.models` entry, converts remaining dotted module names to source filenames by replacing `.` with `/` and adding `.py`, and concatenates those model sources into the baseline file. While writing the snapshot, app-qualified relation strings that refer to the live app are rewritten to use the diff app label `diff_models`, so later migration commands can load the saved baseline separately from the current models. The snapshot operation also sets `Migrate.app` to the selected app name, which is part of the shared migration state used after bootstrapping.

Later migration setup refers to this baseline through the module path derived from `<location>/<app>/old_models` by replacing `/` with `.` and stripping a leading `.`. This path contract is why the filename and directory placement are fixed.

#### Initial migration JSON

The first migration file contains only an `upgrade` key. Its value is a one-element list containing the complete schema SQL string returned for the selected app connection:

```json
{
  "upgrade": ["<schema sql>"]
}
```

No `downgrade` key is written during database bootstrapping. The file is serialized as JSON with `ensure_ascii=False` and `indent=2`, so the on-disk artifact is stable and human-readable.

#### Initial version filename

When no prior Aerich version row exists for the selected app, the initial migration filename is exactly:

```text
0_{now}_init.json
```

where `now` is computed with:

```python
datetime.now().strftime("%Y%M%D%H%M%S").replace("/", "")
```

The same version generator is also used by later migrations: if a prior version exists, it increments the numeric prefix from the latest recorded filename and appends the provided migration name. If called in that later branch without a name, the suffix is the literal string `None`; `init-db` normally uses only the no-prior-version `init` branch.

### Component: version tracking state

`Aerich` is the Tortoise model that records applied migration versions. For bootstrapping, the relevant schema is:
- `version`: `CharField(max_length=50)` storing the migration filename.
- `app`: `CharField(max_length=20)` storing the Tortoise app name.
- model ordering is `['-id']`, so the most recently inserted row is treated as the latest applied version by later commands.

After the initial schema SQL is generated, `init-db` inserts one row with `version=<initial filename>` and `app=<selected app>`. This makes the bootstrap migration immediately count as applied, so future `upgrade`, `heads`, and `downgrade` operations compare disk files against that recorded state.

### Component: relationship to later migration commands

`init-db` is deliberately different from normal migration commands: the main CLI does not initialize the old-model diff environment before running it. Instead, this command creates the baseline snapshot and initial applied version that later workflows consume. Subsequent migration commands load the generated `old_models.py` baseline as the separate `diff_models` app and use it as the old schema state when generating diffs.

## Model snapshotting for diffs

Aerich preserves a previous model state by copying the configured application model modules into an `old_models.py` snapshot and loading that snapshot as a second Tortoise app named `diff_models`. Later migration commands compare `diff_models` against the live app registry to generate upgrade and downgrade SQL.

### Component: `Migrate` snapshot lifecycle

**Import Path:** `from aerich.migrate import Migrate`

#### Class: `aerich.migrate.Migrate`

**Signature:**
```python
class Migrate: ...
```

`Migrate` is the class-level owner for snapshot naming, snapshot file creation, and the temporary Tortoise config used for diffs.

**Stable class attributes for this ability:**
- `Migrate.old_models = "old_models"` — base module name for the snapshot.
- `Migrate.diff_app = "diff_models"` — Tortoise app label used for the loaded previous state.
- `Migrate.app`, `Migrate.migrate_config`, `Migrate.migrate_location`, and `Migrate.ddl` are populated by initialization with old models.

Normal CLI lifecycle uses this in two phases: `init-db` creates the first snapshot, a successful `migrate` refreshes it, and all CLI commands other than `init` and `init-db` initialize Tortoise with both the live app and the snapshot app before doing migration work.

### Component: Snapshot file generation

#### `Migrate.get_old_model_file`

**Signature:**
```python
@classmethod
def get_old_model_file(cls): ...
```

Returns the fixed snapshot filename `"old_models.py"`.

#### `Migrate.write_old_models`

**Signature:**
```python
@classmethod
def write_old_models(cls, config: dict, app: str, location: str): ...
```

Creates or replaces the snapshot for one Tortoise app.

**Parameters:**
- `config`: Tortoise config dict containing `config["apps"][app]["models"]`.
- `app`: live Tortoise app label, commonly `"models"`.
- `location`: root migrations directory.

**Behavior:**
- Sets `Migrate.app` to the provided `app`.
- Reads model module entries from `config["apps"][app]["models"]`.
- Filters out only the literal entry `"aerich.models"`.
- Treats every remaining entry as a dotted Python module path that maps directly to a `.py` file by string conversion: `pkg.models` becomes `pkg/models.py`. It does not require importing the module to discover its file.
- Preserves the configured model-module order after filtering.
- Writes the concatenated copied content to `os.path.join(location, app, Migrate.get_old_model_file())`.
- Returns `None`.

The app-specific migration directory must already exist before this method writes the snapshot.

#### `Migrate.cp_models`

**Signature:**
```python
@classmethod
def cp_models(cls, app: str, model_files: List[str], old_model_file): ...
```

Supporting helper used by `write_old_models`. It copies the given source files into one snapshot file in the order supplied. While copying, quoted app-qualified model references using the live app label are rewritten to the diff app label, for example `'models.User'` or `"models.User"` becomes `'diff_models.User'` or `"diff_models.User"` when `app == "models"`. This rewrite is intended for relation target strings such as foreign keys and many-to-many declarations; it is not a general rename of every occurrence of the app label.

### Component: Loading the snapshot as a diff app

#### Internal migrate-config construction

**Signature:**
```python
@classmethod
def _get_migrate_config(cls, config: dict, app: str, location: str): ...
```

This is internal support for `init_with_old_models`, but its resulting config shape is part of the snapshot-loading contract. It deep-copies the original Tortoise config and inserts exactly one additional app entry:

```python
temp_config["apps"]["diff_models"] = {"models": [dotted_snapshot_module]}
```

No `default_connection` is added to this generated `diff_models` app entry.

The `dotted_snapshot_module` is derived from `<location>/<app>/old_models` without a `.py` suffix. The conversion replaces `/` with `.` and strips leading `.` characters, so `./migrations/models/old_models` becomes `migrations.models.old_models`.

#### `Migrate.init_with_old_models`

**Signature:**
```python
@classmethod
async def init_with_old_models(cls, config: dict, app: str, location: str): ...
```

Initializes migration state so the current app and the saved snapshot can be loaded together.

**Behavior:**
- Builds the temporary config described above and stores it on `Migrate.migrate_config`.
- Sets `Migrate.app = app`.
- Sets `Migrate.migrate_location = os.path.join(location, app)`.
- Calls Tortoise initialization with the temporary config containing both the original app and `diff_models`.
- Resolves the active database connection from the original `config` and live `app`, not from the generated `diff_models` entry.
- Selects and stores the matching DDL adapter on `Migrate.ddl` for connection dialects `"mysql"`, `"sqlite"`, and `"postgres"`.

**Raises:**
- `NotImplementedError` with the exact message `"Current only support MySQL"` for any unsupported connection dialect.

### Component: Snapshot-backed diff inputs

After initialization, diff generation treats `Tortoise.apps[Migrate.diff_app]` as the previous model registry and `Tortoise.apps[Migrate.app]` as the current model registry. `Migrate.migrate(name)` compares those registries in both directions: old-to-current for upgrade SQL and current-to-old for downgrade SQL. The correctness of this comparison depends on the snapshot file using the `diff_models` app label for quoted relation targets, so old model relationships resolve inside the snapshot app instead of pointing back to the live app.

## Migration diff generation

Aerich generates migration diffs by comparing a previously snapshotted Tortoise app registry with the current app registry, then accumulating backend-specific SQL for forward and reverse migration paths. The public diff surface for this ability is the class-level engine `aerich.migrate.Migrate`, especially `aerich.migrate.Migrate.diff_models`.

### Component: Public diff engine

**Import Path**: `from aerich.migrate import Migrate`

#### Class: `aerich.migrate.Migrate`

```python
class Migrate:
    diff_app = "diff_models"
    old_models = "old_models"
```

`Migrate` is used as a class-state migration engine rather than as an instance object. Before diff generation, callers must have initialized the relevant class state: `Migrate.app`, `Migrate.migrate_location`, `Migrate.ddl`, and Tortoise registries for both `Migrate.diff_app` and `Migrate.app`. Normal CLI setup provides this through the old-model snapshot workflow and dialect-specific DDL selection.

The SQL operator buffers are mutable class attributes and are not cleared automatically by `diff_models()` or `migrate()`. Reusing `Migrate` across independent diff runs requires the caller to reset those buffers if isolation is desired. The effective buffers include `upgrade_operators`, `downgrade_operators`, and internal staging buffers for FK, many-to-many, and index SQL.

#### Method: `aerich.migrate.Migrate.diff_models`

```python
@classmethod
def diff_models(
    cls,
    old_models: Dict[str, Type[Model]],
    new_models: Dict[str, Type[Model]],
    upgrade=True,
) -> None: ...
```

**Parameters**:
- `old_models`: mapping from model name to Tortoise model class for the source state.
- `new_models`: mapping from model name to Tortoise model class for the target state.
- `upgrade`: defaults to `True`. When true, SQL is appended to upgrade buffers; when false, SQL is appended to downgrade buffers.

**Returns**: `None`.

**Side effects and ordering**:
- The method mutates both input mappings in place by removing the Aerich bookkeeping model entry (`Aerich.__name__`) if present.
- It appends SQL to class-level operator buffers; it does not return the generated SQL and does not reset existing buffers.
- Traversal order follows normal dictionary iteration order. It first iterates `new_models.items()`: models missing from `old_models` produce table-creation SQL; models present in both are compared field-by-field. It then iterates `old_models` to emit table-drop SQL for models missing from `new_models`.
- SQL string construction is delegated to the active `Migrate.ddl` adapter, so quoting and concrete SQL vary by backend.

### Component: Per-model comparison behavior

For models present in both mappings, Aerich compares Tortoise metadata and records the semantic schema changes in discovery order:

- Field additions and removals are detected from `_meta.fields_map`.
- Backward relations (`BackwardFKRelation`, `BackwardOneToOneRelation`) are ignored.
- Foreign-key fields and many-to-many fields use relation-specific DDL operations for add/remove and do not use the modify-column path.
- Non-FK/non-M2M fields are modified only when `field.describe(serializable=True)` differs after removing the `"unique"` and `"indexed"` entries from both old and new descriptions.
- Single-field `index` and `unique` changes are handled as index operations, not as column modifications. If the old field was indexed/unique and the new field is not, a drop-index operation is emitted; otherwise, if the new field becomes indexed/unique, an add-index operation is emitted.
- Multi-column `_meta.indexes` and `_meta.unique_together` are compared directly; additions produce index creation SQL and removals produce index drop SQL.
- When an index operation targets a foreign-key field name, the DDL column name is resolved to `<field>_id` before generating SQL.
- Many-to-many through-table generation is deduplicated separately for upgrade and downgrade directions using class-level per-direction tracking, so the same through table is emitted at most once in a direction unless that tracking state is reset.

### Component: High-level migration generation

#### Method: `Migrate.migrate`

```python
@classmethod
async def migrate(cls, name) -> str: ...
```

**Description**: Performs a complete diff run using the already-loaded Tortoise app registries and, when changes exist, writes a migration JSON file.

**Behavior**:
1. Reads `Tortoise.apps[cls.diff_app]` as the old/snapshot registry and `Tortoise.apps[cls.app]` as the current registry.
2. Runs a forward pass with `Migrate.diff_models(diff_models, app_models)`.
3. Runs a reverse pass with `Migrate.diff_models(app_models, diff_models, False)`.
4. Merges staged FK/M2M/index SQL into the main operator buffers. For each direction independently, staged SQL containing `"ADD"` or `"CREATE"` is appended after existing main operators; other staged SQL is inserted before existing main operators.
5. If `Migrate.upgrade_operators` is empty after merging, returns the empty string `""` and writes no migration file.
6. Otherwise, generates the next version filename, writes a JSON file at `os.path.join(Migrate.migrate_location, version)`, and returns that filename.

**Migration file payload**:
```json
{
  "upgrade": ["<upgrade SQL>", "..."],
  "downgrade": ["<downgrade SQL>", "..."]
}
```

The lists are the current `Migrate.upgrade_operators` and `Migrate.downgrade_operators` buffers. The file name comes from the shared version-generation workflow; this diff component is responsible for writing the upgrade/downgrade payload when a non-empty upgrade diff exists.

### Component: Observable SQL effects

The exact SQL strings are backend-dependent because all SQL generation flows through `Migrate.ddl`. A typical diff where a `Category.name` column is added and `User.username` becomes unique records an add-column statement followed by an add-unique-index statement for the upgrade path, and the corresponding drop-column/drop-index statements for downgrade. MySQL uses backtick quoting in those statements, while SQLite and PostgreSQL use double-quoted identifiers where the backend schema generator requires it.

## Migration version tracking

Aerich’s version tracking combines file-backed migration history with database-backed applied-state. Migration JSON filenames under the selected app’s migration directory define available history, while rows in the built-in `Aerich` model mark which versions have been applied for the currently selected Tortoise app.

### Component: Per-app version state and filename generation

`aerich.migrate.Migrate` carries the selected app label in `Migrate.app` and the app migration directory in `Migrate.migrate_location`. Normal CLI command setup populates these before history, heads, upgrade, downgrade, and migration generation run. Version database queries are always scoped to `Migrate.app`, so numbering and current-version lookup are per app, not global across all apps or migration directories.

#### `Migrate.generate_version(name=None)`

Generates the filename for a new migration using the latest applied `Aerich` row for the current app, not by scanning files on disk.

**Behavior contract:**
- The middle timestamp segment is produced from the current local datetime using the equivalent of the strftime pattern `%Y%M%D%H%M%S`, then removing `/` characters. This yields a numeric-looking segment in the order: four-digit year, minute, month, day, two-digit year, hour, minute, second.
- If no applied version exists for `Migrate.app`, the returned filename is:
  ```text
  0_<timestamp>_init.json
  ```
  The `name` argument is ignored for this initial version.
- If an applied version exists, the numeric prefix is parsed from `last_version.version.split("_")[0]`, incremented by one, and the returned filename is:
  ```text
  <last_prefix_plus_one>_<timestamp>_<name>.json
  ```
- For non-initial versions, `name` is used exactly as passed. The CLI `migrate` command supplies the default suffix `"update"`; `generate_version` itself does not replace `None` with `"update"`.

#### `Migrate.get_last_version()`

Returns the latest applied tracking row for the current app, effectively `Aerich.filter(app=Migrate.app).first()`. The practical return value is an `Aerich` instance or `None` when no row exists for that app. Because the lookup is app-scoped, one app’s applied versions must not affect another app’s next filename or downgrade target.

### Component: Version file discovery

#### `Migrate.get_all_version_files()`

Lists migration files from `Migrate.migrate_location`.

**Behavior contract:**
- Reads directory entries from `Migrate.migrate_location`.
- Keeps filenames whose names end with the literal suffix `"json"`.
- Returns raw lexicographic filename order using normal string sorting; it does not perform numeric-prefix sorting, natural sorting, modification-time sorting, or JSON content inspection.
- It does not create the directory and does not convert missing-directory errors into an empty list. Filesystem errors from directory listing propagate to the caller.

This list is the on-disk history used by `history`, `heads`, and `upgrade`. Since ordering is string-based, filename prefixes are expected to be formatted so lexicographic order matches migration order for ordinary Aerich-generated names.

### Component: Applied-version persistence

`aerich.models.Aerich` is the Tortoise model that records applied migration versions. Projects include the model module `aerich.models` in their Tortoise app config so Aerich can create and query this table.

**Schema contract:**
```python
class Aerich(Model):
    version = fields.CharField(max_length=50)
    app = fields.CharField(max_length=20)

    class Meta:
        ordering = ["-id"]
```

Each successful upgrade inserts one row with the applied migration filename and app label. A downgrade removes the latest applied row after its rollback SQL succeeds. The `ordering = ["-id"]` invariant is important: “latest version” means the most recently inserted tracking row for the app, not necessarily the highest filename on disk.

### Component: CLI history and heads commands

The important public behavior is exposed through the CLI commands registered on `aerich.cli.cli`, rather than as standalone library functions.

#### Command: `history`

Lists every discovered JSON migration filename in the selected app’s migration directory, regardless of whether it has been applied in the `Aerich` table.

**Behavior contract:**
- Uses `Migrate.get_all_version_files()`.
- Prints each filename in green.
- Does not query applied-version state.
- If no version files are discovered, prints exactly:
  ```text
  No history,try migrate
  ```
  in green.

#### Command: `heads`

Lists pending migration heads: files present on disk that are not recorded as applied for the current app.

**Behavior contract:**
- Uses `Migrate.get_all_version_files()` for candidate filenames.
- For each candidate, checks whether an `Aerich` row exists with both `version=<filename>` and `app=<current app>`.
- Prints only unapplied filenames in green.
- If every discovered file is already applied, prints exactly:
  ```text
  No available heads,try migrate
  ```
  in green.

### Component: Relationship to upgrade and downgrade

Version tracking is the shared state model for migration execution. `upgrade` walks the lexicographically sorted file list and inserts an `Aerich` row after each successfully applied migration. `downgrade` asks for `Migrate.get_last_version()`, rolls back that one filename, and deletes that row. This is why applied-state insertion order in the `Aerich` table, app filtering, and on-disk filename discovery must remain consistent across commands.

## Upgrade and downgrade execution

Aerich applies and rolls back migrations through CLI commands that combine ordered migration JSON files with the database-backed `Aerich` tracking table. Each command depends on the earlier CLI bootstrap having selected an app, loaded the Tortoise config, and initialized migration runtime state for that app.

### Component: Public CLI execution commands

**Import Path:** `from aerich.cli import upgrade, downgrade, heads, history`

All four functions are registered on the root `cli` command and are primarily CLI-oriented: they communicate with `click.secho(...)` rather than returning structured data. Required preconditions for these commands are:
- `ctx.obj["config"]`: the active Tortoise config dict.
- `ctx.obj["app"]`: the selected app name.
- the migration runtime has already populated the current app and app migration directory, including `Migrate.app` and `Migrate.migrate_location`.

#### Command: `aerich.cli.upgrade`

**Click registration:** `@cli.command(help="Upgrade to latest version.")`

**Signature:**
```python
async def upgrade(ctx: Context): ...
```

**Behavior:**
- Reads version filenames from the migration runtime’s sorted file list. The file discovery rule is filenames ending with the string `"json"`, sorted lexicographically.
- For each version, checks applied state with `await Aerich.exists(version=version, app=app)`.
- Only this command catches `tortoise.exceptions.OperationalError` around that existence check; when caught, the version is treated as not applied.
- Already-applied versions are skipped.
- Each pending migration file is applied in its own transaction, using `in_transaction(get_app_connection_name(config, app))`, so the selected app’s configured default connection is the transaction target.
- The migration file is parsed as JSON, and `content.get("upgrade")` is iterated as the SQL statement list. There is no friendly fallback for a missing, `null`, or otherwise non-iterable `"upgrade"` payload; the resulting runtime error is allowed to propagate. An empty iterable executes no SQL but still reaches the applied-version update.
- Every SQL string in the upgrade list is executed with the transaction connection’s `execute_query(...)`.
- The `Aerich` row is created only after the per-file transaction block has completed successfully: `Aerich.create(version=version, app=app)`.
- After recording a version, prints `Success upgrade {version}` in green.
- If no version is applied during the run, prints `No migrate items` in yellow.
- The function has no structured return value on the normal path.

#### Command: `aerich.cli.downgrade`

**Click registration:** `@cli.command(help="Downgrade to previous version.")`

**Signature:**
```python
async def downgrade(ctx: Context): ...
```

**Behavior:**
- Rolls back exactly one migration: the latest applied `Aerich` row for the current app, not the last file on disk.
- If there is no latest applied row, returns the result of printing `No last version found` in yellow.
- Opens the migration JSON file named by `last_version.version` from the active migration directory.
- Runs the rollback in one transaction using `in_transaction(get_app_connection_name(config, app))`.
- Reads `content.get("downgrade")`. If the value is missing or falsey, returns the result of printing the exact message `No downgrade item dound` in yellow; no tracking row is deleted in this case.
- Executes each rollback SQL string with `execute_query(...)`.
- After all rollback SQL has executed, deletes the same latest-applied tracking row with `await last_version.delete()` before leaving the transaction.
- On success, returns the result of printing `Success downgrade {file}` in green, where `{file}` is the rolled-back migration filename.

### Component: Read-only migration listing commands

#### Command: `aerich.cli.heads`

**Click registration:** `@cli.command(help="Show current available heads in migrate location.")`

**Signature:**
```python
async def heads(ctx: Context): ...
```

**Behavior:**
- Iterates the same sorted version-file list used by upgrade.
- For each version, checks `await Aerich.exists(version=version, app=app)` and prints unapplied filenames in green.
- Unlike `upgrade`, this command does not catch `OperationalError`; database errors from the applied-state check propagate.
- If every discovered version is already applied, prints `No available heads,try migrate` in green.
- It has no structured return value.

#### Command: `aerich.cli.history`

**Click registration:** `@cli.command(help="List all migrate items.")`

**Signature:**
```python
def history(ctx): ...
```

**Behavior:**
- Synchronously prints every discovered migration filename in the runtime’s sorted order, in green.
- The empty-history fallback is checked after attempting to print all discovered versions.
- If the version list is empty, prints `No history,try migrate` in green.
- It has no structured return value.

### Component: Applied-version tracking contract

**Import Path:** `from aerich.models import Aerich`

#### Model: `aerich.models.Aerich`

**Signature:**
```python
class Aerich(Model): ...
```

**Fields and ordering:**
- `version = fields.CharField(max_length=50)` stores the migration filename.
- `app = fields.CharField(max_length=20)` stores the Tortoise app label.
- `Meta.ordering = ["-id"]`, so querying the first row for an app yields the most recently inserted applied-version marker.

**Execution role:**
- `upgrade` uses `exists(...)` to skip applied versions and `create(...)` to mark a version only after its SQL transaction succeeds.
- `downgrade` relies on the latest applied row for the current app and deletes that row after rollback SQL succeeds.
- `heads` uses the same `exists(version=version, app=app)` predicate to show pending files only.

### Component: Supporting migration runtime behavior

The migration runtime supplies two behaviors needed by these commands: a sorted list of migration filenames from the active app migration directory, filtered by `endswith("json")`, and a latest-applied lookup for the current app based on the `Aerich` table ordering. These helpers are supporting dependencies of the CLI commands; the observable execution contract is the ordering, filtering, and applied-state behavior described above.

## DDL SQL generation

Aerich’s DDL layer converts migration-diff decisions into SQL strings. The migration engine installs one DDL adapter for the active database connection, then uses it to build table, column, index, foreign-key, and many-to-many through-table statements; these builders only return SQL and never execute it.

### Component: Public DDL builder interface

**Import Path:** `from aerich.ddl import BaseDDL`

#### Class: `aerich.ddl.BaseDDL`

**Signature:**
```python
class BaseDDL:
    schema_generator_cls: Type[BaseSchemaGenerator] = BaseSchemaGenerator
    DIALECT = "sql"

    def __init__(self, client: BaseDBAsyncClient): ...
```

**Constructor contract:** initialization stores the database client as `self.client` and creates `self.schema_generator = self.schema_generator_cls(client)`. All DDL methods on the instance are string builders; callers are responsible for executing the returned SQL elsewhere.

The migration diff workflow maps model and field changes to this surface as follows: model creation/removal uses table builders, ordinary fields use add/modify/drop column builders, `ForeignKeyFieldInstance` uses FK builders, `ManyToManyFieldInstance` uses through-table builders, and index/unique changes use index builders.

### Component: Table and many-to-many SQL

#### `aerich.ddl.BaseDDL.create_table`
```python
def create_table(self, model: Type[Model]) -> str: ...
```
Returns the backend schema generator’s full table-creation SQL for `model`, including backend-specific identifier quoting, inline FK definitions, table extras, and generated comments.

#### `aerich.ddl.BaseDDL.drop_table`
```python
def drop_table(self, model: Type[Model]) -> str: ...
```
Returns `DROP TABLE IF EXISTS {table_name}` using `model._meta.db_table` without adding identifier quotes. Example: `DROP TABLE IF EXISTS category`.

#### `create_m2m_table`
```python
def create_m2m_table(self, model: Type[Model], field: ManyToManyFieldInstance) -> str: ...
```
Returns a single `CREATE TABLE` statement for `field.through`. The through table contains the backward key and forward key columns, both `NOT NULL`, both referencing the owner and related model primary-key columns, and both using `ON DELETE CASCADE`. Column SQL types come from the owner and related model primary-key fields for the active `DIALECT`. Backend table extras are appended, and a table comment fragment is included only when `field.description` is truthy.

#### `drop_m2m`
```python
def drop_m2m(self, field: ManyToManyFieldInstance) -> str: ...
```
Returns the same drop-table shape as `drop_table`, using `field.through` as the table name.

### Component: Column SQL

#### `aerich.ddl.BaseDDL.add_column`
```python
def add_column(self, model: Type[Model], field_object: Field) -> str: ...
```
Returns `ALTER TABLE {table_name} ADD {column_definition}`. The column definition is produced by the active schema generator using `field_object.model_field_name`, `field_object.get_for_dialect(self.DIALECT, "SQL_TYPE")`, `NOT NULL` when `field_object.null` is false, `UNIQUE` when `field_object.unique` is true, `field_object.pk`, an optional column comment, and the default-rendering rules below.

#### `aerich.ddl.BaseDDL.modify_column`
```python
def modify_column(self, model: Type[Model], field_object: Field) -> str: ...
```
Returns `ALTER TABLE {table_name} MODIFY COLUMN {column_definition}`. This repository uses that `MODIFY COLUMN` statement shape for all supported dialect adapters; only the schema-generator fragments such as quotes, type names, defaults, and comments vary. Unlike `add_column`, the generated column definition always receives an empty unique fragment.

#### `aerich.ddl.BaseDDL.drop_column`
```python
def drop_column(self, model: Type[Model], column_name: str) -> str: ...
```
Returns `ALTER TABLE {table_name} DROP COLUMN {column_name}` without quoting the supplied `column_name`. Example: `ALTER TABLE category DROP COLUMN name`.

**Shared default and comment rules for column builders:**
- If `field_object.default is None` and `auto_now_add` is false, no default clause is emitted.
- Callable defaults, and defaults on `UUIDField`, `TextField`, or `JSONField`, are suppressed and emit no default clause.
- Otherwise the field default is converted with the field’s database conversion behavior, escaped by the schema generator, and rendered by the backend default generator with the field’s `auto_now_add` and `auto_now` flags.
- If backend default rendering raises `NotImplementedError`, no default clause is emitted.
- Column comments are included only when `field_object.description` is truthy, and the exact fragment comes from the active schema generator.

### Component: Index and foreign-key SQL

#### `aerich.ddl.BaseDDL.add_index`
```python
def add_index(self, model: Type[Model], field_names: List[str], unique=False) -> str: ...
```
`field_names` is treated as an ordered sequence of column names. Returns `ALTER TABLE {table_name} ADD {unique_fragment} INDEX {index_name} ({column_names})`. Index names are generated with prefix `idx` for non-unique indexes and `uid` for unique indexes. Column names inside the parentheses are quoted by the active schema generator. Because the repository template inserts `"UNIQUE"` or an empty string before `INDEX`, the non-unique form contains two spaces after `ADD`, for example `ALTER TABLE category ADD  INDEX idx_category_name_8b0cb9 (`name`)` on MySQL.

#### `aerich.ddl.BaseDDL.drop_index`
```python
def drop_index(self, model: Type[Model], field_names: List[str], unique=False) -> str: ...
```
Returns `ALTER TABLE {table_name} DROP INDEX {index_name}`. It must use the same index-name generation rule and the same ordered field names as `add_index`.

#### `aerich.ddl.BaseDDL.add_fk`
```python
def add_fk(self, model: Type[Model], field: ForeignKeyFieldInstance) -> str: ...
```
Returns an `ALTER TABLE ... ADD CONSTRAINT ... FOREIGN KEY ... REFERENCES ... ON DELETE ...` statement. The local column is `field.source_field` or, if absent, `field.model_field_name + "_id"`. The referenced column is `field.to_field_instance.source_field` or, if absent, `field.to_field_instance.model_field_name`. The FK name is generated from the source table/column and referenced table/column. FK add SQL uses the repository’s shared FK statement shape: the table name after `ALTER TABLE` is unquoted, while the constraint name, FK column, referenced table, and referenced column are wrapped in backticks. Example: `ALTER TABLE category ADD CONSTRAINT `fk_category_user_e2e3874c` FOREIGN KEY (`user_id`) REFERENCES `user` (`id`) ON DELETE CASCADE`.

#### `aerich.ddl.BaseDDL.drop_fk`
```python
def drop_fk(self, model: Type[Model], field: ForeignKeyFieldInstance) -> str: ...
```
Recomputes the FK name with the same local/referenced column rules as `add_fk` and returns `ALTER TABLE {table_name} DROP FOREIGN KEY {fk_name}`. Example: `ALTER TABLE category DROP FOREIGN KEY fk_category_user_e2e3874c`.

### Component: Dialect adapters used by DDL generation

Aerich provides concrete adapters that inherit `aerich.ddl.BaseDDL` and only swap the schema generator class plus `DIALECT` constant. The migration setup stores an instantiated adapter on `Migrate.ddl` for later SQL generation.

**Import Path:** `from aerich.ddl.mysql import MysqlDDL`
```python
class MysqlDDL(BaseDDL): ...
```
Uses Tortoise’s MySQL schema generator and MySQL dialect value.

**Import Path:** `from aerich.ddl.sqlite import SqliteDDL`
```python
class SqliteDDL(BaseDDL): ...
```
Uses Tortoise’s SQLite schema generator and SQLite dialect value.

**Import Path:** `from aerich.ddl.postgres import PostgresDDL`
```python
class PostgresDDL(BaseDDL): ...
```
Uses Tortoise’s asyncpg/PostgreSQL schema generator and PostgreSQL dialect value.

## Multi-database dialect support

Aerich’s migration engine is database-agnostic at the diffing layer but installs one dialect-specific DDL adapter for the active Tortoise connection, so the same model changes render as MySQL, SQLite, or PostgreSQL SQL strings.

### Component: dialect selection on `Migrate`

**Import Path**: `from aerich.migrate import Migrate`

#### Classmethod: `Migrate.init_with_old_models`

```python
@classmethod
async def init_with_old_models(cls, config: dict, app: str, location: str): ...
```

After preparing the temporary config with the old-model snapshot and calling `Tortoise.init(...)`, this method resolves the selected app connection and reads `connection.schema_generator.DIALECT`. It must set `Migrate.ddl` to a concrete adapter instance as follows:

| Dialect string | Adapter instance |
| --- | --- |
| `"mysql"` | `MysqlDDL(connection)` |
| `"sqlite"` | `SqliteDDL(connection)` |
| `"postgres"` | `PostgresDDL(connection)` |

Any other dialect raises `NotImplementedError` with the exact message `Current only support MySQL`. This happens during initialization, before migration diffing starts. `Migrate.ddl` is also a mutable class attribute: callers may assign a preconfigured `MysqlDDL`, `SqliteDDL`, or `PostgresDDL` instance before invoking DDL helpers or `Migrate.diff_models(...)`.

Once `Migrate.ddl` is set, `Migrate.diff_models(old_models, new_models, upgrade=True)` keeps the same operation ordering across backends, while rendered SQL reflects the adapter. For the standard add-column plus unique-index change, upgrade operators are ordered as `ADD COLUMN` then `ADD UNIQUE INDEX`; downgrade operators are ordered as `DROP COLUMN` then `DROP INDEX`.

### Component: shared DDL adapter contract

**Import Path**: `from aerich.ddl import BaseDDL`

#### Class: `BaseDDL`

```python
class BaseDDL:
    schema_generator_cls: Type[BaseSchemaGenerator] = BaseSchemaGenerator
    DIALECT = "sql"

    def __init__(self, client: BaseDBAsyncClient): ...
    def create_table(self, model: Type[Model]) -> str: ...
    def drop_table(self, model: Type[Model]) -> str: ...
    def create_m2m_table(self, model: Type[Model], field: ManyToManyFieldInstance) -> str: ...
    def drop_m2m(self, field: ManyToManyFieldInstance) -> str: ...
    def add_column(self, model: Type[Model], field_object: Field) -> str: ...
    def drop_column(self, model: Type[Model], column_name: str) -> str: ...
    def modify_column(self, model: Type[Model], field_object: Field) -> str: ...
    def add_index(self, model: Type[Model], field_names: List[str], unique=False) -> str: ...
    def drop_index(self, model: Type[Model], field_names: List[str], unique=False) -> str: ...
    def add_fk(self, model: Type[Model], field: ForeignKeyFieldInstance) -> str: ...
    def drop_fk(self, model: Type[Model], field: ForeignKeyFieldInstance) -> str: ...
```

`BaseDDL.__init__(client)` stores the database client on `self.client` and creates `self.schema_generator = self.schema_generator_cls(client)`. All public DDL methods return plain SQL strings, not structured objects.

Backend-invariant formatting in this repository:
- `drop_table(model)` returns exactly `DROP TABLE IF EXISTS {model._meta.db_table}` with the table name unquoted.
- `drop_m2m(field)` uses the same drop-table form with `field.through`.
- `drop_column(model, column_name)` returns exactly `ALTER TABLE {table} DROP COLUMN {column_name}` with the supplied column name unquoted.
- `modify_column(...)` always uses the `ALTER TABLE {table} MODIFY COLUMN {column_definition}` template; only the generated column definition varies by backend quoting/type/default rules.
- `drop_index(model, field_names, unique=False)` returns `ALTER TABLE {table} DROP INDEX {generated_name}`. The generated prefix is `idx` for non-unique indexes and `uid` for unique indexes.
- `add_fk(...)` and `drop_fk(...)` use MySQL-style constraint SQL for all adapters here: `ADD CONSTRAINT `{fk_name}` FOREIGN KEY (`{local_column}`) REFERENCES `{remote_table}` (`{remote_column}`) ON DELETE {on_delete}` and `ALTER TABLE {table} DROP FOREIGN KEY {fk_name}`.

Column creation and modification delegate quoting, SQL types, comments, and default rendering to the adapter’s Tortoise schema generator. Defaults are omitted for callable defaults and for `UUIDField`, `TextField`, and `JSONField`; `auto_now_add` fields request the backend current-timestamp default from the schema generator; a backend `NotImplementedError` while rendering a default falls back to no default clause.

`create_m2m_table(model, field)` returns a `CREATE TABLE ...` statement for `field.through` containing the backward and forward key columns, each with the related primary-key SQL type for the active `DIALECT`, `NOT NULL`, `REFERENCES ... ON DELETE CASCADE`, backend table extras, and an optional table comment when the many-to-many field has a description.

Representative exact string contracts include:
- `drop_table(Category)` -> `DROP TABLE IF EXISTS category`
- `drop_column(Category, "name")` -> `ALTER TABLE category DROP COLUMN name`
- `drop_index(Category, ["name"])` -> `ALTER TABLE category DROP INDEX idx_category_name_8b0cb9`
- `drop_index(Category, ["name"], True)` -> `ALTER TABLE category DROP INDEX uid_category_name_8b0cb9`
- `add_fk(Category, user_fk)` -> ``ALTER TABLE category ADD CONSTRAINT `fk_category_user_e2e3874c` FOREIGN KEY (`user_id`) REFERENCES `user` (`id`) ON DELETE CASCADE``
- `drop_fk(Category, user_fk)` -> `ALTER TABLE category DROP FOREIGN KEY fk_category_user_e2e3874c`

### Component: concrete backend adapters

#### Class: `MysqlDDL`

**Import Path**: `from aerich.ddl.mysql import MysqlDDL`

```python
class MysqlDDL(BaseDDL): ...
```

`MysqlDDL` is a thin `BaseDDL` subclass. Its public contract is only:
- `schema_generator_cls = tortoise.backends.mysql.schema_generator.MySQLSchemaGenerator`
- `DIALECT = MySQLSchemaGenerator.DIALECT`

It does not override the SQL-building methods. MySQL rendering uses backtick-quoted identifiers in generated column/index definitions. Exact representative outputs include:
- `ALTER TABLE category ADD `name` VARCHAR(200) NOT NULL`
- `ALTER TABLE category MODIFY COLUMN `name` VARCHAR(200) NOT NULL`
- `ALTER TABLE category ADD  INDEX idx_category_name_8b0cb9 (`name`)`
- `ALTER TABLE category ADD UNIQUE INDEX uid_category_name_8b0cb9 (`name`)`

For a `category` table with integer primary key, varchar fields, an `auto_now_add` timestamp, and a described FK to `user`, `create_table(...)` renders a MySQL `CREATE TABLE IF NOT EXISTS `category`` statement with backticks, `INT NOT NULL PRIMARY KEY AUTO_INCREMENT`, `DATETIME(6) NOT NULL  DEFAULT CURRENT_TIMESTAMP(6)`, inline `COMMENT 'User'`, the FK constraint, and the trailing `CHARACTER SET utf8mb4;` table suffix.

#### Class: `SqliteDDL`

**Import Path**: `from aerich.ddl.sqlite import SqliteDDL`

```python
class SqliteDDL(BaseDDL): ...
```

`SqliteDDL` is a thin `BaseDDL` subclass. Its public contract is only:
- `schema_generator_cls = tortoise.backends.sqlite.schema_generator.SqliteSchemaGenerator`
- `DIALECT = SqliteSchemaGenerator.DIALECT`

It inherits all SQL-building methods. SQLite rendering uses double-quoted identifiers in generated column/index definitions. Exact representative outputs include:
- `ALTER TABLE category ADD "name" VARCHAR(200) NOT NULL`
- `ALTER TABLE category MODIFY COLUMN "name" VARCHAR(200) NOT NULL`
- `ALTER TABLE category ADD UNIQUE INDEX uid_category_name_8b0cb9 ("name")`

For the same representative `category` schema, `create_table(...)` uses `INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL`, `TIMESTAMP NOT NULL  DEFAULT CURRENT_TIMESTAMP`, double quotes, and inline column comments such as `/* User */` before the closing `);`.

#### Class: `PostgresDDL`

**Import Path**: `from aerich.ddl.postgres import PostgresDDL`

```python
class PostgresDDL(BaseDDL): ...
```

`PostgresDDL` is a thin `BaseDDL` subclass. Its public contract is only:
- `schema_generator_cls = tortoise.backends.asyncpg.schema_generator.AsyncpgSchemaGenerator`
- `DIALECT = AsyncpgSchemaGenerator.DIALECT`

It inherits all SQL-building methods. PostgreSQL rendering uses double-quoted identifiers in generated column/index definitions. Exact representative outputs include:
- `ALTER TABLE category ADD "name" VARCHAR(200) NOT NULL`
- `ALTER TABLE category MODIFY COLUMN "name" VARCHAR(200) NOT NULL`
- `ALTER TABLE user ADD UNIQUE INDEX uid_user_usernam_9987ab ("username")`

For the representative `category` schema, `create_table(...)` uses `SERIAL NOT NULL PRIMARY KEY`, `TIMESTAMP NOT NULL  DEFAULT CURRENT_TIMESTAMP`, double quotes, and emits column comments as a separate statement after table creation, e.g. `COMMENT ON COLUMN "category"."user_id" IS 'User';`.
