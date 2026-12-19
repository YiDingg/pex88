# Release Notes and Migration

The authoritative per-version list is the `CHANGELOG.md` in the source package.
This page highlights changes that alter how users work.

## 1. Recent behavior changes

| Version | Change |
|---|---|
| v0.9.14 | GF22 capability flag `has_level` is `false` (it only supports transistor-level extraction; behavior unchanged) |
| v0.9.13 | T28 and T12 default to `gate` extraction level (`--level transistor` still available); GF45 and GF22 keep `transistor`; derived T12/T28/GF22 decks no longer `PEX EXTRACT EXCLUDE` power nets and use `SOURCENAMES` for netlist node names |
| v0.9.12 | The CLI now prints warnings to stderr and repeats them in the job summary (`warnings`, `xcell_hits`, `extraction_mode`); `batch --wait` collects per-job status and warnings; `reduce` prints plan warnings; `--strict` turns warnings into exit code 2 |
| v0.9.11 | The selected two-terminal path is drawn at 2.5 px with a solid dot on every node it passes; the two endpoints get a larger hollow ring (6.3 px radius, 2.5 px stroke) |
| v0.9.10 | RC topology gains a Port names toggle: terminal nodes always show a truncated hierarchical name that keeps the `:s` / `:d` / `:b` suffix, and hovering a node enlarges it and highlights its resistors; the selected two-terminal path is drawn in its own layer above the nodes |
| v0.9.9 | T12 CalibreView now contains the extracted parasitic R/C; views created before v0.9.9 must be regenerated |
| v0.9.8 | The GitHub button moves to the far right of the top bar |
| v0.9.7 | T12 gains CALIBREVIEW using the PDK iCellmap; the top bar links to the GitHub repository |
| v0.9.6 | View plans widens to `min(1440px, 96vw)`; headers drop the word "size" |
| v0.9.5 | View plans shows the reduced netlist size next to the plan size |
| v0.9.4 | GDS and CDL export resolve relative `cds.lib` DEFINE/INCLUDE paths before relocating the file |
| v0.9.3 | Coupling partners per victim net (`--kcc`) default to 20; `moderate` reduces negative-resistance nets with signed Kron instead of keeping them whole |
| v0.9.1 | RC dialog, CLI and job API gain a precision preset (`conservative` / `moderate` / `liberal`); negative-resistance nets are kept by default and TICER pruning is off, so `moderate` costs 3.18 MB where the old size-first netlist was 0.74 MB; see [RC reduction](reduction.md) §1.1 |
| v0.8.7 | The top bar shows the web service's resident memory (refreshed every 5 s) and a Restart button that calls `pex88 restart`; see [Local HTTP API](api.md) for the current restart behavior |
| v0.8.0 | Backend selection and deck templates move into technology profiles: `backend_flavor`, `deck_family`, external `${...}` templates for GF45 LVS/StarRC, and schema validation |
| v0.7.15 | RC topology shows the layout background by default |
| v0.7.14 | RC results no longer clips the Coupling C KPI; Top nets adds a Ground C ranking and keeps one decimal on bar widths |
| v0.7.13 | Plans record their provenance (version, source hash, corner/temperature), partial-net counts, timing, worker and coupling statistics; TICER error is marked not measured; View plans shows version/corner and a Details dialog |
| v0.7.12 | TICER input limit raised to 100,000 nodes; nets above 10,000 nodes first fold degree-2 series nodes, so large ground grids such as VSS are reduced instead of skipped |
| v0.7.11 | View plans puts Apply and Delete together in a right-aligned action column; a successful job records the svdb file count and size before the automatic cleanup and shows both in View details |
| v0.7.10 | The RC dialog re-enables Generate plan after an option change mid-run; the job list ships a slim payload; View details loads stage times, CPU counts and the failure excerpt asynchronously |
| v0.7.9 | TICER elimination keeps its order in a lazy heap: a 10k-node net drops from 56 s to 0.2 s with identical reductions |
| v0.7.8 | View details parses the run log in one pass and caches the summary, so repeat opens are near-instant; plan Auto no longer halves itself on load average |
| v0.7.7 | Plan generation uses a worker-process pool (Web `Processes`, CLI `--processes`); the job list shows the latest 40 with Show all and polls slower when idle; View details loads its size totals asynchronously and caches them |
| v0.7.6 | GF22/GF45 netlists written to the task root are moved into `out/`, so v2 jobs no longer fail with "netlist was not produced" |
| v0.7.5 | Configure LVS gains an LVS FILTER field, so Web jobs can filter layout devices that are missing from the CDL (the GF22 bgr example needs `egncap OPEN`) |
| v0.7.4 | GDS + CDL file mode confirms power/ground auto-detection in a dialog, matching the library flow |
| v0.7.3 | GF45 jobs dispatch to the StarRC backend again; GDS / CDL / Output root gain Browse buttons |
| v0.7.2 | Account-level technology visibility (`access.yaml`); `pex88 config check` validates profiles, tools and versions |
| v0.7.1 | Host profiles for pexhost/buildhost; tool paths, environment and optional shell hook come from the host profile |
| v0.6.43 | View details labels the removed svdb row `auto-deleted` |
| v0.6.42 | Netlist size shows the reduced DSPF size already in the plan preview; View plans marks a plan that produced a view as green `done` |
| v0.6.41 | Changing Algorithm or Ground net rebuilds the plan even when KCC stays the same, so every manual plan is cached and listed in View plans |
| v0.6.40 | The RC dialog's default view name follows KCC / Algorithm / Ground net until it is edited by hand |
| v0.6.39 | Records from before v0.6.38 expose a StarRC `.spf` as `outputs.netlist`, so their RC buttons work too |
| v0.6.38 | GF45 jobs expose `outputs.netlist`, so RC buttons and auto plan work; the viewer reads `out/`; auto plan retries three times before it reports failed |
| v0.6.37 | Failed jobs stop the striped progress animation; GF45 StarRC finds query outputs again; failure diagnosis is English-only |
| v0.6.36 | One task layout for all technologies (GF45/GF22 join v2); Create post-view follows `out/`; View plans drops the Source column; per-technology capabilities are config data |
| v0.6.35 | Documentation and packaging: clickable docs map, usage-path nav order, Quick Start RC section, `tools/package.sh` |
| v0.6.34 | Release tooling only: docs freshness check before packaging; no runtime change |
| v0.6.33 | Outputs heading shows `Outputs (N files · X MB)`; shared problem library 3.1.0 adds `calibre_rule_compile` |
| v0.6.32 | Task directory v2 for T28/T12; successful jobs delete svdb, gzip the log, remove empty `sim/`; 329 historical rule copies replaced by links |
| v0.6.31 | Deleting a plan cache also drops the in-memory done task, so regenerating writes a new cache |
| v0.6.30 | Netlist size KPI; View plans dialog; plan cache records created/elapsed |
| v0.6.29 | Automatic default schrc plan after DSPF jobs; CLI `--auto-schrc-plan` |
| v0.6.26 | New schrc view naming and field-by-field overwrite comparison |
| v0.6.25 | T28/T12 rules staged as links, not copies |

