"""Build the CFD tab's car model and flow image from Massimiliano Toffoli's 2026 OpenFOAM study.

Download OpenFOAM_F1_sample_case.zip from https://doi.org/10.5281/zenodo.23604411 (CC BY 4.0), then

    python scripts/cfd_car.py OpenFOAM_F1_sample_case.zip src/parc_ferme/site/static

It needs numpy, Pillow and meshoptimizer, which the package itself doesn't use.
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

RECORD_MD5 = "1627311ea1645e64c09fa8f59b96467f"
CASE = "Sample_Case/Example_case/"
CREDIT = ("Geometry from M. Toffoli, Active Front Wing Deflection and Cooling-Inlet Capture on a 2026 F1 Car: "
          "An OpenFOAM Study, https://doi.org/10.5281/zenodo.23604411, CC BY 4.0. "
          "Half-car surfaces mirrored and simplified for display.")
# Case C3's surfaces: file stem, triangles kept on the half car, material.
PARTS = (("car", 56_000, 0), ("FW", 16_000, 1), ("RW", 7_000, 1), ("FWHL", 4_000, 2), ("RWHL", 4_000, 2))
MATERIALS = (("body", "8c9196", .55), ("wings", "c6cacf", .5), ("wheels", "2f3135", .85))
CREASE = np.cos(np.radians(40))


def half_car(zf: ZipFile, stem: str) -> tuple[np.ndarray, np.ndarray]:
    """Welded surface of one part in glTF axes (y up, nose toward +z), without the symmetry-plane faces."""
    raw = zf.read(f"{CASE}constant/geometry/F1_{stem}_m_half.stl")
    n = struct.unpack_from("<I", raw, 80)[0]
    assert len(raw) == 84 + 50 * n, stem
    tri = np.ndarray((n, 3, 3), "<f4", raw, 96, strides=(50, 12, 4))
    tri = tri[np.abs(tri[:, :, 1]).max(1) > 1e-6]
    corners = np.ascontiguousarray(tri.reshape(-1, 3))
    corners[corners == 0] = 0  # -0.0 and 0.0 must weld
    points, index = np.unique(corners.view("V12").ravel(), return_inverse=True)
    xyz = points.view("<f4").reshape(-1, 3)
    faces = index.reshape(-1, 3)
    faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 2] != faces[:, 0])]
    xyz = np.ascontiguousarray(np.stack([-xyz[:, 1], xyz[:, 2], -xyz[:, 0]], 1))  # x downstream, z up in the case
    a, b, c = xyz[faces[:, 0]], xyz[faces[:, 1]], xyz[faces[:, 2]]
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


def mesh_buffers(xyz: np.ndarray, normals: np.ndarray, faces: np.ndarray) -> dict:
    """Quantized, cache-ordered buffers for one part, with the node transform that restores metres."""
    n = len(xyz)
    index = np.empty(faces.size, np.uint32)
    mo.optimize_vertex_cache(index, faces.ravel(), vertex_count=n)
    remap = np.empty(n, np.uint32)
    mo.optimize_vertex_fetch_remap(remap, index, vertex_count=n)
    index = remap[index]
    lo, hi = xyz.min(0), xyz.max(0)
    centre, step = (lo + hi) / 2, (hi - lo).max() / 2 / 32767
    position = np.zeros((n, 4), np.int16)
    position[remap, :3] = np.round((xyz - centre) / step)
    normal = np.zeros((n, 4), np.int8)
    normal[remap, :3] = normals
    return dict(position=position, normal=normal, index=index.astype(np.uint16 if n < 65536 else np.uint32),
                centre=centre.astype(float), step=float(step))


def glb(parts: list[dict]) -> bytes:
    """One GLB: each part's mesh is drawn twice, the second copy mirrored about the centre line (x = 0).

    Positions and normals are quantized (KHR_mesh_quantization) but not compressed: model-viewer would need a
    separate decoder script for meshopt compression."""
    body, views, accessors, meshes, nodes = bytearray(), [], [], [], []

    def view(data: np.ndarray, stride: int | None = None) -> int:
        stride_key = {"byteStride": stride} if stride else {}
        views.append(dict(buffer=0, byteOffset=len(body), byteLength=data.nbytes) | stride_key)
        body.extend(data.tobytes() + b"\0" * (-data.nbytes % 4))
        return len(views) - 1

    for i, p in enumerate(parts):
        n = len(p["position"])
        lo, hi = p["position"][:, :3].min(0), p["position"][:, :3].max(0)
        accessors += [
            dict(bufferView=view(p["position"], 8), componentType=5122, count=n, type="VEC3",
                 min=lo.tolist(), max=hi.tolist()),
            dict(bufferView=view(p["normal"], 4), componentType=5120, normalized=True, count=n, type="VEC3"),
            dict(bufferView=view(p["index"]), componentType=5123 if p["index"].itemsize == 2 else 5125,
                 count=p["index"].size, type="SCALAR")]
        meshes.append(dict(name=p["name"], primitives=[dict(attributes=dict(POSITION=3 * i, NORMAL=3 * i + 1),
                                                            indices=3 * i + 2, material=p["material"])]))
        x, y, z = p["centre"]
        s = p["step"]
        nodes += [dict(mesh=i, translation=[x, y, z], scale=[s, s, s]),
                  dict(mesh=i, translation=[-x, y, z], scale=[-s, s, s])]
    used = ["KHR_mesh_quantization"]
    materials = [dict(name=name, doubleSided=True, pbrMetallicRoughness=dict(
        baseColorFactor=[(int(rgb[k:k + 2], 16) / 255) ** 2.2 for k in (0, 2, 4)] + [1.0],
        metallicFactor=0.0, roughnessFactor=rough)) for name, rgb, rough in MATERIALS]
    doc = dict(asset=dict(version="2.0", generator="parc-ferme scripts/cfd_car.py", copyright=CREDIT),
               extensionsUsed=used, extensionsRequired=used, scene=0, scenes=[dict(nodes=list(range(len(nodes))))],
               nodes=nodes, meshes=meshes, materials=materials, accessors=accessors, bufferViews=views,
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
    for stem, target, material in PARTS:
        xyz, faces = half_car(zf, stem)
        xyz, faces, error = simplify(xyz, faces, target)
        xyz, normals, faces = creased(xyz, faces)
        parts.append(mesh_buffers(xyz, normals, faces) | dict(name=stem, material=material))
        print(f"{stem:5s} {len(faces):7,d} triangles {len(xyz):7,d} vertices, error {error * 1e3:.2f} mm")
    model = glb(parts)
    (out / "cfd-car.glb").write_bytes(model)
    flow = BytesIO()
    Image.open(BytesIO(zf.read(f"{CASE}postProcessing/images/foam_render.png"))).save(flow, "WEBP", quality=82)
    (out / "cfd-flow.webp").write_bytes(flow.getvalue())
    print(f"cfd-car.glb {len(model):,d} bytes, cfd-flow.webp {flow.tell():,d} bytes")


if __name__ == "__main__":
    main(*sys.argv[1:])
