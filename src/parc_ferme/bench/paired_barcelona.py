"""Run the Barcelona corner and braking comparisons on the same training-derived line draw."""

from ..models import grip
from ..sim.barcelona_backtest import split_laps
from ..sim.ggv import TwoTrack
from ..sim.lapsim import simulate
from . import ggv, hybrid, t1_braking, turn2


def run(session, out, seed):
    laps = split_laps(session)
    training = laps.split.eq("train")
    fit = grip.analyse(session, laps[training], seed=seed)
    car = ggv.refitted_field_car(fit)
    model = fit.model
    lap = simulate(model.line, car, model.zones, two_track=TwoTrack())
    out.mkdir(parents=True, exist_ok=True)
    ggv.held_out(session, fit, laps[~training], car).to_csv(out/"s2.csv", index=False)
    turn2.compare(session, out/"turn2", model, car, lap, laps)
    hybrid.compare(session, out/"hybrid", model, car, lap, laps)
    t1_braking.compare(session, model, car, lap, laps[~training], out/"hybrid", out/"braking",
                       apex=fit.line_windows[1] * model.line.length)
