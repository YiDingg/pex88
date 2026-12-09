# Batch Extraction

`pex88 batch` turns a cell list, a corner list, a format list and a level list
into one job per combination. It is the fastest way to characterise a standard
cell library or compare corners.

## 1. Matrix

The matrix is the Cartesian product:

```text
cells × corners × formats × levels
```

Items default to the technology's default when omitted. The default limit is
64 jobs; a larger matrix is refused unless you split it or raise `--limit`
deliberately.

## 2. Cell list

```bash
--cells INV_X2,NAND2_X1
# or
--cells-file cells.txt
```

`cells.txt` has one cell per line; blank lines and `#` comments are ignored.
Use the same library and cds.lib for every cell.

## 3. Dry run first

```bash
pex88 batch --technology t28 \
  --lib MyLib --cdslib /work/<user>/cds.lib \
  --cells-file cells.txt --corners nominal \
  --formats dspf --levels gate --dry-run --json
```

The dry run prints the expanded matrix and submits nothing. Check the cell
names, corner names and formats before a real run.

## 4. Submit

```bash
pex88 batch --technology t12 \
  --lib MyLib --cdslib /work/<user>/cds.lib \
  --cells-file cells.txt --corners typical,rcworst \
  --formats dspf --levels tran \
  --power-nets "VDD VSS" --threads 16 \
  --auto-schrc-plan --json
```

Each job gets its own task directory under the technology's output root. The
command returns after submitting; use `pex88 list` or the Web page to watch
progress.

## 5. Monitoring

```bash
pex88 list --json
pex88 status <job_id>
pex88 log <job_id> -f
```

The page shows the same jobs with progress, ETA and per-stage CPU. A failed
job writes a summary to the shared problem library; `pex88 triage` groups them.

## 6. Outputs and views

- DSPF jobs can be opened with **View RC results**.
- `--auto-schrc-plan` builds the default RC plan for every DSPF job, so the
  plan is ready when the matrix finishes.
- `pex88 rc-view-batch` creates reduced-RC views for several jobs of the same
  cell, typically one per corner.

## 7. Practical advice

- Start with one cell and one corner; check LVS and the DSPF before expanding.
- Keep the matrix under the 64-job limit; split by corner or format instead of
  queueing hundreds of jobs.
- Use `--threads` per job, not a huge value for every job; the queue already
  runs several jobs in parallel.
- If a cell fails, fix it and re-submit only that cell; do not rerun the whole
  matrix.
