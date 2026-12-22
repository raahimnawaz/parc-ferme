"""Build the site's 3D car and flow image from Massimiliano Toffoli's 2026 OpenFOAM study.

Download OpenFOAM_F1_sample_case.zip from https://doi.org/10.5281/zenodo.23604411 (CC BY 4.0), then

    python scripts/cfd_car.py OpenFOAM_F1_sample_case.zip src/parc_ferme/site/static

It needs Pillow and meshoptimizer as well as the package's own dependencies. The airflow lines come from
scripts/cfd_lines.npz, which cfd_run.py makes.
"""
import hashlib
import json
import struct
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import meshoptimizer as mo
import numpy as np
from PIL import Image

from cfd_run import GRAIN, LINES, SPEED, STUDY

RECORD_MD5 = "1627311ea1645e64c09fa8f59b96467f"
CREDIT = ("Geometry from M. Toffoli, Active Front Wing Deflection and Cooling-Inlet Capture on a 2026 F1 Car: "
          "An OpenFOAM Study, https://doi.org/10.5281/zenodo.23604411, CC BY 4.0. "
          "Half-car surfaces mirrored and simplified for display, tyres split from wheels. "
          "The airflow lines come from parc-ferme's own smaller run of the study's case.")
# Case C3's surfaces: file stem, triangles kept on the half car, material.
SURFACES = (("car", 56_000, "body"), ("FW", 16_000, "wings"), ("RW", 7_000, "wings"),
            ("FWHL", 3_000, "suspension"), ("RWHL", 3_000, "suspension"))
# The study's wheels are plain rounds fused to the suspension: axle (x, z) and inner face (y) in the case's metres.
WHEELS = {"FWHL": ("F", (.0400, .3522), .605), "RWHL": ("R", (3.4400, .3598), .525)}
RIM = .24  # m, where an 18-inch wheel meets its tyre
# Air speed (km/h) and its colour: the study's blue to white to red, lighter so slow air shows on black, and brighter
# again where air is faster than the car's own 330. dash.css draws the same scale as the key.
AIR = ((0, "1f5bff"), (115, "4f9bff"), (200, "e9d9cf"), (265, "f0785a"), (330, "a01826"), (400, "ff2323"))
# Milliseconds of flow the streak picture covers: from one streak to the next, and from its top row to its bottom one.
# The slowest line takes 154 ms to cross. car3d.js slides the picture by the same two numbers.
STREAK, SHEET = 18, 200
# Colour and roughness when the model loads. The pages repaint these by name.
MATERIALS = {"body": ("8c9196", .55), "wings": ("c6cacf", .5), "suspension": ("2f3135", .85),
             "tyre-FL": ("1f2124", .85), "tyre-FR": ("1f2124", .85), "tyre-RL": ("1f2124", .85),
             "tyre-RR": ("1f2124", .85), "wheel-front": ("4b4f55", .6), "wheel-rear": ("4b4f55", .6)}
CREASE = np.cos(np.radians(40))


def triangles(zf: ZipFile, stem: str) -> np.ndarray:
    """One surface in the case's axes (x downstream, y to the car's right, z up), without the symmetry-plane faces."""
    raw = zf.read(f"{STUDY}constant/geometry/F1_{stem}_m_half.stl")
    n = struct.unpack_from("<I", raw, 80)[0]
    assert len(raw) == 84 + 50 * n, stem
    tri = np.ndarray((n, 3, 3), "<f4", raw, 96, strides=(50, 12, 4))
    return tri[np.abs(tri[:, :, 1]).max(1) > 1e-6]


def revolve(profile: list, axle: tuple, turns: int = 72) -> np.ndarray:
    """Triangles of a profile of (y, radius) points spun round an axle."""
    y, r = np.array(profile, float).T
    angle = np.linspace(0, 2 * np.pi, turns + 1)[:, None]
    grid = np.stack([axle[0] + r * np.cos(angle), np.broadcast_to(y, (turns + 1, len(y))),
                     axle[1] + r * np.sin(angle)], -1)
    grid[-1] = grid[0]
    a, b, c, d = grid[:-1, :-1], grid[1:, :-1], grid[:-1, 1:], grid[1:, 1:]
    return np.concatenate([np.stack([a, b, c], 2).reshape(-1, 3, 3), np.stack([c, b, d], 2).reshape(-1, 3, 3)])


