# PEX88 - multi-process parasitic extraction workbench

PEX88 runs layout-versus-schematic and parasitic extraction for four processes
behind one web UI, one CLI and one Virtuoso menu. The technology-specific parts
(everything that differs between a StarRC and a Calibre flow) live in YAML
profiles, so adding a process does not touch the code.

**Full documentation:** [English Docs](docs/README.md) · [中文文档 (Chinese Docs)](docs/zh/README.md)

| Technology | Extractor | Outputs |
|---|---|---|
| GF45 (`45spclo`) | StarRC | SPF, post-layout Spectre template |
| T28 (`tsmcN28`) | Calibre xRC | DSPF, SPECTRE, CALIBREVIEW |
| T12 (`tsmcN12`) | Calibre xACT | DSPF, SPECTRE, CALIBREVIEW |
| GF22 (`cmos22fdsoi`) | Calibre xACT | DSPF, SPECTRE, CALIBREVIEW |

Formats, levels, corners and backend differences are listed in
[Technologies and limits](docs/technologies.md).

## How it works

![PEX88 architecture: Web UI, CLI and Virtuoso menu share a per-account local service; a technology profile selects the extractor and the layout of the job directory](docs/assets/architecture.svg)

Figure 1. Clients talk to a per-account service that keeps one job directory per
run; the technology profile decides which extractor and which deck the job uses.

![PEX88 job flow: submit, job directory, prepare, LVS and technology-specific extraction stages, then optional RC reduction and a post-sim OA view](docs/assets/job-flow.svg)

Figure 2. What one job does, in order. The last two stages (RC reduction and the
OA view) are optional and only run when you ask for them.

![PEX88 RC post-processing in the real Web UI: synthetic View RC results overview, a recorded historical T28 8-bit R2R DAC reduction plan, and a synthetic Create post-view dialog](docs/assets/rc-postprocess-demo.png)

Figure 3. RC post-processing in the real Web UI. **A** and **C** are synthetic
demo views rendered in an isolated local session from a small synthetic demo
netlist (illustrative data, not a real extraction result). **B** is a recorded
historical plan for a T28 8-bit R2R DAC job with Auto / Keep RC, K=3, max
nodes 600 and max R error 25%: 51/51 nets, 0 skipped, nodes 24,863 → 1,810
(−92.7%), capacitors 32,328 → 1,705 (−94.7%), resistors 29,477 → 17,868
(−39.4%), and netlist 3.53 MB → 1.53 MB (−56.7%; decimal MB; the UI displays
binary units). The maximum measured R error among measured nets is 0.027%
(TICER nets are not measured). Same-configuration Spectre
runtime and tCQ were not recorded for this DAC job, so no speed is inferred;
the full DSPF remains the sign-off baseline. The goal of RC reduction is
to shorten post-layout simulation while preserving relevant accuracy. For a
separate evaluation of runtime and accuracy trade-offs, see
[RC setup comparison](docs/rc-setup.md).
**A** — **View RC results** analyses a completed DSPF job: KPI cards, top nets
and a capacitance–resistance map. **B** — **Generate schematic with RC**
previews a per-net reduction plan before any library view is written. **C** —
**Create post-view** opens the dialog for writing the full extracted netlist
into the target Virtuoso library. The reduction rules, plan cache and view
naming are in [Parasitic viewer](docs/parasitics.md),
[RC reduction](docs/reduction.md) and [Post-sim views](docs/postsim.md).

## Highlights

- **One job owns one directory.** Inputs, decks, LVS database, netlist and logs
  stay together, so a run can be reproduced or deleted without side effects.
- **Queue with per-stage parallelism.** Extraction runs in the background; the
  UI shows the current stage, elapsed time and an estimate from history.
- **Parasitic viewer.** Completed DSPF/SPF jobs open a read-only RC overview,
  top nets, capacitance–resistance map, coupling tables and CSV export — see
  [Parasitic viewer](docs/parasitics.md).
- **Post-layout views.** A netlist is annotated back into Virtuoso as an OA view
  named after the setup, with an overwrite dialog that diffs the old and new
  configuration field by field — see [Post-sim views](docs/postsim.md).
