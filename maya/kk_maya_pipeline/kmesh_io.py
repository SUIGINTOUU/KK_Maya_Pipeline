"""Binary .kmesh v1 reader and Unity -> Maya coordinate conversion utilities.

Pure Python (standard library only) so it can be unit-tested outside Maya.

Coordinate convention:
- Unity export space: Left-handed, Y-up, +Z forward, meters.
- Maya world space:   Right-handed, Y-up, +Z forward, centimeters (scale=100).
- Exact reflection matrix S = diag(-1, 1, 1):
    * Position: (x, y, z) -> (-x * scale, y * scale, z * scale)
    * Normal:   (x, y, z) -> (-x, y, z)
    * Delta:    (dx, dy, dz) -> (-dx * scale, dy * scale, dz * scale)
    * Quat:     (qx, qy, qz, qw) -> (qx, -qy, -qz, qw)
    * Triangle: (i0, i1, i2) -> (i0, i2, i1)
"""

from dataclasses import dataclass, field
import math
import struct
from typing import Dict, List, Tuple


DEFAULT_SCALE = 100.0  # Unity meters -> Maya centimeters


@dataclass
class SubMeshData:
    material_index: int
    indices: List[int]  # Maya-wound triangle indices (i0, i2, i1)


@dataclass
class BlendShapeData:
    name: str
    indices: List[int]
    deltas: List[Tuple[float, float, float]]  # Maya space (cm)


@dataclass
class KMeshData:
    vertices: List[Tuple[float, float, float]]
    normals: List[Tuple[float, float, float]]
    uvs: List[Tuple[float, float]]
    submeshes: List[SubMeshData]
    bone_ids: List[int]
    weight_bone_indices: List[int]  # flat length = vertex_count * 4
    weight_values: List[float]      # flat length = vertex_count * 4
    blendshapes: List[BlendShapeData] = field(default_factory=list)
    extra_uvs: Dict[int, List[Tuple[float, float]]] = field(default_factory=dict)  # {2: uv2, 3: uv3, 4: uv4}


def unity_pos_to_maya(pos: Tuple[float, float, float], scale: float = DEFAULT_SCALE) -> Tuple[float, float, float]:
    """Convert Unity character-space position (meters) to Maya world position (cm)."""
    return (-float(pos[0]) * scale, float(pos[1]) * scale, float(pos[2]) * scale)


def unity_vec_to_maya(vec: Tuple[float, float, float]) -> Tuple[float, float, float]:
    """Convert Unity unit direction / normal to Maya space."""
    return (-float(vec[0]), float(vec[1]), float(vec[2]))


