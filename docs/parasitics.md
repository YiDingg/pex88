# Parasitic Viewer

Completed DSPF/SPF jobs get a **View RC results** button. The viewer is
read-only: it parses the extracted netlist and never changes the job.

## 1. Availability

The button appears when the job is done and the output is DSPF or SPF.
SPECTRE and CALIBREVIEW jobs do not keep a DSPF sidecar in the current flow;
re-run with Format = DSPF if you need the viewer.

## 2. Overview

The overview shows total and coupled capacitance, R and C element counts,
the top nets and a capacitance–resistance scatter. Coupling percentage is the
share of total capacitance that is net-to-net coupling; a very high value with
almost no ground capacitance usually means the substrate/shared net is being
counted as a coupling partner.

## 3. Nets and coupling

- The net table is searchable and sortable, and exports to CSV.
- Coupling pairs list the strongest victim/aggressor pairs.
- The coupling matrix shows the top nets as a full N×N grid (top 12).
- Select a row to open the per-net drawer: C split, R path, coupling partners,
  RC topology and a two-terminal resistance readout.

## 4. RC topology

The topology view draws the extracted network for one net. The toolbar has
**Layout** and **Fit**:

- **Layout** overlays the task GDS key layers (OD, PO, CO, M*, VIA*) at 15 %
  transparency, aligned to the DSPF node coordinates.
- **Fit** restores the initial zoom; the wheel zooms around the cursor.
- **Open window** opens the complete net panel in a separate browser window.

For nets with more than 300 nodes the drawer keeps terminals, top-C nodes and
their edges; use the net table for the full count.

## 5. CLI and cache

```bash
pex88 parasitics <job_id> --json
pex88 parasitics <job_id> --net VOUT
pex88 parasitics <job_id> --refresh
```

The analysis is cached under `~/.pex88/cache/parasitics/`; the cache key
includes the source mtime/size and the parser version. `--refresh` ignores it.

## 6. Reading the numbers

- RC is R × C, not a SPICE delay. Do not use it as timing sign-off.
- DSPF may already be TICER-reduced; compare with the extractor report and the
  stated `split_source`.
- Coupling values can differ from a field solver because of the extraction
  settings and the ground definition; treat the viewer as a relative guide.

The reduced-RC trade-off study is in [RC setup](rc-setup.md).
