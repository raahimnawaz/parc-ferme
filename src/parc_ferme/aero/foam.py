"""Find OpenFOAM, run a case's steps, and read back what they printed and wrote."""

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

ENV = "PARC_FERME_OPENFOAM"
APPS = ("/Applications", "~/Applications")
# Open MPI 5 starts up over Wi-Fi by default, which macOS's firewall blocks for this unsigned build ("PML add procs
# failed"). On one machine the loopback interface and shared memory do, and no firewall rule has to change.
LOCAL_MPI = {"PMIX_MCA_pif_base_retain_loopback": "1", "PMIX_MCA_ptl_tcp_if_include": "lo0",
             "OMPI_MCA_btl": "self,sm"} if sys.platform == "darwin" else {}


class FoamError(RuntimeError):
    pass


def launcher() -> list[str]:
    """The command that runs a shell line inside an OpenFOAM environment."""
    given = os.environ.get(ENV)
    if given:
        return [given, "-c"]
    if os.environ.get("WM_PROJECT_DIR"):
        return ["bash", "-c"]
    for folder in APPS:
        found = sorted(Path(folder).expanduser().glob("OpenFOAM-v*.app/Contents/Resources/etc/openfoam"))
        if found:
            return [str(found[-1]), "-c"]
    for name in ("openfoam", "openfoam2606", "openfoam2512"):
        if shutil.which(name):
            return [name, "-c"]
    raise FoamError(f"OpenFOAM isn't installed (set {ENV} to its launcher, or source its environment first)")


@dataclass(frozen=True)
class Foam:
    case: Path
    processes: int = 8

    def run(self, command: str, log: str | None = None, parallel: bool = False) -> str:
        """Run one utility in the case directory, keeping its output in log.<name>."""
        name = log or command.split()[0]
        if parallel:
            command = f"mpirun --oversubscribe -np {self.processes} {command} -parallel"
        path = self.case / f"log.{name}"
        with open(path, "w") as out:
            done = subprocess.run([*launcher(), command], cwd=self.case, env=os.environ | LOCAL_MPI, stdout=out,
                                  stderr=subprocess.STDOUT)
        text = path.read_text(errors="replace")
        if done.returncode or "FOAM FATAL" in text:
            raise FoamError(f"{name} failed; see {path}\n" + "\n".join(text.splitlines()[-25:]))
        return text

    def mesh(self) -> dict:
        for step in ("surfaceFeatureExtract", "blockMesh"):
            self.run(step)
        self.run("decomposePar -force -copyZero")
        self.run("snappyHexMesh -overwrite", parallel=True)
        return self.check()

    def check(self) -> dict:
        text = self.run("checkMesh -latestTime", parallel=True)

        def number(pattern):
            m = re.search(pattern, text)
            return float(m.group(1)) if m else float("nan")

        return {"cells": int(number(r"\n\s+cells:\s+(\d+)")), "max_skewness": number(r"Max skewness = ([\d.eE+-]+)"),
                "max_non_orthogonality": number(r"non-orthogonality Max: (\S+)"), "ok": "Mesh OK." in text}

    def solve(self) -> None:
        for d in sorted(self.case.glob("processor*")):
            shutil.copytree(self.case / "0.orig", d / "0", dirs_exist_ok=True)
        self.run("renumberMesh -overwrite -constant", parallel=True)
        self.run("potentialFoam -initialiseUBCs", parallel=True)
        self.run("simpleFoam", parallel=True)

    def coefficients(self, group: str = "model") -> pd.DataFrame:
        """Force coefficients of every iteration: cl (downforce positive), cd and cm (nose-up positive)."""
        files = sorted((self.case / f"postProcessing/{group}").glob("*/coefficient*.dat"),
                       key=lambda p: float(p.parent.name))
        frames = []
        for f in files:
            header = [line for line in f.read_text().splitlines() if line.startswith("#")][-1]
            names = header.lstrip("# ").split()
            frames.append(pd.DataFrame(np.atleast_2d(np.loadtxt(f, comments="#")), columns=names))
        table = pd.concat(frames, ignore_index=True).drop_duplicates("Time", keep="last")
        return table.rename(columns={"Time": "iteration", "Cl": "cl", "Cd": "cd", "CmPitch": "cm"})
