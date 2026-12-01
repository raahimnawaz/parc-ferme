"""Write an OpenFOAM case: half a model over a moving ground in a box, meshed by snappyHexMesh, solved by simpleFoam.

x runs downstream, y along the span with the symmetry plane at 0, z up from the ground. The set-up follows what
published OpenFOAM studies near the ground found to decide the answer: walls resolved to y+ of about 1 where the flow
may separate, wall functions that hold at any y+, refinement boxes that contain the gap and the separated region, and
the tunnel's own walls where there was one.
"""

from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from .surface import Surface


@dataclass(frozen=True)
class Flow:
    speed: float = 30.0            # m/s
    nu: float = 1.5e-5             # m²/s
    turbulence: float = 0.002      # streamwise rms over the mean
    viscosity_ratio: float = 10.0  # eddy over molecular viscosity at the inlet (assumed)

    @property
    def k(self) -> float:
        return 1.5 * (self.turbulence * self.speed) ** 2

    @property
    def omega(self) -> float:
        return self.k / (self.viscosity_ratio * self.nu)


@dataclass(frozen=True)
class Box:
    """The fluid around the model [m]: x from `front` to `back`, the side wall at y = `side`, the roof at z = `roof`."""

    front: float
    back: float
    side: float
    roof: float


@dataclass(frozen=True)
class Mesh:
    """Cell sizes by refinement level: a cell at level n is cube / 2**n. Layers grow from `first` by `growth`."""

    cube: float                    # background cell [m]
    surface: int = 5
    nose: int = 6                  # where the surface curves
    edge: int = 7                  # along sharp edges
    gap: int = 5                   # between the model and the ground
    near: int = 3                  # around the model
    wake: int = 4                  # behind it
    first: float = 1.5e-5          # first layer [m]
    growth: float = 1.25
    layers: int = 18
    ground_first: float = 3e-4
    ground_layers: int = 4

    def size(self, level: int) -> float:
        return self.cube / 2**level

    def finer(self, ratio: float) -> "Mesh":
        """Every cell `ratio` times smaller, with the layers' first cell and total thickness kept."""
        return replace(self, cube=self.cube / ratio)

    @property
    def layer_stack(self) -> float:
        return self.first * (self.growth**self.layers - 1) / (self.growth - 1)


@dataclass(frozen=True)
class Numerics:
    iterations: int = 2000
    convection: str = "bounded Gauss linearUpwind limited"
    turbulence: str = "bounded Gauss limitedLinear 1"
    relax_u: float = 0.8
    relax_k: float = 0.7
    processes: int = 8


def _text(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dict):
        return "{ " + " ".join(f"{k} {_text(v)}" if isinstance(v, dict) else f"{k} {_text(v)};"
                               for k, v in value.items()) + " }"
    if isinstance(value, tuple | list | np.ndarray):
        return "(" + " ".join(_text(v) for v in value) + ")"
    if isinstance(value, float | np.floating):
        return f"{float(value):.10g}"
    return str(value)


def dictionary(entries: dict, depth: int = 0) -> str:
    """OpenFOAM dictionary syntax."""
    pad, lines = "    " * depth, []
    for key, value in entries.items():
        if isinstance(value, dict):
            lines += [f"{pad}{key}", pad + "{", dictionary(value, depth + 1), pad + "}"]
        elif value is None:
            lines.append(f"{pad}{key};")
        else:
            lines.append(f"{pad}{key} {_text(value)};")
    return "\n".join(lines)


def _write(case: Path, name: str, entries: dict, kind: str = "dictionary") -> None:
    path = case / name
    path.parent.mkdir(parents=True, exist_ok=True)
    head = {"FoamFile": {"version": "2.0", "format": "ascii", "class": kind, "object": path.name}}
    path.write_text(dictionary(head) + "\n\n" + dictionary(entries) + "\n")


