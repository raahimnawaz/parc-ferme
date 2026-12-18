"""Optional linear roll dynamics for the periodic MPCC. Parameters are sensitivity assumptions."""
from dataclasses import dataclass

import casadi as ca
import numpy as np


@dataclass(frozen=True)
class Roll:
    inertia: float = 320.  # kg m²
    stiffness: float = 300_000.  # Nm/rad
    damping_ratio: float = .7
    suspended: float = .75  # fraction of overturning moment passed through the suspension

    def step(self, angle, rate, moment, dt):
        """Exact step at constant applied moment, including both direct and suspended transfer."""
        if not (self.inertia > 0 and self.stiffness > 0 and 0 < self.damping_ratio < 1
                and 0 <= self.suspended <= 1):
            raise ValueError("invalid underdamped roll parameters")
        omega = np.sqrt(self.stiffness/self.inertia)
        decay = self.damping_ratio*omega
        wd = omega*np.sqrt(1-self.damping_ratio**2)
        equilibrium = self.suspended*moment/self.stiffness
        q = angle-equilibrium
        exp = ca.exp(-decay*dt)
        c, s = exp*ca.cos(wd*dt), exp*ca.sin(wd*dt)/wd
        next_angle = equilibrium+c*q+s*(rate+decay*q)
        next_rate = c*rate-s*(omega**2*q+decay*rate)
        # Mean moment transmitted to the wheels follows from angular impulse.
        transmitted = moment-self.inertia*(next_rate-rate)/dt
        return next_angle, next_rate, transmitted

    def periodic(self, opt, side_kn, dt, geo):
        z = opt.variable(2, side_kn.size2()+1)
        angle, rate = ca.vertsplit(z[:, :-1])
        phi, velocity, moment = self.step(angle, rate, 1000*geo.cg_height*side_kn, dt)
        opt.subject_to(z[:, 1:] == ca.vertcat(phi, velocity))
        opt.subject_to(z[:, -1] == z[:, 0])
        return z, moment/(1000*geo.track_width)

