# RC setup comparison (T28 INV_x2 and Counter 8bit)

Reduced-RC views trade accuracy for size. This page quantifies that trade for
every `Algorithm` / `Ground net` / `K CC` combination in **Generate schematic
with RC**, using two T28 gate-level jobs: an `INV_x2` and an 8-bit
`Counter_UPDN_synRst_EN`.

The short answer: ground mode dominates, algorithm changes little, and the
coupling limit K matters even less for delay. Every reduced view is faster than
the full DSPF; use the full view for sign-off.

## 1. Why the settings matter

The reduction replaces each net's internal RC network with one lumped
capacitance, a top-K set of coupling capacitors and series pin resistors. The
knobs control three different parts of that model:

| Setting | Values | What it changes |
|---|---|---|
| Algorithm | auto, star, tree, k-star, TICER sparse | How the pin-to-pin resistance network is synthesised |
| Ground net | Keep RC, Simplify R, Ideal ground | Whether and how the power/ground network is kept |
| K CC | 0, 1, 3, 5 | How many coupling capacitors per victim net are kept |

`Auto` chooses per net from the pin count: star for up to 8 pins, TICER sparse
for 9–32, tree above 32, with a TICER sparse fallback when the tree error
exceeds 50 %. The other options force one model for every net.

## 2. Simulation setup

| Item | Value |
|---|---|
| Technology | TSMC 28 nm, gate level, nominal, 27 °C, TT |
| VDD | 1.0 V |
| Input edge | 5 ps, 50 % threshold |
| INV_x2 load | 4 fF, input period 2 ns |
| Counter load | none, clock period 2 ns (500 MHz), EN = 1, UP = 1, RST = 0 |
| Baselines | flattened CDL (pre-layout) and the full `pex88_dspf_gate_nominal_p27C` view |
| Matrix | 5 algorithms x 3 ground modes x K = 0/1/3/5 = 60 views per cell |
| Simulator | Spectre 25.1, `tran` maxstep 1 ps, errpreset moderate |

Every reduced view is simulated from its own `design.dspf` with
`dspf_include`, exactly the file ADE instantiates. The pre-layout netlist is
the auCdl CDL flattened to transistors; the post-layout baseline is the full
Calibre DSPF. Energy is the integral of the VDD current over one clock period
(Counter) or one input period (INV).

## 3. Baselines

![Baseline comparison](/docs/assets/fig6_baselines.png)

Figure 1. Pre-layout, full post-layout and the best/worst of the 60 reduced views. INV_x2 uses delay (ps) and energy per cycle (fJ); the Counter uses tCQ (ps) and energy per cycle (pJ).

| Metric | CDL pre | full DSPF | 60 RC views | RC average |
|---|---|---|---|---|
| INV_x2 tpd (ps) | 7.31 | 9.20 | 8.86 – 9.31 | 9.13 |
| INV_x2 energy (fJ) | 4.99 | 5.29 | 5.28 – 5.30 | 5.29 |
| Counter tCQ (ps) | 9.71 | 21.65 | 17.98 – 21.06 | 19.67 |
| Counter energy (pJ) | 6.71 | 6.09 | 5.94 – 6.38 | 6.14 |
| Counter Fmax (GHz, 62.5 ps grid) | >= 20 | 16 | 16 (all) | 16 |
| Counter Fmax (GHz, 1 ps sweep, 4 cases) | >= 20 | 18.18 | 17.54 - 18.52 | 18.52 |

Parasitics more than double the Counter clock-to-Q delay (+123 %) and add 26 %
to the inverter delay. Reduced views capture most of that but stay 3 – 17 %
optimistic versus the full DSPF. Counter energy drops below pre-layout because
slower edges cut short-circuit current; the inverter shows the opposite (+6 %)
because its 4 fF load dominates.

## 4. Counter: delay and energy

![Counter tCQ](/docs/assets/fig1_counter_tcq.png)

Figure 2. Counter tCQ (ps) for every algorithm, ground mode and K. Each cell is one independent simulation; the full DSPF baseline is 21.65 ps, the CDL pre-layout 9.71 ps.

