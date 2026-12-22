"""Transient axle-pair tyre model for the experimental MPCC.

Temperatures are scenario states. The public feed has no carcass, tread or disc thermometry.
Effective wear per lap comes from S6. The reversible thermal response is a separate assumption.
"""
from dataclasses import dataclass

import numpy as np

from .ggv import TwoTrack


@dataclass(frozen=True)
class TyreState:
    front_surface_c: float = 90.
    front_core_c: float = 85.
    rear_surface_c: float = 90.
    rear_core_c: float = 85.
    front_disc_heat_mj: float = 0.
    # Offset from reported age. A cool lap can add less than one equivalent lap.
    front_extra_age_laps: float = 0.
    rear_extra_age_laps: float = 0.

    @classmethod
    def final(cls, trace):
        return cls(**{k: float(trace[k].iloc[-1]) for k in cls.__dataclass_fields__})


@dataclass(frozen=True)
class Tyres:
    age: float
    log_fresh: float
    wear_rate: float
    air_c: float
    track_c: float
    initial: TyreState | None = None
    optimum_c: float = 95.
    sensitivity: float = .00005  # log grip per degree C squared
    wear_per_10c: float = 1.  # rate multiplier relative to 90 C surface temperature
    rear_disc_mj: float | None = None
    regen_eff: float = .85

    def __post_init__(self):
        if not 0 < self.regen_eff <= 1:
            raise ValueError("invalid recovery efficiency")
        if self.rear_disc_mj is not None and (not np.isfinite(self.rear_disc_mj) or self.rear_disc_mj < 0):
            raise ValueError("invalid rear disc heat")
        if self.age < 0 or self.sensitivity < 0 or self.wear_per_10c <= 0 or not np.isfinite(
            [self.age, self.log_fresh, self.wear_rate, self.air_c, self.track_c, self.optimum_c, self.sensitivity,
             self.wear_per_10c]
        ).all():
            raise ValueError("invalid tyre scenario")
        if self.initial is not None and (not np.isfinite(list(vars(self.initial).values())).all()
                                         or self.initial.front_disc_heat_mj < 0):
            raise ValueError("invalid starting temperatures or brake heat")

    def wear(self, progress):
        return np.exp(self.log_fresh-self.wear_rate*(self.age+progress))

    def thermal(self, surface, core):
        contact = .8*surface+.2*core
        return np.exp(-self.sensitivity*(contact-self.optimum_c)**2)

    def schedule(self, distance):
        """Base grip per segment, measured age at each node, before any thermal effects."""
        s = np.asarray(distance)
        if len(s) < 2 or not np.isfinite(s).all() or (np.diff(s) <= 0).any():
            raise ValueError("invalid integration distance")
        progress = (s-s[0])/(s[-1]-s[0])
        scales = np.r_[self.wear(.5*(progress[:-1]+progress[1:])), np.nan]
        return dict(tyre_age_laps=self.age+progress, front_grip_scale=scales, rear_grip_scale=scales.copy())

    def heat_rates(self, surface, core, slip_kw, disc_kw, speed):
        """Degrees/s per axle pair. Heat capacities in kJ/K, transfer coefficients in kW/K."""
        exchange = .25*(surface-core)
        cooling = (.05+.0018*speed)*(surface-self.air_c)+.10*(surface-self.track_c)
        return (.55*slip_kw-exchange-cooling)/19., (exchange+.03*disc_kw-.04*(core-self.air_c))/45.

    def advance(self, trace, mass_kg):
        """Integrate one thermal history in time order using the solved wheel forces.

        Keep transient states open at the timing line even though the kinematic path closes.
        The caller feeds these axle grip schedules back into the motion solver.
        """
        s = trace.distance.to_numpy()
        output = self.schedule(s)
        if self.initial is None:
            return output
        dt = trace.dt_s.to_numpy()[:-1]
        if not (np.isfinite(dt) & (dt > 0)).all():
            raise ValueError("invalid integration steps")

        def mid(name):
            values = trace[name].to_numpy()
            return .5*(values[:-1]+values[1:])

        def segments(name):
            return trace[name].to_numpy()[:-1]

        v = mid("speed_ms")
        beta, yaw, steer = mid("beta_rad"), mid("yaw_rad_s"), mid("steer_rad")
        vx, vy = v*np.cos(beta), v*np.sin(beta)
        geo = TwoTrack()
        lf, lr = geo.wheelbase*(1-geo.front_weight), geo.wheelbase*geo.front_weight
        # Recover the axle forces from the MPCC's yaw and lateral balances. kN and tonnes.
        yaw_moment = np.asarray(mass_kg)[:-1]*.001*lf*lr*np.diff(trace.yaw_rad_s)/dt
        side = segments("side_kn")
        front_y = (yaw_moment+lr*side)/geo.wheelbase
        front_x = segments("front_kn")
        lateral = np.array([(front_y-front_x*np.sin(steer))/np.cos(steer), side-front_y])
        slip_ms = np.array([vx*np.sin(steer)-(vy+lf*yaw)*np.cos(steer), lr*yaw-vy])
        # Nominal 2% longitudinal slip magnitude. This estimates thermal inputs only.
        slip_kw = lateral*slip_ms+.02*v*np.abs([front_x, segments("rear_kn")])
        if not np.isfinite(slip_kw).all() or slip_kw.min() < -1e-5:
            raise ValueError("invalid slip dissipation")
        initial = self.initial
        surface, core = np.empty((2, 2, len(s)))
        surface[:, 0] = [initial.front_surface_c, initial.rear_surface_c]
        core[:, 0] = [initial.front_core_c, initial.rear_core_c]
        disc = np.empty(len(s))
        disc[0] = initial.front_disc_heat_mj
        # Same distance-based law as lapsim.disc_heat with a specified initial heat.
        exponent = np.log(2.)*np.diff(s)/500.
        retain = np.exp(-exponent)
        deposited = np.maximum(0., -front_x)*v*dt/1000
        trapped = deposited*(-np.expm1(-exponent))/exponent
        rear_disc = np.zeros(len(s))
        rear_input = np.zeros(len(dt))
        if self.rear_disc_mj is not None:
            rear_disc[0] = self.rear_disc_mj
            # Only friction heating reaches the discs. Motor losses occur in the power unit.
            mechanical = segments("recovered_mj")/self.regen_eff
            rear_input = np.maximum(0., -segments("rear_kn")*v*dt/1000-mechanical)
            rear_trapped = rear_input*(-np.expm1(-exponent))/exponent
        for i, step in enumerate(dt):
            disc[i+1] = retain[i]*disc[i]+trapped[i]
            disc_kw = (deposited[i]+disc[i]-disc[i+1])*1000/step
            if self.rear_disc_mj is not None:
                rear_disc[i+1] = retain[i]*rear_disc[i]+rear_trapped[i]
            rear_kw = (rear_input[i]+rear_disc[i]-rear_disc[i+1])*1000/step
            ts, tc = self.heat_rates(surface[:, i], core[:, i], slip_kw[:, i],
                                     np.array([disc_kw, rear_kw]), v[i])
            surface[:, i+1] = surface[:, i]+step*ts
            core[:, i+1] = core[:, i]+step*tc
        output["front_disc_heat_mj"] = disc
        if self.rear_disc_mj is not None:
            output["rear_disc_heat_mj"] = rear_disc
        for j, axle in enumerate(("front", "rear")):
            # Accumulate only the deviation from S6. Do not count distance twice.
            rate = self.wear_per_10c**((surface[j, :-1]-90.)/10.)
            name = axle+"_extra_age_laps"
            extra = getattr(initial, name)+np.r_[0., np.cumsum((rate-1)*np.diff(output["tyre_age_laps"]))]
            output[name] = extra
            wear = output[axle+"_grip_scale"][:-1]*np.exp(-self.wear_rate*.5*(extra[:-1]+extra[1:]))
            activity = self.thermal(surface[j, :-1], core[j, :-1])
            output[axle+"_surface_c"] = surface[j]
            output[axle+"_core_c"] = core[j]
            output[axle+"_slip_kw"] = np.r_[slip_kw[j], np.nan]
            output[axle+"_grip_scale"] = np.r_[wear*activity, np.nan]
        return output

