# CLI Reference

The `pex88` command talks to the same job queue as the Web UI. A job submitted
from the CLI appears in the page, and a job started from the page can be
inspected with `pex88 status`.

## 1. Invocation

```bash
source ~/.bashrc          # the shared install adds pex88 to PATH
pex88 --version
pex88 --config /path/to/config.json status
```

Every command accepts `--json` where a structured result is useful. Without
`--wait`, `run` and `batch` submit to the user's local Web service; with
`--wait`, the command runs the job in its own process and returns when it
finishes.

## 2. Command map

| Command | Purpose |
|---|---|
| `run` | Submit one extraction job |
| `batch` | Submit a cell × corner × format × level matrix |
| `prepare` | Export GDS/CDL only and return the task directory |
| `status` | Show service status, or one job |
| `log` | Print a job log; `-f` follows it |
| `list` | List jobs |
| `parasitics` | Analyze a completed DSPF/SPF job |
| `reduce` | Build a reduced DSPF (no simulation) |
| `rc-view` | Create an ADE-instantiable view from reduced RC |
| `rc-view-batch` | Create reduced-RC views for several jobs |
| `template` | Build a post-layout Spectre template from `.spf` |
| `triage` | Group failure summaries from the shared inbox |
| `help` | Show one known cause, or list all causes |
| `detect` | Detect pins and power nets from a CDL |
| `setup` | Create/repair the per-user config, token and port |
| `restart` | Restart this user's Web service |
| `url` | Print the local Web address, the sign-in mode and the token file path |
| `show` | Print one config value |
| `backup` | Snapshot, list, restore or prune the small state files |
| `compare` | Decide whether two DSPF/SPF netlists are the same circuit |
| `serve` | Start the Web service in the foreground |

## 3. `run`

```bash
pex88 run --technology t28 --cell INV_X2 \
  --gds /work/<user>/in/INV_X2.gds \
  --cdl /work/<user>/in/INV_X2.cdl \
  --power-nets "VDD VSS" --corner nominal --temp 27 \
  --threads 16 --wait --json
```

| Option | Meaning |
|---|---|
| `--technology` | `gf45`, `t28`, `t12`, `gf22`; default `gf45` |
| `--format` / `--level` | Defaults come from the technology; invalid pairs are rejected |
| `--cell` | Top cell, required |
| `--gds` / `--cdl` | File mode inputs |
| `--lib` / `--view` / `--cdl-view` / `--cdslib` | Library mode; exports GDS and CDL first |
| `--out-root` | Task root; default `/work/<user>/PEX88` |
| `--task-dir` | Reuse a prepared directory as the **source** of inputs |
| `--power-nets` | Power/ground names, for example `"VDD VSS"` |
| `--corner` / `--temp` | Technology corner and temperature in °C |
| `--threads` | Calibre/StarRC parallelism |
| `--lvs-virtual-connect` | `off`, `power_ground` (default), `all_nets` |
| `--lvs-filter` | Opt-in LVS FILTER line, for example `egncap OPEN` |
| `--xcell` / `--hcell` | Extra black-box lists, merged with the PDK list (gate level) |
| `--force` | Continue a T28/T12 transistor job despite xcell-listed devices |
| `--strict` | With `--wait`: exit 2 when the job finishes with warnings |
| `--auto-schrc-plan` | Build the default RC plan after a DSPF job |

### Extraction level

`--level gate` is an extraction setting: xcell-listed devices stay black boxes
and `-g` is passed to the format step. It does not edit `LVS RECOGNIZE GATES`,
which belongs to LVS. T28 and T12 default to `gate`; pass `--level transistor`
for a full transistor-level netlist. GF45 and GF22 have only `transistor`.

A T28/T12 transistor-level job that contains xcell-listed devices keeps the
compact model and extracts the same metal again, so capacitance is roughly
doubled. The Web UI asks before such a job starts.

On the command line the job is refused with an error that lists the matched
devices (`cfmom_2t x2`); pass `--force` (or `--level gate`) to accept the bias.
With `--force` the same text is printed to stderr as `WARNING:` and the run
continues. Every triggered check is also copied into the job record
(`warnings`, `xcell_hits`, `xcell_ack`) and repeated in the `run --wait` JSON
summary. `--strict` turns a finished-with-warnings job into exit code 2.
| `--wait` / `--timeout` | Run extraction locally. At the timeout, request cancellation and wait for cleanup. The timeout applies to extraction only. |