def _block(box: Box, cube: float) -> dict:
    n = [max(1, round(d / cube)) for d in (box.back - box.front, box.side, box.roof)]
    corners = [(x, y, z) for z in (0.0, box.roof) for x, y in
               ((box.front, 0.0), (box.back, 0.0), (box.back, box.side), (box.front, box.side))]
    faces = {"inlet": ("patch", (0, 4, 7, 3)), "outlet": ("patch", (1, 2, 6, 5)), "symmetry": ("symmetryPlane",
             (0, 1, 5, 4)), "side": ("patch", (3, 7, 6, 2)), "ground": ("wall", (0, 3, 2, 1)), "roof": ("patch",
             (4, 5, 6, 7))}
    return {"scale": 1, "vertices": corners,
            "blocks": [f"hex (0 1 2 3 4 5 6 7) {_text(n)} simpleGrading (1 1 1)"],
            "boundary": [f"{name} {_text({'type': kind, 'faces': [face]})}" for name, (kind, face) in faces.items()]}


def _boxes(parts: dict[str, Surface], mesh: Mesh) -> dict:
    """Refinement boxes around the model, in the gap under it and in its wake."""
    low = np.min([p.bounds[0] for p in parts.values()], axis=0)
    high = np.max([p.bounds[1] for p in parts.values()], axis=0)
    length = high[0] - low[0]
    def box(front, back, side, top, level):
        return (low[0] - front * length, -1.0, -1.0), (high[0] + back * length, high[1] + side * length, top), level

    return {"near": box(0.6, 1.2, 0.3, high[2] + 0.6 * length, mesh.near),
            "wake": box(0.2, 0.7, 0.3, high[2] + 0.1 * length, mesh.wake),
            "gap": box(0.0, 0.1, 0.05, low[2] + 0.25 * length, mesh.gap)}


def _snappy(parts: dict[str, Surface], boxes: dict, box: Box, mesh: Mesh, edges: list[str]) -> dict:
    surface = mesh.size(mesh.surface)
    inside = (box.front + 0.31 * mesh.cube, box.side - 0.37 * mesh.cube, box.roof - 0.41 * mesh.cube)
    geometry = {f"{name}.stl": {"type": "triSurfaceMesh", "name": name} for name in parts}
    geometry |= {name: {"type": "searchableBox", "min": low, "max": high} for name, (low, high, _) in boxes.items()}
    regions = {name: {"mode": "inside", "levels": [(1e15, level)]} for name, (_, _, level) in boxes.items()}
    regions |= {name: {"mode": "distance", "levels": [(4 * surface, mesh.surface), (12 * surface, mesh.surface - 1),
                                                      (40 * surface, mesh.surface - 2)]} for name in parts}
    layers = {f'"{name}.*"': {"nSurfaceLayers": mesh.layers, "firstLayerThickness": mesh.first,
                             "expansionRatio": mesh.growth, "minThickness": mesh.first} for name in parts}
    layers["ground"] = {"nSurfaceLayers": mesh.ground_layers, "firstLayerThickness": mesh.ground_first,
                        "expansionRatio": 1.3, "minThickness": mesh.ground_first / 3}
    return {
        "castellatedMesh": True, "snap": True, "addLayers": True,
        "geometry": geometry,
        "castellatedMeshControls": {
            "maxLocalCells": 4000000, "maxGlobalCells": 12000000, "minRefinementCells": 0, "maxLoadUnbalance": 0.1,
            "nCellsBetweenLevels": 3,
            "features": [{"file": f'"{e}"', "level": mesh.edge} for e in edges],
            "refinementSurfaces": {name: {"level": (mesh.surface, mesh.nose), "patchInfo": {"type": "wall",
                                   "inGroups": "(model)"}} for name in parts},
            "resolveFeatureAngle": 20, "refinementRegions": regions,
            "locationInMesh": inside, "allowFreeStandingZoneFaces": False},
        "snapControls": {"nSmoothPatch": 5, "tolerance": 2.0, "nSolveIter": 100, "nRelaxIter": 8,
                         "nFeatureSnapIter": 15, "implicitFeatureSnap": False, "explicitFeatureSnap": True,
                         "multiRegionFeatureSnap": False},
        "addLayersControls": {
            "relativeSizes": False, "layers": layers, "firstLayerThickness": mesh.first,
            "expansionRatio": mesh.growth, "minThickness": mesh.first, "nGrow": 0, "featureAngle": 200,
            "slipFeatureAngle": 30, "nRelaxIter": 8, "nSmoothSurfaceNormals": 2, "nSmoothNormals": 5,
            "nSmoothThickness": 10, "maxFaceThicknessRatio": 0.6, "maxThicknessToMedialRatio": 0.4,
            "minMedialAxisAngle": 90, "nBufferCellsNoExtrude": 0, "nLayerIter": 50, "nRelaxedIter": 20,
            "nOuterIter": 1},
        "meshQualityControls": {
            "maxNonOrtho": 70, "maxBoundarySkewness": 20, "maxInternalSkewness": 4, "maxConcave": 80,
            "minVol": 1e-16, "minTetQuality": -1e30, "minArea": -1, "minTwist": 0.02, "minDeterminant": 1e-5,
            "minFaceWeight": 0.02, "minVolRatio": 0.01, "minTriangleTwist": -1, "nSmoothScale": 4,
            "errorReduction": 0.75, "relaxed": {"maxNonOrtho": 75}},
        "mergeTolerance": 1e-6}


