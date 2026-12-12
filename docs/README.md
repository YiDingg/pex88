# PEX88 Documentation

PEX88 is a multi-process parasitic extraction workbench for the lab EDA server.
It exports GDS/CDL from Virtuoso libraries, runs LVS, extracts RC networks, and
creates post-sim views for four technologies from one Web UI, one CLI, and one
Virtuoso menu.

## Supported technologies

| Technology | Backend | Formats | Levels |
|---|---|---|---|
| GF45 (45spclo) | StarRC | DSPF | transistor |
| T28 (tsmcN28) | Calibre xRC | DSPF / SPECTRE / CALIBREVIEW | transistor / gate |
| T12 (tsmcN12) | Calibre xACT | DSPF / SPECTRE / CALIBREVIEW | transistor / gate |
| GF22 (cmos22fdsoi) | Calibre xACT | DSPF / SPECTRE / CALIBREVIEW | transistor |

## Entry points

- **Web UI**: one local service per account, token protected. Run `pex88 url` to
  print the address.
- **CLI**: `pex88 run`, `pex88 batch`, `pex88 status`, `pex88 restart`, and
  related commands.
- **Virtuoso menu**: load `skill/pex88_menu.il` in the CIW; the menu reads the
  current cell and opens a prefilled page.

## Parasitic viewer

Completed jobs whose output is DSPF/SPF get a **View RC results** button on the
job card. It opens a read-only analysis of the extracted network:

- overview KPIs, top-net ranking, and a capacitance–resistance scatter;
- a searchable/sortable net table with CSV export;
- coupling pairs and a top-net coupling matrix;
- a per-net drawer with C split, R path, coupling partners, RC topology and
  a two-terminal resistance readout.

The viewer reads the DSPF/SPF only. SPECTRE and CALIBREVIEW jobs do not keep a
DSPF sidecar in the current flow, so the button is hidden for them; re-run the
job with Format = DSPF if you need the parasitic view.

## Documentation map

Start here:

- **[Quick Start](quickstart.md)**: install this account, start the service, run the first job.
- **[CLI Reference](cli.md)**: every command and its key options.
- **[Task Directory and Outputs](outputs.md)**: where every file goes and what survives.

Daily work:

- **[Batch Extraction](batch.md)**: cell × corner × format × level matrices.
- **[Post-sim Views](postsim.md)**: DSPF/SPECTRE/CALIBREVIEW views, naming and ADE use.
- **[Parasitic Viewer](parasitics.md)**: RC overview, coupling, topology and CSV export.
- **[RC Reduction](reduction.md)**: plan options, cache, reduced netlist and OA view.
- **[Technologies and Limits](technologies.md)**: formats, levels, corners and per-technology differences.

Diagnosis and operation:

- **[Help](help.md)**: symptom → where to look (the troubleshooting index).
- **[Failure Triage and the Shared Problem Library](problem-library.md)**: `triage`, `help`, privacy.
- **[Administration and Shared Deployment](admin.md)**: install, ACL, upgrade, rollback.
- **[Release Notes and Migration](release-notes.md)**: behavior changes that affect existing scripts.

Reference:

- **[Local HTTP API](api.md)**: endpoints for local automation.
- **[Glossary](glossary.md)**: PEX/DSPF/PHDB/xRC/schrc and the other terms.
- **[RC setup study](rc-setup.md)**: measured reduction settings for T28 INV and Counter.
- **[About](about.md)**: version, architecture, third-party tools, and license notes.

## Editing this documentation

Edit the Markdown files in `docs/`, then rebuild the bundle:

```bash
python tools/build_docs.py
```

The command writes `web/docs/docs.json`. The Web service only reads that JSON,
so the server does not need a Markdown package at runtime.

## Design principles

- The Web service binds `127.0.0.1` and uses a per-user token.
- Jobs are queued per account and written under `<out_root>/.pex88/jobs`.
- Site paths and PDK locations are configuration, not hard-coded logic.
- Every job keeps its inputs, decks, logs, and outputs in one task directory.
