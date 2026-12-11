# Help

## First places to look

- Job card → **View details** → Steps / Setup / Outputs.
- `<task>/logs/run.log` and the per-stage `logs/stage_*.log`.
- `<task>/lvs.report` for LVS errors.
- `pex88 triage` and `pex88 help <cause_id>` for known failure patterns.
- [Task Directory and Outputs](outputs.md) for every file a job keeps.

## Common problems

| Symptom | Likely cause | Action |
|---|---|---|
| Browser shows `unauthorized` | The caller's socket belongs to another account, or `peer_auth` is off | Open the address from the owning account's browser; otherwise paste the token at the browser prompt |
| Cannot open the page | Service not running or wrong port | `pex88 status`, `pex88 restart`, check `~/.pex88/run/web.pid` |
| Menu missing in Virtuoso | `pex88_menu.il` not loaded | In CIW: `load("/opt/pex88/current/skill/pex88_menu.il")` |
| Menu opens but Technology is wrong | Old menu without the Technology field | Reload the menu, or pick `auto` and let `/api/infer-tech` decide |
| Open folder reports `DISPLAY is not set` | Service started over SSH | v0.1.30+ finds the account's VNC socket; confirm `~/.Xauthority` exists |
| Preflight rejects the job | cds.lib DEFINE, cell/view, or `data.dm` tech mismatch | Read the message; fix the library or choose the right Technology |
| LVS INCORRECT | Pins, power/ground, or virtual connect | Inspect `lvs.report`; try `Configure LVS → POWER_GROUND_NETS` |
| `Source could not be read` (T28/T12) | CDL uses `rupolym` / `cfmom_2t` without `source.added` | The job should include `<task>/source.added`; check the CDL header |
| T12 output name has `_CCbest` / `_CCworst` | Calibre writes a corner suffix | PEX88 renames to `<cell>.<ext>`; check the task directory |
| SPECTRE view fails with `SFE-868` | `.spectre.pex` or `.pxi` missing | Recreate the view with v0.2.2+; companions are copied automatically |
| ADE instance has no terminals (`SFE-45`) | The instance was bound to a raw file, not a view | Bind it to the `pex88_dspf_*` or `pex88_spectre_*` view |
| DSPF post-sim waveform is wrong | Port order differs between CDL and DSPF | Recreate the view with v0.2.1+; DSPF ports are aligned to CDL |
| Job stuck in `queued` | Worker limit or a previous job holding a slot | `pex88 status`; wait or cancel the blocking job |
| Port already in use | An old manually started `serve` process | `pgrep -af "pex88.py serve"`, stop it, then `pex88 restart` |

## Parasitic viewer

See [Parasitic Viewer](parasitics.md) for the overview, net table, coupling
matrix, RC topology and CSV export.

## Schematic with RC

See [RC Reduction](reduction.md) for plan options, cache and outputs, and
[Post-sim Views](postsim.md) for view naming, overwrite and ADE use.

## Job progress

The percentage is exact at stage boundaries. Inside a long LVS or PEX step
Calibre does not print a usable percentage, so the bar keeps a solid part for
completed stages and adds a striped estimate for the current one. The text
reads `LVS · 62% · 2m 13s elapsed (~1m left)`. The estimate combines known
log milestones with the median duration of similar past jobs; treat it as an
ETA, not as a measured completion percentage.

## Logs and diagnostics

```bash
pex88 status
pex88 list
pex88 log <job_id>
pex88 triage
```

`~/.pex88/logs/web.log` is the service log. `~/.pex88/logs/launch.log` is the
Virtuoso menu launcher log. The task directory keeps everything a job used.

## Reset or repair an account

```bash
pex88 restart
pex88 url
```

If the token is lost, `pex88 url` regenerates it. Do not delete `~/.pex88`
unless you also want to lose the form memory and job index; task directories
under `out_root` are not removed.