- **Reduced RC.** Terminal-level reduction (1 Cg + K coupling caps + pin R) with
  star / tree / k-star / TICER-sparse algorithms, previewed and cached per
  parameter set before anything is written into the library — see
  [RC reduction](docs/reduction.md).
- **Netlist comparison.** `pex88 compare` decides whether two DSPF/SPF netlists
  describe the same circuit even though extraction renumbers every net.
- **Config backup.** Every write to a configuration or knowledge-base file keeps
  the previous copy, with a heartbeat and an error log so a broken backup store
  cannot fail silently — see [Admin and deployment](docs/admin.md).

## Quick start

```bash
./install.sh                 # per-user config, token, port and launcher
pex88 setup                  # write ~/.pex88/config.json
pex88 serve --open           # start the web UI
pex88 run --technology t28 --cell INV_X2 --lib MyLib --cdslib ~/cds.lib
```

`install.sh` only creates a read-only tree and a launcher symlink; it never
touches `cdsinit` or any Virtuoso startup file. The Virtuoso menu is loaded by
hand from `skill/pex88_menu.il`. See [Quick start](docs/quickstart.md) for the
full first-run walkthrough.

## 1. Requirements

- Server: pexhost, Rocky Linux, Cadence IC25.1, Calibre, StarRC `S-2021.06-SP5-6`.
- PDK: `/opt/pdk/45SPCLO`, BEOL stack `9LM_5Mx_1Bx_2Ux_LB` (51201).
- The login environment must provide `calibre`, `strmout`, `si`, and `StarXtract`
  (normally loaded by `edaenv`).

## 2. Install

The host runs one shared, read-only copy for every account:

```text
/opt/pex88/v0.9.0/     code, root:root
/opt/pex88/current     symlink to the active version
/opt/pex88/pex88_kb/   shared problem library (v3.1.0)
```

The administrator deploys with `tools/deploy.sh`; it never restarts anyone's
service. Each account then registers itself, without root:

```bash
bash /opt/pex88/current/install.sh   # config, token, port, symlink
```

What that creates:

| Path | Content |
|---|---|
| `~/.pex88/config.json` | `out_root=/work/<user>/PEX88`, `web_port` (8800 + uid % 100) |
| `~/.pex88/token` | 32-byte access token, mode 0600 |
| `~/.pex88/{logs,run,state}` | service log, pid, launcher state |
| `~/.local/bin/pex88` | symlink to `current/bin/pex88` |

After a new version is installed, run `pex88 restart`. The page header shows
`restart to update` while the running process is older than `current`.

Web and CLI restart share the running service’s idle-queue guard. See the
administration guide for the first upgrade from an older service. Internal archives from `tools/package.sh`
include `PACKAGE-MANIFEST.json`, which lists SHA-256 hashes and the generated
documentation files. A public tree has its own `PUBLIC-MANIFEST.json` and
omits unreviewed figures.

## 3. Web UI

```bash
pex88 restart     # start in the background on your own port
pex88 url         # print the local address and token file path
pex88 status      # user, port, out_root, service pid, job counts
```

![PEX88 web UI task page with a populated Jobs queue: queued demo_scan, running demo_core with stage progress, completed demo_block with View RC results, Generate schematic with RC, Create post-view and View details buttons, and a Log panel](docs/assets/web-ui.png)

Figure 4. The task page with a populated Jobs queue in an isolated demo session
(synthetic illustrative data). The right-hand list shows a **queued** T12 job, a
**running** GF45 job with per-stage progress, and a **completed** T28 DSPF job
whose card exposes **View RC results**, **Generate schematic with RC**,
**Create post-view** and **View details**. The selected completed job's
synthetic run log is shown below. Real runs use the same cards and actions; see
[Quick start](docs/quickstart.md) and [CLI reference](docs/cli.md).


- Each account gets its own port (`8800 + uid % 100`, probing upward when busy)
  and its own token; the service binds `127.0.0.1` only.
- Opening the URL once stores an `HttpOnly` cookie, so refreshes do not need the
  token in the address.
- From Windows, forward your port over SSH:

```bash
ssh -p pexhost -L 8800:127.0.0.1:8800 <user>@192.0.2.10
```

The form accepts either:

- GDS + CDL files, or
- a Virtuoso library/cell/view plus a `cds.lib`.

