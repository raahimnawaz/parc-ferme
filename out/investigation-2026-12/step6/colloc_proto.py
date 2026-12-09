"""Prototype: polish a line by direct collocation (CasADi Opti + IPOPT) on the reference's 2 m stations (scratch).

Frenet states relative to the reference: offset n, heading xi relative to its tangent, speed v; controls: path
curvature k and drive and brake forces (in units of m g). Same limits as the lap sim: drive force inside the friction
ellipse with zone aero and under the power (the MGU-K below v_star, smoothed over 0.5 m/s), braking inside the ellipse
with corner aero, cornering at most the corner-aero grip. Objective: lap time. Curvature rate held under a limit.
"""
import time

import casadi as ca
import numpy as np

from parc_ferme.core.car import G
from parc_ferme.core.track import Registration, line_from_offsets, offset_bounds
from parc_ferme.sim.lapsim import simulate
from parc_ferme.sim.model import _on_line


def reference_frame(ref):
    """Heading and curvature of the reference in the frame its normals use (np.gradient of x and y)."""
    dx, dy = np.gradient(ref.x), np.gradient(ref.y)
    psi = np.unwrap(np.arctan2(dy, dx))
    total = 2 * np.pi * np.round((psi[-1] - psi[0]) / (2 * np.pi))
    ext = np.r_[psi[-1] - total, psi, psi[0] + total]
    return psi, (ext[2:] - ext[:-2]) / (2 * ref.ds)


def initial_guess(ref, car, zones_ref, a0):
    line = line_from_offsets(ref, a0, "start")
    lap = simulate(line, car, _on_line(line, ref, zones_ref))
    s_l, lat = Registration.identity().project(ref, line.x, line.y)
    o = np.argsort(s_l)
    n0 = np.interp(ref.s, s_l[o], lat[o], period=ref.length)
    hx, hy = np.gradient(line.x), np.gradient(line.y)
    h_line = np.arctan2(hy, hx)
    dx, dy = np.gradient(ref.x), np.gradient(ref.y)
    i = np.searchsorted(ref.s, s_l, side="left") % len(ref.s)
    rel = np.angle(np.exp(1j * (h_line - np.arctan2(dy[i], dx[i]))))
    xi0 = np.interp(ref.s, s_l[o], rel[o], period=ref.length)
    k0 = np.interp(ref.s, s_l[o], line.kappa[o], period=ref.length)
    tr = lap.trace
    f_line = tr.distance.to_numpy() / line.length
    f_ref = ref.lap_distance(ref.s) / ref.length
    v0 = np.interp(f_ref, f_line, tr.v_kph.to_numpy() / 3.6, period=1.0)
    return n0, xi0, k0, v0, lap


def collocate(ref, car, zones_ref, width, a0, v_star, rate_max, margin=0.3, smooth_w=0.5, max_iter=3000,
              print_level=5):
    n = len(ref.s)
    ds = ref.ds
    lo, hi = offset_bounds(ref, width, margin)
    _, kr = reference_frame(ref)
    grade = ref.grade()
    zone = zones_ref.astype(float)
    m, mu, g = car.mass, car.mu, G
    hr = 0.5 * car.rho
    cla_c, cda_c = car.cla_corner, car.cda_corner
    cla_z = cla_c + (car.cla_straight - cla_c) * zone
    cda_z = cda_c + (car.cda_straight - cda_c) * zone
    roll = car.crr * m * g
    eff, ice, mguk = car.driveline_eff, car.ice_w, car.mguk_w
    if v_star * 3.6 > 290:
        raise ValueError("MGU-K taper above 290 km/h not modelled here")
    n0, xi0, k0, v0, lap0 = initial_guess(ref, car, zones_ref, a0)
    sfac0 = (1 - n0 * kr) / np.cos(xi0)
    v0n = np.roll(v0, -1)
    ax0 = (v0n ** 2 - v0 ** 2) / (2 * ds * sfac0)
    f0 = (m * ax0 + hr * cda_z * v0 ** 2 + roll + m * g * grade) / (m * g)

    opti = ca.Opti()
    # scaled unknowns: offset [m], heading [0.1 rad], speed [10 m/s], curvature [0.01 1/m], forces [m g]
    N = opti.variable(n)
    XIs = opti.variable(n)
    Vs = opti.variable(n)
    Ks = opti.variable(n)
    FD = opti.variable(n)
    FB = opti.variable(n)
    XI, V, K = 0.1 * XIs, 10.0 * Vs, 0.01 * Ks

    def sh(x):
        return ca.vertcat(x[1:], x[0])

    sfac = (1 - N * kr) / ca.cos(XI)
    fn = (1 - N * kr) * ca.tan(XI)
    fxi = K * sfac - kr
    ax = g * (FD - FB) - (hr * cda_z * V ** 2 + roll) / m - g * grade
    fv = 2 * ax * sfac
    opti.subject_to(sh(N) - N == ds / 2 * (fn + sh(fn)))
    opti.subject_to(10 * (sh(XI) - XI) == 10 * ds / 2 * (fxi + sh(fxi)))
    opti.subject_to((sh(V) ** 2 - V ** 2) / 100 == ds / 2 * (fv + sh(fv)) / 100)
    lat = V ** 2 * K / g
    grip_c = mu * (1 + hr * cla_c * V ** 2 / (m * g))
    grip_z = mu * (1 + hr * cla_z * V ** 2 / (m * g))
    opti.subject_to(FD ** 2 + lat ** 2 <= grip_z ** 2)
    opti.subject_to(FB ** 2 + lat ** 2 <= grip_c ** 2)
    deploy = 1 / (1 + ca.exp((V - v_star) / smooth_w))
    opti.subject_to(FD * V * m * g / 1e5 <= eff * (ice + mguk * deploy) / 1e5)
    opti.subject_to(opti.bounded(-rate_max * ds * 100, sh(Ks) - Ks, rate_max * ds * 100))
    opti.subject_to(opti.bounded(lo, N, hi))
    opti.subject_to(opti.bounded(0.5, Vs, 12.0))
    opti.subject_to(opti.bounded(-10.0, XIs, 10.0))
    opti.subject_to(FD >= 0)
    opti.subject_to(FB >= 0)
    T = ds * ca.sum1(sfac / V)
    opti.minimize(T)
    opti.set_initial(N, n0)
    opti.set_initial(XIs, xi0 / 0.1)
    opti.set_initial(Vs, v0 / 10.0)
    opti.set_initial(Ks, k0 / 0.01)
    opti.set_initial(FD, np.maximum(f0, 0))
    opti.set_initial(FB, np.maximum(-f0, 0))
    opti.solver("ipopt", {"expand": True}, {"max_iter": max_iter, "print_level": print_level, "tol": 1e-6,
                                            "acceptable_tol": 1e-5, "acceptable_iter": 10,
                                            "mu_strategy": "adaptive"})
    t0 = time.time()
    try:
        sol = opti.solve()
        ok = True
    except RuntimeError:
        sol = opti.debug
        ok = False
    took = time.time() - t0
    get = sol.value
    return dict(ok=ok, took=took, T=float(get(T)), N=np.asarray(get(N)).ravel(), XI=np.asarray(get(XI)).ravel(),
                V=np.asarray(get(V)).ravel(), K=np.asarray(get(K)).ravel(), FD=np.asarray(get(FD)).ravel(),
                FB=np.asarray(get(FB)).ravel(), start_lap=lap0.lap_time, n0=n0, v0=v0, k0=k0)
