"""Bench for the rear-axle traction limit on a synthetic circuit, run before the limit touches Barcelona.

The circuit's six corners run from a 25 m, 120° turn to a 250 m sweep. Checks, fixed before any Barcelona replay:

    readback    with the limit, the drive force read back from the speeds never exceeds the rear axle's grip, and
                the limit binds somewhere
    neutral     under the energy-neutral rule the lap still spends exactly what it harvests

A third check, that at one deployment threshold the limit only removes speed, isn't a property of the explicit
steps: where the point-mass car rides its corner limit, a car just below it has more grip left to drive with. The
bench reports those points instead. It also reports how far the point-mass car asks the rear axle for more than
its grip, where the limit binds, its cost in lap time, and how that cost moves across the estimated parameters.

    python -m parc_ferme.bench.traction
"""

import json

import numpy as np
from scipy.optimize import brentq

from ..core.car import Car
from ..core.ers import deploy_fraction
from ..sim.lapsim import VMAX, RearAxle, kernel_args, qss_speed, rear_drive_limit, simulate
from .circuit import closed_circuit

RADII = (25., 50., 90., 150., 250., 60.)
ANGLES = (120., 60., 45., 30., 45., 60.)
RANGES = {"weight": (.52, .56), "aero": (.50, .60), "cg_height_m": (.25, .32)}


def rear_limit(car, axle, v, k):
    return np.array([rear_drive_limit(x, car.mass, c, car.cla_corner, car.mu, .5 * car.rho, *axle.kernel(car))
                     for x, c in zip(v, k, strict=True)])


def readback(line, car, axle, capped):
    """Speeds with the MGU-K deploying everywhere, which leaves no threshold crossing inside a segment, so the drive
    force of each forward step reads back exactly; with the rear axle's grip at each step. `capped` puts the limit
    in the speeds."""
    k = np.abs(line.kappa)
    ds = np.full(len(k), line.ds)
    args = kernel_args(car, np.zeros(len(k), bool), axle=axle if capped else None)
    v = qss_speed(k, np.zeros(len(k)), ds, *args, VMAX)
    force = car.mass * (np.roll(v, -1) ** 2 - v ** 2) / (2 * ds) + args[3] * .5 * car.rho * v ** 2 + args[6]
    return v, force, rear_limit(car, axle, v, k)


def crossover_kph(car, axle, deploy):
    """Speed on a straight, in corner mode, above which power rather than the rear axle limits the drive."""
    def gap(v):
        power = car.ice_w + (car.mguk_w * deploy_fraction(v) if deploy else 0.)
        return car.driveline_eff * power / v - rear_limit(car, axle, [v], [0.])[0]
    return 3.6 * brentq(gap, 5., VMAX)


def run(car=None, axle=None, seed=0):
    car, axle = car or Car(fuel_kg=20.), axle or RearAxle()
    line = closed_circuit(RADII, ANGLES, seed=seed).track
    zones = np.zeros(len(line.s), bool)
    v_free, f_free, limit_free = readback(line, car, axle, False)
    v, force, limit = readback(line, car, axle, True)
    binding = np.isclose(force, limit, rtol=1e-9)
    over = f_free > limit_free
    fixed = [simulate(line, car, zones, VMAX, axle=a) for a in (None, axle)]
    neutral = [simulate(line, car, zones, axle=a) for a in (None, axle)]
    cap = car.rules["power_unit"]["harvest_per_lap_mj"]
    result = {
        "lap_m": line.length,
        "readback_max_ratio": float((force / limit).max()),
        "binding_segments": int(binding.sum()),
        "binding_kph": [float(3.6 * v[binding].min()), float(3.6 * v[binding].max())],
        "binding_share": float(binding.mean()),
        "point_mass_max_ratio": float((f_free / limit_free).max()),
        "point_mass_over_share": float(over.mean()),
        "point_mass_over_kph": [float(3.6 * v_free[over].min()), float(3.6 * v_free[over].max())],
        "faster_points": int((v > v_free).sum()),
        "faster_max_kph": float(3.6 * (v - v_free).max()),
        "cost_at_one_threshold_s": fixed[1].lap_time - fixed[0].lap_time,
        "cost_energy_neutral_s": neutral[1].lap_time - neutral[0].lap_time,
        "neutral_gap_mj": abs(neutral[1].deploy_mj - min(neutral[1].harvest_mj, cap)),
        "deploy_mj": [n.deploy_mj for n in neutral],
        "v_star_kph": [n.deploy_below_kph for n in neutral],
        "crossover_kph": {"engine": crossover_kph(car, axle, False),
                          "engine_and_mgu_k": crossover_kph(car, axle, True)},
        "sensitivity_s": {name: [simulate(line, car, zones, axle=axle._replace(**{name: x})).lap_time
                                 - neutral[0].lap_time for x in values] for name, values in RANGES.items()},
    }
    result["passes"] = (result["readback_max_ratio"] <= 1 + 1e-9 and result["binding_segments"] > 0
                        and result["neutral_gap_mj"] <= 1e-6)
    return result


if __name__ == "__main__":
    print(json.dumps(run(), indent=1))
