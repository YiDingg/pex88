# Task Directory and Outputs

Every job owns one task directory. Keep it: it contains the inputs, the
generated decks, the logs and every extraction product needed to explain or
reproduce the result.

## 1. Location and name

```text
<out_root>/<YYYYMMDD-HHMMSS>-<serial>_<cell>/
```

`out_root` defaults to `/work/<user>/PEX88` and has one subdirectory per
technology (`GF45`, `T28`, `T12`, `GF22`). The job record is stored under
`<out_root>/.pex88/jobs/<job_id>/job.json`, not inside the task directory.

## 2. Layout v2 (all technologies; T28/T12 from v0.6.32, GF45/GF22 from v0.6.36)

```text
<job>/
├── in/          <cell>.gds, <cell>.cdl
├── pdk/         rules*, *.ptf, *.mipt, source.added, xcell, *mapping
├── decks/       lvs.deck, pex.deck; GF45: pex.lvs.cal, star.cmd, query.cmd
├── lvs/         lvs.report, lvs.report.ext, calibre_erc.*, svdb/ while running;
│                GF45: <cell>.lvs.report, lvs.summary, query_output_StarRC/
├── out/         <cell>.dspf / .spectre / .calibreview;
│                GF45: <cell>.spf, .cc, .star_sum, .spice, postsim.scs
├── reduction/   plan_<hash>.json.gz, reduced.dspf, reduction.csv, mapping.csv
├── logs/        run.log.gz after success; env.sh
└── DFM -> PDK   T12 only
```

Every new job uses this layout, whatever the technology. The presence of
`decks/` marks a v2 job. T12 keeps `DFM` at the task root
because `dfm_device` resolves `./DFM/variable_file` relative to the run
directory.

## 3. Legacy layout

Older jobs without the `decks/` marker retain the legacy flat layout:

```text
in/ logs/ sim/ svdb/ rules* DFM/ source.added xcell ...
lvs.deck pex.deck lvs.report <cell>.dspf
```

PEX88 detects both layouts; do not move files by hand unless you also update
the job record.

## 4. File guide

| Path | Meaning |
|---|---|
| `in/<cell>.gds`, `.cdl` | Inputs used by LVS/PEX |
| `decks/lvs.deck`, `pex.deck` | Job-specific copies with paths, corner and temperature applied |
| `pdk/rules` | Link to the PDK rule file (or a small rewritten copy on T12) |
| `lvs/lvs.report` | Calibre LVS comparison report |
| `out/<cell>.dspf` | Extracted parasitic netlist |
| `reduction/` | RC plans and reduced netlists |
| `logs/run.log.gz` | Full tool log after a successful job |
| `lvs/svdb` | Calibre LVS database; auto-deleted |

## 5. Successful-job cleanup

For the Calibre technologies (T28/T12/GF22), a successful job:

- deletes `lvs/svdb` (about 150 MB for T28);
- gzips `logs/run.log` to `run.log.gz`;
- removes an empty `sim/`;
- removes `.dspf2oa*` scratch directories.

A failed job keeps svdb and the plain log for diagnosis. View details shows
`auto-deleted` on the svdb row.

## 6. Copying and reusing

- To re-run with new settings, submit a new job and pass `--task-dir` pointing
  at the old task; PEX88 uses it as the source of GDS/CDL, not as the output.
- Do not run two jobs in one task directory: Calibre writes `svdb/` there and
  concurrent runs corrupt it.
- To inspect a job from another account, read its `job.json` and task
  directory; write actions need permission on that directory.

## 7. Job record fields

`job.json` under `<out_root>/.pex88/jobs/<job_id>/` keeps the parsed result in
`outputs`:

| Field | Meaning |
|---|---|
| `netlist` / `format` / `level` | Product path and the requested settings |
| `report` | LVS report path when one was produced |
| `extraction_mode` | Calibre's `PEX EXTRACTION MODE` line, for example `GATE-LEVEL` or `FLAT-(TRANSISTOR LEVEL)` |
| `warnings` | Human-readable warnings, including the xcell double-count notice |
| `xcell_hits` / `xcell_ack` | T28/T12 transistor jobs: matched devices and whether the user continued anyway |

View details shows the extraction mode and any matched xcell devices, so a later
reviewer can tell whether a netlist carries the double-count bias.