def _fields(flow: Flow, parts: list[str]) -> dict:
    wind = f"uniform ({flow.speed:g} 0 0)"
    model = f'"({"|".join(parts)})"'
    slip = {"type": "slip"}

    def field(kind, dims, inner, inlet, outlet, ground, wall):
        return kind, {"dimensions": f"[{dims}]", "internalField": inner, "boundaryField": {
            "inlet": inlet, "outlet": outlet, "ground": ground, model: wall, '"(side|roof)"': slip,
            "symmetry": {"type": "symmetryPlane"}}}

    def fixed(v):
        return {"type": "fixedValue", "value": v}

    def out(v):
        return {"type": "inletOutlet", "inletValue": v, "value": v}

    zero = {"type": "zeroGradient"}
    k, w, nut = f"uniform {flow.k:.6g}", f"uniform {flow.omega:.6g}", f"uniform {flow.viscosity_ratio * flow.nu:.6g}"
    k_wall = {"type": "kqRWallFunction", "value": k}
    w_wall = {"type": "omegaWallFunction", "blending": "binomial", "n": 2, "value": w}
    nut_wall = {"type": "nutUSpaldingWallFunction", "value": "uniform 0"}
    calc = {"type": "calculated", "value": nut}
    return {"U": field("volVectorField", "0 1 -1 0 0 0 0", wind, fixed(wind), out(wind), fixed(wind),
                       {"type": "noSlip"}),
            "p": field("volScalarField", "0 2 -2 0 0 0 0", "uniform 0", zero, fixed("uniform 0"), zero, zero),
            "k": field("volScalarField", "0 2 -2 0 0 0 0", k, fixed(k), out(k), k_wall, k_wall),
            "omega": field("volScalarField", "0 0 -1 0 0 0 0", w, fixed(w), out(w), w_wall, w_wall),
            "nut": field("volScalarField", "0 2 -1 0 0 0 0", nut, calc, calc, nut_wall, nut_wall)}


def _functions(flow: Flow, parts: list[str], chord: float, half_area: float, pivot) -> dict:
    def forces(patches):
        return {"type": "forceCoeffs", "libs": ["forces"], "writeControl": "timeStep", "writeInterval": 1,
                "log": False, "patches": patches, "rho": "rhoInf", "rhoInf": 1, "liftDir": (0, 0, -1),
                "dragDir": (1, 0, 0), "CofR": pivot, "pitchAxis": (0, 1, 0), "magUInf": flow.speed, "lRef": chord,
                "Aref": half_area, "coefficients": ["Cd", "Cl", "CmPitch"]}

    write = {"writeControl": "writeTime"}
    return {"model": forces(parts), **{name: forces([name]) for name in parts},
            "residuals": {"type": "solverInfo", "libs": ["utilityFunctionObjects"], "fields": ["U", "p", "k", "omega"]},
            "yPlus": {"type": "yPlus", "libs": ["fieldFunctionObjects"], **write},
            "wallShearStress": {"type": "wallShearStress", "libs": ["fieldFunctionObjects"], **write}}


