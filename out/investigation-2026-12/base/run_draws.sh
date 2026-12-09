#!/bin/zsh
# usage: run_draws.sh before|after SEED [SEED ...]   -> out/<v>/backtest_<seed>
V=$1; shift
S=/private/tmp/claude-501/s/134738899477/scratchpad
if [ "$V" = before ]; then SRC=$S/before/src; ROOT=$S/before; else SRC=/Users/raahimnawaz/parc-ferme-line-repro/src; ROOT=/Users/raahimnawaz/parc-ferme-line-repro; fi
for k in "$@"; do
  ( cd $ROOT && OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 PYTHONPATH=$SRC PARC_FERME_DATA=/Users/raahimnawaz/parc-ferme/data /Users/raahimnawaz/parc-ferme/.venv/bin/python -W ignore $S/measure.py backtest $k $S/out/$V/backtest_$k > $S/logs/draw_${V}_$k.log 2>&1 ) &
done
wait
