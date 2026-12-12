# Quick Start

This page takes a new account from zero to the first extraction.

## 1. Initialize the account

The shared install lives in `/opt/pex88/current`. Register the account
once:

```bash
bash /opt/pex88/current/install.sh
```

This writes `~/.pex88/config.json`, a token, a per-user port, and
`~/.local/bin/pex88`. The default port is `8800 + uid % 100`; edit `web_port`
in `config.json` to pin a different port.

## 2. Start the service and get the address

```bash
pex88 restart
pex88 url
```

`pex88 url` prints the local Web address without a credential. A browser
running as your own account is admitted by the socket's uid and needs no
token; another account opening the same port gets `401`. Browsers that
cannot present your socket (a local proxy, a container) fall back to the
token prompt, and that token is exchanged for an HttpOnly cookie.

## 3. Load the Virtuoso menu (optional)

The site does not write any `.cdsinit`. Load the menu manually in the CIW:

```skill
load("/opt/pex88/current/skill/pex88_menu.il")
```

Open a layout, then use `PEX88 > Run PEX88...`. Keep `Technology` on `auto`:
the page infers the technology from the library path or `data.dm`.

## 4. Run the first job from the Web UI

1. Choose **Virtuoso library** and fill Cell, Library, Layout view, CDL view,
   and cds.lib; or choose **GDS + CDL files** and fill both paths.
2. Confirm Technology, Format, Level, Corner, Temperature, and Threads.
3. Click **Extract GDS / CDL** if you are in library mode.
4. Click **Start extraction**.
5. Watch the job card. **View details** shows the per-stage log, CPU usage,
   setup, and outputs.

When a DSPF job finishes, **View RC results** opens the parasitic viewer:
overview KPIs, top-net ranking, a searchable net table, coupling pairs and a
per-net RC topology. SPECTRE and CALIBREVIEW jobs do not keep a DSPF sidecar;
re-run with Format = DSPF to use the viewer.

## 5. Run from the CLI

```bash
pex88 run --technology t28 --cell mycell \
  --gds /work/<user>/in/mycell.gds \
  --cdl /work/<user>/in/mycell.cdl \
  --power-nets "VDD VSS" --corner nominal --temp 27 --threads 16 \
  --wait --json
```

For a matrix of cells and corners:

```bash
pex88 batch --technology t12 --lib mylib \
  --cdslib /work/<user>/cds.lib \
  --cells inv,nand2 --corners rcworst --formats dspf \
  --levels tran --threads 16 --dry-run
```

## 6. Create a post-sim view

After a job is done, click **Create post-view**. The view name is
`pex88_<format>[_<level>]_<corner>_p<temp>C`.

- DSPF views are OA smart views with a retained `design.dspf`.
- SPECTRE views include `netlist.oa`, `spectre.scs`, `netlist`, and the
  `.spectre.pex` / `.pxi` companions, so they work in ADE and on the CLI.
- CALIBREVIEW writes a real CalibreView schematic (T28 / T12 / GF22).

Existing views are not overwritten unless you confirm the overwrite prompt.

## 7. Generate schematic with RC

A reduced schematic keeps the same ports and devices but collapses the RC
network, which is much smaller to open and simulate. From a completed DSPF
job, click **Generate schematic with RC** on the job card.

1. Pick the reduction options (KCC, max nodes, RC error) and click
   **Generate plan**; the progress bar shows reduced/total nets and the
   elimination node count for the current net.
2. Review the source → reduced comparison, then click **Generate** to build
   the OA view named `pex88_schrc_<alg>_<gnd>_k<KCC>_...`.
3. Use **Open** in the same dialog. An existing view asks for an explicit
   overwrite.

The plan is cached per job and option set, so reopening the dialog or
restarting the service does not recompute it. CLI equivalents are
`pex88 reduce` and `pex88 rc-view`; see [RC Reduction](reduction.md).

## 8. Where outputs go

```text
<out_root>/<job_id>_<cell>/
  in/                  GDS and CDL
  pdk/                 PDK rule files, mappings, source.added, xcell
  decks/               lvs.deck and pex.deck
  lvs/                 lvs.report, calibre_erc.*, svdb/ while the job runs
  out/                 <cell>.dspf (or .spectre / .calibreview)
  reduction/           schrc plans and reduced netlists
  logs/                run.log.gz after success
  DFM -> PDK           T12 only: dfm_device expects ./DFM at run time
```

A successful Calibre job (T28/T12/GF22) deletes `lvs/svdb` (about 150 MB
for T28) and gzips `run.log`; a failed job keeps both for diagnosis. Jobs
created before v0.6.32 keep their original flat layout.

`out_root` defaults to `/work/<user>/PEX88`.