In **Virtuoso library** mode, opening the page does **not** start extraction.
Click **Extract GDS / CDL** to run `strmout` + `si`; the paths and prepared
directory are filled in when it finishes. This avoids an accidental extraction
when you only wanted to look at the page.

Use **Detect pins / power nets from CDL** to fill `POWER_NETS`. Detection reads
`POWER_NAMES` / `GROUND_NAMES` from the LVS deck and falls back to common name
families (`VDD*`, `VSS*`, `GND*`, `VCC*`, `SUB`, ...). If it is left blank, the
form auto-detects from the CDL and shows a warning with the detected names;
review them before clicking **Start extraction** again. Nets that look like
control signals (`VDD_OK`, `VDD_EN`, `GND_DET`) or start with a digit (`2VDD`)
are listed but not selected. When nothing matches, the list stays empty and the
form asks you to fill it; PEX88 no longer inserts a guessed `VDD VSS` pair.

The job list shows status, stage progress, output directory, **Log**,
**Copy path**, **Open folder**, **Apply setup**, **View details**, and **Cancel**
for active jobs; completed DSPF/SPF jobs add **View RC results** and **Generate
schematic with RC**, and completed jobs add **Create post-view**. `View details`
lists every stage of the technology (for example prepare, LVS, PHDB, PDB and
format on T28, or prepare, LVS, Query, StarRC and template on GF45) with start
and end time, duration, CPU use and a one-line result, followed by the optional
post-sim and RC steps, the exact Setup table and the Outputs table. The raw run
log opens in the bottom Log panel from **Log**. A failed step gets a **Find
help** panel with likely causes and the key log excerpt. Up to four jobs run in
parallel by default. Every job gets its own task directory, even when the same
cell is submitted repeatedly. The body font is 14 px, matching v1.4.

![PEX88 View details dialog for a completed synthetic demo job: five T28 stages with times, durations and CPU stats, pending post-sim and RC steps, Setup and Outputs tables](docs/assets/job-details-demo.png)

Figure 5. **View details** for the completed demo job rendered by the real Web
UI: every stage with start/end time, duration, CPU statistics and a one-line
result, plus the pending optional **Create post-sim view** and **Generate
schematic with RC** steps, the exact Setup table and the Outputs table.
Illustrative demo data from an isolated session; not a real extraction result.

The page reopens with the last Technology and, for each technology, its own
Format, Level, Threads, Cell name, Library and cds.lib path (`last_technology`
and `form_last.<technology>` in `~/.pex88/config.json`). Switching technology
restores that technology's set, so each one only has to be set up once. The
library / GDS+CDL mode itself is not remembered; double-clicking a cell or path
field still offers the session history without changing the saved defaults.

### Configure LVS

**Configure LVS** (after Corner / Threads) sets the Virtual connect mode:

| Mode | Effect |
|---|---|
| `OFF` | Nets must be physically connected; nothing is merged by name |
| `POWER_GROUND_NETS` | Same-named power/ground nets are merged (default) |
| `ALL_NETS` | Every same-named net is merged, signals included |

The names come from `POWER_GROUND_NETS`; blank falls back to `VDD VSS`. The
choice travels with the job and is stored per technology in
`~/.pex88/config.json` under `lvs_last`, so the form opens the way it was left.
T28/T12/GF45/GF22 all default to `POWER_GROUND_NETS`, matching the buildhost
Calibre Interactive runset (VDD rails that are stitched only by labels still
compare CORRECT).

### View RC results

A completed DSPF/SPF job gets **View RC results** (Figure 3A): a read-only
viewer with overview KPIs, top-net ranking, a capacitance–resistance map,
searchable net and coupling tables, a per-net RC topology drawer and CSV
export. It reads only DSPF/SPF netlists; SPECTRE and CALIBREVIEW jobs keep no
DSPF sidecar, so re-run with Format = DSPF if you need the viewer. See
[Parasitic viewer](docs/parasitics.md).

### Reduce RC

