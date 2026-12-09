# Contributing to PEX88

## Before you start

PEX88 runs commercial extraction tools (Calibre, StarRC) against commercial
PDKs. Those are **not** part of this repository and cannot be added to it: never
commit a PDK file, a licence file, a deck generated from a vendor deck, or a
netlist produced from a real design. Use a small synthetic cell when you need
an end-to-end check.

Never commit:

- `~/.pex88/token` or any other credential;
- `config/access.yaml` with real account names - use
  `config/access.yaml.example`;
- absolute paths from a specific machine - write `/path/to/pdk` or use a
  placeholder in the example, and let `config/technologies/*.yaml` hold the
  real one.

## Running the tests

```bash
python3 -m pytest tests -q
```

The suite is standard-library only; there is no virtualenv to create. Tests must
not touch the network, a real PDK or a real job directory. Anything that needs
Calibre belongs in a manual smoke run, not in `tests/`.

`tools/prepackage_check.sh` runs the same suite plus the documentation build,
version consistency and line-ending checks. Run it before opening a pull
request:

```bash
bash tools/prepackage_check.sh
```

## Code layout

| Path | Responsibility |
|---|---|
| `pex88/core.py` | the GF45 (StarRC) flow |
| `pex88/backends/calibre.py` | T28 / T12 / GF22 flows |
| `pex88/profile.py`, `pex88/technologies.py` | profiles, path resolution, validation |
| `pex88/jobs.py` | queue, persistence, stage bookkeeping |
| `pex88/web.py` | HTTP API and the single-page UI |
| `pex88/views.py` | OA view creation, post-sim views, annotate-back |
| `pex88/reduction/` | RC reduction and schematic generation |
| `pex88/netcompare.py` | structural comparison of two netlists |
| `pex88/backup.py` | pre-write snapshots of configuration and state |

## Adding a technology

1. Copy `config/technologies/t28.yaml` and change `backend_flavor`,
   `deck_family`, `settings`, `corners` and the temperature defaults.
2. If the flow needs a new command family, extend
   `pex88/backends/calibre.py`; do not branch on the technology id.
3. Add the id to the host profile's `enabled_technologies`.
4. Add a test that renders the deck and checks the command line, the way
   `tests/test_decks.py` does.

## Style

- Standard library only. No new runtime dependency without discussing it first.
- User-visible strings in the UI and CLI are English; `docs/zh/` carries the
  Chinese manual.
- Every write to a JSON state file goes through `atomic_write_json()`; every
  user-facing error carries an actionable next step.
- Keep a change focused. A behaviour change and a refactor in the same commit
  make the review harder than it needs to be.

## Reporting a problem

Include the job id, the stage it stopped in, and the last 50 lines of
`<task>/logs/run.log`. If the failure is reproducible, add the failing fragment
to `tests/` as a small synthetic case - that is what turns a one-off report into
a fixed bug.
