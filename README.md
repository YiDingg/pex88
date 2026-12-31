# PEX88 - multi-process parasitic extraction workbench

PEX88 runs layout-versus-schematic and parasitic extraction for four processes
behind one web UI, one CLI and one Virtuoso menu. The technology-specific parts
(everything that differs between a StarRC and a Calibre flow) live in YAML
profiles, so adding a process does not touch the code.

| Technology | Extractor | Outputs |
|---|---|---|
| GF45 (`45spclo`) | StarRC | SPF, post-layout Spectre template |
| T28 (`tsmcN28`) | Calibre xRC | DSPF, SPECTRE, CALIBREVIEW |
| T12 (`tsmcN12`) | Calibre xACT | DSPF, SPECTRE, CALIBREVIEW |
| GF22 (`cmos22fdsoi`) | Calibre xACT | DSPF, SPECTRE, CALIBREVIEW |

## How it works

![PEX88 architecture: Web UI, CLI and Virtuoso menu share a per-account local service; a technology profile selects the extractor and the layout of the job directory](docs/assets/architecture.svg)

Figure 1. Clients talk to a per-account service that keeps one job directory per
run; the technology profile decides which extractor and which deck the job uses.

![PEX88 job flow: submit, job directory, prepare, LVS and technology-specific extraction stages, then optional RC reduction and a post-sim OA view](docs/assets/job-flow.svg)

Figure 2. What one job does, in order. The last two stages (RC reduction and the
OA view) are optional and only run when you ask for them.

RC reduction (figure omitted from public build)

Figure 3. Reducing RC: the netlist is parsed per net, nets above 10 000 nodes are
series-merged first, then one of four algorithms turns each net into a terminal
model. The plan is a preview; nothing is written into the library until you press
Generate.

## Highlights

- **One job owns one directory.** Inputs, decks, LVS database, netlist and logs
  stay together, so a run can be reproduced or deleted without side effects.
- **Queue with per-stage parallelism.** Extraction runs in the background; the
  UI shows the current stage, elapsed time and an estimate from history.
- **Post-layout views.** A netlist is annotated back into Virtuoso as an OA view
  named after the setup, with an overwrite dialog that diffs the old and new
  configuration field by field.
- **Reduced RC.** Terminal-level reduction (1 Cg + K coupling caps + pin R) with
  star / tree / k-star / TICER-sparse algorithms, previewed and cached per
  parameter set before anything is written into the library.
- **Netlist comparison.** `pex88 compare` decides whether two DSPF/SPF netlists
  describe the same circuit even though extraction renumbers every net.
- **Config backup.** Every write to a configuration or knowledge-base file keeps
  the previous copy, with a heartbeat and an error log so a broken backup store
  cannot fail silently.

## Quick start

```bash
./install.sh                 # per-user config, token, port and launcher
pex88 setup                  # write ~/.pex88/config.json
pex88 serve --open           # start the web UI
pex88 run --technology t28 --cell INV_X2 --lib MyLib --cdslib ~/cds.lib
```

`install.sh` only creates a read-only tree and a launcher symlink; it never
touches `cdsinit` or any Virtuoso startup file. The Virtuoso menu is loaded by
hand from `skill/pex88_menu.il`.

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

![PEX88 web UI task page: technology, format, level, Virtuoso library and GDS+CDL input modes, extraction options, and the job list before the first job](docs/assets/web-ui.png)

Figure 4. The task page: technology, cell, extraction options, and the job
list (empty until the first job is submitted).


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

The job list shows stage, progress, log, output directory, **View details**, and
a Cancel button. `View details` shows each step (setup, extract, LVS, Query,
StarRC, template); a failed step gets a **Find help** panel with likely causes
and the key log excerpt. Up to four jobs run in parallel by default. Every job
gets its own task directory, even when the same cell is submitted repeatedly.
The body font is 14 px, matching v1.4.

Job details (figure omitted from public build)

Figure 5. Job details for a finished GF45 job: every stage with its start, end,
duration and a one-line result, followed by the exact setup the job ran with.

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

### Reduce RC

**Generate schematic with RC** opens the plan page: view name, K coupling caps
per net, max nodes, max R error, algorithm, ground net and processes. **Generate
plan** reduces every net and shows what changed before anything is written.

RC plan (figure omitted from public build)

Figure 6. A finished plan on an 8-bit R2R DAC: 51 nets, 24 863 nodes down to
1 810, 32 328 capacitors down to 1 705, and a per-net table with RC before and
after. The plan is cached with the job, so reopening the page is instant.

### Create post-sim view

A finished job gets **Create post-sim view**. Enter the target library and its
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

CLI (figure omitted from public build)

Figure 7. A complete run from the command line. Behaviour is identical to
the web form; both submit to the same queue.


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
`template`, `detect`, `serve`.

`run` without `--wait` submits the job to this user's running web service
(`pex88 restart` first); it does not keep a short-lived CLI process alive.
Add `--json` to any command for machine-readable output.

## 5. Virtuoso menu

PEX88 writes no `.cdsinit`. After acceptance the menu line goes into the
site-level cdsinit that every account loads:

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

The manual lives in [`docs/`](docs/README.md) (English) and
[`docs/zh/`](docs/zh/README.md) (Chinese); the same pages are served inside the
web UI under **Docs**.

- [Manual index](docs/README.md) - what every page covers
- [Quick start](docs/quickstart.md) - install and a first extraction
- [CLI](docs/cli.md) - `run`, `batch`, `reduce`, `compare`
- [Technologies](docs/technologies.md) - the four profiles, corners and decks
- [Reduction](docs/reduction.md) - algorithms, plans and accuracy
- [Problem library](docs/problem-library.md) - triage and failure diagnosis
- [Admin and deployment](docs/admin.md) - shared install, ACL, upgrades
- [HTTP API](docs/api.md) - the endpoints behind the page

`CHANGELOG.md` is the authoritative release history; git tags mark each release.

## License

Apache License 2.0 - see [LICENSE](LICENSE).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).