**Generate schematic with RC** opens the plan dialog (Figure 3B): view name,
K coupling caps per net, max nodes, max R error, algorithm, ground net and
processes. Figure 3B is a recorded historical plan (T28 8-bit R2R DAC), not a
synthetic demo; A and C in the same figure remain synthetic demo views.
**Generate plan** parses the netlist per net, series-merges very large nets,
reduces each net to a terminal model and shows the KPIs and a per-net
before/after table before anything is written. The plan is cached with the
job, so reopening the dialog is instant. Confirm **Generate schematic with
RC** in the dialog to write the reduced view; an existing view triggers a
field-by-field overwrite dialog. Algorithms, precision presets, outputs and
accuracy notes are in [RC reduction](docs/reduction.md) and
[RC setup comparison](docs/rc-setup.md).

### Create post-sim view

A finished job gets **Create post-view** on the job card, or **Create post-sim
view** inside View details (Figure 3C). Enter the target library and its
`cds.lib`; the view name defaults to

```text
pex88_<viewType>[_<level>][_<corner>][_<temp>C]
```

`<temp>` is `p27` for +27 °C and `n27` for -27 °C; the sign letter is part of
the temperature, not a separate field.

- All four technologies label the level. GF45 has a single level
  (transistor, written `tran`): `pex88_dspf_tran_nominal_p27C`.
- T28 / T12 / GF22 keep the level before the corner:
  `pex88_dspf_tran_nominal_p27C`, `pex88_spectre_gate_cworst_p27C`,
  `pex88_calibre_gate_nominal_p27C`. The corner is in every name so a
  multi-corner sweep cannot overwrite one view with the next.

View types, ADE usage and port-order checks are documented in
[Post-sim views](docs/postsim.md); the reduced-view CLI (`pex88 rc-view`) is
covered in [RC reduction](docs/reduction.md).

DSPF and SPECTRE are Virtuoso text views: a directory holding the job's netlist
plus a `master.tag` (`design.dspf` or `netlist`). CALIBREVIEW runs `fdiBA` with
the PDK cellmap and writes a real OpenAccess schematic view (`sch.oa`), which
Virtuoso opens as a normal CalibreView; it is offered for T28, T12 and GF22,
each using the cellmap shipped with its PDK. If the view already holds files, the page shows a
warning with its path and timestamp and asks for confirmation before overwriting.

Long paths (GDS, CDL, cds.lib, output root) are shortened in the middle, so both
the root and the file name stay visible. Focus the field to see and edit the full
path, hover for the browser tooltip, or press **Copy**. The submitted value is
always the full path stored in the field, never the shortened display text.
The field keeps the four-character right margin, so the trailing `.gds` and `.cdl`
are never clipped by the browser's end ellipsis. The New job and Jobs columns
use a 6:6 split, and auto-refresh pauses while text is selected in either
column, so copy/paste is not interrupted.

## 4. CLI

```bash
# File mode
pex88 run --cell mycell \
  --gds /work/xxx/mycell.gds \
  --cdl /work/xxx/mycell.cdl \
  --power-nets "VDD VSS" \
  --out-root /work/<user>/PEX88/GF45 \
  --wait --json

# Library mode
pex88 run --cell mycell --lib mylib --view layout \
  --cdl-view schematic --cdslib /work/xxx/cds.lib \
  --out-root /work/<user>/PEX88/GF45 --wait --json

# Calibre PEX: T28 / T12 / GF22 in DSPF, SPECTRE or CALIBREVIEW
pex88 run --technology t28 --format calibreview --level gate --cell mycell \
  --gds /work/xxx/mycell.gds --cdl /work/xxx/mycell.cdl \
  --out-root /work/<user>/PEX88/T28 --threads 16 --wait --json

# GF22 sample decks may need an opt-in LVS filter (e.g. the official bgr demo)
pex88 run --technology gf22 --format dspf --cell bgr \
  --gds bgr.gds --cdl bgr.cdl --lvs-filter "egncap OPEN" --wait --json

# Export only, do not run LVS/StarRC
pex88 prepare --lib mylib --cell mycell --view layout \
  --cdslib /work/xxx/cds.lib --json

# Batch matrix (CLI only): cells x corners x formats x levels
pex88 batch --technology t12 --lib mylib --cdslib /work/xxx/cds.lib \
  --cells-file cells.txt --corners typical,cworst --formats dspf --levels gate
pex88 batch --technology t12 --lib mylib --cdslib /work/xxx/cds.lib \
  --cells INV,NAND2 --corners typical --dry-run
```