## 2. Migration notes

### Task directory v2 (v0.6.32; every technology from v0.6.36)

New jobs use:

```text
in/ pdk/ decks/ lvs/ out/ reduction/ logs/
```

Old jobs keep the flat layout; PEX88 reads both. From v0.6.36 GF45 and GF22 use it too. If you have scripts that
assume `<task>/lvs.report` or `<task>/<cell>.dspf`, update them to try
`<task>/lvs/lvs.report` and `<task>/out/<cell>.dspf` first, or read the job
record's `outputs.netlist`.

### Uniform layout for GF45/GF22 (v0.6.36)

GF45 now writes StarRC products to `out/` (`<cell>.spf`, `.cc`, `.star_sum`,
`.spice`, `postsim.scs`), the LVS report, summary and `query_output_StarRC/`
to `lvs/`, and its generated command files to `decks/`. Existing task
directories are not moved; PEX88 reads both layouts.

### Create post-view fix (v0.6.36)

View creation used to look only at `<task>/<cell>.dspf`, so v2 jobs failed
with `No DSPF netlist found`. It now follows `outputs.netlist` and
`<task>/out/`. Upgrade and retry; no re-extraction is needed.

### svdb deletion (v0.6.32)

Successful jobs no longer keep `lvs/svdb`. Use a failed job for Calibre RVE
debugging, or re-run the job. View details shows `auto-deleted`.

### Gzipped log (v0.6.32)

`logs/run.log` becomes `run.log.gz` after success. `pex88 log`, View details
and the failure parser read it transparently; external scripts must handle
the `.gz` name.

### Problem library 3.1.0 (v0.6.33)

`calibre_rule_compile` covers Calibre rule compilation and missing INCLUDE
files. Historical summaries keep their old classification.

### Problem library 3.2.0 (v0.8.6)

Four causes came out of the 2026-12-10 triage, and `power_ground_missing` now
also matches the `POWER_NETS not found ...` line from the CDL check:

- `starrc_command_failed` - StarXtract exited non-zero.
- `netlist_not_written` - extraction finished but the DSPF was not produced.
- `lvs_failed_generic` - LVS failed without a named rule error.
- `profile_deck_missing` - the technology profile has no deck for the request.

Historical summaries keep their classification; the new causes apply to jobs
that finish after the upgrade.

## 3. Checking the running version

```bash
pex88 --version
curl -sI http://127.0.0.1:8901/ | grep Server
```

The Web footer and `pex88 status` show the same version.