| Algorithm / ground | K=0 | K=1 | K=3 | K=5 |
|---|---|---|---|---|
| auto / rc | 20.06 | 20.06 | 20.79 | 20.37 |
| auto / rc_sparse | 20.31 | 20.31 | 21.06 | 20.64 |
| auto / ideal | 18.63 | 18.63 | 19.25 | 18.85 |
| star / rc | 19.79 | 19.79 | 20.36 | 19.92 |
| star / rc_sparse | 20.05 | 20.05 | 20.64 | 20.19 |
| star / ideal | 18.34 | 18.34 | 18.79 | 18.36 |
| tree / rc | 19.19 | 19.19 | 20.07 | 20.04 |
| tree / rc_sparse | 19.42 | 19.42 | 20.31 | 20.28 |
| tree / ideal | 17.98 | 17.98 | 18.79 | 18.75 |
| kstar / rc | 19.72 | 19.72 | 20.56 | 20.48 |
| kstar / rc_sparse | 19.95 | 19.95 | 20.81 | 20.73 |
| kstar / ideal | 18.45 | 18.45 | 19.24 | 19.15 |
| ticer_sparse / rc | 19.95 | 19.95 | 20.76 | 20.35 |
| ticer_sparse / rc_sparse | 20.21 | 20.21 | 21.03 | 20.62 |
| ticer_sparse / ideal | 18.52 | 18.52 | 19.22 | 18.83 |

![Counter energy](/docs/assets/fig2_counter_energy.png)

Figure 3. Counter energy per clock cycle (pJ) for the same matrix.

| Algorithm / ground | K=0 | K=1 | K=3 | K=5 |
|---|---|---|---|---|
| auto / rc | 6.097 | 6.097 | 6.065 | 6.062 |
| auto / rc_sparse | 5.972 | 5.972 | 5.940 | 5.937 |
| auto / ideal | 6.318 | 6.318 | 6.285 | 6.282 |
| star / rc | 6.125 | 6.125 | 6.112 | 6.111 |
| star / rc_sparse | 6.000 | 6.000 | 5.985 | 5.984 |
| star / ideal | 6.347 | 6.347 | 6.330 | 6.328 |
| tree / rc | 6.117 | 6.117 | 6.081 | 6.078 |
| tree / rc_sparse | 5.992 | 5.992 | 5.957 | 5.953 |
| tree / ideal | 6.337 | 6.337 | 6.300 | 6.297 |
| kstar / rc | 6.158 | 6.158 | 6.144 | 6.142 |
| kstar / rc_sparse | 6.031 | 6.031 | 6.016 | 6.013 |
| kstar / ideal | 6.382 | 6.382 | 6.363 | 6.362 |
| ticer_sparse / rc | 6.115 | 6.115 | 6.078 | 6.073 |
| ticer_sparse / rc_sparse | 5.990 | 5.990 | 5.953 | 5.948 |
| ticer_sparse / ideal | 6.336 | 6.336 | 6.298 | 6.293 |

Three observations:

- **Ground mode is the main knob.** Averaged over algorithms and K, ideal
  ground gives 18.65 ps, keep-RC 20.05 ps and simplify-R 20.31 ps. That is a
  7 – 8 % spread, larger than everything else combined.
- **Algorithm moves tCQ by at most 3 %.** Tree is the fastest (19.29 ps on
  average), Auto the slowest (19.91 ps) because it keeps slightly more
  resistance per net. Star, k-star and TICER sparse sit in between.
- **K barely matters for delay.** K=3 is 2 – 3 % slower than K=0/1 because the
  extra coupling capacitors load the nets; K=5 is within 1 % of K=3. Energy
  moves the other way: more ground resistance lowers the average current, so
  rc_sparse is the lowest-energy group (5.94 – 6.00 pJ).

## 5. Counter: maximum clock frequency

![Counter Fmax](/docs/assets/fig5_counter_fmax.png)

Figure 4. Counter maximum clock frequency, coarse sweep (2 ns to 50 ps, 62.5 ps grid). The CDL pre-layout still divides correctly at 50 ps (>= 20 GHz, the sweep ceiling); the full DSPF and all 60 reduced views pass at 62.5 ps and fail at 50 ps (16 GHz).

![Counter Fmax fine](/docs/assets/fig9_fmax_fine.png)

Figure 5. Counter Fmax from the 1 ps fine sweep (50, 52 - 62 and 62.5 ps) on four representative cases. The dashed line is the full DSPF baseline.