The CLI talks to the same local job queue as the Web UI; `--wait` runs the job
in the current process and `--json` gives machine-readable output. Every
command and option is documented in the [CLI reference](docs/cli.md), with
matrix examples in [Batch extraction](docs/batch.md).

`pex88 batch` expands the matrix, runs the preflight once per cell, and hands
every job to the running service (start it with `pex88 restart` first). The
service's `max_parallel` decides how many run at once; the rest queue. Use
`--limit` (default 64) to refuse an accidental huge sweep.

Both `run` and `batch` accept
`--lvs-virtual-connect {off,power_ground,all_nets}`. Without it the last choice
saved for that technology is used (default `power_ground`); passing it also
updates the saved choice.

`--technology` takes `gf45` (default), `t28`, `t12` or `gf22`.

Other commands: `setup`, `restart`, `url`, `status`, `show`, `log`, `list`,
`template`, `detect`, `serve`, `parasitics`, `reduce`, `rc-view`,
`rc-view-batch`, `compare`, `triage`, `help` and `backup`. `pex88 parasitics`
exports the viewer data, `pex88 reduce` and `pex88 rc-view` run RC reduction
headlessly, and `pex88 triage` / `pex88 help` diagnose failures; see the
[CLI reference](docs/cli.md) and [Problem library](docs/problem-library.md).

`run` without `--wait` submits the job to this user's running web service
(`pex88 restart` first); it does not keep a short-lived CLI process alive.
Add `--json` to any command for machine-readable output.

## 5. Virtuoso menu

The optional Virtuoso menu reads the current cell and opens a pre-filled local
Web page; setup is covered in [Quick start](docs/quickstart.md). PEX88 writes
no `.cdsinit`. After acceptance the menu line goes into the site-level cdsinit
that every account loads:

```skill
load("/opt/pex88/current/skill/pex88_menu.il")
```

Restart Virtuoso, or load the file in the CIW:

```skill
load("/opt/pex88/current/skill/pex88_menu.il")
```

Loading the menu prints a one-time banner in the CIW:

```text
============================================================
PEX88 v0.9.14 2026.12.20 | PEX88 multi-process extraction
Loaded: Dec  2 03:12:40 2026
Menu: CIW + layout | CLI: pex88 | Web: per-user port (run: pex88 url)
Tool root: /opt/pex88/current
============================================================
```

The `PEX88` menu appears in the CIW and in layout windows. `Run PEX88...`
reads the current cell, shows a confirmation form, and opens the prefilled web
page. It does **not** export GDS/CDL until you click **Extract GDS / CDL** in
the page.

The cell must have both `layout` and `schematic` views. PDK primitive devices
such as `45spclo/adnfet` have layout only and cannot generate CDL automatically;
the tool reports this instead of starting a job.

CDL is netlisted with `auCdl` (`simSimulator = "auCdl"`), not the plain `cdl`
view. The old `cdl` setting emitted only a `.subckt` shell with no devices.
With `auCdl`, schematic instances appear as `X` devices and LVS has a source
netlist to compare.

Pin names that start with a digit, such as `2VDD`, are written by the CDL
netlister as port `0`. Calibre then sees layout port `2VDD` against source port
`0` and reports a connectivity error. Rename such pins to a letter-first name
(for example `VDD2`) in both schematic and layout symbols, then re-export.

The CIW prints a compact status block instead of a URL-encoded query string:

```text
PEX88 | READY
  cell     : mycell
  library  : mylib
  view     : layout
  cds.lib  : /work/<user>/cds.lib
  out root : /work/<user>/PEX88
  log      : /home/<user>/.pex88/logs/launch.log
  URL      : http://127.0.0.1:<your port>/?...&token=<your token>
  note     : click Extract GDS / CDL in the page, then Start extraction
```

If the browser does not open, use the `URL` above. The launcher log is
`~/.pex88/logs/launch.log`; the machine-readable URL remains in
`~/.pex88/run/url.txt`.

## 6. Output layout

GF45 jobs (the other technologies use the same layout under `PEX88/T28`,
`PEX88/T12`, `PEX88/GF22`):

