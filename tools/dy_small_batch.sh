#!/bin/bash
# Two reduced-RC views on the T28 INV job, in a dedicated comparison library.
set -uo pipefail
SRC=/work/user2/PEX88_app/pex88_v0.6.14_20261207-0858
JOB=20261207-045752-f77a40
CELL=INV_x2
ROOT=/work/user2/PEX88_Compare_20261207
LIB=MyLib_compare
LIBPATH=$ROOT/$LIB
CDSLIB=$ROOT/cds.lib
LOG=$ROOT/small_batch.log

mkdir -p "$LIBPATH/$CELL" || exit 1
cp -n /work/user2/AA_Workspace_tsmcN28/cds.lib "$CDSLIB"
grep -q "^DEFINE $LIB " "$CDSLIB" || echo "DEFINE $LIB $LIBPATH" >> "$CDSLIB"
: > "$LOG"
cd "$SRC" || exit 1

run() {
  local alg=$1 gnd=$2 kcc=$3 view=$4
  echo "=== $view ($alg/$gnd/k$kcc) $(date +%H:%M:%S)" | tee -a "$LOG"
  PYTHONPATH=. python3 bin/pex88.py rc-view "$JOB" --lib "$LIB" --cell "$CELL" \
     --cdslib "$CDSLIB" --algorithm "$alg" --ground-mode "$gnd" --kcc "$kcc" \
     --view-name "$view" --json >>"$LOG" 2>&1
  echo "rc=$?" >>"$LOG"
}

run auto rc 3 schrc_pex88_dspf_gate_nominal_p27C_a_rc_k3
run tree ideal 0 schrc_pex88_dspf_gate_nominal_p27C_t_id_k0

for view in schrc_pex88_dspf_gate_nominal_p27C_a_rc_k3 \
            schrc_pex88_dspf_gate_nominal_p27C_t_id_k0; do
  echo "--- $view"
  f="$LIBPATH/$CELL/$view/pex88_info.json"
  if [ -f "$f" ]; then
    python3 - "$f" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
i, s, r = d["identity"], d["source"], d.get("reduction") or {}
t = r.get("totals") or {}
print("kind=%s job=%s tech=%s/%s/%s %sC" % (i["kind"], s["job_id"], s["technology"],
      s["level"], s["corner"], s["temp"]))
print("alg=%s gnd=%s kcc=%s nets=%s R=%s C=%s CC=%s" % (
    r.get("algorithm"), r.get("ground_mode"), r.get("kcc"), t.get("nets_reduced"),
    t.get("reduced_r_elements"), t.get("reduced_c_elements"), t.get("cc_pairs")))
print("steps=%d setup=%d files=%d view_details=%s" % (
    len(d["view_details"].get("steps") or []), len(d["view_details"].get("setup") or []),
    len(d["files"]), d["view_details"].get("available")))
EOF
  else
    echo "MISSING $f"
  fi
done
echo "SMALL_BATCH_DONE"
