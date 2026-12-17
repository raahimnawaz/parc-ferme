"""Speed integrated over each driver's fastest green lap at the Barcelona race (scratch): Hamilton's, and the field's."""
from parc_ferme import warmup
from parc_ferme.checks import lap_distances
from parc_ferme.session import Session

s = Session(11307)
laps = warmup.laps(s)
dist = lap_distances(s, laps)
g = laps[laps.green]
ham = g[g.driver == "HAM"]
best = ham.loc[ham.lap_time.idxmin()]
print(f"HAM fastest green lap: lap {int(best.lap_number)}, {best.lap_time:.3f} s, integrated {dist['HAM']:.1f} m")
print(f"field: median {dist.median():.1f} m, range {dist.min():.1f}-{dist.max():.1f} m over {len(dist)} drivers")
print(dist.sort_values().round(1).to_string())
