# Glossary

| Term | Meaning in PEX88 |
|---|---|
| **PEX** | Parasitic extraction: derive R/C from layout and produce a post-layout netlist |
| **LVS** | Layout versus schematic; PEX88 requires a correct LVS before extraction |
| **DSPF** | Detailed Standard Parasitic Format; the main PEX88 output for RC viewing and reduction |
| **SPF** | Standard Parasitic Format used by StarRC; GF45's default output |
| **CDL** | Circuit description netlist exported from the schematic; LVS source |
| **GDS** | Layout stream file; LVS layout input |
| **PHDB** | Parasitic hierarchical database built by Calibre xRC/xACT before device extraction |
| **PDB** | Parasitic database step used by T28 xRC before formatting |
| **xRC** | Calibre rule-based RC extraction flow (`calibre -xrc`), used by T28 |
| **xACT** | Calibre extraction engine/flow (`calibre -xact`), used by T12/GF22 |
| **StarRC** | Synopsys extraction tool used for GF45 |
| **svdb** | Calibre LVS database; used during the run and auto-deleted after a successful run |
| **Cg** | Capacitance to ground for a net |
| **CC** | Coupling capacitance between two nets |
| **KCC / K** | Number of strongest coupling partners kept per victim net |
| **RC** | Product of path resistance and total capacitance; a first-order delay proxy, not SPICE delay |
| **schrc** | PEX88 view family for a reduced/back-annotated schematic |
| **TICER** | Model-order-reduction algorithm that eliminates internal RC nodes |
| **star / tree / k-star** | RC network synthesis topologies; `auto` picks one by pin count and fit error |
| **plan** | A cached reduction result for one job and option set |
| **post-sim view** | OA view created from the extracted DSPF for ADE/Spectre |
| **dspf2oa** | Tool that converts a DSPF into an OA DSPF view |
| **accepted / skipped net** | A net is reduced, or skipped because its star-fit R error exceeds the gate |
| **job** | One extraction run with its own task directory |
| **corner** | Process/RC corner, for example `typical`, `rcworst`, `nominal` |
| **technology** | One of `gf45`, `t28`, `t12`, `gf22` |