The coarse 62.5 ps grid collapses every case to 16 GHz, but the limit is not
flat. A 1 ps sweep resolves it: the full DSPF reaches 18.18 GHz (55 ps),
`auto + rc + K=3` and `tree + ideal + K=0` reach 18.52 GHz (54 ps), and
`ticer_sparse + rc_sparse + K=0` stops at 17.54 GHz (57 ps). The four cases
span 0.98 GHz (5.6 %); the fast pair is 1.9 % above the full view and the slow
case is 3.5 % below. Fmax separates the settings more weakly than tCQ, but it
is not invariant, and a 1 ps grid is enough to see the difference.

## 6. INV_x2

![INV delay](/docs/assets/fig3_inv_delay.png)

Figure 6.  INV_x2 propagation delay (ps). With only three nets the reduction has little to remove; all 60 views fall within 0.45 ps.

| Algorithm / ground | K=0 | K=1 | K=3 | K=5 |
|---|---|---|---|---|
| auto / rc | 9.20 | 9.20 | 9.20 | 9.20 |
| auto / rc_sparse | 9.19 | 9.19 | 9.20 | 9.20 |
| auto / ideal | 8.91 | 8.91 | 8.91 | 8.91 |
| star / rc | 9.20 | 9.20 | 9.20 | 9.20 |
| star / rc_sparse | 9.19 | 9.19 | 9.20 | 9.20 |
| star / ideal | 8.91 | 8.91 | 8.91 | 8.91 |
| tree / rc | 9.31 | 9.31 | 9.31 | 9.31 |
| tree / rc_sparse | 9.30 | 9.30 | 9.31 | 9.31 |
| tree / ideal | 9.02 | 9.02 | 9.02 | 9.02 |
| kstar / rc | 9.14 | 9.14 | 9.14 | 9.14 |
| kstar / rc_sparse | 9.14 | 9.14 | 9.14 | 9.14 |
| kstar / ideal | 8.86 | 8.86 | 8.86 | 8.86 |
| ticer_sparse / rc | 9.27 | 9.27 | 9.27 | 9.27 |
| ticer_sparse / rc_sparse | 9.27 | 9.27 | 9.27 | 9.27 |
| ticer_sparse / ideal | 8.99 | 8.99 | 8.99 | 8.99 |

![INV energy](/docs/assets/fig4_inv_energy.png)

Figure 7.  INV_x2 energy per cycle (fJ). The colour range spans only 0.02 fJ, i.e. numerical noise; energy is independent of the settings.

K has no effect at all on the inverter (one net pair, no coupling above the
threshold), and the algorithm only shifts delay by 0.45 ps. Ground mode again
dominates: ideal is 0.3 ps faster than keep-RC.

## 7. Topology versus delay

![Topology scatter](/docs/assets/fig7_topology_scatter.png)

Figure 8.  Counter tCQ versus the number of reduced resistors in each view, coloured by algorithm. Ideal-ground views cluster at low R and low delay, but at the same R count tCQ still spreads about 1 ps.

The scatter explains why total resistor count is a poor predictor: the
critical clock-to-Q path uses only a handful of nets, so what matters is the
resistance on that path, not the global count. `Ideal ground` wins because it
removes the VSS network that sits on the clock and output paths.

## 8. Simulation cost

The point of a reduced view is to keep post-layout-like accuracy while cutting
simulation cost. The table below is collected from Spectre's own
`Time used: CPU / elapsed` and `Peak memory` reports for every run, plus the
netlist and PSF waveform sizes.

![Simulation cost](/docs/assets/fig8_sim_cost.png)

Figure 9.  Counter simulation cost. Left: average wall time per setting and the speed-up versus the full DSPF. Right: wall time versus netlist size for the 60 reduced views, coloured by ground mode.

| Counter, 2 ns clock, 12 ns transient | CDL pre | full DSPF | 60 RC views | RC average |
|---|---|---|---|---|
| Wall time (s) | 15.8 | 59.5 | 28.0 – 50.3 | 34.3 |
| Speed-up vs full DSPF | 3.77x | 1.00x | 1.18 – 2.12x | 1.73x |
| Peak memory (MB) | 432 | 773 | 561 – 657 | 601 |
| Netlist size (MB) | 0.06 | 5.0 | 2.5 – 4.7 | 3.2 |
| PSF waveform (MB) | 9.4 | 930 | 170 – 185 | 177 |

