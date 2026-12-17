#!/bin/zsh
# The eight base backtests again, on this checkout's code: draw 0 (seed none) and draws 1-7.
# usage: run_draws.sh SEED [SEED ...]   -> out/investigation-2026-12/recovery/backtest[_SEED]
ROOT=${0:A:h:h:h:h}
OUT=$ROOT/out/investigation-2026-12/recovery
for k in "$@"; do
  name=backtest_$k; [ "$k" = none ] && name=backtest
  ( cd $ROOT && OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
      NUMBA_NUM_THREADS=1 PYTHONPATH=$ROOT/src PARC_FERME_DATA=$HOME/parc-ferme/data \
      /usr/bin/time -p $HOME/parc-ferme/.venv/bin/python -W ignore out/investigation-2026-12/base/measure.py \
      backtest $k $OUT/$name > $OUT/$name.log 2>&1 ) &
done
wait