## 4. `batch`

`batch` expands a matrix and submits one job per combination. See
[Batch extraction](batch.md) for the file format and a full example.

| Option | Meaning |
|---|---|
| `--cells` / `--cells-file` | Comma/space list, or one cell per line (`#` comments allowed) |
| `--corners` / `--formats` / `--levels` | Comma-separated lists; defaults from the technology |
| `--limit` | Refuse a matrix larger than this (default 64) |
| `--dry-run` | Print the matrix and submit nothing |
| `--wait` | Run the matrix in this process and wait for every job |
| `--strict` | With `--wait`: treat any warning as a failure |
| `--timeout` | Per-job timeout for `--wait` |
| `--auto-schrc-plan` | Build a default plan for every DSPF job |

## 5. Inspecting jobs

```bash
pex88 list --json
pex88 status <job_id> --json
pex88 log <job_id> -f
```

`status` without an id prints the service state. `log` reads the task log; after
a successful job the file may be `run.log.gz`, and the command still works.

## 6. Parasitics and reduction

```bash
pex88 parasitics <job_id> --net VOUT --json
pex88 reduce <job_id> --kcc 3 --max-nodes 600 --processes 0   # 0 = auto
pex88 rc-view <job_id> --lib MyLib --cell INV_X2 --cdslib /path/cds.lib
pex88 rc-view-batch --jobs id1,id2 --lib MyLib --cell INV_X2 --cdslib /path/cds.lib
```

`reduce` writes `reduced.dspf`, `reduction.json`, `reduction.csv` and
`mapping.csv` under `<task>/reduction/`. `rc-view` adds an OA DSPF view.
`rc-view-batch` is for the same cell extracted at several corners.

## 7. Diagnosis and account commands

```bash
pex88 triage --since 30          # group shared-inbox failures
pex88 help --list                # list known causes
pex88 help calibre_rule_compile  # one cause and its fix
pex88 detect --cdl INV_X2.cdl    # pins and power nets
pex88 url                        # local Web address and token file path
pex88 restart                    # restart this account's service
pex88 backup status              # what is stored, how many, how large
pex88 backup list --key token    # every snapshot of one object
pex88 backup snapshot --site     # before editing site/access.yaml
pex88 backup restore --key config.json
```

## 8. `backup`

`pex88 backup` keeps a copy of the state files from **before** each write. The
covered objects and the storage layout are in the administrator guide
(section 8); the CLI surface is:

| Action | Meaning |
|---|---|
| `status` (default) | Objects, snapshot counts, total size, latest stamp |
| `list` | Rows of `key / stamp / reason / bytes / path` |
| `snapshot` | Copy every covered file; `--site` limits it to the policy dir |
| `restore` | Write a snapshot back; the current version is kept first |
| `prune` | Drop snapshots older than `--days` (default 360) |

Exit code `0` means success, `1` means a handled error, `130` means an
interrupt. Long stages print progress to the job log; use `pex88 log -f` when
watching from a terminal.

## 9. `compare`

Parallel extraction renumbers nets between runs, so a plain `diff` of two
DSPF files shows thousands of lines even when nothing changed. `compare` builds
a structural fingerprint per node (iterative neighbourhood hashing anchored on
device pins and ports) and reports equality up to renaming:

```bash
pex88 compare old.dspf new.dspf
pex88 compare old.dspf new.dspf --map      # also print the node renaming
pex88 compare old.dspf new.dspf --digits 3 # coarser value buckets
```

| Flag | Meaning |
|---|---|
| `--rounds` | Neighbourhood rounds for the fingerprint (default 5) |
| `--digits` | Significant digits kept when bucketing values (default 4) |
| `--map` | Print the node renaming when the netlists match |

Exit code `0` means equivalent, `1` means different, `2` means a file could not
be parsed. Values are compared by multiset, so a changed resistor is reported
even when no net fingerprint moves.