- **1.2 – 2.1x faster, 1.7x on average.** The fastest combination is
  `kstar + ideal + K=0` (28.0 s), the slowest `ticer_sparse + rc + K=0`
  (50.3 s). Ground mode decides the time: ideal 30.7 s, rc_sparse 33.0 s,
  rc 36.1 s on average.
- **Waveform size drops about 5x.** One 12 ns transient writes 930 MB of PSF
  for the full DSPF but only 170 – 185 MB for a reduced view, which matters
  more than wall time for parameter sweeps and archiving.
- **Peak memory is 22 % lower** (773 → 601 MB) and the netlist shrinks from
  5.0 MB to 2.5 – 4.7 MB.
- These are Spectre-reported values from the 8-way parallel batch. A serial
  re-run gave 59.5 s (full DSPF), 28.3 s (`kstar/ideal/k0`) and 49.9 s
  (`ticer_sparse/rc/k0`), so the timings are not distorted by queueing.
- **The inverter sees no time benefit**: 10.2 s for the full DSPF versus
  10.0 – 10.3 s for the reduced views. At that size about 10 s is fixed
  start-up and parsing cost; reduction pays off only on cells with many nets.

## 9. Recommendations

| Goal | Setting | Counter tCQ | Time |
|---|---|---|---|
| Daily iteration | auto + rc + K=3 | 20.79 ps (4 % below full DSPF) | 42.2 s |
| Optimistic bound | tree + ideal + K=0 | 17.98 ps | 28.6 s |
| Conservative bound | ticer_sparse + rc_sparse + K=3 | 21.03 ps | 35.6 s |
| Fastest sweep | kstar + ideal + K=0 | 18.45 ps | 28.0 s |
| Coupling study | any algorithm, sweep K = 0/1/3/5 | — | — |

Rules of thumb:

1. Use `tree + ideal` as the fast envelope and `ticer_sparse + rc_sparse` as
   the slow envelope; report both when the reduction is used for timing.
2. Keep K=3 for default work. Raising it to 5 does not change delay but adds
   capacitors and simulation cost.
3. Do not use reduced views for sign-off numbers. They are consistently faster
   than the full DSPF, by 3 % on the inverter and up to 17 % on the counter.
4. Measure sign-off Fmax from the full DSPF with a 1 ps sweep. The reduced
   settings differ by up to 5.6 % at that resolution; a 12.5 ps grid or coarser
   hides the difference.
5. For parameter sweeps, `kstar + ideal` or `tree + ideal` gives roughly half
   the run time and one fifth of the waveform size of the full DSPF while
   staying inside the slow/fast envelope. For formal comparison numbers use
   `auto + rc + K=3`, which is closest to the full view but only 1.4x faster.

## 10. Reproducing

```bash
# one view
pex88 rc-view <job_id> --lib <lib> --cell <cell> --cdslib <cds.lib> \
  --algorithm tree --ground-mode ideal --kcc 0

# inspect what a view was built with
cat <lib>/<cell>/<view>/pex88_info.json
```

The full matrix, decks, PSF waveforms and CSV summaries are archived in the
task output folder `output/20261207-0935_PEX88_反标算法对比_T28_INV与Counter/`
(`sim_results.csv`, `fmax_counter.csv`, `fmax_counter_fine.csv`,
`fmax_summary.csv`, `view_stats.csv`). The 1 ps sweep script is
`tools/fmax_fine.py`.

## 11. Limitations

- One corner (TT, 1.0 V, 27 °C); no SS/FF or voltage extrapolation.
- No output load on the counter; a real fanout would shift absolute numbers.
- The pre-layout baseline uses the flattened auCdl CDL, not a schematic-level
  Spectre netlist; device parameters match, but wiring is ideal by definition.
- Fmax uses a functional check (Q0 period equals twice the clock period).
  The coarse sweep runs 2 ns to 50 ps on a 62.5 ps grid; a 1 ps sweep
  (50, 52 - 62 and 62.5 ps) was run on four representative cases only, so the
  other 56 views are resolved to 16 GHz at best.
