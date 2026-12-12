# Post-sim Views

A post-sim view turns the extracted netlist into something ADE can
instantiate. The view is written into the target Virtuoso library; the task
directory keeps the source DSPF and a log.

## 1. Supported view types

| Format | View contents | ADE ready |
|---|---|---|
| DSPF | `layout.oa` (OA DSPF), `data.dm`, `design.dspf` | Yes |
| SPECTRE | `netlist.oa`, `spectre.scs`, `netlist`, `.spectre.pex`, `.pxi` | Yes, with the Spectre view |
| CALIBREVIEW | Real CalibreView schematic via `fdiBA` | T28 / T12 / GF22 |

T12 uses the full iCellmap shipped at `PDK/iDeck/RCX/icellmap.yaml`. Since
v0.9.9 the generated view also contains the extracted parasitic R/C; views
created by an earlier version must be regenerated.

## 2. Naming

The default full-extraction view is:

```text
pex88_<format>_<level>_<corner>_p<temp>C
```

For GF45 the format token includes `tran`, for example
`pex88_dspf_tran_nominal_p27C`.

A reduced/back-annotated schematic uses:

```text
pex88_schrc_<alg>_<gnd>_k<KCC>_<format>_<level>_<corner>_p<temp>C
```

Every tag is written even at its default value. Algorithm codes: `a` auto,
`s` star, `t` tree, `k` k-star, `x` TICER sparse. Ground codes: `rc`, `rs`
Simplify R, `id` Ideal ground.

## 3. Port order

ADE connects instances by position. PEX88 reads the CDL `.SUBCKT` port order
and rewrites the DSPF top-level `.subckt` to match before calling `dspf2oa`.
If the port sets differ, creation is refused with `missing` / `extra` lists;
fix the CDL or the extraction, do not rename pins in the view.

## 4. Creating a view

From the Web page, open a completed DSPF job and click **Create post-view**
(or **Create post-sim view** inside View details). For a reduced view, use
**Generate schematic with RC** and its **Open** button.

The dialog does not create anything until you confirm. If the target view
exists, PEX88 shows a field-by-field comparison and requires **Overwrite**.
**All corners of this cell** creates one view per distinct corner and
temperature, reusing the target library. File-mode jobs have no library in
their spec; fill Library, Cell and cds.lib path in the dialog.

CLI equivalents:

```bash
pex88 rc-view <job_id> --lib MyLib --cell INV_X2 --cdslib /path/cds.lib
pex88 rc-view-batch --jobs id1,id2 --lib MyLib --cell INV_X2 --cdslib /path/cds.lib
```

## 5. Using the view

- Instantiate the view in ADE; do not bind a raw `.dspf` file as a schematic.
- The DSPF view includes a full device section and every unreduced net; it is
  simulatable without Schematic Check and Save.
- `design.dspf` inside the view is the retained text source; Spectre can still
  read it with `dspf_include`.
- `pex88_info.json` records the source job, options and file list; the
  overwrite dialog compares these fields.

## 6. Common errors

| Message | Meaning | Action |
|---|---|---|
| `SFE-868` | `.spectre.pex` or `.pxi` missing | Recreate with v0.2.2+ |
| `SFE-45` | Instance bound to a file, not a view | Bind the `pex88_*` view |
| `DSPF .subckt spans multiple lines` | Old parser | Use v0.5.6+ |
| Port mismatch | CDL and DSPF port sets differ | Fix CDL/extraction and recreate |