```text
/work/<user>/PEX88/GF45/
`-- <YYYYmmdd-HHMMSS>-<6hex>_<cell>/
    |-- in/                     GDS + CDL
    |-- pex.lvs.cal
    |-- lvs.summary
    |-- svdb/
    |-- query.cmd
    |-- query_output_StarRC/    eleven intermediate files
    |-- star.cmd
    |-- <cell>.spf              DSPF parasitic netlist
    |-- <cell>.star_sum
    |-- <cell>.cc
    |-- <cell>.spice
    |-- sim/
    |   |-- <cell>.spf
    |   `-- postsim.scs         empty post-layout template
    |-- logs/run.log
    `-- env.sh
`-- .pex88/jobs/<job_id>/job.json
```

Each run creates a new timestamped directory; old results are never overwritten.

## 7. Configuration

Per-user file `~/.pex88/config.json`, created by `install.sh`. Set
`PEX88_CONFIG` to use a different path. The tool-root `config.json` is only a
legacy fallback; the shared install ships no site paths.

| Key | Default | Meaning |
|---|---|---|
| `out_root` | `/work/<user>/PEX88` | Base output root; each technology writes to `<out_root>/<GF45\|T28\|T12\|GF22>` |
| `max_parallel` | `4` | Maximum simultaneous jobs |
| `default_threads` | `8` | Default LVS thread count |
| `default_temp` | `27` | Extraction and simulation temperature |
| `default_corner` | `nominal` | Default extraction corner |

Corner names carry a hint in the page: `Func` = functional timing, `Sig` =
signal integrity; `Cmax`/`Cmin` = capacitance extremes, `RCmax`/`RCmin` =
both R and C. `nominal` stays plain.
| `web_host` | `127.0.0.1` | Web bind address |
| `web_port` | `8800 + uid % 100` | Per-user web port |
| `cdslib` | empty | Default cds.lib path |
| `stage_timeout_sec` | `3600` | Per-stage timeout |
| `kb_dir` | `/opt/pex88/pex88_kb` | Shared problem library root |
| `kb_report` | `true` | Write a failure summary to the shared inbox |
| `kb_inbox` | empty | Override the inbox path (default `<kb_dir>/inbox`) |

PDK paths stay in the built-in defaults and are not copied into the user file,
so a PDK move only needs one code change.

Environment overrides: `PEX88_CONFIG`, `PEX88_OUT_ROOT`, `PEX88_HOME`,
`PEX88_TOKEN`, `PEX88_TOOL_ROOT`.

## 8. Problem library

Every failed job is matched against `causes.json`; a summary of about 8 KB is
written to the shared inbox. Full logs stay in the user's task directory.
Diagnosis, privacy and triage are covered in [Problem
library](docs/problem-library.md) and [Help](docs/help.md).

