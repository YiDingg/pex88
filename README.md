# PEX88 - multi-process parasitic extraction workbench v0.8.5

PEX88 runs layout-versus-schematic and parasitic extraction for four processes
behind one web UI, one CLI and one Virtuoso menu. The technology-specific parts
(everything that differs between a StarRC and a Calibre flow) live in YAML
profiles, so adding a process does not touch the code.

| Technology | Extractor | Outputs |
|---|---|---|
| GF45 (45SPCLO, silicon photonics) | StarRC | SPF, post-layout Spectre template |
| T28 (`tsmcN28`) | Calibre xRC | DSPF, SPECTRE, CALIBREVIEW |
| T12 (`tsmcN12`) | Calibre xACT | DSPF, SPECTRE |
| GF22 (`cmos22fdsoi`) | Calibre xACT | DSPF, SPECTRE, CALIBREVIEW |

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
/opt/pex88/v2.6.0/     code, root:root
/opt/pex88/current     symlink to the active version
/opt/pex88/pex88_kb/   shared problem library (v2.7.0)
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

## 3. Web UI

```bash
pex88 restart     # start in the background on your own port
pex88 url         # print the URL including the access token
pex88 status      # user, port, out_root, service pid, job counts
```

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

### Create post-sim view

A finished job gets **Create post-sim view**. Enter the target library and its
`cds.lib`; the view name defaults to

```text
pex88_<viewType>[_<level>][_<corner>]_p<temp>C
```

- GF45 (StarRC) has no level: `pex88_dspf_typical_p27C`.
- T28 / T12 / GF22 keep the level before the corner:
  `pex88_dspf_tran_nominal_p27C`, `pex88_spectre_gate_cworst_p27C`,
  `pex88_calibre_gate_nominal_p27C`. The corner is in every name so a
  multi-corner sweep cannot overwrite one view with the next.

DSPF and SPECTRE are Virtuoso text views: a directory holding the job's netlist
plus a `master.tag` (`design.dspf` or `netlist`). CALIBREVIEW runs `fdiBA` with
the PDK cellmap and writes a real OpenAccess schematic view (`sch.oa`), which
Virtuoso opens as a normal CalibreView; it is offered for T28 and GF22 only
(T12 ships no cellmap). If the view already holds files, the page shows a
warning with its path and timestamp and asks for confirmation before overwriting.

Long paths (GDS, CDL, cds.lib, output root) are shortened in the middle, so both
the root and the file name stay visible. Focus the field to see and edit the full
path, hover for the browser tooltip, or press **Copy**. The submitted value is
always the full path stored in the field, never the shortened display text.
v2.0 keeps the four-character right margin, so the trailing `.gds` and `.cdl`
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

# Calibre PEX: T28 in DSPF, SPECTRE or CALIBREVIEW; T12 in DSPF or SPECTRE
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
PEX88 v2.6.0 | GF45 (45SPCLO) StarRC extraction tool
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
|-- inbox/             one summary per failed job (1777, sticky)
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

## 11. Version history

- **v2.7.2** (2026-12-03): `pex88 run` without `--wait` submits to the user's service instead of dying with the CLI process; `tools/preflight.sh` and `tools/selftest.py` add offline regression checks.
- **v2.7.1** (2026-12-02): View details puts Configure setup before Extract; corner names in the dropdown carry a short explanation; KB v3.0.0 adds input-file and Calibre non-zero-exit causes.
- **v2.7.0** (2026-12-02): shared problem library: every failure is matched against `kb/causes.json`, a lightweight summary goes to `pex88_kb/inbox/`, `pex88 help` / `pex88 triage` inspect causes and clusters, and Find help shows the cause id and KB version; web log rotates at 20 MB.
- **v2.6.0** (2026-12-02): shared read-only install under `/opt/pex88` with `current`; per-user `~/.pex88/config.json`, token (0600), port (8800 + uid % 100) and output root; `setup` / `restart` / `url` / `status` commands; the UI shows user, port and "restart to update"; the menu and launcher read per-user values instead of fixed paths.
- **v2.5.2** (2026-12-02): the job card's elapsed time ticks every second.
- **v2.5.1** (2026-12-02): a job card shows elapsed time, refreshed with the job list.
- **v2.5.0** (2026-12-02): the unused space below the job list is filled instead of changing the Jobs card height.
- **v2.4.0** (2026-12-02): version scheme moved to three parts (`vX.Y.Z`) for software, matching skills; no functional change.
- **v2.4** (2026-12-02): the CIW banner carries the release date, `PEX88 v2.4 2026.12.02 | ...`.
- **v2.3** (2026-12-02): a Done card shows `DSPF view = <name>` after Create spf view; dragging to select text in the Jobs list no longer switches the selected job.
- **v2.2** (2026-12-02): View details lists Extract before Configure setup; Create spf view checks for an existing view and asks before overwriting; CIW reprints the full banner on every page open.
- **v2.1** (2026-12-02): job buttons are Log / Copy path / Open folder / View details / Create spf view; **Open help** collapses in place with a triangle; **Create spf view** writes the `.spf` as a DSPF text view (default `pex88_spf`) into the cell's library.
- **v2.0** (2026-12-02): every job gets a unique task_dir (`<time>-<serial>_<cell>`); extraction is a separate **Extract GDS / CDL** button; **View details** shows per-step status and **Find help** for failed steps; POWER_NETS blank shows auto-detect warning.
- **v1.9** (2026-12-02): New job / Jobs columns are 6:6; auto-refresh pauses while text is selected in the job list or log.
- **v1.8** (2026-12-02): path fields reserve four extra characters; total display is four characters shorter than v1.6 and the middle omission is four characters longer.
- **v1.7** (2026-12-02): path fields reserve two extra characters of right margin, so `.gds` and `.cdl` are never clipped.
- **v1.6** (2026-12-02): CIW load banner with version/time/paths; width-aware middle-ellipsis path fields with hover and Copy; `auCdl` CDL netlisting so schematic devices reach LVS; font reverted to 14 px.
- **v1.5** (2026-12-02): CIW status blocks show decoded fields; web default font is 16 px.
- **v1.4** (2026-12-02): Firefox falls back to a writable XDG config directory when `~/.config` is root-owned; all component text is English.
- **v1.3** (2026-12-02): All component text is English; the CLI wrapper and launcher strip Cadence Python paths from `LD_LIBRARY_PATH`; menu launcher fixes.
- **v1.2** (2026-12-01): Removed `hiFormDone` from the form callback (fixed
  recursive hang); dropped Cadence's Python lib from `LD_LIBRARY_PATH` so the
  launcher uses the system interpreter; all component text is English.
- **v1.1** (2026-12-01): Use `/usr/bin/python3`; write the URL to
  `/tmp/pex88_url.txt`; pre-check for a schematic view.
- **v1.0** (2026-12-01): Initial web UI, CLI, and Virtuoso menu.

## Documentation

`docs/` holds the manual (English in `docs/`, Chinese in `docs/zh/`); the same
text is served inside the web UI. Start with `docs/quickstart.md`, then
`docs/cli.md` and `docs/technologies.md`.

## License

Apache License 2.0 - see [LICENSE](LICENSE).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).
