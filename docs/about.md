# About PEX88

PEX88 is a multi-process parasitic extraction workbench built for the lab EDA
server. It provides one interface for four technologies and keeps the full job
history on disk.

## Version

The running version is shown in the page footer and in `pex88 status`. The
build date and source snapshot are recorded in the deployment notes.

## Architecture

```text
bin/pex88              CLI entry point
pex88/cli.py           run / batch / prepare / status / log / list / restart
pex88/web.py           local HTTP service and JSON API
pex88/jobs.py          queue, workers, job.json, rescan, cancel
pex88/technologies.py  technology table, corners, formats, levels, deck paths
pex88/core.py          GF45 StarRC flow
pex88/backends/        T28 / T12 / GF22 Calibre flows
pex88/export.py        GDS/CDL export from Virtuoso libraries
pex88/preflight.py     cds.lib, cell/view, and technology checks
pex88/views.py         post-sim views (DSPF, SPECTRE, CalibreView)
pex88/details.py       View details: steps, CPU, setup, outputs
pex88/parasitics/      DSPF/SPF parsing, net metrics, cache and viewer API
web/                   single-page UI
docs/                  this documentation
skill/                 Virtuoso menu and launcher
```

## Third-party tools

PEX88 drives installed EDA tools; it does not include them:

- Cadence Virtuoso / Spectre
- Siemens Calibre (xRC / xACT / LVS)
- Synopsys StarRC
- PDK decks provided by the technology vendor

Each tool and PDK keeps its own license and NDA. Do not redistribute deck
files, cellmaps, model files, or extracted design data.

## License

The PEX88 source is maintained by the lab. Add an explicit license file before
publishing the repository. Until then, treat it as internal software.

## Contact

YiDingg, dingyi233@mails.ucas.ac.cn

Additional contact details and the issue tracker will be added here later.