def unity_quat_to_maya(quat: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    """Convert Unity left-handed quaternion (x, y, z, w) to Maya right-handed (x, y, z, w)."""
    qx, qy, qz, qw = float(quat[0]), float(quat[1]), float(quat[2]), float(quat[3])
    mag = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if mag > 1e-8:
        inv = 1.0 / mag
        qx, qy, qz, qw = qx * inv, qy * inv, qz * inv, qw * inv
    else:
        return (0.0, 0.0, 0.0, 1.0)
    return (qx, -qy, -qz, qw)


def quat_to_euler_xyz_deg(quat: Tuple[float, float, float, float]) -> Tuple[float, float, float]:
    """Convert a right-handed quaternion (x, y, z, w) to XYZ Euler angles in degrees."""
    x, y, z, w = quat
    # Rotation matrix R from quaternion
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z

    r00 = 1.0 - 2.0 * (yy + zz)
    r01 = 2.0 * (xy - wz)
    r02 = 2.0 * (xz + wy)
    r10 = 2.0 * (xy + wz)
    r11 = 1.0 - 2.0 * (xx + zz)
    r12 = 2.0 * (yz - wx)
    r20 = 2.0 * (xz - wy)
    r21 = 2.0 * (yz + wx)
    r22 = 1.0 - 2.0 * (xx + yy)

    # Maya XYZ intrinsic = Rz * Ry * Rx => r20 = -sin(ry)
    sy = max(-1.0, min(1.0, -r20))
    ry = math.asin(sy)
    if abs(abs(sy) - 1.0) > 1e-6:
        rx = math.atan2(r21, r22)
        rz = math.atan2(r10, r00)
    else:
        rx = math.atan2(-r12, r11)
        rz = 0.0
    return (math.degrees(rx), math.degrees(ry), math.degrees(rz))


def read_kmesh(filepath: str, scale: float = DEFAULT_SCALE) -> KMeshData:
    """Read a binary .kmesh v1 file and convert geometry to Maya coordinates."""
    with open(filepath, "rb") as f:
        data = f.read()

    offset = 0
    if len(data) < 36 or data[:4] != b"KMSH":
        raise ValueError(f"Invalid .kmesh header in {filepath}")
    offset = 4

    version, v_cnt, n_cnt, uv_cnt, sub_cnt, bone_cnt, has_weights, bs_cnt = struct.unpack_from("<8I", data, offset)
    offset += 32
    if version not in (1, 2):
        raise ValueError(f"Unsupported .kmesh version {version} in {filepath}")

    # Vertices
    v_floats = struct.unpack_from(f"<{v_cnt * 3}f", data, offset)
    offset += v_cnt * 12
    vertices = [
        (-v_floats[i] * scale, v_floats[i + 1] * scale, v_floats[i + 2] * scale)
        for i in range(0, v_cnt * 3, 3)
    ]

    # Normals
    normals: List[Tuple[float, float, float]] = []
    if n_cnt > 0:
        n_floats = struct.unpack_from(f"<{n_cnt * 3}f", data, offset)
        offset += n_cnt * 12
        normals = [
            (-n_floats[i], n_floats[i + 1], n_floats[i + 2])
            for i in range(0, n_cnt * 3, 3)
        ]

    # UVs (bottom-left origin matches both Unity and Maya)
    uvs: List[Tuple[float, float]] = []
    if uv_cnt > 0:
        uv_floats = struct.unpack_from(f"<{uv_cnt * 2}f", data, offset)
        offset += uv_cnt * 8
        uvs = [(uv_floats[i], uv_floats[i + 1]) for i in range(0, uv_cnt * 2, 2)]

    # Submeshes (reverse triangle winding for X-mirror reflection)
    submeshes: List[SubMeshData] = []
    for _ in range(sub_cnt):
        mat_idx, idx_cnt = struct.unpack_from("<iI", data, offset)
        offset += 8
        raw_idx = struct.unpack_from(f"<{idx_cnt}I", data, offset)
        offset += idx_cnt * 4
        maya_idx: List[int] = []
        for t in range(0, idx_cnt - 2, 3):
            maya_idx.append(raw_idx[t])
            maya_idx.append(raw_idx[t + 2])
            maya_idx.append(raw_idx[t + 1])
        submeshes.append(SubMeshData(material_index=mat_idx, indices=maya_idx))

    # Bone IDs
    bone_ids: List[int] = []
    if bone_cnt > 0:
        bone_ids = list(struct.unpack_from(f"<{bone_cnt}i", data, offset))
        offset += bone_cnt * 4

    # Skin Weights
    w_indices: List[int] = []
    w_values: List[float] = []
    if has_weights and v_cnt > 0:
        w_indices = list(struct.unpack_from(f"<{v_cnt * 4}i", data, offset))
        offset += v_cnt * 16
        w_values = list(struct.unpack_from(f"<{v_cnt * 4}f", data, offset))
        offset += v_cnt * 16

    # BlendShapes (sparse deltas)
    blendshapes: List[BlendShapeData] = []
    for _ in range(bs_cnt):
        (name_len,) = struct.unpack_from("<I", data, offset)
        offset += 4
        bs_name = data[offset : offset + name_len].decode("utf-8", errors="replace")
        offset += name_len

        (d_cnt,) = struct.unpack_from("<I", data, offset)
        offset += 4
        d_indices = list(struct.unpack_from(f"<{d_cnt}I", data, offset)) if d_cnt > 0 else []
        offset += d_cnt * 4

        d_vecs: List[Tuple[float, float, float]] = []
        if d_cnt > 0:
            d_floats = struct.unpack_from(f"<{d_cnt * 3}f", data, offset)
            offset += d_cnt * 12
            d_vecs = [
                (-d_floats[i] * scale, d_floats[i + 1] * scale, d_floats[i + 2] * scale)
                for i in range(0, d_cnt * 3, 3)
            ]
        blendshapes.append(BlendShapeData(name=bs_name, indices=d_indices, deltas=d_vecs))

    # Extra UV channels in v2 (uv2=nipples, uv3=underhair/pubic, uv4=extra)
    extra_uvs: Dict[int, List[Tuple[float, float]]] = {}
    if version >= 2 and offset + 4 <= len(data):
        (extra_cnt,) = struct.unpack_from("<I", data, offset)
        offset += 4
        for _ in range(extra_cnt):
            if offset + 8 > len(data):
                break
            ch_idx, cnt = struct.unpack_from("<2I", data, offset)
            offset += 8
            if cnt > 0 and offset + cnt * 8 <= len(data):
                e_floats = struct.unpack_from(f"<{cnt * 2}f", data, offset)
                offset += cnt * 8
                extra_uvs[int(ch_idx)] = [(e_floats[i], e_floats[i + 1]) for i in range(0, cnt * 2, 2)]

    return KMeshData(
        vertices=vertices,
        normals=normals,
        uvs=uvs,
        submeshes=submeshes,
        bone_ids=bone_ids,
        weight_bone_indices=w_indices,
        weight_values=w_values,
        blendshapes=blendshapes,
        extra_uvs=extra_uvs,
    )