```text
/opt/pex88/pex88_kb/
|-- causes.json        curated rules, shared by every account
|-- inbox/             one summary per failed job (sticky, authorized accounts)
|-- pending/           triage reports waiting for review
`-- archive/           summaries older than the review window
```

- The summary carries user, job id, cell/lib/view/corner/temp, stage, error,
  cause id, signature, matched signal lines, log paths and the tool/KB version.
- It never contains GDS, CDL, netlists or log bodies; other accounts only get
  paths, and `/work/<user>` is readable for the follow-up.
- Opt out per account with `"kb_report": false` in `~/.pex88/config.json`;
  the default is on. A user is capped at 100 summaries per day.
- The bundled rules live in `<tool>/kb/causes.json`; the shared copy wins once
  it has been curated.

```bash
pex88 help --list                       # all known causes
pex88 help empty_gds_schematic_view     # one cause and its fix steps
pex88 triage --since 30                 # group inbox summaries
```

`triage` writes `pending/triage-<time>.json` and `.md`; if the shared
`pending/` is not writable it falls back to `~/.pex88/state`, or pass `--out DIR`.
New causes are merged
into `causes.json` after review and the KB version (`X.Y.Z`) is bumped; nothing
is added automatically.

## 9. Limits

- Does not run Spectre; it writes `sim/postsim.scs` only.
- Failure summaries are reported to the shared KB by default; set `kb_report=false` to opt out.
- One cell and one extraction corner per job; use `pex88 batch` to sweep cells,
  corners, formats and levels as a job matrix (CLI only, the web form stays
  single-job). T12 offers five RC corners and GF22 five; T28 has one deck.
- Token auth on loopback; every account has its own port, token and out_root.
- Library mode requires both layout and schematic views.
- No per-user or per-workspace `.cdsinit` is written; the menu comes from the site-level cdsinit.

## 10. Troubleshooting

| Symptom | Action |
|---|---|
| `calibre: command not found` | Log in again and check `which calibre`. |
| `StarXtract: command not found` | Log in again and check `echo $STARRC_HOME`. |
| LVS `INCORRECT` | Inspect `lvs.summary` and `<cell>.lvs.report`; check cell name, pins, `subcircuit.cdl`. |
| Query produces fewer than 11 files | Re-run in the job directory after LVS is `CORRECT`. |
| StarRC `BASE_License.C@386` | Wrong StarRC version; use `S-2021.06-SP5-6`. |
| `pex88 serve` port is busy | Another process holds your port; `pex88 status` shows it, then pick a free `web_port` in `~/.pex88/config.json`. |
| Browser shows `401 Unauthorized` | Use `pex88 url`; it prints the address with your token. |
| PEX88 menu missing | Load the menu file in the CIW; verify `hiGetBannerMenus(hiGetCIWindow())` contains `pex88Menu`. |
| Browser does not open | Read `~/.pex88/run/url.txt` and open it in the VNC browser; check `~/.pex88/logs/launch.log`. |
| Firefox says `Profile Missing` | `~/.config` is not writable; v1.4 uses `~/.mozilla/xdg` as `XDG_CONFIG_HOME` automatically. |
| `No module named 'encodings'` | Use v1.4, which removes Cadence's Python path from `LD_LIBRARY_PATH`. |
| Virtuoso hangs after pressing OK | Use v1.4; earlier versions called `hiFormDone` inside the form callback and recursed. |
| Cell has no schematic | Use a cell with both layout and schematic, or provide CDL on the web page. |
| `XSTRM-21` cannot open library | The library is not defined in the chosen `cds.lib`; check `DEFINE <lib>` and the spelling. |
| `XSTRM-22` cannot open technology file `tsmcN28` | T28 `cds.lib` must include `.../tsmc28n/1p9m6x1z1u_2v5/cds.lib`; the old `1p9m6x1z1u` path no longer exists. |
| Preflight says library is built on another technology | The library `data.dm` records `techLibName`; pick a library built on the selected technology, e.g. GF45 libraries on `45spclo`, T28 on `tsmcN28`. |
| `si` reports invalid master `tsmcN28/...` | Same stale T28 include; fix the `cds.lib` line and re-export. |
| LVS reports layout port `2VDD` vs source port `0` | The pin name starts with a digit; rename it to a letter-first name in schematic and layout, then re-export. |
| CDL has only `.subckt` and `.ends` | Use `auCdl` netlisting; v1.6 sets `simSimulator = "auCdl"` and `simViewList = ("auCdl" "schematic")`. |

## Documentation

**Full manual:** [English Docs](docs/README.md) · [中文文档 (Chinese Docs)](docs/zh/README.md).
The same pages are served inside the web UI under **Docs**.

- [Manual index](docs/README.md) - what every page covers
- [Quick start](docs/quickstart.md) - install and a first extraction
- [Parasitic viewer](docs/parasitics.md) - RC overview, coupling, topology and CSV
- [RC reduction](docs/reduction.md) - algorithms, plans and accuracy
- [Post-sim views](docs/postsim.md) - DSPF, SPECTRE and CALIBREVIEW views
- [Batch extraction](docs/batch.md) - cells × corners × formats × levels
- [CLI](docs/cli.md) - `run`, `batch`, `reduce`, `compare`
- [Technologies](docs/technologies.md) - the four profiles, corners and decks
- [Output layout](docs/outputs.md) - task directories and retained files
- [Problem library](docs/problem-library.md) - triage and failure diagnosis
- [Help](docs/help.md) - symptom-to-guide troubleshooting index
- [Admin and deployment](docs/admin.md) - shared install, ACL, upgrades
- [HTTP API](docs/api.md) - the endpoints behind the page

`CHANGELOG.md` is the authoritative release history; git tags mark each release.

## License

Apache License 2.0 - see [LICENSE](LICENSE).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).