def write(case: Path, parts: dict[str, Surface], chord: float, area: float, pivot, flow: Flow, box: Box, mesh: Mesh,
          numerics: Numerics) -> None:
    """Everything OpenFOAM needs to mesh and solve the y > 0 half of `parts`."""
    case = Path(case)
    (case / "constant/triSurface").mkdir(parents=True, exist_ok=True)
    for name, s in parts.items():
        s.write(case / f"constant/triSurface/{name}.stl")
    names = list(parts)
    boxes = _boxes(parts, mesh)
    _write(case, "system/blockMeshDict", _block(box, mesh.cube))
    _write(case, "system/surfaceFeatureExtractDict", {f"{n}.stl": {
        "extractionMethod": "extractFromSurface", "includedAngle": 150, "subsetFeatures": {
            "nonManifoldEdges": False, "openEdges": True}, "writeObj": False} for n in names})
    _write(case, "system/snappyHexMeshDict", _snappy(parts, boxes, box, mesh, [f"{n}.eMesh" for n in names]))
    _write(case, "system/decomposeParDict", {"numberOfSubdomains": numerics.processes, "method": "scotch"})
    _write(case, "system/controlDict", {
        "application": "simpleFoam", "startFrom": "latestTime", "startTime": 0, "stopAt": "endTime",
        "endTime": numerics.iterations, "deltaT": 1, "writeControl": "timeStep",
        "writeInterval": max(1, numerics.iterations // 4), "purgeWrite": 1, "writeFormat": "binary",
        "writePrecision": 8, "writeCompression": False, "timeFormat": "general", "timePrecision": 8,
        "runTimeModifiable": True, "functions": _functions(flow, names, chord, area / 2, pivot)})
    _write(case, "system/fvSchemes", {
        "ddtSchemes": {"default": "steadyState"},
        "gradSchemes": {"default": "Gauss linear", "limited": "cellLimited Gauss linear 1",
                        "grad(k)": "cellLimited Gauss linear 1", "grad(omega)": "cellLimited Gauss linear 1"},
        "divSchemes": {"default": "none", "div(phi,U)": numerics.convection, "div(phi,k)": numerics.turbulence,
                       "div(phi,omega)": numerics.turbulence, "div((nuEff*dev2(T(grad(U)))))": "Gauss linear"},
        "laplacianSchemes": {"default": "Gauss linear limited corrected 0.5"},
        "interpolationSchemes": {"default": "linear"},
        "snGradSchemes": {"default": "limited corrected 0.5"}, "wallDist": {"method": "meshWave"}})
    smooth = {"solver": "smoothSolver", "smoother": "symGaussSeidel", "tolerance": 1e-9, "relTol": 0.1,
              "nSweeps": 1}
    _write(case, "system/fvSolution", {
        "solvers": {"p": {"solver": "GAMG", "smoother": "GaussSeidel", "tolerance": 1e-8, "relTol": 0.05},
                    "Phi": {"$p": None}, '"(U|k|omega)"': smooth},
        "SIMPLE": {"consistent": True, "nNonOrthogonalCorrectors": 0},
        "potentialFlow": {"nNonOrthogonalCorrectors": 10},
        "relaxationFactors": {"equations": {"U": numerics.relax_u, '"(k|omega)"': numerics.relax_k}}})
    _write(case, "constant/transportProperties", {"transportModel": "Newtonian", "nu": flow.nu})
    _write(case, "constant/turbulenceProperties", {"simulationType": "RAS", "RAS": {
        "RASModel": "kOmegaSST", "turbulence": True, "printCoeffs": True}})
    for name, (kind, entries) in _fields(flow, names).items():
        _write(case, f"0.orig/{name}", entries, kind)