def split_wheel(tri: np.ndarray, axle: tuple, inner: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The tyre, the wheel's two faces and the suspension left over. The rounds are redrawn from their own profile."""
    x, y, z = tri.reshape(-1, 3).T.astype(float)
    r = np.hypot(x - axle[0], z - axle[1])
    outer = y.max()
    across, up = y - (inner + outer) / 2, r - RIM
    angle, reach = np.arctan2(up, across), np.hypot(up, across)
    profile = [(outer, RIM)]
    for low in np.linspace(0, np.pi, 29)[:-1]:
        near = np.flatnonzero((y > inner - 2e-3) & (angle > low) & (angle <= low + np.pi / 28))
        if len(near):
            k = near[reach[near].argmax()]
            profile.append((y[k], r[k]))
    profile.append((inner, RIM))
    faces = np.concatenate([revolve([(outer, 0), (outer, RIM)], axle), revolve([(inner, RIM), (inner, 0)], axle)])
    return revolve(profile, axle), faces, tri[tri[:, :, 1].min(1) < inner - 2e-3]


def weld(tri: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Shared points and faces in glTF axes (y up, nose toward +z)."""
    corners = np.ascontiguousarray(tri.reshape(-1, 3), "<f4")
    corners[corners == 0] = 0  # -0.0 and 0.0 must weld
    points, index = np.unique(corners.view("V12").ravel(), return_inverse=True)
    xyz = points.view("<f4").reshape(-1, 3)
    faces = index.reshape(-1, 3)
    faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 2] != faces[:, 0])]
    xyz = np.ascontiguousarray(np.stack([-xyz[:, 1], xyz[:, 2], -xyz[:, 0]], 1))
    a, b, c = (xyz[faces[:, k]] - xyz.mean(0) for k in range(3))
    if np.einsum("ij,ij->", a, np.cross(b, c)) < 0:
        faces = faces[:, ::-1]
    return xyz, np.ascontiguousarray(faces, np.uint32)


def simplify(xyz: np.ndarray, faces: np.ndarray, target: int) -> tuple[np.ndarray, np.ndarray, float]:
    """Keep about `target` triangles. Returns positions, faces and the error in metres."""
    out = np.empty(faces.size, np.uint32)
    err = np.zeros(1, np.float32)
    k = mo.simplify(out, faces.ravel(), xyz, target_index_count=3 * target, target_error=1e-3, result_error=err)
    used, index = np.unique(out[:k], return_inverse=True)
    return xyz[used], index.reshape(-1, 3).astype(np.uint32), float(err[0]) * mo.simplify_scale(xyz)


def creased(xyz: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Smooth normals, split where faces meet at more than 40 degrees. Returns positions, int8 normals, faces."""
    fn = np.cross(xyz[faces[:, 1]] - xyz[faces[:, 0]], xyz[faces[:, 2]] - xyz[faces[:, 0]]).astype(np.float64)
    keep = np.linalg.norm(fn, axis=1) > 0
    faces, fn = faces[keep], fn[keep]
    unit = fn / np.linalg.norm(fn, axis=1, keepdims=True)
    vertex, face = faces.ravel(), np.repeat(np.arange(len(faces)), 3)
    order = np.argsort(vertex, kind="stable")
    count = np.bincount(vertex, minlength=len(xyz))
    size = count[vertex[order]]
    a = np.repeat(np.arange(len(order)), size)  # every pair of corners that share a vertex
    b = (np.cumsum(count) - count)[vertex[order]][a] + np.arange(len(a)) - np.repeat(np.cumsum(size) - size, size)
    fa, fb = face[order[a]], face[order[b]]
    near = np.einsum("ij,ij->i", unit[fa], unit[fb]) > CREASE
    summed = np.stack([np.bincount(a[near], fn[fb[near], i], len(order)) for i in range(3)], 1)
    normal = np.empty_like(summed)
    normal[order] = summed / np.linalg.norm(summed, axis=1, keepdims=True)
    q = np.round(normal * 127).astype(np.int8)
    key = np.column_stack([vertex.astype(np.int32), q.view(np.uint8).astype(np.int32)])
    corner, first, index = np.unique(key, axis=0, return_index=True, return_inverse=True)
    return xyz[corner[:, 0]], q[first], index.reshape(-1, 3).astype(np.uint32)


def packed(xyz: np.ndarray) -> tuple[np.ndarray, dict]:
    """Positions as 16-bit whole numbers, and the node transform that restores metres."""
    lo, hi = xyz.min(0), xyz.max(0)
    centre, step = (lo + hi) / 2, (hi - lo).max() / 2 / 32767
    position = np.zeros((len(xyz), 4), np.int16)
    position[:, :3] = np.round((xyz - centre) / step)
    return position, dict(centre=centre.astype(float).tolist(), step=float(step))


def mesh_buffers(xyz: np.ndarray, normals: np.ndarray, faces: np.ndarray) -> dict:
    """Quantized, cache-ordered buffers for one part."""
    n = len(xyz)
    index = np.empty(faces.size, np.uint32)
    mo.optimize_vertex_cache(index, faces.ravel(), vertex_count=n)
    remap = np.empty(n, np.uint32)
    mo.optimize_vertex_fetch_remap(remap, index, vertex_count=n)
    order = np.argsort(remap)
    position, place = packed(xyz[order])
    normal = np.zeros((n, 4), np.int8)
    normal[:, :3] = normals[order]
    return dict(POSITION=position, NORMAL=normal, index=remap[index]) | place


def streaks() -> bytes:
    """The picture that slides along the air lines: one streak, faint tail to bright head, as wide as one repeat.

    Its rows say how far the wind has come: no air at the top, then streaks, then a solid line for a still view."""
    along = (np.arange(256) + .5) / 256
    streak = .34 + .66 * np.minimum(np.clip((along - .33) / .6, 0, 1) ** 1.3, np.clip((.96 - along) / .03, 0, 1))
    alpha = np.outer(np.interp(np.arange(64), [1, 3], [0, 1]), streak)
    alpha[60:] = 1
    picture = np.full((*alpha.shape, 4), 255, np.uint8)
    picture[..., 3] = np.round(alpha * 255)
    png = BytesIO()
    Image.fromarray(picture).save(png, "PNG", optimize=True)
    return png.getvalue()


def threads(lines: list[np.ndarray]) -> dict:
    """Airflow lines one pixel wide, coloured by the air's speed, with each point's place on the streak picture."""
    offset, place = np.random.default_rng(7).random(len(lines)), []  # so the streaks don't cross the scene in step
    for line, start in zip(lines, offset, strict=True):
        step = np.linalg.norm(np.diff(line[:, :3], axis=0), axis=1)
        ms = np.append(0, np.cumsum(step / (line[1:, 3] + line[:-1, 3]) * 2 / SPEED * 1000))
        place.append(np.column_stack([ms / STREAK + start, -ms / SHEET]))
    points = np.concatenate(lines)
    at, colours = zip(*AIR, strict=True)
    rgb = np.array([[int(c[k:k + 2], 16) for k in (0, 2, 4)] for c in colours], float)
    colour = np.full((len(points), 4), 255, np.uint8)
    for k in range(3):
        colour[:, k] = np.round((np.interp(points[:, 3] * SPEED * 3.6, at, rgb[:, k]) / 255) ** 2.2 * 255)
    last = np.cumsum([len(line) for line in lines]) - 1
    start = np.delete(np.arange(len(points)), last)
    position, transform = packed(np.stack([-points[:, 1], points[:, 2], -points[:, 0]], 1))
    return dict(name="air", materials=("air", "air"), mode=1, POSITION=position, COLOR_0=colour,
                TEXCOORD_0=np.concatenate(place).astype("<f4"),
                index=np.column_stack([start, start + 1]).ravel()) | transform


def glb(parts: list[dict]) -> bytes:
    """One GLB: each part is drawn twice, the second copy mirrored to the car's left (+x).

    Positions and normals are quantized (KHR_mesh_quantization) but not compressed: model-viewer would need a
    separate decoder script for meshopt compression."""
    body, views, accessors, meshes, nodes = bytearray(), [], [], [], []
    samplers, channels, names = [], [], [*MATERIALS, "air"]

    def keep(raw: bytes, **more) -> int:
        views.append(dict(buffer=0, byteOffset=len(body), byteLength=len(raw)) | more)
        body.extend(raw + b"\0" * (-len(raw) % 4))
        return len(views) - 1

    def store(data: np.ndarray, kind: str, count: int, stride: int | None = None, **more) -> int:
        view = keep(data.tobytes(), **({"byteStride": stride} if stride else {}))
        component = {"i1": 5120, "u1": 5121, "i2": 5122, "u2": 5123, "u4": 5125, "f4": 5126}[data.dtype.str[1:]]
        accessors.append(dict(bufferView=view, componentType=component, count=count, type=kind) | more)
        return len(accessors) - 1

    for p in parts:
        position = p["POSITION"]
        n = len(position)
        attributes = dict(POSITION=store(position, "VEC3", n, 8, min=position[:, :3].min(0).tolist(),
                                         max=position[:, :3].max(0).tolist()))
        if "NORMAL" in p:
            attributes["NORMAL"] = store(p["NORMAL"], "VEC3", n, 4, normalized=True)
        if "COLOR_0" in p:
            attributes["COLOR_0"] = store(p["COLOR_0"], "VEC4", n, 4, normalized=True)
        if "TEXCOORD_0" in p:
            attributes["TEXCOORD_0"] = store(p["TEXCOORD_0"], "VEC2", n)
        index = store(p["index"].astype(np.uint16 if n < 65536 else np.uint32), "SCALAR", p["index"].size)
        (x, y, z), s = p["centre"], p["step"]
        for side, material in zip((1, -1), p["materials"], strict=True):
            mesh = dict(name=p["name"], primitives=[dict(attributes=attributes, indices=index, mode=p.get("mode", 4),
                                                         material=names.index(material))])
            if mesh not in meshes:
                meshes.append(mesh)
            scale = [side * s, s, s]
            if p["name"] == "air":  # no size until 1 s: model-viewer can't hide lines, but it can move through a clip
                sizes = store(np.outer([0, 1, 1], scale).astype("<f4"), "VEC3", 3)
                channels.append(dict(sampler=len(samplers), target=dict(node=len(nodes), path="scale")))
                samplers.append(dict(input=store(np.arange(3, dtype="<f4"), "SCALAR", 3, min=[0], max=[2]),
                                     output=sizes, interpolation="STEP"))
                scale = [0, 0, 0]
            nodes.append(dict(mesh=meshes.index(mesh), translation=[side * x, y, z], scale=scale))
    materials = [dict(name=name, doubleSided=True, pbrMetallicRoughness=dict(
        baseColorFactor=[(int(rgb[k:k + 2], 16) / 255) ** 2.2 for k in (0, 2, 4)] + [1.0],
        metallicFactor=0.0, roughnessFactor=rough)) for name, (rgb, rough) in MATERIALS.items()]
    materials.append(dict(name="air", alphaMode="BLEND", extensions={"KHR_materials_unlit": {}},
                          pbrMetallicRoughness=dict(baseColorTexture=dict(index=0))))
    images = [dict(bufferView=keep(streaks()), mimeType="image/png")]
    doc = dict(asset=dict(version="2.0", generator="parc-ferme scripts/cfd_car.py", copyright=CREDIT),
               extensionsUsed=["KHR_mesh_quantization", "KHR_materials_unlit"],
               extensionsRequired=["KHR_mesh_quantization"], scene=0,
               scenes=[dict(nodes=list(range(len(nodes))))],
               nodes=nodes, meshes=meshes, materials=materials, accessors=accessors, bufferViews=views,
               images=images, textures=[dict(source=0, sampler=0)],
               samplers=[dict(magFilter=9729, minFilter=9729, wrapS=10497, wrapT=33071)],  # repeat along, clamp down
               animations=[dict(name="air", samplers=samplers, channels=channels)],
               buffers=[dict(byteLength=len(body))])
    text = json.dumps(doc, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    total = 12 + 8 + len(text) + 8 + len(body)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(text), b"JSON") + text
            + struct.pack("<I4s", len(body), b"BIN\0") + bytes(body))


def main(zip_path: str, out_dir: str) -> None:
    data = Path(zip_path).read_bytes()
    if hashlib.md5(data).hexdigest() != RECORD_MD5:
        sys.exit(f"{zip_path} is not the Zenodo record's file (md5 differs)")
    zf, out, parts = ZipFile(BytesIO(data)), Path(out_dir), []
    for stem, target, material in SURFACES:
        tri = triangles(zf, stem)
        if stem in WHEELS:
            axle, *place = WHEELS[stem]
            tyre, faces, tri = split_wheel(tri, *place)
            wheel = "wheel-front" if axle == "F" else "wheel-rear"
            parts += [mesh_buffers(*creased(*weld(tyre))) | dict(name=f"tyre-{axle}",
                                                                 materials=(f"tyre-{axle}R", f"tyre-{axle}L")),
                      mesh_buffers(*creased(*weld(faces))) | dict(name=wheel, materials=(wheel, wheel))]
        xyz, faces, error = simplify(*weld(tri), target)
        xyz, normals, faces = creased(xyz, faces)
        parts.append(mesh_buffers(xyz, normals, faces) | dict(name=stem, materials=(material, material)))
        print(f"{stem:5s} {len(faces):7,d} triangles {len(xyz):7,d} vertices, error {error * 1e3:.2f} mm")
    air = np.load(LINES)
    lines = np.split(air["points"] / GRAIN, np.cumsum(air["count"])[:-1])
    parts.append(threads(lines))
    print(f"{len(lines)} airflow lines a side, {len(air['points']):,d} points")
    model = glb(parts)
    (out / "cfd-car.glb").write_bytes(model)
    flow = BytesIO()
    Image.open(BytesIO(zf.read(f"{STUDY}postProcessing/images/foam_render.png"))).save(flow, "WEBP", quality=82)
    (out / "cfd-flow.webp").write_bytes(flow.getvalue())
    print(f"cfd-car.glb {len(model):,d} bytes, cfd-flow.webp {flow.tell():,d} bytes")


if __name__ == "__main__":
    main(*sys.argv[1:])
