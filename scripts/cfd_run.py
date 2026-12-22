"""Run a smaller copy of Massimiliano Toffoli's 2026 half-car OpenFOAM study and keep its streamlines.

    python scripts/cfd_run.py OpenFOAM_F1_sample_case.zip data/cfd-run

The study's flow field isn't published, only one picture of it. This keeps its car, speed, moving ground, still wheels
and k-omega SST model, but uses far fewer cells and treats the air as incompressible. It needs OpenFOAM v2606 and
meshoptimizer. The lines go to scripts/cfd_lines.npz, where cfd_car.py finds them.
"""
import argparse
import base64
import os
import re
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import numpy as np

SPEED, RHO, NU = 91.7, 1.189, 1.53e-5  # the study's air: 1 bar and 293 K
PARTS = ("car", "FW", "RW", "FWHL", "RWHL")
ERROR = 3e-4  # m, how far a surface may move when it is thinned for meshing
# Refinement: a cell at level n is CELL / 2**n. Boxes are (level, low corner, high corner) in the case's metres.
# Known gap: the airbox's pressure coefficient is 0.36 where the study has 0.90, because the halo's wake reaches it.
# With cells half the size on the halo and a quarter of the size behind it, that had risen to 0.72 after 450 steps. It
# was still climbing, and so was the drag, so that fix needs a longer run.
CELL = 1 / 3
BOXES = {"far": (1, (-5, -1, -1), (20, 4.5, 4)), "mid": (2, (-3, -1, -1), (12, 2.4, 2.2)),
         "near": (3, (-1.8, -1, -1), (7.5, 1.4, 1.4)), "close": (4, (-1.4, -1, -1), (4.6, 1.02, 1.05))}
LEVELS = {"car": 5, "FW": 6, "RW": 6, "FWHL": 5, "RWHL": 5}
# The study's own readings, averaged over its last 1,000 iterations, at its own probe points.
PROBES = {"sidepod": [(1.19, y, z) for y in (.6, .55943, .51885, .47828, .4377, .39713)
                      for z in (.5493, .52547, .50165)],
          "airbox": [(1.85, .1261, .8975)] + [(1.85, y, z) for y in (.10667, .08, .05333, .02667)
                                              for z in (.93, .8975, .865)]}
# The row of air to follow: one flat sheet ahead of the car, spaced and tilted as in the study's picture.
START, END, SHEET, SPACING = -2.4, 5.9, 1.9, 3.75 / 199  # m
STUDY = "Sample_Case/Example_case/"
LINES, GRAIN = Path(__file__).with_name("cfd_lines.npz"), 4096  # whole numbers of 1/4096 m, or of the car's speed
OPENFOAM = Path.home() / "Applications/OpenFOAM-v2606.app/Contents/Resources/etc/openfoam"
# Open MPI starts up over Wi-Fi, which macOS's firewall blocks for this unsigned build. Loopback needs no rule.
LOCAL_MPI = {"PMIX_MCA_pif_base_retain_loopback": "1", "PMIX_MCA_ptl_tcp_if_include": "lo0", "OMPI_MCA_btl": "self,sm"}


def surface(zf: ZipFile, stem: str) -> np.ndarray:
    """One of the study's surfaces, open at the symmetry plane and thinned to within ERROR."""
    import meshoptimizer as mo
    raw = zf.read(f"{STUDY}constant/geometry/F1_{stem}_m_half.stl")
    n = int.from_bytes(raw[80:84], "little")
    tri = np.ndarray((n, 3, 3), "<f4", raw, 96, strides=(50, 12, 4))
    corners = np.ascontiguousarray(tri[np.abs(tri[:, :, 1]).max(1) > 1e-6].reshape(-1, 3))
    corners[corners == 0] = 0  # -0.0 and 0.0 must weld
    points, index = np.unique(corners.view("V12").ravel(), return_inverse=True)
    xyz, faces = points.view("<f4").reshape(-1, 3), index.astype(np.uint32)
    out = np.empty(faces.size, np.uint32)
    kept = mo.simplify(out, faces, xyz, target_index_count=0, target_error=ERROR / mo.simplify_scale(xyz))
    return xyz[out[:kept].reshape(-1, 3)]


