#!/bin/sh
# Step 7's bench again, with the shape and width read over the fitted corners only: the same 100 races (seeds
# 100-199) in each world, into step10/bench. Seven processes, one thread each.
#   sh out/investigation-2026-12/step10/run_bench.sh
set -e
cd "$(dirname "$0")/../../.."
export PYTHONPATH=src OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
out=out/investigation-2026-12/step10/bench
py=${PYTHON:-python}
$py -W ignore -m parc_ferme.bench.line_fit $out clean 100-199 > $out-clean.log 2>&1 &
for w in confounded u_unknown; do
  $py -W ignore -m parc_ferme.bench.line_fit $out $w 100-139 > $out-$w.log 2>&1 &
  $py -W ignore -m parc_ferme.bench.line_fit $out $w 140-169 > $out-${w}_140-169.log 2>&1 &
  $py -W ignore -m parc_ferme.bench.line_fit $out $w 170-199 > $out-${w}_170-199.log 2>&1 &
done
wait
for w in clean confounded u_unknown; do $py -W ignore -m parc_ferme.bench.line_fit $out/$w report > $out-$w-report.log 2>&1; done
$py out/investigation-2026-12/step7/tables.py $out > out/investigation-2026-12/step10/bench_tables.md
