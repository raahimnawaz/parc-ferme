"""Wing-closing diagnostics on the radius-60 stadium: convergence over passes, step size, and a hand estimate."""
import numpy as np

from parc_ferme.core import track as T
from parc_ferme.core.car import Car, G
from parc_ferme.sim import lapsim
from parc_ferme.sim.lapsim import VMAX, simulate


def stadium(straight=1200.0, radius=60.0, ds=2.0):
    a = np.linspace(-np.pi / 2, np.pi / 2, 400)
    right = np.c_[straight / 2 + radius * np.cos(a), radius * np.sin(a)]
    left = np.c_[-straight / 2 - radius * np.cos(a), -radius * np.sin(a)]
    top = np.c_[np.linspace(straight / 2, -straight / 2, 600), np.full(600, radius)]
    bottom = np.c_[np.linspace(-straight / 2, straight / 2, 600), np.full(600, -radius)]
    p = np.r_[right, top[1:-1], left, bottom[1:-1]]
    return T.build("stadium", p[:, 0], p[:, 1], ds=ds)


car = Car()
for ds in (2.0, 1.0, 0.5):
    tr = stadium(ds=ds)
    zones = np.abs(tr.kappa) < 1e-3
    inst = simulate(tr, car, zones, VMAX)
    out = []
    for passes in (1, 2, 4, 8, 16):
        lapsim.WING_PASSES = passes
        out.append(simulate(tr, car, zones, VMAX, wing_close_s=.4))
    lapsim.WING_PASSES = 4
    d = [o.lap_time - inst.lap_time for o in out]
    dv = np.abs(out[2].trace.v_kph.to_numpy() - out[4].trace.v_kph.to_numpy()).max()
    b0, b1 = (o.trace.distance.to_numpy()[np.flatnonzero(np.diff((o.trace.brake == 100).astype(int)) == 1) + 1]
              for o in (inst, out[2]))
    print(f"ds {ds}: n {len(tr.s)}  instant {inst.lap_time:.4f}  wing cost by passes 1,2,4,8,16 [ms]",
          " ".join(f"{1e3 * x:.3f}" for x in d), f"| max |dv| 4 vs 16 passes {dv:.2e} km/h",
          f"| brake onsets instant {np.round(b0, 1)} -> {np.round(b1, 1)}")

# hand estimate for one braking zone, from the instant lap's own numbers (ds 1)
tr = stadium(ds=1.0)
zones = np.abs(tr.kappa) < 1e-3
lap = simulate(tr, car, zones, VMAX)
tr_ = lap.trace
on = np.flatnonzero(np.diff((tr_.brake == 100).astype(int)) == 1)[0] + 1
v = tr_.v_kph.to_numpy()[on] / 3.6
m, mu, hr = car.mass, car.mu, .5 * car.rho
f_c = mu * (m * G + hr * car.cla_corner * v * v) + hr * car.cda_corner * v * v
f_s = mu * (m * G + hr * car.cla_straight * v * v) + hr * car.cda_straight * v * v
a, d0 = f_c / m, (f_c - f_s) / m
T_ = .4
dD = v * d0 * T_ / (2 * a)
dt_est = T_ * a * dD / (2 * v ** 2)
print(f"onset v {3.6 * v:.1f} km/h, decel corner {a / G:.2f} g, deficit at open {d0 / G:.2f} g "
      f"(cla {car.cla_corner:.2f}->{car.cla_straight:.2f}, cda {car.cda_corner:.2f}->{car.cda_straight:.2f}, mu {mu})")
print(f"hand estimate per zone: extra braking distance {dD:.2f} m, time {1e3 * dt_est:.2f} ms; two zones "
      f"{2e3 * dt_est:.2f} ms")

# independent check: integrate the straight-line braking in time, from the real onset speed to the corner speed,
# with the wings closed at once and closing linearly over 0.4 s; the cost is the extra braking time less the
# distance it no longer spends at the onset speed
from parc_ferme.sim.lapsim import BrakingModel  # noqa: E402

u = BrakingModel().utilisation
tr = stadium(ds=0.5)
zones = np.abs(tr.kappa) < 1e-3
lap = simulate(tr, car, zones, VMAX)
x = lap.trace
starts = np.flatnonzero(np.diff((x.brake == 100).astype(int)) == 1) + 1
real = [i for i in starts if zones[i]]
m, mu, hr, roll = car.mass, car.mu, .5 * car.rho, car.crr * car.mass * G
total = 0.
for i in real:
    v0 = x.v_kph.iloc[i] / 3.6
    j = i + np.argmax(np.abs(tr.kappa[i:]) > 1e-3)
    v1 = x.v_kph.iloc[i:j + 400].min() / 3.6

    def run(close):
        t, s, v, h = 0., 0., v0, 1e-5
        while v > v1:
            w = max(1 - t / close, 0.) if close else 0.
            cla = (1 - w) * car.cla_corner + w * car.cla_straight
            cda = (1 - w) * car.cda_corner + w * car.cda_straight
            a = (u * mu * (m * G + hr * cla * v * v) + hr * cda * v * v + roll) / m
            v, s, t = v - a * h, s + v * h, t + h
        return t, s

    (t0, s0), (t1, s1) = run(0.), run(.4)
    cost = (t1 - t0) - (s1 - s0) / v0
    total += cost
    print(f"braking zone at {x.distance.iloc[i]:.0f} m: {3.6 * v0:.1f} -> {3.6 * v1:.1f} km/h, utilisation {u}: "
          f"extra distance {s1 - s0:.2f} m, cost {1e3 * cost:.2f} ms")
print(f"time-domain total {1e3 * total:.2f} ms vs the lap sim's 8.33 ms at ds 0.5 (corner entry not included)")