def write_stl(path: Path, tri: np.ndarray) -> None:
    facets = np.zeros(len(tri), [("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("extra", "<u2")])
    facets["corners"] = tri
    path.write_bytes(bytes(80) + len(tri).to_bytes(4, "little") + facets.tobytes())


def vectors(points) -> str:
    return "(" + " ".join("({:.6g} {:.6g} {:.6g})".format(*p) for p in points) + ")"


def dictionaries(cell: float, iterations: int, cores: int, layers: int) -> dict[str, str]:
    """Every OpenFOAM file but the surfaces and the starting fields."""
    nx, ny, nz = round(40 / cell), round(8 / cell), round(6 / cell)
    per_part = "\n".join
    probes = "\n".join(f"    {name} {{ type probes; libs (sampling); fields (p U); writeControl timeStep; "
                       f"probeLocations {vectors(points)}; }}" for name, points in PROBES.items())
    return {
        "system/blockMeshDict": f"""
scale 1;
vertices ((-10 0 0) (30 0 0) (30 8 0) (-10 8 0) (-10 0 6) (30 0 6) (30 8 6) (-10 8 6));
blocks (hex (0 1 2 3 4 5 6 7) ({nx} {ny} {nz}) simpleGrading (1 1 1));
boundary
(
    symmetry {{ type symmetry; faces ((0 1 5 4)); }}
    inlet    {{ type patch; faces ((0 4 7 3)); }}
    outlet   {{ type patch; faces ((1 2 6 5)); }}
    side     {{ type patch; faces ((3 7 6 2)); }}
    roof     {{ type patch; faces ((4 5 6 7)); }}
    ground   {{ type wall; faces ((0 3 2 1)); }}
);
""",
        "system/surfaceFeatureExtractDict": per_part(
            f"{p}.stl {{ extractionMethod extractFromSurface; includedAngle 140; "
            "subsetFeatures { nonManifoldEdges no; openEdges no; } }" for p in LEVELS),
        "system/snappyHexMeshDict": f"""
castellatedMesh true;
snap true;
addLayers {"true" if layers else "false"};
geometry
{{
{per_part(f"    {p}.stl {{ type triSurfaceMesh; name {p}; }}" for p in LEVELS)}
{per_part(f"    {n} {{ type searchableBox; min ({a[0]} {a[1]} {a[2]}); max ({b[0]} {b[1]} {b[2]}); }}"
          for n, (_, a, b) in BOXES.items())}
}}
castellatedMeshControls
{{
    maxLocalCells 4000000; maxGlobalCells 8000000; minRefinementCells 10; maxLoadUnbalance 0.1;
    nCellsBetweenLevels 2; resolveFeatureAngle 40; allowFreeStandingZoneFaces false;
    locationInMesh (-4.013 2.017 2.011);
    features ({" ".join(f'{{ file "{p}.eMesh"; level {LEVELS[p]}; }}' for p in LEVELS)});
    refinementSurfaces
    {{
{per_part(f"        {p} {{ level ({n} {n}); patchInfo {{ type wall; inGroups (model); }} }}"
          for p, n in LEVELS.items())}
    }}
    refinementRegions
    {{
{per_part(f"        {n} {{ mode inside; levels ((1e15 {level})); }}" for n, (level, *_) in BOXES.items())}
        FW {{ mode distance; levels ((0.04 5)); }}
        RW {{ mode distance; levels ((0.04 5)); }}
    }}
}}
snapControls
{{
    nSmoothPatch 3; tolerance 2; nSolveIter 50; nRelaxIter 5; nFeatureSnapIter 10;
    implicitFeatureSnap false; explicitFeatureSnap true; multiRegionFeatureSnap false;
}}
addLayersControls
{{
    relativeSizes true; expansionRatio 1.4; finalLayerThickness 0.4; minThickness 0.05; nGrow 0;
    layers {{ "({"|".join(LEVELS)})" {{ nSurfaceLayers {layers}; }} }}
    featureAngle 130; slipFeatureAngle 30; nRelaxIter 5; nSmoothSurfaceNormals 1; nSmoothNormals 3;
    nSmoothThickness 10; maxFaceThicknessRatio 0.5; maxThicknessToMedialRatio 0.3; minMedialAxisAngle 90;
    nBufferCellsNoExtrude 0; nLayerIter 10;
}}
meshQualityControls
{{
    maxNonOrtho 65; maxBoundarySkewness 20; maxInternalSkewness 4; maxConcave 80; minVol 1e-14; minTetQuality 1e-15;
    minArea -1; minTwist 0.02; minDeterminant 0.001; minFaceWeight 0.05; minVolRatio 0.01; minTriangleTwist -1;
    nSmoothScale 4; errorReduction 0.75; relaxed {{ maxNonOrtho 75; }}
}}
mergeTolerance 1e-6;
""",
        "system/decomposeParDict": f"numberOfSubdomains {cores};\nmethod scotch;\n",
        "system/controlDict": f"""
application simpleFoam;
startFrom latestTime; startTime 0; stopAt endTime; endTime {iterations}; deltaT 1;
writeControl timeStep; writeInterval {iterations}; purgeWrite 1; writeFormat binary; writePrecision 7;
timeFormat general; timePrecision 6; runTimeModifiable true;
functions
{{
    mean
    {{
        type fieldAverage; libs (fieldFunctionObjects); writeControl writeTime; timeStart {iterations * 2 // 3};
        fields (U {{ mean on; prime2Mean off; base time; }} p {{ mean on; prime2Mean off; base time; }});
    }}
    body
    {{
        type forceCoeffs; libs (forces); patches (car); rho rhoInf; rhoInf {RHO}; pRef 1325; magUInf {SPEED};
        lRef 5; Aref 0.7; CofR (0 0 0); liftDir (0 0 1); dragDir (1 0 0); pitchAxis (0 1 0); writeControl timeStep;
    }}
{probes}
}}
""",
        "system/fvSchemes": """
ddtSchemes { default steadyState; }
gradSchemes
{
    default Gauss linear; limited cellLimited Gauss linear 1;
    grad(U) $limited; grad(k) $limited; grad(omega) $limited;
}
divSchemes
{
    default none; div(phi,U) bounded Gauss linearUpwind limited;
    div(phi,k) bounded Gauss upwind; div(phi,omega) bounded Gauss upwind;
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear limited corrected 0.5; }
interpolationSchemes { default linear; }
snGradSchemes { default limited corrected 0.5; }
wallDist { method meshWave; }
""",
        "system/fvSolution": """
solvers
{
    p { solver GAMG; smoother GaussSeidel; tolerance 1e-8; relTol 0.05; }
    Phi { $p; relTol 0.01; }
    "(U|k|omega)" { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-9; relTol 0.1; nSweeps 1; }
}
SIMPLE { consistent yes; nNonOrthogonalCorrectors 0; }
potentialFlow { nNonOrthogonalCorrectors 10; }
relaxationFactors { equations { U 0.8; "(k|omega)" 0.7; } }
cache { grad(U); }
""",
        "constant/transportProperties": f"transportModel Newtonian;\nnu {NU};\n",
        "constant/turbulenceProperties": "simulationType RAS;\n"
                                         "RAS { RASModel kOmegaSST; turbulence on; printCoeffs on; }\n"}


def fields() -> dict[str, tuple[str, str]]:
    """Starting fields. The study's inlet values, with walls that work at any distance from the surface."""
    wind, k, w = f"uniform ({SPEED} 0 0)", "uniform 1e-3", "uniform 1.78"

    def field(kind, dims, inside, inlet, outlet, ground, car):
        return kind, f"""
dimensions [{dims}];
internalField {inside};
boundaryField
{{
    #includeEtc "caseDicts/setConstraintTypes"
    "(side|roof)" {{ type slip; }}
    inlet {{ {inlet} }}
    outlet {{ {outlet} }}
    ground {{ {ground} }}
    "({"|".join(LEVELS)})" {{ {car} }}
}}
"""

    def fixed(value):
        return f"type fixedValue; value {value};"

    def leaves(value):
        return f"type inletOutlet; inletValue {value}; value {value};"

    k_wall, w_wall = f"type kqRWallFunction; value {k};", f"type omegaWallFunction; value {w};"
    nut_wall, calculated = "type nutUSpaldingWallFunction; value uniform 0;", "type calculated; value uniform 0;"
    return {"U": field("volVectorField", "0 1 -1 0 0 0 0", wind, fixed(wind), leaves(wind), fixed(wind),
                       "type noSlip;"),
            "p": field("volScalarField", "0 2 -2 0 0 0 0", "uniform 0", "type zeroGradient;", fixed("uniform 0"),
                       "type zeroGradient;", "type zeroGradient;"),
            "k": field("volScalarField", "0 2 -2 0 0 0 0", k, fixed(k), leaves(k), k_wall, k_wall),
            "omega": field("volScalarField", "0 0 -1 0 0 0 0", w, fixed(w), leaves(w), w_wall, w_wall),
            "nut": field("volScalarField", "0 2 -1 0 0 0 0", "uniform 5.6e-4", calculated, calculated, nut_wall,
                         nut_wall)}


def openfoam_file(path: Path, kind: str, text: str) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"FoamFile {{ version 2.0; format ascii; class {kind}; object {path.name}; }}\n{text}")


def write_case(zf: ZipFile, case: Path, cell: float, iterations: int, cores: int, layers: int) -> None:
    (case / "constant/triSurface").mkdir(parents=True, exist_ok=True)
    for part in PARTS:
        tri = surface(zf, part)
        write_stl(case / f"constant/triSurface/{part}.stl", tri)
        print(f"{part}: {len(tri):,} triangles")
    files = {name: ("dictionary", text) for name, text in dictionaries(cell, iterations, cores, layers).items()}
    files |= {f"0/{name}": value for name, value in fields().items()}
    for name, (kind, text) in files.items():
        openfoam_file(case / name, kind, text)


def foam(case: Path, command: str, cores: int = 1) -> str:
    """Run one OpenFOAM program in the case, keeping what it prints in log.<program>."""
    log = case / f"log.{command.split()[0]}"
    if cores > 1:
        command = f"mpirun --oversubscribe -np {cores} {command} -parallel"
    with open(log, "w") as out:
        done = subprocess.run([OPENFOAM, "-c", command], cwd=case, env=os.environ | LOCAL_MPI, stdout=out,
                              stderr=subprocess.STDOUT)
    text = log.read_text(errors="replace")
    if done.returncode or "FOAM FATAL" in text:
        sys.exit(f"{command} failed, see {log}\n" + "\n".join(text.splitlines()[-25:]))
    return text


def averaged(text: str, steps: int) -> np.ndarray:
    """A probe or force history's mean over its last `steps` rows: a row for each probe, or a value for each column."""
    rows = [line for line in text.splitlines() if line.strip() and line[0] != "#"][-steps:]
    values = [[v.split() for v in re.findall(r"\(([^()]*)\)", row)] or row.split()[1:] for row in rows]
    return np.array(values, float).mean(0)


def compare(zf: ZipFile, case: Path, steps: int) -> dict[str, list[float]]:
    """Print the air at the two cooling inlets and the body's forces beside the study's own readings, and give back
    the forces: here, then the study's."""
    def ours(name):
        return (case / "postProcessing" / name).read_text()

    def theirs(name):
        return zf.read(f"{STUDY}postProcessing/{name}").decode()

    q = SPEED ** 2 / 2
    for name in PROBES:
        for who, read, folder, n, base, scale in (("here", ours, name, steps, 0, q),
                                                  ("study", theirs, f"probes_{name}", 1000, 1e5, RHO * q)):
            speed = np.linalg.norm(averaged(read(f"{folder}/0/U"), n), axis=1).mean()
            pressure = (averaged(read(f"{folder}/0/p"), n).mean() - base) / scale
            print(f"{name} inlet, {who}: {speed:.1f} m/s, pressure coefficient {pressure:.2f}")
    # The study divides by air at 1.225 kg/m3 and wrote its forces every 500 iterations.
    here, study = averaged(ours("body/0/coefficient.dat"), steps), averaged(theirs("forceCoeffs/0/forceCoeffs.dat"), 3)
    forces = {"drag": [here[0] * RHO / 1.225, study[1]], "lift": [here[3] * RHO / 1.225, study[2]]}
    for name, (mine, published) in forces.items():
        print(f"body {name}, here: {mine:.3f}, study: {published:.3f}")
    return forces


def read_lines(text: str) -> list[np.ndarray]:
    """OpenFOAM's VTK lines as rows of x, y, z and air speed over the car's own."""
    kinds, data = {"Float32": "<f4", "Int32": "<i4"}, {}
    for kind, name, body in re.findall(r"<DataArray type='(\w+)' Name='(\w+)'[^>]*>([^<]*)", text):
        data[name] = np.frombuffer(base64.b64decode(body), kinds[kind], offset=8)
    speed = np.linalg.norm(data["UMean"].reshape(-1, 3), axis=1) / SPEED
    rows = np.column_stack([data["Points"].reshape(-1, 3), speed])
    return np.split(rows[data["connectivity"]], data["offsets"][:-1])


def simplify(line: np.ndarray, metres: float = .0005, speed: float = .01) -> np.ndarray:
    """Drop points that a straight line between their neighbours already gives, in place and in speed."""
    scaled = line * [1, 1, 1, metres / speed]
    along = np.append(0, np.cumsum(np.linalg.norm(np.diff(line[:, :3], axis=0), axis=1)))
    keep = np.zeros(len(line), bool)
    keep[[0, -1]] = True
    spans = [(0, len(line) - 1)]
    while spans:
        a, b = spans.pop()
        if b - a < 2:
            continue
        s = (along[a + 1:b, None] - along[a]) / (along[b] - along[a])
        gap = np.linalg.norm(scaled[a + 1:b] - (scaled[a] * (1 - s) + scaled[b] * s), axis=1)
        if gap.max() > metres:
            m = a + 1 + int(gap.argmax())
            keep[m] = True
            spans += [(a, m), (m, b)]
    return line[keep]


def streamlines(case: Path, cores: int) -> list[np.ndarray]:
    """Follow the row of air through the averaged flow, from ahead of the car to just behind it."""
    y = np.arange(.0026, SHEET, SPACING)
    row = np.column_stack([np.full(len(y), START), y, .25 + y / 15])
    openfoam_file(case / "system/lines", "dictionary", f"""
type streamLine; libs (fieldFunctionObjects); writeControl writeTime; setFormat vtk;
U UMean; fields (UMean); direction forward; lifeTime 1500; trackLength 0.01; cloud tracks;
seedSampleSet {{ type cloud; axis xyz; points {vectors(row)}; }}
""")
    foam(case, "postProcess -func lines -latestTime", cores)
    path, = case.glob("postProcessing/sets/lines/*/track0.vtp")
    lines = [line[:np.argmax(np.append(line[:, 0], np.inf) > END)] for line in read_lines(path.read_text())]
    return [simplify(line) for line in lines if len(line) > 1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("archive", type=Path)
    parser.add_argument("case", type=Path)
    parser.add_argument("--cell", type=float, default=CELL, help="background cell, m")
    parser.add_argument("--iterations", type=int, default=450)
    parser.add_argument("--cores", type=int, default=8)
    parser.add_argument("--layers", type=int, default=3)
    parser.add_argument("--solved", action="store_true", help="the case has already run: only export its lines")
    a = parser.parse_args()
    with ZipFile(a.archive) as zf:
        if not a.solved:
            write_case(zf, a.case, a.cell, a.iterations, a.cores, a.layers)
            for step in ("surfaceFeatureExtract", "blockMesh", "decomposePar -force -copyZero"):
                foam(a.case, step)
            for step in ("snappyHexMesh -overwrite", "checkMesh", "renumberMesh -overwrite",
                         "potentialFoam -initialiseUBCs", "simpleFoam"):
                foam(a.case, step, a.cores)
        forces = compare(zf, a.case, round(.4 * a.iterations))
    cells = int(re.search(r"cells:\s+(\d+)", (a.case / "log.checkMesh").read_text())[1])
    lines = streamlines(a.case, a.cores)
    np.savez_compressed(LINES, points=np.round(np.concatenate(lines) * GRAIN).astype(np.int16),
                        count=[len(line) for line in lines], cells=cells, **forces)
    print(f"{cells:,} cells, {len(lines)} lines, {sum(map(len, lines)):,} points, {LINES.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
