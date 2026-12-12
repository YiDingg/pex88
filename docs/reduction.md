# RC Reduction

RC reduction turns a large extracted DSPF into a smaller network that is fast
to simulate. PEX88 does not run a simulation; it builds the reduced netlist
and, optionally, an OA view.

## 1. Options

| Option | Default | Meaning |
|---|---|---|
| Algorithm | `auto` | `auto`, `star`, `tree`, `kstar`, `ticer_sparse`, `ticer` |
| Ground net | `rc` | `rc` Keep RC, `rc_sparse` Simplify R, `ideal` Ideal ground |
| Precision | `moderate` | `conservative` / `moderate` / `liberal`; see §1.1 |
| Top K CC | 20 | Coupling partners kept per victim net; weak partners carry most of the crosstalk error |
| Max nodes | 600 | Exact-reduction node limit; larger nets use TICER |
| Max R error | preset | Skip a net whose star/tree/k-star R error exceeds this fraction; an explicit value overrides the preset gate |
| Processes | Auto | Worker processes for the per-net reduction; Auto = min(8, CPUs, nets/8), capped by `plan_processes` |

### 1.1 Precision presets

| Preset | Star/tree gate | Negative resistors | TICER pruning | GF22 bgr.dspf |
|---|---:|---|---|---:|
| `conservative` | 5 % | kept, net skipped | off | 3.20 MB, AC 4.1 % |
| `moderate` (default) | 25 % | signed TICER | degree 6 | 0.80 MB, AC 4.7 % |
| `liberal` | 50 % | dropped (warning) | degree 6 | 0.80 MB, AC 4.7 % |

`moderate` runs Kron elimination with signed conductances on nets that contain
negative resistors, so those nets are reduced instead of kept whole; the
terminal DC matrix is preserved and negative elements stay in the output where
they survive elimination. Coupling partners default to 20 per victim: on GF22
bgr.dspf, keeping 3 partners leaves 16.4 % AC error while 20 partners leave
4.7 % at a cost of 60 kB. `liberal` drops negative resistors first and lands on
almost the same netlist, so it is only useful as a warn-and-continue mode.
A non-default preset is written into the plan warnings and into the default
view name (`pex88_schrc_c_...` / `pex88_schrc_l_...`).

`auto` chooses by pin count and falls back to TICER sparse when the tree
error exceeds 50 %. Large nets are eliminated low-degree first; the order
is kept in a lazy heap, so a 10k-node net such as a supply grid takes well
under a second.

## 2. Web flow

1. Open **Generate schematic with RC** on a completed DSPF/SPF job.
2. Click **Generate plan**. Plan generation runs in a separate process, so the page keeps responding while the pool works. Closing the dialog does not stop the backend.
3. Review the plan: processed/skipped nets, Cg, CC pairs, pin R, star-fit
   error, source → reduced node/R/C/RC values.
4. Adjust options and generate again if needed.
5. Click **Generate schematic with RC** to write the reduced netlist and OA
   view.

**View plans** lists every cached plan for the job with its PEX88 version,
corner/temperature, plan-cache size (`Plan`) and the size of the reduced
DSPF it writes (`Netlist`); **Details** opens the full metadata (source hash,
timing, worker count, coupling coverage, pre-merge stats, skipped reasons).
**Apply** loads its settings, **Delete** removes the cache after confirmation. A plan that has
already produced a view is green **done** (hover shows the view name and
time); the state is kept in `<task>/reduction/applied.json` and dropped when
the plan cache is deleted.

## 3. Plan cache

Each job/option combination is cached as:

```text
<task>/reduction/plan_<hash>.json.gz
```

The cache records creation time, elapsed time, totals and source size. It is
reused after a Web restart; changing the DSPF or options rebuilds it. The
default **Generate schrc plan with default setup** option (Auto / Keep RC /
K=3 / 600 nodes / 25 %) runs automatically after a DSPF job.

## 4. Outputs

Under `<task>/reduction/`:

| File | Content |
|---|---|
| `reduced.dspf` | Reduced netlist, same device section, unreduced nets kept |
| `reduction.json` | Full plan, options and per-net details |
| `reduction.csv` | One row per net |
| `mapping.csv` | Source → reduced node mapping |

`rc-view` adds `design.dspf` and an OA DSPF view. The reduced view is complete
and can be instantiated in ADE.

## 5. Accuracy and limits

- The reduced view is **optimistic by about 3–17 %** on tCQ versus a full
  post-layout simulation; use it for iteration and relative comparison.
- Sign-off uses the full extracted DSPF, not the reduced view.
- A net is skipped when its star-fit R error exceeds the gate; it stays in the
  reduced DSPF unreduced.
- INV-sized cells may show no runtime benefit because the fixed simulator
  startup dominates.
- The measured setting comparison is in [RC setup](rc-setup.md).

## 6. CLI

```bash
pex88 reduce <job_id> --kcc 20 --max-nodes 600 --processes 0   # 0 = auto
pex88 rc-view <job_id> --lib MyLib --cell INV_X2 --cdslib /path/cds.lib
pex88 rc-view-batch --jobs id1,id2 --lib MyLib --cell INV_X2 --cdslib /path/cds.lib
```

`reduce` writes only the reduction artifacts; `rc-view` additionally creates
the OA view.
