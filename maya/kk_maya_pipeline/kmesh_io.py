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
from typing import Dict, List, Optional, Tuple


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


def det3x3_from_maya_matrix16(m_maya: List[float]) -> float:
    """Compute determinant of the upper-left 3x3 submatrix of a row-major 4x4 matrix."""
    return (
        float(m_maya[0]) * (float(m_maya[5]) * float(m_maya[10]) - float(m_maya[6]) * float(m_maya[9]))
        - float(m_maya[1]) * (float(m_maya[4]) * float(m_maya[10]) - float(m_maya[6]) * float(m_maya[8]))
        + float(m_maya[2]) * (float(m_maya[4]) * float(m_maya[9]) - float(m_maya[5]) * float(m_maya[8]))
    )


def unity_matrix16_to_maya(m16: List[float], scale: float = DEFAULT_SCALE) -> Tuple[List[float], float]:
    """Convert Unity left-handed column-vector row-major 4x4 matrix (meters) to Maya row-vector 4x4 (cm).

    Applies two-sided similarity transform M_rh = S * M_unity * S with S = diag(-1, 1, 1)
    and transposes to Maya row-vector M_maya = M_rh^T so det(M_maya) == det(M_unity).
    """
    m_maya = [
         float(m16[0]), -float(m16[4]), -float(m16[8]),  0.0,
        -float(m16[1]),  float(m16[5]),  float(m16[9]),  0.0,
        -float(m16[2]),  float(m16[6]),  float(m16[10]), 0.0,
        -float(m16[3]) * scale, float(m16[7]) * scale, float(m16[11]) * scale, 1.0,
    ]
    return m_maya, det3x3_from_maya_matrix16(m_maya)


def _norm3(v: List[float], fallback: Tuple[float, float, float] = (1.0, 0.0, 0.0)) -> List[float]:
    l2 = v[0] * v[0] + v[1] * v[1] + v[2] * v[2]
    if l2 < 1e-16:
        return [fallback[0], fallback[1], fallback[2]]
    inv = 1.0 / math.sqrt(l2)
    return [v[0] * inv, v[1] * inv, v[2] * inv]


def _dot3(a: List[float], b: List[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross3(a: List[float], b: List[float]) -> List[float]:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def _inv_transpose_3x3(rows: List[List[float]]) -> Optional[List[List[float]]]:
    a, b, c = rows[0]
    d, e, f = rows[1]
    g, h, i = rows[2]
    c00 = e * i - f * h
    c01 = -(d * i - f * g)
    c02 = d * h - e * g
    c10 = -(b * i - c * h)
    c11 = a * i - c * g
    c12 = -(a * h - b * g)
    c20 = b * f - c * e
    c21 = -(a * f - c * d)
    c22 = a * e - b * d
    det = a * c00 + b * c01 + c * c02
    if abs(det) < 1e-12:
        return None
    inv = 1.0 / det
    return [
        [c00 * inv, c01 * inv, c02 * inv],
        [c10 * inv, c11 * inv, c12 * inv],
        [c20 * inv, c21 * inv, c22 * inv],
    ]


def extract_clean_trs_from_maya_matrix(
    m_maya: List[float],
    lossy_scale: Optional[List[float]] = None,
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], float, bool]:
    """Extract world translation and strict det==+1 orthogonalized XYZ Euler degrees from Maya matrix."""
    if not m_maya or len(m_maya) != 16 or any(math.isnan(float(v)) or math.isinf(float(v)) for v in m_maya):
        return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), 0.0, True

    pos = (float(m_maya[12]), float(m_maya[13]), float(m_maya[14]))
    det_raw = det3x3_from_maya_matrix16(m_maya)
    if abs(det_raw) < 1e-10:
        return pos, (0.0, 0.0, 0.0), det_raw, True

    ux = _norm3([float(m_maya[0]), float(m_maya[1]), float(m_maya[2])], (1.0, 0.0, 0.0))
    uy = _norm3([float(m_maya[4]), float(m_maya[5]), float(m_maya[6])], (0.0, 1.0, 0.0))
    uz = _norm3([float(m_maya[8]), float(m_maya[9]), float(m_maya[10])], (0.0, 0.0, 1.0))

    if det_raw < 0.0:
        if lossy_scale and len(lossy_scale) >= 3:
            sx, sy, sz = float(lossy_scale[0]), float(lossy_scale[1]), float(lossy_scale[2])
            if sy < 0.0 <= sx:
                uy = [-uy[0], -uy[1], -uy[2]]
            elif sz < 0.0 <= sx:
                uz = [-uz[0], -uz[1], -uz[2]]
            else:
                ux = [-ux[0], -ux[1], -ux[2]]
        else:
            ux = [-ux[0], -ux[1], -ux[2]]

    u_rows = [ux, uy, uz]
    det_u = (
        u_rows[0][0] * (u_rows[1][1] * u_rows[2][2] - u_rows[1][2] * u_rows[2][1])
        - u_rows[0][1] * (u_rows[1][0] * u_rows[2][2] - u_rows[1][2] * u_rows[2][0])
        + u_rows[0][2] * (u_rows[1][0] * u_rows[2][1] - u_rows[1][1] * u_rows[2][0])
    )
    if abs(det_u) > 1e-4:
        for _ in range(4):
            it = _inv_transpose_3x3(u_rows)
            if it is None:
                break
            u_rows = [
                [0.5 * (u_rows[r][c] + it[r][c]) for c in range(3)]
                for r in range(3)
            ]

    ex = _norm3(u_rows[0], (1.0, 0.0, 0.0))
    d_yx = _dot3(u_rows[1], ex)
    ey_raw = [u_rows[1][0] - d_yx * ex[0], u_rows[1][1] - d_yx * ex[1], u_rows[1][2] - d_yx * ex[2]]
    if _dot3(ey_raw, ey_raw) < 1e-12:
        cand = [0.0, 1.0, 0.0] if abs(ex[1]) < 0.9 else [0.0, 0.0, 1.0]
        d_cx = _dot3(cand, ex)
        ey_raw = [cand[0] - d_cx * ex[0], cand[1] - d_cx * ex[1], cand[2] - d_cx * ex[2]]
    ey = _norm3(ey_raw, (0.0, 1.0, 0.0))
    ez = _norm3(_cross3(ex, ey), (0.0, 0.0, 1.0))

    r00, r10, r20 = ex[0], ex[1], ex[2]
    r01, r11, r21 = ey[0], ey[1], ey[2]
    r02, r12, r22 = ez[0], ez[1], ez[2]
    sy = max(-1.0, min(1.0, -r20))
    ry = math.asin(sy)
    if abs(abs(sy) - 1.0) > 1e-6:
        rx_a = math.atan2(r21, r22)
        rz_a = math.atan2(r10, r00)
    else:
        rx_a = math.atan2(-r12, r11)
        rz_a = 0.0
    return pos, (math.degrees(rx_a), math.degrees(ry), math.degrees(rz_a)), det_raw, False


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
