"""Elapsed race pace conditional on the Barcelona path-and-physics replay."""

import json
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from .barcelona import fuel
from .barcelona_sections import SET

# Age is in tens of laps and race progress in twenties. Ridge penalties shrink sparse
# driver/compound adjustments towards the field. A new driver has zero personal terms.
FEATURES = ("opening", "compound", "driver", "driver_slope", "race_progress")


@dataclass
class PaceModel:
    max_age: dict[str, float]
    drivers: list[str]
    max_lap: int
    features: list[str]
    coefficients: list[float]

    def design(self, laps):
        age_limit = laps.compound.map(self.max_age).fillna(max(self.max_age.values()))
        age = (np.minimum(laps.tyre_age, age_limit) - 10.) / 10.
        columns = [np.ones(len(laps)), age]
        penalties = [0., 10.]

        def add(values, penalty):
            columns.append(values)
            penalties.append(penalty)

        if "opening" in self.features:
            start = laps.stint_number.eq(1)
            add(start, 5.)
            add(start * age, 5.)
        if "compound" in self.features:
            for compound in self.max_age:
                match = laps.compound.eq(compound)
                add(match, 5.)
                add(match * age, 5.)
        if "driver" in self.features:
            for driver in self.drivers:
                match = laps.driver.eq(driver)
                add(match, 10.)
                if "driver_slope" in self.features:
                    add(match * age, 40.)
        if "race_progress" in self.features:
            add((laps.lap_number.clip(upper=self.max_lap) - 20.) / 20., 12.)
        if "corner_exposure" in self.features:
            add(laps.corner_exposure, 1.)
        return np.column_stack(columns), np.asarray(penalties)

    def seconds(self, laps):
        """Signed correction to the replay clock. No elapsed time or telemetry enters this calculation."""
        return self.design(laps)[0] @ self.coefficients

    def save(self, path):
        path.write_text(json.dumps(asdict(self), indent=2) + "\n")

    @classmethod
    def load(cls, path):
        return cls(**json.loads(path.read_text()))


def fit(train, features=FEATURES):
    if train.empty or not train.split.eq("train").all():
        raise ValueError("pace fit requires training stints only")
    model = PaceModel(train.groupby("compound").tyre_age.max().astype(float).to_dict(),
                      sorted(train.driver.unique()), int(train.lap_number.max()), list(features), [])
    design, penalties = model.design(train)
    residual = (train.lap_time - train.calibrated).to_numpy()
    weights = np.ones(len(train))
    for _ in range(10):
        coefficients = np.linalg.solve(design.T @ (weights[:, None] * design) + np.diag(penalties),
                                       design.T @ (weights * residual))
        # Reduce the influence of isolated slow laps without removing them from the sample.
        weights = 1. / np.maximum(1., abs(residual - design @ coefficients) / .55)
    model.coefficients = coefficients.tolist()
    return model


def fit_replay_pace(train, cal, line, zones, conditions):
    if train.empty or not train.split.eq("train").all():
        raise ValueError("replay pace requires training stints only")
    physical = [cal.lap(line, zones, r.team, r.tyre_age, fuel(r.lap_number), revision="calibrated",
                        conditions=conditions.loc[r.driver_number, r.lap_number]).lap_time for r in train.itertuples()]
    training = train.assign(calibrated=physical)
    return fit(training), validation(training)


def validation(train):
    """Check only the pace layer in grouped training folds, conditional on the frozen training physics."""
    drivers = np.random.default_rng(35).permutation(sorted(train.driver.unique()))
    stints = train.groupby("driver").stint_number
    last = stints.transform("nunique").gt(1) & train.stint_number.eq(stints.transform("max"))
    folds = {"unseen drivers": [train.driver.isin(d) for d in np.array_split(drivers, 4)],
             "one last set per fold": [last & train.driver.eq(d) for d in sorted(train[last].driver.unique())],
             "all last sets together": [last]}
    rows = []
    for name, masks in folds.items():
        for label, features in (("physics", None), ("age only", ()), ("compound and opening set", FEATURES[:2]),
                                ("full pace", FEATURES)):
            parts = []
            for held in masks:
                sample = train.loc[held].copy()
                sample["pred"] = sample.calibrated
                if features is not None:
                    sample["pred"] += fit(train.loc[~held], features).seconds(sample)
                parts.append(sample)
            joined = pd.concat(parts)
            errors = []
            for _, group in joined.sort_values("lap_number").groupby(SET):
                k = len(group) // 3
                if k >= 3:
                    timing = group[["pred", "lap_time"]]
                    change = timing.iloc[-k:].median() - timing.iloc[:k].median()
                    errors.append(change.pred - change.lap_time)
            rows.append(dict(fold=name, model=label, laps=len(joined), stints=len(errors),
                             lap_mae_s=(joined.pred-joined.lap_time).abs().mean(), change_mae_s=np.abs(errors).mean()))
    return pd.DataFrame(rows)
