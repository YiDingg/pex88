# Technologies and Limits

PEX88 wraps four backends. The table below describes the shipped defaults;
technologies are data files (`config/technologies/*.yaml`, with site overrides
in `/opt/pex88/site/technologies/`), so a new PDK that reuses an
existing backend needs a profile, not code.

## 1. Matrix

| Technology | Backend | Formats | Levels | Corners | Default threads |
|---|---|---|---|---|---|
| GF45 (45spclo) | StarRC | DSPF | transistor | nominal, FuncCmax, FuncCmin, FuncRCmax, FuncRCmin, SigCmax, SigCmin | 8 |
| T28 (tsmcN28) | Calibre xRC | DSPF, SPECTRE, CALIBREVIEW | transistor, gate | nominal | 16 |
| T12 (tsmcN12) | Calibre xACT | DSPF, SPECTRE, CALIBREVIEW | transistor, gate | typical, cbest, cworst, rcbest, rcworst | 16 |
| GF22 (cmos22fdsoi) | Calibre xACT | DSPF, SPECTRE, CALIBREVIEW | transistor | nominal, FuncCmax, FuncCmin, FuncRCmax, FuncRCmin | 8 |

Default level: T28 and T12 use **gate** (xcell-listed devices stay black boxes;
`--level transistor` keeps the full transistor-level extraction); GF45 and GF22
have a single level, `transistor`. All four default to 27 °C and accept `--temp`.

## 2. Stages

| Technology | Stages |
|---|---|
| GF45 | prepare → LVS → query → StarRC → template |
| T28 | prepare → LVS → PHDB → PDB → format |
| T12 | prepare → LVS → PHDB → extract |
| GF22 | prepare → configure → LVS → extract |

## 3. Output extensions

| Format | Extension |
|---|---|
| DSPF | `.dspf` |
| SPECTRE | `.spectre` (companions `.spectre.pex`, `.pxi`) |
| CALIBREVIEW | `.calibreview` |
| HSPICE (where supported) | `pex.netlist` |

GF45 uses `.spf` for its StarRC output; the viewer accepts both DSPF and SPF.

## 4. Limits and differences

- **T12 CALIBREVIEW** uses the full iCellmap shipped with the PDK at
  `PDK/iDeck/RCX/icellmap.yaml` (166 device models); the smaller
  `iPDK_Patch_.../update_item/icellmap.yaml` is a subset of the same map.
  Since v0.9.9 the view also contains the extracted parasitic R/C; views
  created before v0.9.9 must be regenerated.
- **GF22 is transistor-level only**: the deck has no gate-recognition switch.
- **GF45 is DSPF-only** and has no Calibre LVS/PHDB stages; it uses StarRC.
- **T28 has one corner** (`nominal`); T12's non-typical corners put the tech
  files under `<corner>/Tech/<corner>/` and Calibre may write a `_CCbest` /
  `_CCworst` suffix, which PEX88 renames to `<cell>.<ext>`.
- **Temperature** changes the deck's extraction temperature; it is not a
  simulation temperature.
- **No power-net exclusion and source net names**: derived T12/T28/GF22 decks
  comment out `PEX EXTRACT EXCLUDE` (power nets are extracted like any other
  net, so decoupling/MOM parasitics on supply nets are kept) and write
  `PEX NETLIST ... SOURCENAMES`, so netlist node names follow the CDL/source
  names. The PDK files themselves are never edited.

## 5. Backend flavor and deck templates

`backend` selects the Python module; two profile fields select the flow
inside it:

| Field | Values | Meaning |
|---|---|---|
| `backend_flavor` | `tsmc`, `gf22`, `starrc` | Calibre TSMC wrapper, GF22 xACT template, or StarRC flow |
| `deck_family` | `t28`, `t12`, `gf22` | PDK family used for DFM/rules and `-xrc` vs `-xact` |
| `decks` | `{lvs: <path>, star: <path>}` | Optional deck templates, relative to `config/technologies/` |

Deck templates use `${name}` placeholders only; missing placeholders are an
error. Built-in Python decks remain as a fallback when a profile has no
`decks` entry. `pex88 config check` validates the field types.

The historical GF45 flat keys (`pdk_home`, `lvs_deck`, `techdir_lvs`, ...)
are no longer migrated. A config that still carries them gets a warning and
the keys are ignored: the technology profile is the only source of GF45
paths. Move any customised path into `technologies.gf45.settings` instead.

## 6. PDK paths

The deck, corner root and layer map live in the technology settings, not in
this page. Changing a PDK path is a configuration change; see the
maintainer's [Administration](admin.md) page.
