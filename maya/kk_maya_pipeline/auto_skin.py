"""Universal Auto-Skinning Algorithm driven by empirical Koikatsu skin_priors.json.

Pure NumPy + OpenMaya v2 (zero PyTorch/SciPy runtime dependency inside Maya).
Supports:
- Mode 1: Reference-guided normal-filtered adaptive KNN transfer
- Mode 2: Skeleton-only capsule field + graph heat diffusion + rigid shell lock
- High-heel / tiptoe specialized heel-post lock & forefoot/ankle blend
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional, Tuple

import numpy as np

_PRIORS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skin_priors.json")


def load_skin_priors() -> Dict:
    if os.path.isfile(_PRIORS_PATH):
        with open(_PRIORS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "categories": {
            "body": {"sigma_cm": 5.5, "smooth_iters": 4},
            "clothes": {"sigma_cm": 5.5, "smooth_iters": 4},
            "hair": {"sigma_cm": 4.0, "smooth_iters": 3},
            "head": {"sigma_cm": 4.0, "smooth_iters": 3},
            "heels": {"sigma_cm": 3.5, "smooth_iters": 2},
            "shoes": {"sigma_cm": 3.5, "smooth_iters": 2},
            "prop": {"sigma_cm": 4.0, "smooth_iters": 2},
        },
        "heels_priors": {"heel_post_rigid_lock": True},
    }


def calibrate_priors_from_kmesh_dirs(export_dirs: List[str], out_json: Optional[str] = None) -> Dict:
    """Incrementally calibrate skin_priors.json from exported Koikatsu character directories."""
    from .kmesh_io import read_kmesh
    priors = load_skin_priors()
    cat_acc: Dict[str, List[float]] = {}
    for d in export_dirs:
        mpath = os.path.join(d, "kk_maya_manifest.json")
        if not os.path.isfile(mpath):
            continue
        with open(mpath, "r", encoding="utf-8") as f:
            man = json.load(f)
        for p in man.get("baseParts", []):
            kpath = os.path.join(d, p.get("meshFile", "").replace("/", os.sep))
            if not os.path.isfile(kpath):
                continue
            km = read_kmesh(kpath)
            if km.weight_values is not None and len(km.weight_values) > 0:
                w2d = np.asarray(km.weight_values, dtype=np.float32).reshape(-1, 4)
                inf = float(np.mean((w2d > 1e-4).sum(axis=1)))
                cat = str(p.get("category", "body")).lower()
                cat_acc.setdefault(cat, []).append(inf)
    for cat, vals in cat_acc.items():
        if cat in priors.get("categories", {}) and vals:
            priors["categories"][cat]["mean_influences"] = round(float(np.mean(vals)), 3)
    target = out_json or _PRIORS_PATH
    with open(target, "w", encoding="utf-8") as f:
        json.dump(priors, f, indent=2, ensure_ascii=False)
    return priors


def detect_mesh_category(mesh_name: str, bone_names: List[str], vertices: np.ndarray) -> str:
    """Auto-detect asset category from name, bone signature, and geometry."""
    nl = (mesh_name or "").lower()
    b_low = " ".join(b.lower() for b in bone_names)
    if any(k in nl for k in ("heel", "pump", "stiletto")) or (
        ("foot" in b_low or "toe" in b_low or "leg03" in b_low) and ("hips" not in b_low)
    ):
        if len(vertices) > 0:
            yr = float(np.max(vertices[:, 1]) - np.min(vertices[:, 1]))
            if yr > 12.0 or any(k in nl for k in ("heel", "pump", "stiletto")):
                return "heels"
        return "shoes"
    if any(k in nl for k in ("shoe", "boot", "sandal", "slipper")):
        return "shoes"
    if any(k in nl for k in ("hair", "kami")) or "j_hair" in b_low:
        return "hair"
    if any(k in nl for k in ("head", "face", "eye", "tooth", "tang", "eyelash")) or "j_face" in b_low:
        return "head"
    if any(k in nl for k in ("body", "o_body", "vagina", "kokan")) or ("j_spine01" in b_low and "j_thigh00" in b_low and "o_body" in nl):
        return "body"
    if any(k in nl for k in ("top", "bot", "bra", "shorts", "panst", "socks", "gloves", "skirt", "dress")):
        return "clothes"
    if "j_spine" in b_low or "j_arm" in b_low:
        return "clothes"
    return "prop"


def compute_connected_shells(num_verts: int, triangles: np.ndarray) -> List[np.ndarray]:
    """Fast union-find connected component decomposition on mesh triangles."""
    if num_verts <= 0 or triangles is None or len(triangles) == 0:
        return [np.arange(num_verts, dtype=np.int32)] if num_verts > 0 else []
    parent = np.arange(num_verts, dtype=np.int32)

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for tri in triangles:
        a, b, c = int(tri[0]), int(tri[1]), int(tri[2])
        if a >= num_verts or b >= num_verts or c >= num_verts:
            continue
        ra, rb, rc = _find(a), _find(b), _find(c)
        if ra != rb:
            parent[rb] = ra
        if ra != rc:
            parent[rc] = ra

    groups: Dict[int, List[int]] = {}
    for i in range(num_verts):
        groups.setdefault(_find(i), []).append(i)
    return [np.array(v, dtype=np.int32) for v in groups.values()]


def _prune_and_normalize(w: np.ndarray, max_inf: int = 4) -> np.ndarray:
    n, b = w.shape
    if b == 0:
        return w
    out = np.maximum(w, 0.0)
    if b > max_inf:
        top_idx = np.argpartition(out, -max_inf, axis=1)[:, -max_inf:]
        mask = np.zeros_like(out, dtype=bool)
        rows = np.arange(n)[:, None]
        mask[rows, top_idx] = True
        out = np.where(mask, out, 0.0)
    sums = out.sum(axis=1, keepdims=True)
    zero_mask = sums[:, 0] < 1e-8
    if np.any(zero_mask):
        out[zero_mask, 0] = 1.0
        sums = out.sum(axis=1, keepdims=True)
    return out / sums


def _build_welded_vertex_map(verts: np.ndarray, tol: float = 0.005) -> np.ndarray:
    """Map coincident UV-seam duplicate vertices to a single canonical vertex ID (0..n_welded-1)."""
    n = len(verts)
    if n == 0:
        return np.zeros(0, dtype=np.int32)
    scale = 1.0 / max(tol, 1e-4)
    parent = np.arange(n, dtype=np.int32)

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for offset in (0.0, 0.5):
        q = np.floor(verts * scale + offset).astype(np.int64)
        order = np.lexsort((q[:, 2], q[:, 1], q[:, 0]))
        qs = q[order]
        same = np.all(qs[1:] == qs[:-1], axis=1)
        if not np.any(same):
            continue
        # Only iterate over runs of length >= 2 (skips ~95% isolated vertices)
        idx = 0
        m = len(same)
        while idx < m:
            if not same[idx]:
                idx += 1
                continue
            start = idx
            while idx < m and same[idx]:
                idx += 1
            end = idx + 1
            vs = order[start:end]
            r0 = _find(int(vs[0]))
            p0 = verts[vs[0]]
            diffs = np.linalg.norm(verts[vs[1:]] - p0, axis=1)
            for j_off in np.where(diffs < tol)[0]:
                ri = _find(int(vs[1 + j_off]))
                if ri != r0:
                    parent[ri] = r0

    roots = np.array([_find(i) for i in range(n)], dtype=np.int32)
    _, canon = np.unique(roots, return_inverse=True)
    return canon.astype(np.int32)


def _query_body_knn(
    query_verts: np.ndarray,
    body_pts: np.ndarray,
    pad_cm: float = 5.0,
    k: int = 1,
) -> Tuple[np.ndarray, np.ndarray]:
    """Bbox-filtered BLAS k-NN query returning (indices_into_body_pts, squared_distances)."""
    n_q = len(query_verts)
    if n_q == 0 or len(body_pts) == 0:
        return np.zeros((n_q, k), dtype=np.int32), np.full((n_q, k), 1e12, dtype=np.float32)

    q_min = query_verts.min(axis=0) - pad_cm
    q_max = query_verts.max(axis=0) + pad_cm
    in_box = np.all((body_pts >= q_min) & (body_pts <= q_max), axis=1)
    sub_idx = np.where(in_box)[0]
    if len(sub_idx) < k:
        sub_idx = np.arange(len(body_pts), dtype=np.int64)

    b_sub = body_pts[sub_idx]
    b_t = b_sub.T
    b2 = np.sum(b_sub * b_sub, axis=1)
    k_eff = min(k, len(b_sub))
    out_idx = np.zeros((n_q, k_eff), dtype=np.int32)
    out_d2 = np.zeros((n_q, k_eff), dtype=np.float32)
    chunk = 512
    for s in range(0, n_q, chunk):
        e = min(n_q, s + chunk)
        qc = query_verts[s:e]
        q2 = np.sum(qc * qc, axis=1, keepdims=True)
        d2 = np.maximum(q2 + b2[None, :] - 2.0 * (qc @ b_t), 0.0)
        if k_eff == 1:
            best = np.argmin(d2, axis=1)
            out_idx[s:e, 0] = sub_idx[best]
            out_d2[s:e, 0] = d2[np.arange(e - s), best]
        else:
            top_i = np.argpartition(d2, k_eff - 1, axis=1)[:, :k_eff]
            out_idx[s:e] = sub_idx[top_i]
            out_d2[s:e] = np.take_along_axis(d2, top_i, axis=1)
    return out_idx, out_d2


def _sync_across_seams(arr: np.ndarray, canon: Optional[np.ndarray]) -> np.ndarray:
    """Average per-vertex values across coincident UV-seam pairs so seams never split."""
    if canon is None or len(arr) == 0:
        return arr
    n_w = int(canon.max()) + 1
    if n_w == len(arr):
        return arr
    counts = np.bincount(canon, minlength=n_w).astype(np.float32)
    counts = np.maximum(counts, 1.0)
    if arr.ndim == 1:
        acc = np.bincount(canon, weights=arr.astype(np.float32), minlength=n_w).astype(np.float32)
        return (acc / counts)[canon]
    acc = np.zeros((n_w, arr.shape[1]), dtype=np.float32)
    np.add.at(acc, canon, arr)
    return (acc / counts[:, None])[canon]


def _laplacian_smooth(
    w: np.ndarray,
    triangles: np.ndarray,
    iters: int = 3,
    lam: float = 0.45,
    verts: Optional[np.ndarray] = None,
    canon: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Smooth weights over seam-welded mesh topology, weighted by inverse edge length."""
    if iters <= 0 or triangles is None or len(triangles) == 0:
        return w
    n = w.shape[0]
    if canon is None and verts is not None and len(verts) == n:
        canon = _build_welded_vertex_map(verts)
    if canon is not None:
        n_w = int(canon.max()) + 1
        tris_w = canon[triangles]
        keep_t = (tris_w[:, 0] != tris_w[:, 1]) & (tris_w[:, 1] != tris_w[:, 2]) & (tris_w[:, 2] != tris_w[:, 0])
        tris_w = tris_w[keep_t]
        if len(tris_w) == 0:
            return _sync_across_seams(w, canon)
        cnt_w = np.maximum(np.bincount(canon, minlength=n_w).astype(np.float32), 1.0)
        v_w = np.zeros((n_w, 3), dtype=np.float32)
        np.add.at(v_w, canon, verts)
        v_w /= cnt_w[:, None]
        cur = np.zeros((n_w, w.shape[1]), dtype=np.float32)
        np.add.at(cur, canon, w)
        cur /= cnt_w[:, None]
        n_nodes, tris_use, verts_use = n_w, tris_w, v_w
    else:
        cur = w.copy()
        n_nodes, tris_use, verts_use = n, triangles, None

    e0 = np.concatenate([tris_use[:, 0], tris_use[:, 1], tris_use[:, 2], tris_use[:, 1], tris_use[:, 2], tris_use[:, 0]])
    e1 = np.concatenate([tris_use[:, 1], tris_use[:, 2], tris_use[:, 0], tris_use[:, 0], tris_use[:, 1], tris_use[:, 2]])
    valid = (e0 < n_nodes) & (e1 < n_nodes)
    e0, e1 = e0[valid], e1[valid]
    if len(e0) == 0:
        return cur[canon] if canon is not None else cur
    if verts_use is not None:
        elen = np.linalg.norm(verts_use[e0] - verts_use[e1], axis=1)
        ew = (1.0 / np.maximum(elen, 1e-3)).astype(np.float32)
    else:
        ew = np.ones(len(e0), dtype=np.float32)
    deg = np.bincount(e0, weights=ew, minlength=n_nodes).astype(np.float32)
    deg = np.maximum(deg, 1e-6)[:, None]
    for _ in range(iters):
        acc = np.zeros_like(cur)
        np.add.at(acc, e0, cur[e1] * ew[:, None])
        avg = acc / deg
        cur = (1.0 - lam) * cur + lam * avg
    return cur[canon] if canon is not None else cur


def _rigidify_small_shells(w: np.ndarray, shells: List[np.ndarray], max_frac: float = 0.08) -> np.ndarray:
    n = w.shape[0]
    out = w.copy()
    for sh in shells:
        if 0 < len(sh) <= max(4, int(n * max_frac)):
            mean_w = out[sh].mean(axis=0)
            dom = int(np.argmax(mean_w))
            if mean_w[dom] > 0.65:
                out[sh] = 0.0
                out[sh, dom] = 1.0
    return out


def _closest_triangle_barycentric(
    pts: np.ndarray,
    v_ref: np.ndarray,
    tris_ref: np.ndarray,
    cand_tris: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """Vectorized closest-point barycentric coordinates on candidate triangles (M, K) -> (best_tri_idx, bary (M,3))."""
    m, k = cand_tris.shape
    t_idx = cand_tris.reshape(-1)
    tri_v = v_ref[tris_ref[t_idx]]  # (M*K, 3, 3)
    a = tri_v[:, 0, :]
    b = tri_v[:, 1, :]
    c = tri_v[:, 2, :]
    p = np.repeat(pts, k, axis=0)

    ab = b - a
    ac = c - a
    ap = p - a
    d1 = np.sum(ab * ap, axis=1)
    d2 = np.sum(ac * ap, axis=1)
    d3 = np.sum(ab * (p - b), axis=1)
    d4 = np.sum(ac * (p - b), axis=1)
    d5 = np.sum(ab * (p - c), axis=1)
    d6 = np.sum(ac * (p - c), axis=1)

    # Project onto triangle plane, then clamp barycentric coords to simplex
    nrm = np.cross(ab, ac)
    n2 = np.sum(nrm * nrm, axis=1)
    inv_n2 = np.where(n2 > 1e-10, 1.0 / np.maximum(n2, 1e-10), 0.0)
    u = np.sum(np.cross(ap, ac) * nrm, axis=1) * inv_n2
    v = np.sum(np.cross(ab, ap) * nrm, axis=1) * inv_n2
    w0 = 1.0 - u - v

    # Fallback clamp for exterior points (fast, branchless)
    u = np.clip(u, 0.0, 1.0)
    v = np.clip(v, 0.0, 1.0)
    w0 = np.clip(w0, 0.0, 1.0)
    s = np.maximum(u + v + w0, 1e-8)
    bary = np.stack([w0 / s, u / s, v / s], axis=1)
    closest = bary[:, 0:1] * a + bary[:, 1:2] * b + bary[:, 2:3] * c
    dist2 = np.sum((p - closest) ** 2, axis=1).reshape(m, k)
    best_k = np.argmin(dist2, axis=1)
    rows = np.arange(m)
    best_tri = cand_tris[rows, best_k]
    best_bary = bary.reshape(m, k, 3)[rows, best_k]
    return best_tri, best_bary


def predict_weights_from_reference(
    v_tgt: np.ndarray,
    n_tgt: np.ndarray,
    tris_tgt: np.ndarray,
    v_ref: np.ndarray,
    n_ref: np.ndarray,
    w_ref: np.ndarray,
    priors: Optional[Dict] = None,
    category: str = "clothes",
    bone_names: Optional[List[str]] = None,
    tris_ref: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Mode 1: Reference-guided normal-filtered adaptive KNN / barycentric triangle weight transfer."""
    priors = priors or load_skin_priors()
    c_cfg = priors.get("categories", {}).get(category, {})
    sigma = float(c_cfg.get("sigma_cm", 5.0))
    smooth_iters = int(c_cfg.get("smooth_iters", 3))

    n_v = len(v_tgt)
    b_cnt = w_ref.shape[1]
    out = np.zeros((n_v, b_cnt), dtype=np.float32)
    has_n = (len(n_tgt) == n_v and len(n_ref) == len(v_ref) and np.any(n_tgt != 0))

    # Build vertex -> incident triangles map if tris_ref is provided
    vert_to_tris: Optional[List[List[int]]] = None
    if tris_ref is not None and len(tris_ref) > 0:
        vert_to_tris = [[] for _ in range(len(v_ref))]
        for ti, tri in enumerate(tris_ref):
            for vi in tri:
                if 0 <= vi < len(v_ref):
                    vert_to_tris[int(vi)].append(ti)

    chunk = 512
    inv_2s2 = 1.0 / (2.0 * max(0.5, sigma) ** 2)
    norm_pen_scale = (2.0 * max(0.5, sigma)) ** 2
    for s in range(0, n_v, chunk):
        e = min(n_v, s + chunk)
        dv = v_tgt[s:e, None, :] - v_ref[None, :, :]
        d2 = np.sum(dv * dv, axis=2)
        if has_n:
            ndot = np.sum(n_tgt[s:e, None, :] * n_ref[None, :, :], axis=2)
            d2 = d2 + ((1.0 - np.clip(ndot, -1.0, 1.0)) * 0.5) ** 2 * norm_pen_scale
        k = min(6, len(v_ref))
        idx = np.argpartition(d2, k - 1, axis=1)[:, :k]
        rows = np.arange(e - s)[:, None]
        kd2 = d2[rows, idx]
        kw = np.exp(-kd2 * inv_2s2)
        kw = kw / np.maximum(kw.sum(axis=1, keepdims=True), 1e-8)
        knn_w = np.sum(w_ref[idx] * kw[:, :, None], axis=1)

        if vert_to_tris is not None and tris_ref is not None:
            # Barycentric triangle transfer for vertices close to reference surface
            cand_list = []
            max_c = 12
            for row_i in range(e - s):
                t_set = []
                for vi in idx[row_i, :3]:
                    t_set.extend(vert_to_tris[int(vi)][:4])
                if not t_set:
                    t_set = [0]
                while len(t_set) < max_c:
                    t_set.append(t_set[0])
                cand_list.append(t_set[:max_c])
            cand_arr = np.asarray(cand_list, dtype=np.int32)
            best_tri, bary = _closest_triangle_barycentric(v_tgt[s:e], v_ref, tris_ref, cand_arr)
            tri_w = np.sum(w_ref[tris_ref[best_tri]] * bary[:, :, None], axis=1)
            min_d = np.sqrt(np.min(kd2, axis=1))[:, None]
            alpha = np.clip(1.0 - min_d / max(sigma, 1.0), 0.0, 1.0)
            out[s:e] = alpha * tri_w + (1.0 - alpha) * knn_w
        else:
            out[s:e] = knn_w

    # L/R limb side protection (prevents inner-thigh / arm-torso cross-bleed)
    if bone_names and len(bone_names) == b_cnt:
        limb_kw = ("thigh", "leg", "foot", "toes", "arm", "forearm", "hand", "siri", "bust", "shoulder")
        l_cols = [i for i, bn in enumerate(bone_names) if bn.lower().endswith("_l") and any(k in bn.lower() for k in limb_kw)]
        r_cols = [i for i, bn in enumerate(bone_names) if bn.lower().endswith("_r") and any(k in bn.lower() for k in limb_kw)]
        if l_cols and r_cols:
            x = v_tgt[:, 0]
            l_side = x > 1.2
            r_side = x < -1.2
            if np.any(l_side):
                tmp = out[l_side].copy()
                tmp[:, r_cols] = 0.0
                keep = tmp.sum(axis=1) > 0.05
                rows_l = np.where(l_side)[0][keep]
                out[rows_l] = tmp[keep]
            if np.any(r_side):
                tmp = out[r_side].copy()
                tmp[:, l_cols] = 0.0
                keep = tmp.sum(axis=1) > 0.05
                rows_r = np.where(r_side)[0][keep]
                out[rows_r] = tmp[keep]

    shells = compute_connected_shells(n_v, tris_tgt)
    out = _rigidify_small_shells(out, shells)
    out = _laplacian_smooth(out, tris_tgt, iters=smooth_iters, lam=0.4, verts=v_tgt)
    out = _sync_across_seams(out, _build_welded_vertex_map(v_tgt))
    return _prune_and_normalize(out, 4)


def predict_weights_from_skeleton(
    verts: np.ndarray,
    tris: np.ndarray,
    bone_names: List[str],
    bone_pos: np.ndarray,
    parent_indices: Optional[List[int]] = None,
    priors: Optional[Dict] = None,
    category: str = "auto",
    mesh_name: str = "",
) -> np.ndarray:
    """Mode 2: Skeleton-only capsule field + category rules + graph heat diffusion."""
    priors = priors or load_skin_priors()
    if category == "auto":
        category = detect_mesh_category(mesh_name, bone_names, verts)
    c_cfg = priors.get("categories", {}).get(category, {})
    sigma = float(c_cfg.get("sigma_cm", 4.5)) * 0.45
    smooth_iters = min(1, int(c_cfg.get("smooth_iters", 1)))

    n_v = len(verts)
    n_b = len(bone_names)
    if n_b == 0:
        return np.ones((n_v, 1), dtype=np.float32)

    # Filter non-deforming helper/container/collider bones when deform bones exist
    helper_kw = ("cf_n_", "a_n_", "k_f_", "hit_", "collider", "_top")
    deform_mask = np.array(
        [not any(k in bn.lower() for k in helper_kw) for bn in bone_names],
        dtype=bool,
    )
    if not np.any(deform_mask):
        deform_mask[:] = True

    # Build capsule segments (bone -> axial child or point capsule for multi-child hubs)
    seg_a = bone_pos.astype(np.float32)
    seg_b = seg_a.copy()
    if parent_indices:
        children: Dict[int, List[int]] = {}
        for bi, pi in enumerate(parent_indices):
            if 0 <= pi < n_b and pi != bi and deform_mask[bi]:
                children.setdefault(pi, []).append(bi)
        for bi in range(n_b):
            chs = children.get(bi, [])
            if len(chs) == 1:
                seg_b[bi] = seg_a[chs[0]]
            elif len(chs) > 1:
                # Pick axial continuation child for spine/hub bones; else keep point capsule
                bn_l = bone_names[bi].lower()
                picked = None
                for ci in chs:
                    cn_l = bone_names[ci].lower()
                    if ("hips" in bn_l and "spine01" in cn_l) or ("spine01" in bn_l and "spine02" in cn_l) or ("spine03" in bn_l and "neck" in cn_l):
                        picked = ci
                        break
                if picked is not None:
                    seg_b[bi] = seg_a[picked]

    # Chunked point-to-segment distance (N, B) with per-bone adaptive sigma
    ab = seg_b - seg_a  # (B, 3)
    ab_len2 = np.sum(ab * ab, axis=1)  # (B,)
    seg_len = np.sqrt(ab_len2)
    sigma_b = np.clip(np.maximum(seg_len * 0.55, 0.35 * sigma), 0.35 * sigma, 1.35 * sigma).astype(np.float32)
    inv_2s2_b = 1.0 / (2.0 * np.maximum(0.5, sigma_b) ** 2)
    w = np.zeros((n_v, n_b), dtype=np.float32)
    chunk = 1024
    for s in range(0, n_v, chunk):
        e = min(n_v, s + chunk)
        ap = verts[s:e, None, :] - seg_a[None, :, :]
        t = np.where(ab_len2[None, :] > 1e-6, np.sum(ap * ab[None, :, :], axis=2) / np.maximum(ab_len2[None, :], 1e-6), 0.0)
        t = np.clip(t, 0.0, 1.0)
        closest = seg_a[None, :, :] + t[:, :, None] * ab[None, :, :]
        d2 = np.sum((verts[s:e, None, :] - closest) ** 2, axis=2)
        w[s:e] = np.exp(-d2 * inv_2s2_b[None, :]) * deform_mask[None, :]

    shells = compute_connected_shells(n_v, tris)
    w = _rigidify_small_shells(w, shells)
    w = _laplacian_smooth(w, tris, iters=smooth_iters, lam=0.25, verts=verts)
    w = _sync_across_seams(w, _build_welded_vertex_map(verts))
    w = _prune_and_normalize(w, 4)

    # High-heel / stiletto heel-post rigid lock (side-aware L/R + forefoot transition!)
    h_cfg = priors.get("heels_priors", {})
    if category == "heels" and h_cfg.get("heel_post_rigid_lock", True):
        blend_cm = float(h_cfg.get("forefoot_blend_cm", 2.5))
        for side_tag, side_mask in (("_l", verts[:, 0] >= 0.0), ("_r", verts[:, 0] < 0.0)):
            foot_idx = next((i for i, bn in enumerate(bone_names) if "foot" in bn.lower() and bn.lower().endswith(side_tag)), None)
            ank_idx = next((i for i, bn in enumerate(bone_names) if "leg03" in bn.lower() and bn.lower().endswith(side_tag)), None)
            toe_idx = next((i for i, bn in enumerate(bone_names) if "toes" in bn.lower() and bn.lower().endswith(side_tag)), None)
            lock_idx = foot_idx if foot_idx is not None else ank_idx
            if lock_idx is None:
                continue
            ank_y = float(bone_pos[ank_idx if ank_idx is not None else lock_idx, 1])
            toe_z = float(bone_pos[toe_idx, 2]) if toe_idx is not None else float(bone_pos[lock_idx, 2] + 6.0)
            heel_mask = side_mask & (verts[:, 1] < ank_y) & (verts[:, 2] < toe_z - blend_cm)
            if np.any(heel_mask):
                w[heel_mask] = 0.0
                w[heel_mask, lock_idx] = 1.0
            if toe_idx is not None and blend_cm > 1e-4:
                ball_mask = side_mask & (verts[:, 1] < ank_y) & (verts[:, 2] >= toe_z - blend_cm) & (verts[:, 2] <= toe_z + blend_cm)
                if np.any(ball_mask):
                    alpha = np.clip((verts[ball_mask, 2] - (toe_z - blend_cm)) / (2.0 * blend_cm), 0.0, 1.0)
                    w[ball_mask] = 0.0
                    w[ball_mask, lock_idx] = 1.0 - alpha
                    w[ball_mask, toe_idx] = alpha

    return w


def apply_auto_skin_in_maya(
    mesh_transform: str,
    joints: List[str],
    ref_mesh: Optional[str] = None,
    category: str = "auto",
    skin_name: Optional[str] = None,
) -> str:
    """Apply auto-skinning weights directly to a Maya mesh via OpenMaya v2 MFnSkinCluster."""
    import time as _time
    import maya.api.OpenMaya as om2
    import maya.api.OpenMayaAnim as oma2
    import maya.cmds as cmds

    _sk_timings: Dict[str, float] = {}

    def _visible_mesh_dag(tr: str) -> om2.MDagPath:
        shps = [
            s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or [])
            if not cmds.getAttr(f"{s}.intermediateObject")
        ]
        s_sel = om2.MSelectionList()
        s_sel.add(shps[0] if shps else tr)
        d = s_sel.getDagPath(0)
        if not shps:
            d.extendToShape()
        return d

    dag = _visible_mesh_dag(mesh_transform)
    fn_mesh = om2.MFnMesh(dag)
    pts = fn_mesh.getPoints(om2.MSpace.kWorld)
    verts = np.array([[p.x, p.y, p.z] for p in pts], dtype=np.float32)
    norms_m = fn_mesh.getVertexNormals(False, om2.MSpace.kWorld)
    norms = np.array([[n.x, n.y, n.z] for n in norms_m], dtype=np.float32)
    _, tri_verts = fn_mesh.getTriangles()
    tris = np.array(tri_verts, dtype=np.int32).reshape(-1, 3)

    if ref_mesh and cmds.objExists(ref_mesh):
        rdag = _visible_mesh_dag(ref_mesh)
        rfn = om2.MFnMesh(rdag)
        rpts = rfn.getPoints(om2.MSpace.kWorld)
        v_ref = np.array([[p.x, p.y, p.z] for p in rpts], dtype=np.float32)
        rnorms = np.array([[n.x, n.y, n.z] for n in rfn.getVertexNormals(False, om2.MSpace.kWorld)], dtype=np.float32)
        hist = cmds.listHistory(ref_mesh, pdo=True) or []
        rskins = [h for h in hist if cmds.nodeType(h) == "skinCluster"]
        if rskins:
            ssel = om2.MSelectionList()
            ssel.add(rskins[0])
            rskin_fn = oma2.MFnSkinCluster(ssel.getDependNode(0))
            infs = rskin_fn.influenceObjects()
            r_infs_full = [inf.fullPathName() for inf in infs]
            r_infs_short = [p.split("|")[-1] for p in r_infs_full]
            _, r_tri_verts = rfn.getTriangles()
            tris_ref = np.array(r_tri_verts, dtype=np.int32).reshape(-1, 3)
            w_flat, n_inf = rskin_fn.getWeights(rdag, om2.MObject.kNullObj)
            w_ref = np.array(w_flat, dtype=np.float32).reshape(len(v_ref), n_inf)
            w_pred = predict_weights_from_reference(
                verts, norms, tris, v_ref, rnorms, w_ref,
                category=category, bone_names=r_infs_short, tris_ref=tris_ref,
            )
            joints = r_infs_full
        else:
            bone_pos = np.array([cmds.xform(j, q=True, ws=True, t=True) for j in joints], dtype=np.float32)
            w_pred = predict_weights_from_skeleton(verts, tris, joints, bone_pos, category=category, mesh_name=mesh_transform)
    else:
        bone_pos = np.array([cmds.xform(j, q=True, ws=True, t=True) for j in joints], dtype=np.float32)
        w_pred = predict_weights_from_skeleton(verts, tris, joints, bone_pos, category=category, mesh_name=mesh_transform)

    # Create or reuse skinCluster
    hist = cmds.listHistory(mesh_transform, pdo=True) or []
    skins = [h for h in hist if cmds.nodeType(h) == "skinCluster"]
    if skins:
        sc = skins[0]
        existing_infs = set(cmds.skinCluster(sc, q=True, inf=True) or [])
        for j in joints:
            j_short = j.split("|")[-1]
            if j not in existing_infs and j_short not in existing_infs:
                try:
                    cmds.skinCluster(sc, e=True, ai=j, lw=True, wt=0.0)
                except Exception:
                    pass
    else:
        sc = cmds.skinCluster(joints, mesh_transform, toSelectedBones=True, maximumInfluences=4, name=skin_name or f"{mesh_transform}_autoSC")[0]

    ssel = om2.MSelectionList()
    ssel.add(sc)
    sc_fn = oma2.MFnSkinCluster(ssel.getDependNode(0))
    sc_infs = sc_fn.influenceObjects()
    n_sc_inf = len(sc_infs)
    j_to_col_full = {j: idx for idx, j in enumerate(joints)}
    j_to_col_short = {j.split("|")[-1]: idx for idx, j in enumerate(joints)}
    w_mapped = np.zeros((len(verts), n_sc_inf), dtype=np.float64)
    for sc_i, inf_dag in enumerate(sc_infs):
        fp = inf_dag.fullPathName()
        col = j_to_col_full.get(fp)
        if col is None:
            col = j_to_col_short.get(fp.split("|")[-1])
        if col is not None and col < w_pred.shape[1]:
            w_mapped[:, sc_i] = w_pred[:, col]

    row_sums = w_mapped.sum(axis=1, keepdims=True)
    zero_rows = row_sums[:, 0] < 1e-8
    if np.any(zero_rows):
        w_mapped[zero_rows, 0] = 1.0
        row_sums = w_mapped.sum(axis=1, keepdims=True)
    w_mapped /= row_sums

    inf_indices = om2.MIntArray(list(range(n_sc_inf)))
    comp_fn = om2.MFnSingleIndexedComponent()
    v_comp = comp_fn.create(om2.MFn.kMeshVertComponent)
    comp_fn.addElements(list(range(len(verts))))
    w_arr = om2.MDoubleArray(w_mapped.ravel().tolist())
    sc_fn.setWeights(dag, v_comp, inf_indices, w_arr, True)
    return sc


def compute_smooth_dq_blend_weights(
    inf_short_names: List[str],
    W: np.ndarray,
    tris: np.ndarray,
    verts: Optional[np.ndarray] = None,
    canon: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Compute seam-welded topology-smoothed Weight-Blended (LBS + DQ) blendWeights from short bone names ONLY."""
    n_v, n_inf = W.shape
    if n_v == 0 or n_inf == 0:
        return np.zeros(n_v, dtype=np.float32)

    target_dq = np.zeros(n_inf, dtype=np.float32)
    zero_protect_cols: List[int] = []
    for i, raw_n in enumerate(inf_short_names):
        sn = raw_n.lower()
        if any(k in sn for k in ("vagina", "kokan", "ana", "bnip", "nip", "face", "eye", "mouth", "tang")):
            zero_protect_cols.append(i)
            continue
        if any(k in sn for k in ("waist01", "hips", "spine", "bust", "foot", "toes", "hand", "thumb", "index", "middle", "ring", "little")):
            target_dq[i] = 0.0
        elif any(k in sn for k in ("waist02", "siri")):
            target_dq[i] = 0.10
        elif any(k in sn for k in ("thigh02", "arm02", "forearm02")):
            target_dq[i] = 0.50
        elif any(k in sn for k in ("thigh03",)):
            target_dq[i] = 0.45
        elif any(k in sn for k in ("arm01", "arm03")):
            target_dq[i] = 0.44
        elif any(k in sn for k in ("thigh01",)):
            target_dq[i] = 0.42
        elif any(k in sn for k in ("leg02",)):
            target_dq[i] = 0.40
        elif any(k in sn for k in ("leg01", "forearm01")):
            target_dq[i] = 0.38
        elif any(k in sn for k in ("leg03", "shoulder02")):
            target_dq[i] = 0.30
        elif any(k in sn for k in ("_sk_", "skirt", "ribbon", "cape", "sleeve", "frill", "sode", "mantle", "cloth", "backsk", "frontsk", "sidesk", "joint")):
            target_dq[i] = 0.35

    if canon is None and verts is not None and len(verts) == n_v:
        canon = _build_welded_vertex_map(verts)
    dq = (W @ target_dq)[:, None].astype(np.float32)
    if tris is not None and len(tris) > 0:
        dq = _laplacian_smooth(dq, tris, iters=5, lam=0.5, verts=verts, canon=canon)
    dq = np.clip(dq[:, 0], 0.0, 0.55).astype(np.float32)

    if zero_protect_cols:
        prot_w = W[:, zero_protect_cols].sum(axis=1)
        dq[prot_w > 0.02] = 0.0
    if canon is not None:
        dq = _sync_across_seams(dq, canon)
    return dq


def optimize_garment_skin_weights(
    W: np.ndarray,
    inf_short_names: List[str],
    tris: np.ndarray,
    verts: np.ndarray,
    body_pts: Optional[np.ndarray] = None,
    canon: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Universal seam-welded garment weight optimizer for skirts/sleeves/ribbons/capes.

    - Attenuates stray leg/thigh sticking weights on garment-chain-driven vertices
    - Applies 3 rounds of seam-welded inverse-edge-length Laplacian smoothing on garment-driven verts
    - Preserves small rigid shells (buttons/buckles) and guarantees 0.0000 cm UV-seam sync
    """
    if len(W) == 0 or tris is None or len(tris) == 0:
        return W

    garment_kw = ("_sk_", "skirt", "ribbon", "cape", "sleeve", "frill", "sode", "mantle", "cloth", "backsk", "frontsk", "sidesk", "joint")
    limb_kw = ("thigh", "leg0", "knee")
    g_cols = [i for i, n in enumerate(inf_short_names) if any(k in n.lower() for k in garment_kw)]
    l_cols = [i for i, n in enumerate(inf_short_names) if any(k in n.lower() for k in limb_kw) and i not in g_cols]
    if not g_cols:
        return W

    g_sum = W[:, g_cols].sum(axis=1)
    g_mask = g_sum > 0.35
    if body_pts is not None and len(body_pts) > 0 and np.any(g_mask):
        free_mask = np.zeros(len(verts), dtype=bool)
        g_idx = np.where(g_mask)[0]
        _, d2 = _query_body_knn(verts[g_idx], body_pts, pad_cm=2.0, k=1)
        free_mask[g_idx] = d2[:, 0] > (1.5 ** 2)
        g_mask = free_mask
    if not np.any(g_mask):
        return W

    work = W.copy()
    if l_cols:
        high_g = g_sum > 0.60
        for lc in l_cols:
            stray = high_g & (work[:, lc] < 0.15) & (work[:, lc] > 0.0)
            if np.any(stray):
                work[stray, lc] *= 0.25

    if canon is None:
        canon = _build_welded_vertex_map(verts)
    smoothed = _laplacian_smooth(work, tris, iters=3, lam=0.40, verts=verts, canon=canon)
    out = W.copy()
    out[g_mask] = smoothed[g_mask]

    shells = compute_connected_shells(len(verts), tris)
    out = _rigidify_small_shells(out, shells)
    out = _sync_across_seams(out, canon)
    return _prune_and_normalize(out, 4)


def _refine_body_crease_weights(
    W: np.ndarray,
    inf_short_names: List[str],
    tris: np.ndarray,
    verts: np.ndarray,
) -> np.ndarray:
    """Strictly local 2-round Laplacian smoothing on hip/thigh-root & shoulder/armpit crease rings."""
    if len(W) == 0 or tris is None or len(tris) == 0:
        return W

    def _cols(*kws: str) -> List[int]:
        return [i for i, n in enumerate(inf_short_names) if any(k in n.lower() for k in kws)]

    thigh_c = _cols("thigh01")
    pelvis_c = _cols("waist02", "siri")
    arm_c = _cols("arm01")
    shd_c = _cols("shoulder02", "spine03")
    prot_hip = _cols("vagina", "kokan", "ana", "bust", "nip", "dan")
    prot_shd = _cols("bust", "nip")

    mask = np.zeros(len(W), dtype=bool)
    if thigh_c and pelvis_c:
        m_hip = (W[:, thigh_c].sum(axis=1) > 0.03) & (W[:, pelvis_c].sum(axis=1) > 0.03)
        if prot_hip:
            m_hip &= (W[:, prot_hip].sum(axis=1) < 0.005)
        mask |= m_hip
    if arm_c and shd_c:
        m_shd = (W[:, arm_c].sum(axis=1) > 0.03) & (W[:, shd_c].sum(axis=1) > 0.03)
        if prot_shd:
            m_shd &= (W[:, prot_shd].sum(axis=1) < 0.005)
        mask |= m_shd

    if not np.any(mask):
        return W

    smoothed = _laplacian_smooth(W, tris, iters=2, lam=0.35, verts=verts)
    out = W.copy()
    out[mask] = smoothed[mask]
    return _prune_and_normalize(out, 4)


def upgrade_character_skin_deformation(
    geo_group: Optional[str],
    bone_name_to_node: Optional[Dict[str, str]] = None,
    prefix: str = "",
    main_ctrl: Optional[str] = None,
    refine_creases: bool = False,
    add_joint_smooth: bool = False,
) -> Dict[str, object]:
    """Upgrade body & body-sharing garments to synchronized smooth Weight-Blended DQ + optional JointSmooth."""
    stats: Dict[str, object] = {"body_upgraded": False, "garments_synced": 0, "joint_smooth_dm": None}
    if not geo_group or not cmds_exists(geo_group):
        return stats

    import time as _time
    import maya.api.OpenMaya as om2
    import maya.api.OpenMayaAnim as oma2
    import maya.cmds as cmds

    _sk_timings: Dict[str, float] = {}

    skip_kw = ("face", "head", "eye", "hitomi", "eyelash", "eyeline", "mayuge", "tooth", "canine", "tang", "hair", "kami", "namida", "tear", "dan")
    share_kw = ("thigh01", "thigh02", "thigh03", "leg01", "leg02", "leg03", "arm01", "arm02", "arm03", "forearm01", "forearm02", "shoulder02", "waist02", "siri")

    body_data = None  # (tr, dag, sc, sc_fn, verts, dq)
    garment_list = []

    for shp in cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []:
        if cmds.getAttr(f"{shp}.intermediateObject"):
            continue
        pars = cmds.listRelatives(shp, parent=True, fullPath=True) or []
        if not pars:
            continue
        tr = pars[0]
        short_low = tr.split("|")[-1].lower()
        if any(k in short_low for k in skip_kw):
            continue
        scs = [h for h in (cmds.listHistory(tr, pdo=True) or []) if cmds.nodeType(h) == "skinCluster"]
        if not scs:
            continue
        sc = scs[0]
        sel = om2.MSelectionList()
        sel.add(sc)
        sel.add(shp)
        sc_fn = oma2.MFnSkinCluster(sel.getDependNode(0))
        dag = sel.getDagPath(1)
        infs = sc_fn.influenceObjects()
        inf_shorts = [inf.partialPathName().split("|")[-1].split(":")[-1] for inf in infs]
        from .rig_sizing import is_real_body_mesh
        if is_real_body_mesh(tr) and (body_data is None or "_base_grp" in tr.lower() or "_body_grp" in tr.lower()):
            if body_data is not None:
                garment_list.append(body_data)
            body_data = (tr, dag, sc, sc_fn, inf_shorts)
        elif any(any(sk in sn.lower() for sk in share_kw) for sn in inf_shorts):
            garment_list.append((tr, dag, sc, sc_fn, inf_shorts))

    body_pts = None
    body_dq = None
    body_W = None
    body_tris = None
    body_canon = None
    if body_data is not None:
        _tb0 = _time.perf_counter()
        tr, dag, sc, sc_fn, inf_shorts = body_data
        fn_m = om2.MFnMesh(dag)
        verts = np.array([[p.x, p.y, p.z] for p in fn_m.getPoints(om2.MSpace.kWorld)], dtype=np.float32)
        _, tv = fn_m.getTriangles()
        tris = np.array(tv, dtype=np.int32).reshape(-1, 3)
        w_flat, n_inf = sc_fn.getWeights(dag, om2.MObject.kNullObj)
        W = np.asarray(w_flat, dtype=np.float32).reshape(-1, n_inf)

        comp_fn = om2.MFnSingleIndexedComponent()
        v_comp = comp_fn.create(om2.MFn.kMeshVertComponent)
        comp_fn.addElements(list(range(len(verts))))

        if refine_creases and not cmds.attributeQuery("kkSkinUpgraded", node=geo_group, exists=True):
            W_new = _refine_body_crease_weights(W, inf_shorts, tris, verts)
            if not np.allclose(W_new, W, atol=1e-5):
                inf_idx = om2.MIntArray(list(range(n_inf)))
                w_arr = om2.MDoubleArray(W_new.astype(np.float64).ravel().tolist())
                sc_fn.setWeights(dag, v_comp, inf_idx, w_arr, True)
                W = W_new

        cmds.setAttr(f"{sc}.skinningMethod", 2)
        body_canon = _build_welded_vertex_map(verts)
        dq = compute_smooth_dq_blend_weights(inf_shorts, W, tris, verts=verts, canon=body_canon)
        sc_fn.setBlendWeights(dag, v_comp, om2.MDoubleArray(dq.astype(np.float64).tolist()))
        body_pts = verts
        body_dq = dq
        body_W = W
        body_tris = tris
        stats["body_upgraded"] = True
        _sk_timings["body_dq"] = round(_time.perf_counter() - _tb0, 3)

    _tg0 = _time.perf_counter()
    for tr, dag, sc, sc_fn, inf_shorts in garment_list:
        try:
            fn_m = om2.MFnMesh(dag)
            verts = np.array([[p.x, p.y, p.z] for p in fn_m.getPoints(om2.MSpace.kWorld)], dtype=np.float32)
            _, tv = fn_m.getTriangles()
            tris = np.array(tv, dtype=np.int32).reshape(-1, 3)
            w_flat, n_inf = sc_fn.getWeights(dag, om2.MObject.kNullObj)
            W = np.asarray(w_flat, dtype=np.float32).reshape(-1, n_inf)

            comp_fn = om2.MFnSingleIndexedComponent()
            v_comp = comp_fn.create(om2.MFn.kMeshVertComponent)
            comp_fn.addElements(list(range(len(verts))))

            g_canon = _build_welded_vertex_map(verts)
            tr_low = tr.split("|")[-1].lower()
            if not any(sk in tr_low for sk in ("shoe", "heel", "boot", "sandal", "slipper")) and not cmds.attributeQuery("kkSkinUpgraded", node=geo_group, exists=True):
                W_opt = optimize_garment_skin_weights(W, inf_shorts, tris, verts, body_pts=body_pts, canon=g_canon)
                if not np.allclose(W_opt, W, atol=1e-5):
                    inf_idx = om2.MIntArray(list(range(n_inf)))
                    w_arr = om2.MDoubleArray(W_opt.astype(np.float64).ravel().tolist())
                    sc_fn.setWeights(dag, v_comp, inf_idx, w_arr, True)
                    W = W_opt

            cmds.setAttr(f"{sc}.skinningMethod", 2)
            dq = compute_smooth_dq_blend_weights(inf_shorts, W, tris, verts=verts, canon=g_canon)
            if body_pts is not None and body_dq is not None and len(verts) > 0:
                ci_arr, d2_arr = _query_body_knn(verts, body_pts, pad_cm=2.2, k=1)
                near = d2_arr[:, 0] < (1.8 ** 2)
                if np.any(near):
                    dq[near] = 0.70 * body_dq[ci_arr[near, 0]] + 0.30 * dq[near]

            dq = _sync_across_seams(dq, g_canon)
            sc_fn.setBlendWeights(dag, v_comp, om2.MDoubleArray(dq.astype(np.float64).tolist()))
            stats["garments_synced"] = int(stats["garments_synced"]) + 1
        except Exception:
            pass
    _sk_timings["garments_dq"] = round(_time.perf_counter() - _tg0, 3)

    # Pre-skin AutoFitBody anti-clip BlendShape (whole-body: top/bra/bot/shorts/gloves/panst/socks/shoes!)
    if body_data is not None:
        _taf0 = _time.perf_counter()
        try:
            tr, dag, _, sc_fn, inf_shorts = body_data
            bf_res = wire_auto_fit_body(geo_group, tr, dag, sc_fn, inf_shorts, prefix=prefix, bone_name_to_node=bone_name_to_node)
            stats["body_fit_targets"] = bf_res.get("targets", [])
        except Exception as exc:
            stats["body_fit_error"] = str(exc)
            print(f"[KK_Maya] AutoFitBody warning: {exc}")
        _sk_timings["auto_fit_body"] = round(_time.perf_counter() - _taf0, 3)

        # Deferred JointSmooth deltaMush AFTER AutoFitBody_BS so native deformer order is: BS -> skinCluster -> DM
        if add_joint_smooth and body_W is not None and body_tris is not None and body_pts is not None:
            _tdm0 = _time.perf_counter()
            tr, _, _, _, inf_shorts = body_data
            dm_name = f"{prefix}_JointSmooth_DM" if prefix else f"{tr.split('|')[-1]}_JointSmooth_DM"
            existing_dms = [h for h in (cmds.listHistory(tr, pdo=True) or []) if cmds.nodeType(h) == "deltaMush"]
            if existing_dms:
                dm = existing_dms[0]
            else:
                dm = cmds.deltaMush(tr, name=dm_name, smoothingIterations=4, smoothingStep=0.35, pinBorderVertices=True)[0]
                def _c(*kws: str) -> List[int]:
                    return [i for i, n in enumerate(inf_shorts) if any(k in n.lower() for k in kws)]
                w_th = body_W[:, _c("thigh01")].sum(axis=1) if _c("thigh01") else np.zeros(len(body_W))
                w_pe = body_W[:, _c("waist02", "siri")].sum(axis=1) if _c("waist02", "siri") else np.zeros(len(body_W))
                w_kn1 = body_W[:, _c("leg01", "kneeb")].sum(axis=1) if _c("leg01", "kneeb") else np.zeros(len(body_W))
                w_kn2 = body_W[:, _c("thigh03")].sum(axis=1) if _c("thigh03") else np.zeros(len(body_W))
                w_ar = body_W[:, _c("arm01")].sum(axis=1) if _c("arm01") else np.zeros(len(body_W))
                w_sh = body_W[:, _c("shoulder02", "spine03")].sum(axis=1) if _c("shoulder02", "spine03") else np.zeros(len(body_W))
                w_el1 = body_W[:, _c("forearm01", "elbo")].sum(axis=1) if _c("forearm01", "elbo") else np.zeros(len(body_W))
                w_el2 = body_W[:, _c("arm03")].sum(axis=1) if _c("arm03") else np.zeros(len(body_W))

                mask = np.zeros(len(body_W), dtype=np.float32)
                mask = np.maximum(mask, np.where((w_th > 0.05) & (w_pe > 0.05), 0.55, 0.0))
                mask = np.maximum(mask, np.where((w_kn1 > 0.05) & (w_kn2 > 0.05), 0.45, 0.0))
                mask = np.maximum(mask, np.where((w_ar > 0.05) & (w_sh > 0.05), 0.55, 0.0))
                mask = np.maximum(mask, np.where((w_el1 > 0.05) & (w_el2 > 0.05), 0.45, 0.0))
                mask = _laplacian_smooth(mask[:, None], body_tris, iters=3, lam=0.45, verts=body_pts, canon=body_canon)[:, 0]
                prot = _c("vagina", "kokan", "ana", "bust", "nip", "face", "eye", "hand", "foot", "toes")
                if prot:
                    mask[body_W[:, prot].sum(axis=1) > 0.02] = 0.0
                mask = np.clip(mask, 0.0, 1.0)
                cmds.setAttr(f"{dm}.weightList[0].weights[0:{len(mask)-1}]", *mask.tolist(), size=len(mask))

            if main_ctrl and cmds.objExists(main_ctrl):
                if not cmds.attributeQuery("JointSmooth", node=main_ctrl, exists=True):
                    cmds.addAttr(main_ctrl, longName="JointSmooth", niceName="关节折痕柔化", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
                try:
                    cmds.connectAttr(f"{main_ctrl}.JointSmooth", f"{dm}.envelope", force=True)
                except Exception:
                    pass
            stats["joint_smooth_dm"] = dm
            _sk_timings["joint_smooth_dm"] = round(_time.perf_counter() - _tdm0, 3)

    # Pre-skin artist-adjustable garment normal-push BlendShape (ClothesOffset + category offsets)
    _tco0 = _time.perf_counter()
    try:
        b_dag = body_data[1] if body_data is not None else None
        co_res = wire_clothes_normal_offset(geo_group, prefix=prefix, body_dag=b_dag)
        stats["clothes_offset_meshes"] = co_res.get("count", 0)
    except Exception as exc:
        stats["clothes_offset_error"] = str(exc)
        print(f"[KK_Maya] ClothesOffset warning: {exc}")
    _sk_timings["clothes_offset"] = round(_time.perf_counter() - _tco0, 3)
    stats["timings"] = _sk_timings

    try:
        if not cmds.attributeQuery("kkSkinUpgraded", node=geo_group, exists=True):
            cmds.addAttr(geo_group, longName="kkSkinUpgraded", attributeType="bool", defaultValue=True)
        cmds.setAttr(f"{geo_group}.kkSkinUpgraded", True)
    except Exception:
        pass
    return stats


_FIT_KIND_SPECS = (
    ("top", "Top", 0.42, 6.0),
    ("bra", "Bra", 0.38, 6.0),
    ("bot", "Bottom", 0.28, 2.5),
    ("shorts", "Shorts", 0.28, 2.5),
    ("gloves", "Gloves", 0.24, 1.9),
    ("panst", "Pantyhose", 0.22, 1.8),
    ("socks", "Socks", 0.22, 1.8),
    ("shoes_inner", "ShoesInner", 0.22, 1.8),
    ("shoes_outer", "ShoesOuter", 0.22, 1.8),
)


def _expand_vtx_components(comps: List[str]) -> List[int]:
    """Expand Maya componentList strings like ['vtx[3]', 'vtx[10:12]'] into vertex indices."""
    import re
    out: List[int] = []
    pat = re.compile(r"\[(\d+)(?::(\d+))?\]")
    for c in comps or []:
        m = pat.search(str(c))
        if not m:
            continue
        start = int(m.group(1))
        end = int(m.group(2)) if m.group(2) is not None else start
        if end < start:
            start, end = end, start
        out.extend(range(start, end + 1))
    return out


def _read_bs_target_world_disp(
    bs_node: str,
    target_alias: str,
    num_verts: int,
    body_wm_3x3: np.ndarray,
) -> Optional[np.ndarray]:
    """Read sparse object-space deltas of a blendShape alias and transform to world space."""
    import re
    import maya.cmds as cmds
    if not bs_node or not target_alias or not cmds.objExists(bs_node):
        return None
    pairs = cmds.aliasAttr(bs_node, q=True) or []
    w_idx: Optional[int] = None
    for i in range(0, len(pairs) - 1, 2):
        if str(pairs[i]) == str(target_alias):
            m = re.search(r"\[(\d+)\]", str(pairs[i + 1]))
            if m:
                w_idx = int(m.group(1))
                break
    if w_idx is None:
        return None
    item_plug = f"{bs_node}.inputTarget[0].inputTargetGroup[{w_idx}].inputTargetItem[6000]"
    try:
        comps = cmds.getAttr(f"{item_plug}.inputComponentsTarget") or []
        pts = cmds.getAttr(f"{item_plug}.inputPointsTarget") or []
    except Exception:
        return None
    vids = _expand_vtx_components(comps)
    if not vids or not pts or len(vids) != len(pts):
        return None
    disp_obj = np.zeros((num_verts, 3), dtype=np.float32)
    for vi, p in zip(vids, pts):
        if 0 <= vi < num_verts:
            disp_obj[vi, 0] = float(p[0])
            disp_obj[vi, 1] = float(p[1])
            disp_obj[vi, 2] = float(p[2])
    return disp_obj @ body_wm_3x3


def _collect_uv_tris_by_sg(mesh_shape: str) -> Tuple[List[object], Dict[int, np.ndarray], Optional[np.ndarray]]:
    """Return (sg_objs, sg_idx -> UV triangle array (N,3,2), all_tris (M,3,2))."""
    import maya.api.OpenMaya as om2
    sel = om2.MSelectionList()
    sel.add(mesh_shape)
    dag = sel.getDagPath(0)
    fn_m = om2.MFnMesh(dag)
    try:
        u_arr, v_arr = fn_m.getUVs()
        uv_counts, uv_ids = fn_m.getAssignedUVs()
    except Exception:
        return [], {}, None
    if len(u_arr) == 0 or len(uv_counts) == 0:
        return [], {}, None
    try:
        sg_objs, poly_sg_idx = fn_m.getConnectedShaders(0)
    except Exception:
        sg_objs, poly_sg_idx = [], []

    u_np = np.asarray(u_arr, dtype=np.float32)
    v_np = np.asarray(v_arr, dtype=np.float32)
    uv_ids_list = list(uv_ids)
    by_sg: Dict[int, List[Tuple[int, int, int]]] = {}
    all_t: List[Tuple[int, int, int]] = []
    cursor = 0
    for fi, cnt in enumerate(uv_counts):
        c = int(cnt)
        if c >= 3 and (cursor + c) <= len(uv_ids_list):
            sg_i = int(poly_sg_idx[fi]) if fi < len(poly_sg_idx) else -1
            i0 = int(uv_ids_list[cursor])
            bucket = by_sg.setdefault(sg_i, [])
            for k in range(1, c - 1):
                tri = (i0, int(uv_ids_list[cursor + k]), int(uv_ids_list[cursor + k + 1]))
                bucket.append(tri)
                all_t.append(tri)
        cursor += c

    def _pack(tlist: List[Tuple[int, int, int]]) -> np.ndarray:
        idx = np.asarray(tlist, dtype=np.int32)
        tris = np.empty((len(idx), 3, 2), dtype=np.float32)
        tris[:, :, 0] = u_np[idx]
        tris[:, :, 1] = v_np[idx]
        return tris

    out_map = {k: _pack(v) for k, v in by_sg.items() if v}
    all_tris = _pack(all_t) if all_t else None
    return list(sg_objs), out_map, all_tris


_ALPHA_IMG_CACHE: Dict[Tuple[str, float], np.ndarray] = {}


def _load_image_rgba_np(fp: str) -> Optional[np.ndarray]:
    """Unicode-safe RGBA uint8 image loader (row 0 = bottom V=0, matching Maya MImage)."""
    import ctypes
    import shutil
    import tempfile
    import maya.api.OpenMaya as om2

    if not fp or not os.path.isfile(fp):
        return None
    try:
        mtime = float(os.path.getmtime(fp))
    except Exception:
        mtime = 0.0
    ck = (fp, mtime)
    if ck in _ALPHA_IMG_CACHE:
        return _ALPHA_IMG_CACHE[ck]

    tmp_path = None
    try:
        is_ascii = all(ord(ch) < 128 for ch in fp)
        read_path = fp
        if not is_ascii:
            ext = os.path.splitext(fp)[1] or ".png"
            fd, tmp_path = tempfile.mkstemp(prefix="kk_tex_", suffix=ext)
            os.close(fd)
            shutil.copyfile(fp, tmp_path)
            read_path = tmp_path

        img = om2.MImage()
        img.readFromFile(read_path)
        w, h = img.getSize()
        if w <= 0 or h <= 0:
            return None
        raw = (ctypes.c_ubyte * (w * h * 4)).from_address(int(img.pixels()))
        arr = np.ctypeslib.as_array(raw).reshape(h, w, 4).copy()
        if len(_ALPHA_IMG_CACHE) >= 64:
            _ALPHA_IMG_CACHE.pop(next(iter(_ALPHA_IMG_CACHE)))
        _ALPHA_IMG_CACHE[ck] = arr
        return arr
    except Exception:
        # Qt QImage fallback if available
        try:
            try:
                from PySide6.QtGui import QImage
            except ImportError:
                from PySide2.QtGui import QImage
            qi = QImage(fp)
            if qi.isNull():
                return None
            qi = qi.convertToFormat(QImage.Format_RGBA8888)
            w, h = qi.width(), qi.height()
            if w <= 0 or h <= 0:
                return None
            ptr = qi.constBits()
            buf = np.frombuffer(ptr, dtype=np.uint8, count=h * qi.bytesPerLine()).reshape(h, qi.bytesPerLine())
            arr = buf[:, : w * 4].reshape(h, w, 4)[::-1].copy()
            if len(_ALPHA_IMG_CACHE) >= 64:
                _ALPHA_IMG_CACHE.pop(next(iter(_ALPHA_IMG_CACHE)))
            _ALPHA_IMG_CACHE[ck] = arr
            return arr
        except Exception:
            return None
    finally:
        if tmp_path and os.path.isfile(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


def _build_mesh_alpha_info(mesh_shape: str, fn_g: object) -> Optional[dict]:
    """Build per-shadingGroup opacity/alpha texture lookup for per-hit UV cutout filtering."""
    import maya.api.OpenMaya as om2
    import maya.cmds as cmds
    try:
        sg_objs, poly_sg_idx = fn_g.getConnectedShaders(0)
    except Exception:
        return None
    sg_tex: Dict[int, Tuple[np.ndarray, int, bool]] = {}
    for sg_i, obj in enumerate(sg_objs or []):
        try:
            sg = om2.MFnDependencyNode(obj).name()
        except Exception:
            continue
        for shd in cmds.listConnections(f"{sg}.surfaceShader", s=True, d=False) or []:
            plug_hit = None
            inv = False
            for attr_n, is_inv in (("opacityR", False), ("opacity", False), ("transparencyR", True), ("transparency", True)):
                if not cmds.attributeQuery(attr_n, node=shd, exists=True):
                    continue
                cons = cmds.listConnections(f"{shd}.{attr_n}", s=True, d=False, type="file", plugs=True) or []
                if cons:
                    plug_hit = str(cons[0])
                    inv = is_inv
                    break
            if not plug_hit:
                continue
            fnode = plug_hit.split(".")[0]
            fp = str(cmds.getAttr(f"{fnode}.fileTextureName") or "")
            px = _load_image_rgba_np(fp)
            if px is None:
                continue
            ch_idx = 0 if plug_hit.endswith((".outColorR", ".outColorG", ".outColorB")) else 3
            # Check if alpha channel / color channel actually has any transparency before enabling
            if not inv and int(px[:, :, ch_idx].min()) >= 250:
                continue
            if inv and int(px[:, :, ch_idx].max()) <= 5:
                continue
            sg_tex[sg_i] = (px, ch_idx, inv)
            break
    if not sg_tex:
        return None
    return {"poly_sg": list(poly_sg_idx), "sg_tex": sg_tex}


def _is_hit_opaque(
    fn_g: object,
    alpha_info: Optional[dict],
    world_pt: object,
    face_id: int,
    threshold: int = 128,
) -> bool:
    """Return True if the UV point at `world_pt` on `face_id` is opaque cloth (alpha >= threshold)."""
    if not alpha_info:
        return True
    import maya.api.OpenMaya as om2
    poly_sg = alpha_info["poly_sg"]
    sg_tex = alpha_info["sg_tex"]
    sg_i = int(poly_sg[face_id]) if (0 <= face_id < len(poly_sg)) else 0
    tex = sg_tex.get(sg_i)
    if tex is None:
        if len(sg_tex) == 1:
            tex = next(iter(sg_tex.values()))
        else:
            return True
    px, ch_idx, inv = tex
    try:
        u, v, _ = fn_g.getUVAtPoint(world_pt, om2.MSpace.kWorld)
    except Exception:
        return True
    h, w = px.shape[0], px.shape[1]
    col = min(w - 1, max(0, int((float(u) % 1.0) * w)))
    row = min(h - 1, max(0, int((float(v) % 1.0) * h)))
    val = int(px[row, col, ch_idx])
    if inv:
        val = 255 - val
    return val >= threshold


def _is_export_inactive_or_hidden(mesh_shape: str, stop_ancestor: Optional[str] = None) -> bool:
    """Return True if mesh_shape or an ancestor is flagged kkExportInactive or explicitly hidden."""
    import maya.cmds as cmds
    if not mesh_shape or not cmds.objExists(mesh_shape):
        return True
    stop_fp = (cmds.ls(stop_ancestor, long=True) or [stop_ancestor])[0] if (stop_ancestor and cmds.objExists(stop_ancestor)) else None
    cur = (cmds.ls(mesh_shape, long=True) or [mesh_shape])[0]
    depth = 0
    while cur and depth < 32:
        depth += 1
        if cmds.attributeQuery("kkExportInactive", node=cur, exists=True):
            try:
                if bool(cmds.getAttr(f"{cur}.kkExportInactive")):
                    return True
            except Exception:
                pass
        if stop_fp and cur == stop_fp:
            break
        if cmds.attributeQuery("visibility", node=cur, exists=True):
            try:
                if not bool(cmds.getAttr(f"{cur}.visibility")):
                    return True
            except Exception:
                pass
        pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
        cur = pars[0] if pars else ""
    return False


def _get_pre_deformer_points_object(mesh_tr: str, fallback_fn: object, expected_verts: int):
    """Read true undeformed object-space points from the upstream intermediate ShapeOrig.

    Prevents post-skin offsets (e.g. AutoNippleFlatten, Pushup, deltaMush) from baking into
    every pre-skin blendShape target delta and multiplying when several garments are active.
    """
    import maya.api.OpenMaya as om2
    import maya.cmds as cmds
    shps = cmds.listRelatives(mesh_tr, shapes=True, type="mesh", fullPath=True) or []
    inter = [s for s in shps if cmds.getAttr(f"{s}.intermediateObject")]
    if inter:
        def _rank(shp: str) -> Tuple[int, int, str]:
            has_out = bool(
                cmds.listConnections(f"{shp}.outMesh", s=False, d=True)
                or cmds.listConnections(f"{shp}.worldMesh", s=False, d=True)
            )
            return (0 if has_out else 1, 0 if "orig" in shp.split("|")[-1].lower() else 1, shp)

        for s in sorted(inter, key=_rank):
            try:
                sel = om2.MSelectionList()
                sel.add(s)
                fn_o = om2.MFnMesh(sel.getDagPath(0))
                pts = fn_o.getPoints(om2.MSpace.kObject)
                if len(pts) == expected_verts:
                    return pts
            except Exception:
                continue
    return fallback_fn.getPoints(om2.MSpace.kObject)


def _compute_boundary_feather_disp(
    base_disp: np.ndarray,
    covered_mask: np.ndarray,
    eligible_mask: np.ndarray,
    start_v: np.ndarray,
    b_tris: np.ndarray,
    adj: List[List[int]],
    feather_r: float,
    canon: Optional[np.ndarray],
) -> np.ndarray:
    """Geodesic cosine-bell outward feathering + curvature-continuous smoothing across half-cup rims."""
    import heapq

    n_v = len(start_v)
    if not np.any(covered_mask) or feather_r <= 1e-4:
        return base_disp

    # Find covered vertices that touch at least one uncovered eligible neighbor
    cov_ids = np.where(covered_mask)[0]
    dist = np.full(n_v, np.inf, dtype=np.float32)
    src_b = np.full(n_v, -1, dtype=np.int32)
    pq: List[Tuple[float, int, int]] = []
    for vi in cov_ids:
        vi_i = int(vi)
        if np.linalg.norm(base_disp[vi_i]) < 1e-4:
            continue
        is_bnd = False
        for nb in adj[vi_i]:
            if eligible_mask[nb] and not covered_mask[nb]:
                is_bnd = True
                break
        if is_bnd:
            dist[vi_i] = 0.0
            src_b[vi_i] = vi_i
            heapq.heappush(pq, (0.0, vi_i, vi_i))

    if not pq:
        return base_disp

    while pq:
        d_cur, u, s_id = heapq.heappop(pq)
        if d_cur > dist[u] + 1e-6:
            continue
        if d_cur >= feather_r:
            continue
        pu = start_v[u]
        for nb in adj[u]:
            if covered_mask[nb] or not eligible_mask[nb]:
                continue
            step_l = float(np.linalg.norm(start_v[nb] - pu))
            nd = d_cur + step_l
            if nd < feather_r and nd < dist[nb]:
                dist[nb] = nd
                src_b[nb] = s_id
                heapq.heappush(pq, (nd, nb, s_id))

    feather_mask = (~covered_mask) & (src_b >= 0) & (dist <= feather_r)
    if not np.any(feather_mask):
        return base_disp

    out = base_disp.copy()
    f_ids = np.where(feather_mask)[0]
    ratio = np.clip(dist[f_ids] / float(feather_r), 0.0, 1.0)
    # Cosine bell: 1.0 at cup rim -> 0.0 at feather_r with zero-slope tangent at both ends
    bell = (0.5 * (1.0 + np.cos(np.pi * ratio))).astype(np.float32)
    out[f_ids] = base_disp[src_b[f_ids]] * bell[:, None]

    union_mask = covered_mask | feather_mask
    # Smooth displacement continuously across covered + feather collar (preserve zero outside union)
    sm = _laplacian_smooth(out, b_tris, iters=6, lam=0.48, verts=start_v, canon=canon)
    return np.where(union_mask[:, None], sm, 0.0)


def _is_cutout_or_sheer_mesh(mesh_shape: str) -> bool:
    """Return True if a garment mesh's opacity texture has >30% cutout inside UV-covered triangles.

    Samples only UV-triangle interiors weighted by UV area so empty UV padding/margins
    (common on wedding dresses & lingerie atlases) never cause false-positive skips.
    """
    import ctypes
    import os
    import maya.api.OpenMaya as om2
    import maya.cmds as cmds

    sg_objs, uv_tris_by_sg, all_uv_tris = _collect_uv_tris_by_sg(mesh_shape)
    if all_uv_tris is None or len(all_uv_tris) == 0:
        return False

    sg_names: List[str] = []
    for obj in sg_objs:
        try:
            sg_names.append(om2.MFnDependencyNode(obj).name())
        except Exception:
            sg_names.append("")
    if not sg_names:
        sg_names = list(dict.fromkeys(cmds.listConnections(mesh_shape, type="shadingEngine") or []))

    # Barycentric stencils (all strictly inside triangle)
    bary_10 = np.array([
        [1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0],
        [0.8, 0.1, 0.1], [0.1, 0.8, 0.1], [0.1, 0.1, 0.8],
        [0.5, 0.3, 0.2], [0.5, 0.2, 0.3], [0.3, 0.5, 0.2],
        [0.2, 0.5, 0.3], [0.3, 0.2, 0.5], [0.2, 0.3, 0.5],
    ], dtype=np.float32)
    bary_4 = np.array([
        [1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0],
        [0.6, 0.2, 0.2], [0.2, 0.6, 0.2], [0.2, 0.2, 0.6],
    ], dtype=np.float32)

    seen_sg = set()
    for sg_i, sg in enumerate(sg_names):
        if not sg or sg in seen_sg:
            continue
        seen_sg.add(sg)
        tris = uv_tris_by_sg.get(sg_i) if len(sg_names) > 1 else all_uv_tris
        if tris is None or len(tris) == 0:
            continue
        # Signed double-area in UV space
        du1 = tris[:, 1, 0] - tris[:, 0, 0]
        dv1 = tris[:, 1, 1] - tris[:, 0, 1]
        du2 = tris[:, 2, 0] - tris[:, 0, 0]
        dv2 = tris[:, 2, 1] - tris[:, 0, 1]
        areas = 0.5 * np.abs(du1 * dv2 - dv1 * du2)
        valid = areas > 1e-10
        if not np.any(valid):
            continue
        tris = tris[valid]
        areas = areas[valid]
        if float(areas.sum()) < 1e-9:
            continue

        for shd in cmds.listConnections(f"{sg}.surfaceShader", s=True, d=False) or []:
            if not cmds.attributeQuery("opacityR", node=shd, exists=True):
                continue
            op_plugs = cmds.listConnections(f"{shd}.opacityR", s=True, d=False, type="file", plugs=True) or []
            if not op_plugs:
                continue
            src_plug = str(op_plugs[0])
            file_node = src_plug.split(".")[0]
            fp = str(cmds.getAttr(f"{file_node}.fileTextureName") or "")
            if not fp or not os.path.isfile(fp):
                continue
            ch_idx = 0 if src_plug.endswith((".outColorR", ".outColorG", ".outColorB")) else 3
            try:
                px = _load_image_rgba_np(fp)
                if px is None:
                    continue
                h, w = px.shape[0], px.shape[1]
                bary = bary_10 if len(tris) < 500 else bary_4
                k_pts = len(bary)
                # (N, k_pts) UV sample coordinates
                su = tris[:, 0, 0:1] * bary[:, 0] + tris[:, 1, 0:1] * bary[:, 1] + tris[:, 2, 0:1] * bary[:, 2]
                sv = tris[:, 0, 1:2] * bary[:, 0] + tris[:, 1, 1:2] * bary[:, 1] + tris[:, 2, 1:2] * bary[:, 2]
                cols = np.clip((np.mod(su, 1.0) * w).astype(np.int32), 0, w - 1)
                rows = np.clip((np.mod(sv, 1.0) * h).astype(np.int32), 0, h - 1)
                vals = px[rows, cols, ch_idx]
                sample_w = np.broadcast_to((areas / float(k_pts))[:, None], vals.shape)
                tot_w = float(sample_w.sum())
                if tot_w > 0.0 and (float(sample_w[vals < 20].sum()) / tot_w) > 0.30:
                    return True
            except Exception:
                pass
    return False


def _create_pre_skin_blendshape(dup_tr: str, target_tr: str, bs_name: str) -> str:
    """Create a pre-skin blendShape node without triggering deformer-order warnings when deltaMush exists."""
    import maya.cmds as cmds
    hist = cmds.listHistory(target_tr, pdo=True) or []
    dms = [h for h in hist if cmds.nodeType(h) == "deltaMush"]
    scs = [h for h in hist if cmds.nodeType(h) == "skinCluster"]
    if not dms:
        return cmds.blendShape(dup_tr, target_tr, name=bs_name, frontOfChain=True)[0]
    bs_node = cmds.blendShape(dup_tr, target_tr, name=bs_name, before=True)[0]
    if scs:
        try:
            cmds.reorderDeformers(scs[0], bs_node, target_tr)
        except Exception:
            pass
    return bs_node


def wire_auto_fit_body(
    geo_group: str,
    body_tr: str,
    body_dag: object,
    sc_fn: object,
    inf_shorts: List[str],
    prefix: str = "",
    min_trigger_cm: float = 0.08,
    bone_name_to_node: Optional[Dict[str, str]] = None,
) -> Dict[str, object]:
    """Build universal pre-skin `AutoFitBody` BlendShape targets across ALL 9 garment kinds.

    Eliminates body-through-clothes pokethrough on chest, waist, back, hips, hands, legs & feet:
    - Uses Pass 0 outward ray gate (`dot > 0.20`) so exposed skin (cleavage, neck, face, open cuffs) is untouched.
    - Pulls covered penetrating vertices orthogonally along the garment's closest face normal `-cn` (3 passes).
    - Skips cutout/lace/fishnet meshes (>30% transparent opacity) to prevent shrinking skin under holes.
    - Mutual-exclusion gates prevent double-shrinking (`Top` covers `Bra`; `Bottom` covers `Shorts`).
    """
    import json
    import math
    import re
    import maya.api.OpenMaya as om2
    import maya.cmds as cmds

    out: Dict[str, object] = {"targets": []}
    if not prefix:
        root_hit = geo_group.split("|")[1] if "|" in geo_group else ""
        prefix = root_hit[:-5] if root_hit.endswith("_ROOT") else root_hit

    ctrl_hits = (
        cmds.ls(f"{prefix}_CTRL_Outfit", f"*:{prefix}_CTRL_Outfit", type="transform", long=True)
        or []
    )
    if not ctrl_hits:
        return out
    outfit_ctrl = ctrl_hits[0]
    if not cmds.attributeQuery("AutoFitBody", node=outfit_ctrl, exists=True):
        cmds.addAttr(outfit_ctrl, longName="AutoFitBody", niceName="穿衣全身自动防穿模", attributeType="bool", defaultValue=False, keyable=True)
    if not cmds.attributeQuery("BodyFitStrength", node=outfit_ctrl, exists=True):
        cmds.addAttr(outfit_ctrl, longName="BodyFitStrength", niceName="穿衣防穿模收缩强度", attributeType="double", min=0.0, max=2.0, defaultValue=1.0, keyable=True)

    # Temporarily disable AutoFlattenNipple so snapshot captures pure undeformed BindPose skin & garments
    saved_afn: Optional[bool] = None
    if cmds.attributeQuery("AutoFlattenNipple", node=outfit_ctrl, exists=True):
        try:
            if not cmds.getAttr(f"{outfit_ctrl}.AutoFlattenNipple", lock=True) and not (cmds.listConnections(f"{outfit_ctrl}.AutoFlattenNipple", s=True, d=False) or []):
                saved_afn = bool(cmds.getAttr(f"{outfit_ctrl}.AutoFlattenNipple"))
                if saved_afn:
                    cmds.setAttr(f"{outfit_ctrl}.AutoFlattenNipple", False)
        except Exception:
            saved_afn = None

    # Temporarily zero existing blendShape/deltaMush envelopes so we snapshot true bare rest geometry
    saved_envs: List[Tuple[str, float]] = []
    hist_all = cmds.listHistory(body_tr, pdo=True) or []
    for h_node in hist_all:
        nt = cmds.nodeType(h_node)
        if nt in ("blendShape", "deltaMush") and cmds.attributeQuery("envelope", node=h_node, exists=True):
            try:
                if cmds.getAttr(f"{h_node}.envelope", lock=True):
                    continue
                if cmds.listConnections(f"{h_node}.envelope", s=True, d=False):
                    continue
                cur_e = float(cmds.getAttr(f"{h_node}.envelope"))
                saved_envs.append((h_node, cur_e))
                if cur_e != 0.0:
                    cmds.setAttr(f"{h_node}.envelope", 0.0)
            except Exception:
                pass

    try:
        fn_b = om2.MFnMesh(body_dag)
        mpts = fn_b.getPoints(om2.MSpace.kWorld)
        mnrms = fn_b.getVertexNormals(False, om2.MSpace.kWorld)
        b_verts = np.array([[p.x, p.y, p.z] for p in mpts], dtype=np.float32)
        b_nrms = np.array([[n.x, n.y, n.z] for n in mnrms], dtype=np.float32)
        b_nrms = b_nrms / np.maximum(np.linalg.norm(b_nrms, axis=1, keepdims=True), 1e-6)
        _, tv = fn_b.getTriangles()
        b_tris = np.array(tv, dtype=np.int32).reshape(-1, 3)

        body_wm = om2.MMatrix(cmds.xform(body_tr, q=True, ws=True, matrix=True))
        body_inv = body_wm.inverse()
        body_wm_3x3 = np.array([[body_wm.getElement(r, c) for c in range(3)] for r in range(3)], dtype=np.float32)
        orig_local = _get_pre_deformer_points_object(body_tr, fn_b, len(b_verts))

        existing_bs = [h for h in hist_all if cmds.nodeType(h) == "blendShape"]
        bs_node = existing_bs[0] if existing_bs else None
        if bs_node:
            w_indices = cmds.getAttr(f"{bs_node}.weight", multiIndices=True) or []
            target_idx = (max(int(i) for i in w_indices) + 1) if w_indices else 0
        else:
            target_idx = 0

        # Load ClothedBodyFit map written by ctrl_outfit (or fallback-scan blendShape aliases)
        cbf_slot_map: Dict[str, dict] = {}
        if cmds.attributeQuery("kkClothedBodyFitMap", node=outfit_ctrl, exists=True):
            try:
                raw_cbf = str(cmds.getAttr(f"{outfit_ctrl}.kkClothedBodyFitMap") or "").strip()
                if raw_cbf:
                    parsed = json.loads(raw_cbf)
                    if isinstance(parsed, dict):
                        cbf_slot_map = parsed
            except Exception:
                cbf_slot_map = {}

        cbf_alias_scan: Dict[Tuple[int, str], Tuple[str, str]] = {}
        if not cbf_slot_map and bs_node:
            pat_cbf = re.compile(r"^ClothedBodyFit_s(\d+)_(full|bra)$")
            for bsn in existing_bs:
                pairs = cmds.aliasAttr(bsn, q=True) or []
                for i in range(0, len(pairs) - 1, 2):
                    m = pat_cbf.match(str(pairs[i]))
                    if m:
                        cbf_alias_scan[(int(m.group(1)), m.group(2))] = (bsn, str(pairs[i]))

        cbf_disp_cache: Dict[Tuple[str, str], Optional[np.ndarray]] = {}

        def _get_cbf_disp(sel_idx: int, role: str) -> Optional[np.ndarray]:
            entry = cbf_slot_map.get(str(sel_idx))
            bsn = ""
            tgt = ""
            if isinstance(entry, dict):
                bsn = str(entry.get("bs_node") or "")
                tgt = str(entry.get("top_target" if role == "top" else "bra_target") or "")
            elif cbf_alias_scan:
                hit = cbf_alias_scan.get((sel_idx, "full" if role == "top" else "bra"))
                if hit:
                    bsn, tgt = hit
            if not bsn or not tgt:
                return None
            key = (bsn, tgt)
            if key not in cbf_disp_cache:
                cbf_disp_cache[key] = _read_bs_target_world_disp(bsn, tgt, len(b_verts), body_wm_3x3)
            return cbf_disp_cache[key]

        # Discover all (sel_idx, kind_key) -> on_grp lists from CTRL_Outfit condition nodes
        slot_garments: Dict[int, Dict[str, List[str]]] = {}
        kind_to_attr = {k: a for k, a, _, _ in _FIT_KIND_SPECS}
        kind_to_spec = {k: (a, clr, cap) for k, a, clr, cap in _FIT_KIND_SPECS}
        pat_c = re.compile(rf"^{re.escape(prefix)}_s(\d+)_([a-z0-9_]+)_onCond$")
        for kind_k, attr_n in kind_to_attr.items():
            if not cmds.attributeQuery(attr_n, node=outfit_ctrl, exists=True):
                continue
            for cnd in cmds.listConnections(f"{outfit_ctrl}.{attr_n}", s=False, d=True, type="condition") or []:
                m = pat_c.match(cnd.split("|")[-1].split(":")[-1])
                if m and m.group(2) == kind_k:
                    grps = cmds.listConnections(f"{cnd}.outColorR", s=False, d=True, type="transform") or []
                    if grps:
                        slot_garments.setdefault(int(m.group(1)), {})[kind_k] = grps
        if not slot_garments:
            return out

        # Precompute vertex adjacency once for smooth displacement transitions
        adj: List[List[int]] = [[] for _ in range(len(b_verts))]
        for a, b, c in b_tris:
            adj[a].extend((int(b), int(c)))
            adj[b].extend((int(a), int(c)))
            adj[c].extend((int(a), int(b)))

        # Exclude head/face/eyes from ever being shrunk by collars/hats/masks
        head_y_cut = float(b_verts[:, 1].max()) - 22.0
        bmap_fit = bone_name_to_node or {}
        head_j_direct = bmap_fit.get("cf_j_head") or bmap_fit.get("cm_j_head")
        if head_j_direct and cmds.objExists(head_j_direct):
            head_y_cut = float(cmds.xform(head_j_direct, q=True, ws=True, translation=True)[1]) - 1.5
        else:
            head_j = cmds.ls("*cf_j_head", "*:*cf_j_head", "*cm_j_head", "*:*cm_j_head", type="joint", long=True) or []
            if head_j:
                head_y_cut = float(cmds.xform(head_j[0], q=True, ws=True, translation=True)[1]) - 1.5
        eligible_mask = b_verts[:, 1] < head_y_cut

        def _compute_normals(cur_v: np.ndarray) -> np.ndarray:
            v0 = cur_v[b_tris[:, 0]]
            fn_t = np.cross(cur_v[b_tris[:, 1]] - v0, cur_v[b_tris[:, 2]] - v0)
            vn = np.zeros_like(cur_v)
            np.add.at(vn, b_tris[:, 0], fn_t)
            np.add.at(vn, b_tris[:, 1], fn_t)
            np.add.at(vn, b_tris[:, 2], fn_t)
            return vn / np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-6)

        def _collect_mesh_fns(grps: List[str]) -> Tuple[List[Tuple[object, object, Optional[dict], Tuple[float, ...]]], Optional[Tuple[float, ...]]]:
            mfs = []
            union_bb = None
            for g in grps:
                if not cmds.objExists(g):
                    continue
                for shp in cmds.listRelatives(g, allDescendents=True, type="mesh", fullPath=True) or []:
                    if cmds.getAttr(f"{shp}.intermediateObject"):
                        continue
                    if _is_export_inactive_or_hidden(shp, stop_ancestor=g):
                        continue
                    gbb = tuple(float(v) for v in cmds.exactWorldBoundingBox(shp))
                    if union_bb is None:
                        union_bb = list(gbb)
                    else:
                        for i in range(3):
                            union_bb[i] = min(union_bb[i], gbb[i])
                        for i in range(3, 6):
                            union_bb[i] = max(union_bb[i], gbb[i])
                    sel = om2.MSelectionList()
                    sel.add(shp)
                    fn_g = om2.MFnMesh(sel.getDagPath(0))
                    a_info = _build_mesh_alpha_info(shp, fn_g)
                    mfs.append((fn_g, fn_g.autoUniformGridParams(), a_info, gbb))
            return mfs, tuple(union_bb) if union_bb is not None else None

        def _solve_disp_for_grps(
            grps: List[str],
            clearance_cm: float,
            max_cap: float,
            base_disp_world: Optional[np.ndarray] = None,
        ) -> Tuple[np.ndarray, float]:
            disp = np.zeros_like(b_verts)
            mesh_fns, ubb = _collect_mesh_fns(grps)
            if not mesh_fns or ubb is None:
                return disp, 0.0

            start_v = (b_verts + base_disp_world) if base_disp_world is not None else b_verts.copy()
            start_n = _compute_normals(start_v) if base_disp_world is not None else b_nrms.copy()

            pad = max_cap + 0.6
            in_box = (
                eligible_mask
                & (start_v[:, 0] >= ubb[0] - pad) & (start_v[:, 0] <= ubb[3] + pad)
                & (start_v[:, 1] >= ubb[1] - pad) & (start_v[:, 1] <= ubb[4] + pad)
                & (start_v[:, 2] >= ubb[2] - pad) & (start_v[:, 2] <= ubb[5] + pad)
            )
            cand_ids = np.where(in_box)[0]
            if len(cand_ids) < 3:
                return disp, 0.0

            cur_v = start_v.copy()
            cur_n = start_n.copy()
            covered_mask = np.zeros(len(b_verts), dtype=bool)
            max_raw = 0.0
            for pass_idx in range(3):
                step_disp = np.zeros_like(b_verts)
                hit_mask = np.zeros(len(b_verts), dtype=bool)
                clr = clearance_cm if pass_idx == 0 else (clearance_cm * 0.85)
                iter_ids = cand_ids if pass_idx == 0 else np.where(covered_mask)[0]
                if len(iter_ids) == 0:
                    break

                for vi in iter_ids:
                    pv = cur_v[vi]
                    px, py, pz = float(pv[0]), float(pv[1]), float(pv[2])
                    nv = cur_n[vi]
                    p_pt = om2.MPoint(px, py, pz)
                    retreat = float(clr)
                    ray_src = om2.MFloatPoint(
                        px + float(nv[0]) * retreat,
                        py + float(nv[1]) * retreat,
                        pz + float(nv[2]) * retreat,
                        1.0,
                    )
                    ray_dir = om2.MFloatVector(float(-nv[0]), float(-nv[1]), float(-nv[2]))
                    ray_max = retreat + max_cap
                    best_signed = 0.0
                    best_vec = None
                    for fn_g, accel, a_info, gbb in mesh_fns:
                        if not (
                            gbb[0] - pad <= px <= gbb[3] + pad
                            and gbb[1] - pad <= py <= gbb[4] + pad
                            and gbb[2] - pad <= pz <= gbb[5] + pad
                        ):
                            continue
                        opaque_hit_pt = None
                        opaque_hit_nrm = None
                        if pass_idx == 0:
                            hits = fn_g.allIntersections(
                                ray_src, ray_dir, om2.MSpace.kWorld, ray_max, False,
                                sortHits=True, accelParams=accel, tolerance=1e-5,
                            )
                            if not hits or len(hits[0]) == 0:
                                continue
                            for hp, t_dist, fid in zip(hits[0], hits[1], hits[2]):
                                if t_dist < 0.0 or t_dist > ray_max:
                                    continue
                                if not _is_hit_opaque(fn_g, a_info, om2.MPoint(float(hp.x), float(hp.y), float(hp.z)), int(fid)):
                                    continue
                                nf = fn_g.getPolygonNormal(int(fid), om2.MSpace.kWorld)
                                nf_len = max(1e-6, float(nf.length()))
                                if (float(nf.x) * float(nv[0]) + float(nf.y) * float(nv[1]) + float(nf.z) * float(nv[2])) / nf_len > 0.20:
                                    opaque_hit_pt = om2.MPoint(float(hp.x), float(hp.y), float(hp.z))
                                    opaque_hit_nrm = (float(nf.x) / nf_len, float(nf.y) / nf_len, float(nf.z) / nf_len)
                                    break
                            if opaque_hit_pt is None:
                                continue
                            covered_mask[vi] = True
                        cp, cn, cp_fid = fn_g.getClosestPointAndNormal(p_pt, om2.MSpace.kWorld)
                        if a_info is not None and not _is_hit_opaque(fn_g, a_info, cp, int(cp_fid)):
                            if opaque_hit_pt is not None and opaque_hit_nrm is not None:
                                cp = opaque_hit_pt
                                cnx, cny, cnz = opaque_hit_nrm
                            else:
                                continue
                        else:
                            cn_len = max(1e-6, float(cn.length()))
                            cnx, cny, cnz = float(cn.x) / cn_len, float(cn.y) / cn_len, float(cn.z) / cn_len
                        cd = math.sqrt((px - float(cp.x)) ** 2 + (py - float(cp.y)) ** 2 + (pz - float(cp.z)) ** 2)
                        if cd > (max_cap if pass_idx == 0 else 1.2):
                            continue
                        if (cnx * float(nv[0]) + cny * float(nv[1]) + cnz * float(nv[2])) <= 0.15:
                            continue
                        signed = (px - float(cp.x)) * cnx + (py - float(cp.y)) * cny + (pz - float(cp.z)) * cnz
                        if signed > -clr:
                            push = min(max_cap, signed + clr)
                            if push > best_signed:
                                best_signed = push
                                best_vec = np.array([-cnx * push, -cny * push, -cnz * push], dtype=np.float32)
                    if best_vec is not None:
                        step_disp[vi] = best_vec
                        hit_mask[vi] = True
                        if pass_idx == 0 and best_signed > max_raw:
                            max_raw = best_signed

                if not np.any(hit_mask):
                    break
                if pass_idx == 0 and max_raw < min_trigger_cm:
                    return np.zeros_like(b_verts), 0.0

                if pass_idx == 0:
                    sm_v = _laplacian_smooth(step_disp, b_tris, iters=3, lam=0.45, verts=start_v)
                    # Restrict neighbor feathering strictly to ray-covered vertices (exposed skin stays == 0)
                    disp = np.where(hit_mask[:, None], step_disp, np.where(covered_mask[:, None], sm_v, 0.0))
                else:
                    disp += step_disp
                    if pass_idx == 1:
                        for vi in np.where(hit_mask)[0]:
                            sv = step_disp[vi]
                            for nb in adj[int(vi)]:
                                if covered_mask[nb] and not hit_mask[nb]:
                                    disp[nb] += sv * 0.15

                tot_l = np.linalg.norm(disp, axis=1)
                over_t = tot_l > max_cap
                if np.any(over_t):
                    disp[over_t] *= (max_cap / tot_l[over_t])[:, None]
                cur_v = start_v + disp
                cur_n = _compute_normals(cur_v)

            # Large gap without game ClothedBodyFit (e.g. half-cup/cutout on large bust):
            # cosine-bell outward feathering + curvature-continuous smoothing eliminates jagged cup-rim cliff!
            if base_disp_world is None and max_raw > 1.0 and np.any(covered_mask):
                canon_v = _build_welded_vertex_map(start_v)
                feather_r = min(6.0, max(2.8, float(max_raw) * 2.0))
                disp = _compute_boundary_feather_disp(
                    disp, covered_mask, eligible_mask, start_v, b_tris, adj, feather_r, canon_v
                )
                # Final anti-penetration clamp on covered opaque cloth region (push deeper only where needed)
                cur_v = start_v + disp
                cur_n = _compute_normals(cur_v)
                clamp_step = np.zeros_like(b_verts)
                clamped_any = False
                for vi in np.where(covered_mask)[0]:
                    pv = cur_v[vi]
                    px, py, pz = float(pv[0]), float(pv[1]), float(pv[2])
                    nv = cur_n[vi]
                    p_pt = om2.MPoint(px, py, pz)
                    best_push = 0.0
                    best_v = None
                    for fn_g, _accel, a_info, gbb in mesh_fns:
                        if not (
                            gbb[0] - pad <= px <= gbb[3] + pad
                            and gbb[1] - pad <= py <= gbb[4] + pad
                            and gbb[2] - pad <= pz <= gbb[5] + pad
                        ):
                            continue
                        cp, cn, cp_fid = fn_g.getClosestPointAndNormal(p_pt, om2.MSpace.kWorld)
                        if a_info is not None and not _is_hit_opaque(fn_g, a_info, cp, int(cp_fid)):
                            continue
                        cn_len = max(1e-6, float(cn.length()))
                        cnx, cny, cnz = float(cn.x) / cn_len, float(cn.y) / cn_len, float(cn.z) / cn_len
                        if (cnx * float(nv[0]) + cny * float(nv[1]) + cnz * float(nv[2])) <= 0.15:
                            continue
                        cd = math.sqrt((px - float(cp.x)) ** 2 + (py - float(cp.y)) ** 2 + (pz - float(cp.z)) ** 2)
                        if cd > 2.5:
                            continue
                        signed = (px - float(cp.x)) * cnx + (py - float(cp.y)) * cny + (pz - float(cp.z)) * cnz
                        if signed > -(clearance_cm * 0.65):
                            push = signed + clearance_cm * 0.65
                            if push > best_push:
                                best_push = push
                                best_v = np.array([-cnx * push, -cny * push, -cnz * push], dtype=np.float32)
                    if best_v is not None:
                        clamp_step[vi] = best_v
                        clamped_any = True
                if clamped_any:
                    pin_m = np.linalg.norm(clamp_step, axis=1) > 1e-4
                    disp += clamp_step
                    tot_l = np.linalg.norm(disp, axis=1)
                    over_t = tot_l > max_cap
                    if np.any(over_t):
                        disp[over_t] *= (max_cap / tot_l[over_t])[:, None]
                    pinned_disp = disp.copy()
                    union_m = covered_mask | (np.linalg.norm(disp, axis=1) > 1e-4)
                    # Pinned Laplacian relaxation: keep newly clamped vertices strictly behind cloth
                    # while smoothing surrounding rim/collar vertices to avoid creases or re-penetration.
                    cur_d = disp
                    for _ in range(4):
                        sm_fin = _laplacian_smooth(cur_d, b_tris, iters=1, lam=0.45, verts=start_v, canon=canon_v)
                        cur_d = np.where(pin_m[:, None], pinned_disp, np.where(union_m[:, None], sm_fin, 0.0))
                    disp = cur_d
            return disp, float(max_raw)

        def _add_bs_target(t_name: str, disp_world: np.ndarray) -> str:
            nonlocal bs_node, target_idx
            dup = cmds.duplicate(body_tr, name=t_name)[0]
            d_shps = [s for s in (cmds.listRelatives(dup, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
            sel_s = om2.MSelectionList()
            sel_s.add(d_shps[0])
            fn_d = om2.MFnMesh(sel_s.getDagPath(0))
            inv_3x3 = np.array([[body_inv.getElement(r, c) for c in range(3)] for r in range(3)], dtype=np.float32)
            orig_np = np.array([[p.x, p.y, p.z] for p in orig_local], dtype=np.float32)
            new_np = orig_np + (disp_world @ inv_3x3)
            pts_list = new_np.tolist()
            new_pts = om2.MPointArray([om2.MPoint(p[0], p[1], p[2]) for p in pts_list])
            try:
                fn_d.setPoints(new_pts, om2.MSpace.kObject)
                if bs_node is None:
                    bs_node = _create_pre_skin_blendshape(dup, body_tr, f"{prefix}_AutoFitBody_BS")
                    if not cmds.attributeQuery(t_name, node=bs_node, exists=True):
                        cmds.aliasAttr(t_name, f"{bs_node}.w[0]")
                    cmds.setAttr(f"{bs_node}.{t_name}", 0.0)
                    saved_envs.append((bs_node, 1.0))
                    target_idx = 1
                else:
                    cmds.blendShape(bs_node, edit=True, target=(body_tr, target_idx, dup, 1.0))
                    if not cmds.attributeQuery(t_name, node=bs_node, exists=True):
                        cmds.aliasAttr(t_name, f"{bs_node}.w[{target_idx}]")
                    cmds.setAttr(f"{bs_node}.{t_name}", 0.0)
                    target_idx += 1
            finally:
                if cmds.objExists(dup):
                    cmds.delete(dup)
            return f"{bs_node}.{t_name}"

        def _wire_kind_gate(sel_idx: int, kind_k: str, attr_n: str, md_gate: str, t_plug: str, exclude_cond: Optional[str] = None) -> str:
            c_on = cmds.createNode("condition", name=f"{prefix}_fitBody_s{sel_idx}_{kind_k}_C")
            cmds.setAttr(f"{c_on}.operation", 0)
            cmds.setAttr(f"{c_on}.secondTerm", 2.0)
            cmds.setAttr(f"{c_on}.colorIfTrueR", 1.0)
            cmds.setAttr(f"{c_on}.colorIfFalseR", 0.0)
            cmds.connectAttr(f"{outfit_ctrl}.{attr_n}", f"{c_on}.firstTerm", force=True)
            md_k = cmds.createNode("multiplyDivide", name=f"{prefix}_fitBody_s{sel_idx}_{kind_k}_MD")
            cmds.connectAttr(f"{md_gate}.outputX", f"{md_k}.input1X", force=True)
            cmds.connectAttr(f"{c_on}.outColorR", f"{md_k}.input2X", force=True)
            if exclude_cond:
                rev_e = cmds.createNode("reverse", name=f"{prefix}_fitBody_s{sel_idx}_{kind_k}_exclR")
                cmds.connectAttr(f"{exclude_cond}.outColorR", f"{rev_e}.inputX", force=True)
                md_ex = cmds.createNode("multiplyDivide", name=f"{prefix}_fitBody_s{sel_idx}_{kind_k}_exclMD")
                cmds.connectAttr(f"{md_k}.outputX", f"{md_ex}.input1X", force=True)
                cmds.connectAttr(f"{rev_e}.outputX", f"{md_ex}.input2X", force=True)
                cmds.connectAttr(f"{md_ex}.outputX", t_plug, force=True)
            else:
                cmds.connectAttr(f"{md_k}.outputX", t_plug, force=True)
            return c_on

        pairs = (("top", "bra"), ("bot", "shorts"))
        handled = set()
        for sel_idx, kinds_map in sorted(slot_garments.items()):
            c_slot = cmds.createNode("condition", name=f"{prefix}_fitBody_s{sel_idx}_slotC")
            cmds.setAttr(f"{c_slot}.operation", 0)
            cmds.setAttr(f"{c_slot}.secondTerm", float(sel_idx))
            cmds.setAttr(f"{c_slot}.colorIfTrueR", 1.0)
            cmds.setAttr(f"{c_slot}.colorIfFalseR", 0.0)
            cmds.connectAttr(f"{outfit_ctrl}.OutfitSlot", f"{c_slot}.firstTerm", force=True)
            md_gate = cmds.createNode("multiplyDivide", name=f"{prefix}_fitBody_s{sel_idx}_gate")
            cmds.connectAttr(f"{c_slot}.outColorR", f"{md_gate}.input1X", force=True)
            cmds.connectAttr(f"{outfit_ctrl}.AutoFitBody", f"{md_gate}.input2X", force=True)
            md_str = cmds.createNode("multiplyDivide", name=f"{prefix}_fitBody_s{sel_idx}_strMD")
            cmds.connectAttr(f"{md_gate}.outputX", f"{md_str}.input1X", force=True)
            cmds.connectAttr(f"{outfit_ctrl}.BodyFitStrength", f"{md_str}.input2X", force=True)

            slot_created = 0
            for outer_k, inner_k in pairs:
                handled.update((outer_k, inner_k))
                o_grps = kinds_map.get(outer_k) or []
                i_grps = kinds_map.get(inner_k) or []
                o_attr, o_clr, o_cap = kind_to_spec[outer_k]
                i_attr, i_clr, i_cap = kind_to_spec[inner_k]
                o_base = _get_cbf_disp(sel_idx, "top") if outer_k == "top" else None
                i_base = _get_cbf_disp(sel_idx, "bra") if inner_k == "bra" else None
                o_disp, o_raw = _solve_disp_for_grps(o_grps + i_grps, o_clr, o_cap, base_disp_world=o_base) if o_grps else (np.zeros_like(b_verts), 0.0)
                i_disp, i_raw = _solve_disp_for_grps(i_grps, i_clr, i_cap, base_disp_world=i_base) if i_grps else (np.zeros_like(b_verts), 0.0)
                o_cond = None
                if o_raw >= min_trigger_cm:
                    t_plug = _add_bs_target(f"BodyFit_s{sel_idx}_{o_attr}", o_disp)
                    o_cond = _wire_kind_gate(sel_idx, outer_k, o_attr, md_str, t_plug)
                    out["targets"].append((f"BodyFit_s{sel_idx}_{o_attr}", round(o_raw, 3), round(float(np.linalg.norm(o_disp, axis=1).max()), 3)))
                    slot_created += 1
                if i_raw >= min_trigger_cm:
                    t_plug = _add_bs_target(f"BodyFit_s{sel_idx}_{i_attr}", i_disp)
                    _wire_kind_gate(sel_idx, inner_k, i_attr, md_str, t_plug, exclude_cond=o_cond)
                    out["targets"].append((f"BodyFit_s{sel_idx}_{i_attr}", round(i_raw, 3), round(float(np.linalg.norm(i_disp, axis=1).max()), 3)))
                    slot_created += 1

            for kind_k, attr_n, clr, cap in _FIT_KIND_SPECS:
                if kind_k in handled or kind_k not in kinds_map:
                    continue
                disp_k, raw_k = _solve_disp_for_grps(kinds_map[kind_k], clr, cap)
                if raw_k >= min_trigger_cm:
                    t_plug = _add_bs_target(f"BodyFit_s{sel_idx}_{attr_n}", disp_k)
                    _wire_kind_gate(sel_idx, kind_k, attr_n, md_str, t_plug)
                    out["targets"].append((f"BodyFit_s{sel_idx}_{attr_n}", round(raw_k, 3), round(float(np.linalg.norm(disp_k, axis=1).max()), 3)))
                    slot_created += 1

            if slot_created == 0:
                cmds.delete(md_str, md_gate, c_slot)

        if out["targets"]:
            print(f"[KK_Maya] AutoFitBody pre-skin BlendShape built on {body_tr.split('|')[-1]}: {out['targets']}")
        return out
    finally:
        if saved_afn is not None and cmds.objExists(outfit_ctrl):
            try:
                cmds.setAttr(f"{outfit_ctrl}.AutoFlattenNipple", saved_afn)
            except Exception:
                pass
        for h_node, orig_e in saved_envs:
            if cmds.objExists(h_node):
                try:
                    cmds.setAttr(f"{h_node}.envelope", orig_e)
                except Exception:
                    pass


_CLOTHES_OFFSET_ATTR_MAP = {
    "top": ("TopOffset", "上衣外扩"),
    "bra": ("BraOffset", "内衣外扩"),
    "bot": ("BotOffset", "下装外扩"),
    "shorts": ("ShortsOffset", "内裤外扩"),
    "gloves": ("LimbsOffset", "手袜鞋外扩"),
    "panst": ("LimbsOffset", "手袜鞋外扩"),
    "socks": ("LimbsOffset", "手袜鞋外扩"),
    "shoes_inner": ("LimbsOffset", "手袜鞋外扩"),
    "shoes_outer": ("LimbsOffset", "手袜鞋外扩"),
}


def wire_clothes_normal_offset(
    geo_group: str,
    prefix: str = "",
    push_cm: float = 1.0,
    body_dag: object = None,
) -> Dict[str, object]:
    """Build lightweight pre-skin outward-push BlendShapes (`NormalPush_1cm`) on garments.

    Uses closest-point outward normals from `o_body_a` (smoothed & seam-welded) so solidified
    double-walled garments, inner linings, shoes, pearls & lace ALL expand rigidly away from skin
    without collapsing inner linings inward or cracking UV seams. Driven live by
    `CTRL_Outfit.ClothesOffset` + category offset (`TopOffset`, `BraOffset`, `BotOffset`,
    `ShortsOffset`, `LimbsOffset`) in [-0.5, +2.0] cm at 60 FPS.
    """
    import re
    import maya.api.OpenMaya as om2
    import maya.cmds as cmds

    out: Dict[str, object] = {"count": 0, "meshes": []}
    if not geo_group or not cmds.objExists(geo_group):
        return out
    if not prefix:
        root_hit = geo_group.split("|")[1] if "|" in geo_group else ""
        prefix = root_hit[:-5] if root_hit.endswith("_ROOT") else root_hit

    ctrl_hits = (
        cmds.ls(f"{prefix}_CTRL_Outfit", f"*:{prefix}_CTRL_Outfit", type="transform", long=True)
        or []
    )
    if not ctrl_hits:
        return out
    outfit_ctrl = ctrl_hits[0]

    if not cmds.attributeQuery("ClothesOffset", node=outfit_ctrl, exists=True):
        cmds.addAttr(outfit_ctrl, longName="ClothesOffset", niceName="衣服整体外扩贴合", attributeType="double", min=-0.5, max=2.0, defaultValue=0.0, keyable=True)
    for attr_n, nice_n in dict.fromkeys(_CLOTHES_OFFSET_ATTR_MAP.values()):
        if not cmds.attributeQuery(attr_n, node=outfit_ctrl, exists=True):
            cmds.addAttr(outfit_ctrl, longName=attr_n, niceName=nice_n, attributeType="double", min=-0.5, max=2.0, defaultValue=0.0, keyable=True)

    # Collect unique garment transforms per offset category from _onCond and _halfCond nodes
    kind_to_attr = {k: a for k, a, _, _ in _FIT_KIND_SPECS}
    pat_c = re.compile(rf"^{re.escape(prefix)}_s(\d+)_([a-z0-9_]+)_(on|half)Cond$")
    seen_meshes = set()
    cat_pmas: Dict[str, str] = {}
    mesh_targets: List[Tuple[str, str, str]] = []

    for kind_k, attr_n in kind_to_attr.items():
        if not cmds.attributeQuery(attr_n, node=outfit_ctrl, exists=True):
            continue
        off_attr = _CLOTHES_OFFSET_ATTR_MAP[kind_k][0]
        for cnd in cmds.listConnections(f"{outfit_ctrl}.{attr_n}", s=False, d=True, type="condition") or []:
            m = pat_c.match(cnd.split("|")[-1].split(":")[-1])
            if not m or m.group(2) != kind_k:
                continue
            for grp in cmds.listConnections(f"{cnd}.outColorR", s=False, d=True, type="transform") or []:
                for shp in cmds.listRelatives(grp, allDescendents=True, type="mesh", fullPath=True) or []:
                    if cmds.getAttr(f"{shp}.intermediateObject"):
                        continue
                    if _is_export_inactive_or_hidden(shp, stop_ancestor=grp):
                        continue
                    pars = cmds.listRelatives(shp, parent=True, fullPath=True) or []
                    if not pars or pars[0] in seen_meshes:
                        continue
                    seen_meshes.add(pars[0])
                    mesh_targets.append((pars[0], shp, off_attr))

    if not mesh_targets:
        return out

    def _get_cat_plug(off_attr: str) -> str:
        if off_attr not in cat_pmas:
            pma_n = f"{prefix}_clothesOff_{off_attr}_PMA"
            if cmds.objExists(pma_n):
                cat_pmas[off_attr] = pma_n
            else:
                pma = cmds.createNode("plusMinusAverage", name=pma_n)
                cmds.setAttr(f"{pma}.operation", 1)
                cmds.connectAttr(f"{outfit_ctrl}.ClothesOffset", f"{pma}.input1D[0]", force=True)
                cmds.connectAttr(f"{outfit_ctrl}.{off_attr}", f"{pma}.input1D[1]", force=True)
                cat_pmas[off_attr] = pma
        return f"{cat_pmas[off_attr]}.output1D"

    b_verts = None
    b_nrms = None
    b_v2 = None
    if body_dag is not None:
        fn_body = om2.MFnMesh(body_dag)
        b_pts = fn_body.getPoints(om2.MSpace.kWorld)
        b_ns = fn_body.getVertexNormals(True, om2.MSpace.kWorld)
        b_verts = np.array([[p.x, p.y, p.z] for p in b_pts], dtype=np.float32)
        b_nrms = np.array([[n.x, n.y, n.z] for n in b_ns], dtype=np.float32)
        b_nrms /= np.maximum(np.linalg.norm(b_nrms, axis=1, keepdims=True), 1e-6)
        b_v2 = np.sum(b_verts * b_verts, axis=1)
    t_name = "NormalPush_1cm"
    rc_cfg = load_skin_priors().get("rig_craft_v48", {})
    max_hw_verts = int(rc_cfg.get("tq603_rigid_shell_max_verts", 220))
    max_hw_diag = float(rc_cfg.get("tq603_rigid_shell_max_diag_cm", 6.5))
    _RIGID_HARDWARE_KW = (
        "pearl", "button", "buckle", "metal", "gem", "ring", "brooch", "clasp",
        "pin", "zipper", "chain", "badge", "star", "bell", "bow", "jewel",
        "bead", "stud", "hook", "charm",
    )
    for idx, (tr, shp, off_attr) in enumerate(mesh_targets):
        existing_bs = [h for h in (cmds.listHistory(tr, pdo=True) or []) if cmds.nodeType(h) == "blendShape"]
        if existing_bs and cmds.attributeQuery(t_name, node=existing_bs[0], exists=True):
            continue

        sel = om2.MSelectionList()
        sel.add(shp)
        fn_m = om2.MFnMesh(sel.getDagPath(0))
        pts_w = fn_m.getPoints(om2.MSpace.kWorld)
        if len(pts_w) == 0:
            continue
        verts_w = np.array([[p.x, p.y, p.z] for p in pts_w], dtype=np.float32)
        _, tv = fn_m.getTriangles()
        tris_g = np.array(tv, dtype=np.int32).reshape(-1, 3) if tv else np.zeros((0, 3), dtype=np.int32)
        canon = _build_welded_vertex_map(verts_w)
        if b_verts is not None and b_nrms is not None and b_v2 is not None and len(b_verts) > 0:
            # Body-guided smooth outward direction keeps inner linings & outer walls moving together away from skin
            k = min(3, len(b_verts))
            top_i, kd2 = _query_body_knn(verts_w, b_verts, pad_cm=6.0, k=k)
            kw = 1.0 / np.maximum(kd2 + 0.05, 1e-4)
            kw /= kw.sum(axis=1, keepdims=True)
            dirs_w = np.sum(b_nrms[top_i] * kw[:, :, None], axis=1)
            if len(tris_g) > 0:
                dirs_w = _laplacian_smooth(dirs_w, tris_g, iters=2, lam=0.45, verts=verts_w, canon=canon)
            nrms_w = dirs_w
        else:
            nrms_w = np.array([[n.x, n.y, n.z] for n in fn_m.getVertexNormals(True, om2.MSpace.kWorld)], dtype=np.float32)

        # TQ-603: 3-class garment offset separation — rigid hardware/ornament shells translate uniformly
        tr_low = tr.split("|")[-1].lower()
        mesh_is_hw = any(kw in tr_low for kw in _RIGID_HARDWARE_KW)
        if len(tris_g) > 0:
            shells = compute_connected_shells(len(verts_w), tris_g)
            max_sh_verts = max(24, int(len(verts_w) * 0.15))
            for sh in shells:
                if len(sh) == 0:
                    continue
                sh_pts = verts_w[sh]
                diag = float(np.linalg.norm(sh_pts.max(axis=0) - sh_pts.min(axis=0)))
                if mesh_is_hw or (4 <= len(sh) <= max_hw_verts and diag <= max_hw_diag and len(sh) <= max_sh_verts):
                    mean_d = nrms_w[sh].mean(axis=0)
                    d_len = float(np.linalg.norm(mean_d))
                    if d_len > 1e-6:
                        nrms_w[sh] = mean_d / d_len

        # Weld coincident UV-seam duplicate directions so expanding never splits UV seams
        nrms_w = _sync_across_seams(nrms_w, canon)
        nrms_w = nrms_w / np.maximum(np.linalg.norm(nrms_w, axis=1, keepdims=True), 1e-6)

        orig_local = _get_pre_deformer_points_object(tr, fn_m, len(verts_w))
        wm_inv = om2.MMatrix(cmds.xform(tr, q=True, ws=True, matrix=True)).inverse()
        dup = cmds.duplicate(tr, name=f"__kk_np_tmp_{idx}")[0]
        try:
            d_shps = [
                s for s in (cmds.listRelatives(dup, shapes=True, type="mesh", fullPath=True) or [])
                if not cmds.getAttr(f"{s}.intermediateObject")
            ]
            sel_d = om2.MSelectionList()
            sel_d.add(d_shps[0])
            fn_d = om2.MFnMesh(sel_d.getDagPath(0))
            inv_3x3 = np.array([[wm_inv.getElement(r, c) for c in range(3)] for r in range(3)], dtype=np.float32)
            orig_np = np.array([[p.x, p.y, p.z] for p in orig_local], dtype=np.float32)
            new_np = orig_np + ((nrms_w * float(push_cm)) @ inv_3x3)
            new_pts = om2.MPointArray([om2.MPoint(p[0], p[1], p[2]) for p in new_np.tolist()])
            fn_d.setPoints(new_pts, om2.MSpace.kObject)

            if not existing_bs:
                tr_local = tr.split("|")[-1].split(":")[-1]
                bs_name = f"{prefix}_{tr_local}_OffsetBS"
                bs_node = _create_pre_skin_blendshape(dup, tr, bs_name)
                t_idx = 0
            else:
                bs_node = existing_bs[0]
                t_idx = len(cmds.blendShape(bs_node, q=True, weight=True) or [])
                cmds.blendShape(bs_node, edit=True, target=(tr, t_idx, dup, 1.0))

            if not cmds.attributeQuery(t_name, node=bs_node, exists=True):
                cmds.aliasAttr(t_name, f"{bs_node}.w[{t_idx}]")
            t_plug = f"{bs_node}.{t_name}"
            cmds.setAttr(t_plug, 0.0)
            cmds.connectAttr(_get_cat_plug(off_attr), t_plug, force=True)
            out["count"] = int(out["count"]) + 1
            out["meshes"].append(tr.split("|")[-1])
        finally:
            if cmds.objExists(dup):
                cmds.delete(dup)

    if out["count"]:
        print(f"[KK_Maya] ClothesOffset pre-skin BlendShape built on {out['count']} garment meshes.")
    return out


def wire_auto_fit_bust(
    geo_group: str,
    body_tr: str,
    body_dag: object,
    sc_fn: object,
    inf_shorts: List[str],
    prefix: str = "",
    **_kwargs: object,
) -> Dict[str, object]:
    """Backwards-compatible alias delegating to full-body `wire_auto_fit_body`."""
    return wire_auto_fit_body(geo_group, body_tr, body_dag, sc_fn, inf_shorts, prefix=prefix)


def cmds_exists(node: str) -> bool:
    try:
        import maya.cmds as cmds
        return bool(cmds.objExists(node))
    except Exception:
        return False


VALID_LEDGER_STAGES = ("exporter", "importer", "rig", "expression", "material")
VALID_LEDGER_SEVERITIES = ("info", "warn", "error")


def make_ledger_entry(
    stage: str,
    code: str,
    target: str,
    message: str,
    fallback_action: str,
    severity: str = "warn",
    recoverable: bool = True,
    detail: Optional[Dict[str, object]] = None,
) -> dict:
    """Build a v5.0.0-compliant 8-field fallback_ledger entry for any pipeline stage."""
    stg = stage if stage in VALID_LEDGER_STAGES else "importer"
    sev = severity if severity in VALID_LEDGER_SEVERITIES else "warn"
    return {
        "code": str(code),
        "severity": sev,
        "stage": stg,
        "target": str(target),
        "message": str(message),
        "fallbackAction": str(fallback_action),
        "recoverable": bool(recoverable),
        "detail": dict(detail or {}) if isinstance(detail, dict) else {},
    }


def make_imp_ledger_entry(
    code: str,
    target: str,
    message: str,
    fallback_action: str,
    severity: str = "warn",
    recoverable: bool = True,
    detail: Optional[Dict[str, object]] = None,
) -> dict:
    """Build a v5.0.0-compliant 8-field fallback_ledger entry for the `importer` stage."""
    return make_ledger_entry("importer", code, target, message, fallback_action, severity, recoverable, detail)


def make_rig_ledger_entry(
    code: str,
    target: str,
    message: str,
    fallback_action: str,
    severity: str = "warn",
    recoverable: bool = True,
    detail: Optional[Dict[str, object]] = None,
) -> dict:
    """Build a v5.0.0-compliant 8-field fallback_ledger entry for the `rig` stage."""
    return make_ledger_entry("rig", code, target, message, fallback_action, severity, recoverable, detail)


def normalize_ledger_entry(raw: dict, default_stage: str = "importer") -> dict:
    """Normalize any upstream/cross-window ledger dict to the exact 8-field v5.0.0 schema."""
    code = str(raw.get("code") or "IMP_UNKNOWN")
    stg = str(raw.get("stage") or "")
    if stg not in VALID_LEDGER_STAGES:
        if code.startswith("EXP_"):
            stg = "exporter"
        elif code.startswith("RIG_"):
            stg = "rig"
        elif code.startswith("EXPR_"):
            stg = "expression"
        elif code.startswith("MAT_"):
            stg = "material"
        elif code.startswith("IMP_"):
            stg = "importer"
        else:
            stg = default_stage if default_stage in VALID_LEDGER_STAGES else "importer"
    return make_ledger_entry(
        stage=stg,
        code=code,
        target=str(raw.get("target") or ""),
        message=str(raw.get("message") or ""),
        fallback_action=str(raw.get("fallbackAction") or raw.get("fallback_action") or ""),
        severity=str(raw.get("severity") or "warn"),
        recoverable=bool(raw.get("recoverable", True)),
        detail=raw.get("detail") if isinstance(raw.get("detail"), dict) else {},
    )


def sanitize_skeleton_and_skin_weights(
    root_group: str,
    skel_group: Optional[str] = None,
    geo_group: Optional[str] = None,
    max_influences: int = 4,
    out_ledger: Optional[List[dict]] = None,
    space_and_scale: Optional[dict] = None,
    part_records: Optional[List[Tuple[dict, str]]] = None,
    bone_id_to_node: Optional[Dict[int, str]] = None,
    bone_name_to_node: Optional[Dict[str, str]] = None,
) -> Dict[str, object]:
    """Pre-rig/post-import sanitization: detect duplicate/illegal joints, negative scale, and repair 0-weight & >N-influence verts."""
    import re
    import time as _time
    import maya.api.OpenMaya as om2
    import maya.api.OpenMayaAnim as oma2
    import maya.cmds as cmds

    _sk_timings: Dict[str, float] = {}

    ledger: List[dict] = []
    dup_joints: List[str] = []
    neg_scale_nodes: List[str] = []
    twisted_tpose_joints: List[str] = []
    repaired_meshes: List[str] = []
    zero_fixed_total = 0
    over_fixed_total = 0

    if not root_group or not cmds.objExists(root_group):
        ledger.append(make_rig_ledger_entry(
            "RIG_SAN_ROOT_MISSING", str(root_group),
            "缺少角色根节点，跳过导入前消毒", "skip_sanitize",
            severity="error", recoverable=True,
        ))
        if out_ledger is not None:
            out_ledger.extend(ledger)
        return {
            "ok": False,
            "repaired_meshes": [],
            "zero_weight_verts_fixed": 0,
            "over4_verts_fixed": 0,
            "negative_scale_nodes": [],
            "duplicate_joint_names": [],
            "fallback_ledger": ledger,
        }

    # 1. Duplicate/illegal joint names under skel_group (never rename core cf_j_*/cm_j_*/cf_s_*/cf_d_*)
    s_root = skel_group if (skel_group and cmds.objExists(skel_group)) else root_group
    joints = cmds.listRelatives(s_root, allDescendents=True, type="joint", fullPath=True) or []
    seen_sib: set = set()
    for j in joints:
        pars = cmds.listRelatives(j, parent=True, fullPath=True) or [""]
        short = j.split("|")[-1]
        local_short = short.split(":")[-1]
        key = (pars[0], local_short)
        if key in seen_sib or re.search(r"[^A-Za-z0-9_]", local_short):
            dup_joints.append(j)
            ledger.append(make_rig_ledger_entry(
                "RIG_SAN_DUP_JOINT", short,
                "检测到同父重名或含非法字符骨骼，保留原骨并记录", "keep_original_joint_flag_only",
                severity="warn", recoverable=True, detail={"fullPath": j},
            ))
        seen_sib.add(key)

    # 2. Negative scale detection & safe tagging (local scale < 0 or worldMatrix upper-3x3 det < 0)
    all_trs = [root_group] + (cmds.listRelatives(root_group, allDescendents=True, type="transform", fullPath=True) or [])
    for tr in all_trs:
        if not cmds.objExists(tr):
            continue
        try:
            sc = cmds.getAttr(f"{tr}.scale")[0]
            m = cmds.xform(tr, q=True, ws=True, matrix=True)
            det = (
                m[0] * (m[5] * m[10] - m[6] * m[9])
                - m[1] * (m[4] * m[10] - m[6] * m[8])
                + m[2] * (m[4] * m[9] - m[5] * m[8])
            )
            if any(float(v) < 0.0 for v in sc) or det < -1e-6:
                neg_scale_nodes.append(tr)
                if not cmds.attributeQuery("kkNegativeScale", node=tr, exists=True):
                    cmds.addAttr(tr, longName="kkNegativeScale", attributeType="bool", defaultValue=True, keyable=False)
                cmds.setAttr(f"{tr}.kkNegativeScale", True)
                if not cmds.attributeQuery("kkOrigScale", node=tr, exists=True):
                    cmds.addAttr(tr, longName="kkOrigScale", attributeType="double3", keyable=False)
                cmds.setAttr(f"{tr}.kkOrigScale", float(sc[0]), float(sc[1]), float(sc[2]), type="double3")
                ledger.append(make_rig_ledger_entry(
                    "RIG_SAN_NEG_SCALE", tr.split("|")[-1],
                    "检测到负缩放或负行列式镜像变换，已打标保留 BindPose", "tag_kkNegativeScale_preserve_bindpose",
                    severity="warn", recoverable=True,
                    detail={"scale": [float(v) for v in sc], "det": round(float(det), 6)},
                ))
        except Exception:
            pass

    # 2b. Manifest v5.0.1 spaceAndScale & part-level negativeScale / skinInfluenceBoneIds cross-consumption
    ss = space_and_scale if isinstance(space_and_scale, dict) else {}
    neg_part_ids = set(str(x) for x in (ss.get("negativeScalePartIds") or []))
    for bname in (ss.get("negativeScaleBoneNames") or []):
        bn_node = (bone_name_to_node or {}).get(str(bname))
        if not bn_node:
            hits = [j for j in joints if j.split("|")[-1] == str(bname)]
            bn_node = hits[0] if hits else None
        if bn_node and cmds.objExists(bn_node):
            if bn_node not in neg_scale_nodes:
                neg_scale_nodes.append(bn_node)
            try:
                if not cmds.attributeQuery("kkNegativeScale", node=bn_node, exists=True):
                    cmds.addAttr(bn_node, longName="kkNegativeScale", attributeType="bool", defaultValue=True, keyable=False)
                cmds.setAttr(f"{bn_node}.kkNegativeScale", True)
            except Exception:
                pass
            ledger.append(make_imp_ledger_entry(
                "IMP_SAN_MANIFEST_NEG_BONE", str(bname),
                "清单标记负缩放骨骼，已正交化为右手系并保留 BindPose",
                "orthogonalized_det_plus1_tagged",
                severity="info", recoverable=True,
            ))

    for p_meta, m_tr in (part_records or []):
        if not m_tr or not cmds.objExists(m_tr):
            continue
        pid = str(p_meta.get("id", p_meta.get("name", "")))
        ns_meta = p_meta.get("negativeScale") if isinstance(p_meta.get("negativeScale"), dict) else {}
        is_mirrored = bool(ns_meta.get("isMirrored", False)) or (float(ns_meta.get("worldDeterminant", 1.0)) < -1e-6) or (pid in neg_part_ids)
        if is_mirrored:
            if m_tr not in neg_scale_nodes:
                neg_scale_nodes.append(m_tr)
            try:
                if not cmds.attributeQuery("kkNegativeScale", node=m_tr, exists=True):
                    cmds.addAttr(m_tr, longName="kkNegativeScale", attributeType="bool", defaultValue=True, keyable=False)
                cmds.setAttr(f"{m_tr}.kkNegativeScale", True)
                if not cmds.attributeQuery("kkWindingFlipped", node=m_tr, exists=True):
                    cmds.addAttr(m_tr, longName="kkWindingFlipped", attributeType="bool", defaultValue=False, keyable=False)
                cmds.setAttr(f"{m_tr}.kkWindingFlipped", bool(ns_meta.get("windingFlipped", False)))
            except Exception:
                pass
            ledger.append(make_imp_ledger_entry(
                "IMP_SAN_MANIFEST_NEG_PART", pid or m_tr.split("|")[-1],
                "清单标记负缩放镜像部件（导出端已翻绕序），保持单位缩放防法线黑面",
                "keep_unit_scale_winding_preserved",
                severity="info", recoverable=True,
                detail={"windingFlipped": bool(ns_meta.get("windingFlipped", False))},
            ))
        if p_meta.get("isSkinned") and bone_id_to_node is not None:
            missing_bids = [
                int(bid) for bid in (p_meta.get("skinInfluenceBoneIds") or [])
                if int(bid) not in bone_id_to_node
            ]
            if missing_bids:
                ledger.append(make_imp_ledger_entry(
                    "IMP_SAN_MISSING_INFLUENCE_BONE", pid or m_tr.split("|")[-1],
                    f"蒙皮部件缺少 {len(missing_bids)} 根影响骨，已自动重映射并归一化",
                    "remapped_and_normalized",
                    severity="warn", recoverable=True,
                    detail={"missing_bone_ids": missing_bids[:10]},
                ))

    # 2c. Read-only T-Pose arm/hand axial twist sanity detector (catches Mod dirty bindpose exports)
    import math as _math

    def _find_j(*names: str) -> Optional[str]:
        bmap_s = bone_name_to_node or {}
        for nm in names:
            hit = bmap_s.get(nm)
            if hit and cmds.objExists(hit):
                return hit
        low_set = {nm.lower() for nm in names}
        for j in joints:
            if j.split("|")[-1].split(":")[-1].lower() in low_set:
                return j
        return None

    def _quat_world(node: str):
        m = om2.MMatrix(cmds.xform(node, q=True, ws=True, matrix=True))
        return om2.MTransformationMatrix(m).rotation(asQuaternion=True).normal()

    for _side in ("L", "R"):
        _j_arm = _find_j(f"cf_j_arm00_{_side}", f"cm_j_arm00_{_side}")
        if not _j_arm:
            continue
        try:
            _q_arm = _quat_world(_j_arm)
        except Exception:
            continue
        _ref_short = _j_arm.split("|")[-1].split(":")[-1]
        for _j_cand in (
            _find_j(f"cf_j_forearm01_{_side}", f"cm_j_forearm01_{_side}"),
            _find_j(f"cf_j_hand_{_side}", f"cm_j_hand_{_side}"),
        ):
            if not _j_cand:
                continue
            try:
                _q_c = _quat_world(_j_cand)
                _dot = min(1.0, abs(_q_arm.x * _q_c.x + _q_arm.y * _q_c.y + _q_arm.z * _q_c.z + _q_arm.w * _q_c.w))
                _ang_deg = _math.degrees(2.0 * _math.acos(_dot))
                if _ang_deg > 45.0:
                    _short_j = _j_cand.split("|")[-1].split(":")[-1]
                    twisted_tpose_joints.append(_short_j)
                    _msg = (
                        f"检测到 {_short_j} 相对大臂静息拧转 {_ang_deg:.1f}°（>45°），"
                        "疑似导出包 T-Pose 被 Mod 脏 bindpose 污染，请升级导出插件重导"
                    )
                    cmds.warning(f"[KK_Maya] {_msg}")
                    ledger.append(make_rig_ledger_entry(
                        "RIG_SAN_TWISTED_TPOSE_ARM",
                        _short_j,
                        _msg,
                        "warn_only_preserve_bindpose",
                        severity="warn",
                        recoverable=True,
                        detail={"side": _side, "angle_deg": round(_ang_deg, 2), "ref_joint": _ref_short},
                    ))
            except Exception:
                pass

    # 3. Zero-weight, abnormal weight-sum & >max_influences repair on skinned meshes
    g_root = geo_group if (geo_group and cmds.objExists(geo_group)) else root_group
    meshes = cmds.listRelatives(g_root, allDescendents=True, type="transform", fullPath=True) or []
    max_inf = max(1, int(max_influences))
    for mtr in meshes:
        shps = [s for s in (cmds.listRelatives(mtr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
        if not shps:
            continue
        scs = [h for h in (cmds.listHistory(shps[0], pdo=True) or []) if cmds.nodeType(h) == "skinCluster"]
        if not scs:
            continue
        try:
            sel = om2.MSelectionList()
            sel.add(scs[0])
            sel.add(shps[0])
            sc_fn = oma2.MFnSkinCluster(sel.getDependNode(0))
            dag = sel.getDagPath(1)
            fn_m = om2.MFnMesh(dag)
            n_v = fn_m.numVertices
            if n_v == 0:
                continue
            infs = sc_fn.influenceObjects()
            n_inf = len(infs)
            if n_inf == 0:
                continue

            wf, _ = sc_fn.getWeights(dag, om2.MObject.kNullObj)
            w = np.asarray(wf, dtype=np.float64).reshape(n_v, n_inf).copy()

            row_sums = w.sum(axis=1)
            zero_mask = row_sums < 1e-5
            n_zero = int(np.sum(zero_mask))
            unnorm_mask = (~zero_mask) & (np.abs(row_sums - 1.0) > 1e-3)
            n_unnorm = int(np.sum(unnorm_mask))
            active_counts = np.sum(w > 1e-5, axis=1)
            over_mask = active_counts > max_inf
            n_over = int(np.sum(over_mask))

            if n_zero > 0 or n_over > 0 or n_unnorm > 0:
                if n_zero > 0:
                    pts = fn_m.getPoints(om2.MSpace.kWorld)
                    z_idxs = np.where(zero_mask)[0]
                    v_xyz = np.array([[pts[i].x, pts[i].y, pts[i].z] for i in z_idxs], dtype=np.float64)
                    j_xyz = np.array([cmds.xform(inf.fullPathName(), q=True, ws=True, t=True) for inf in infs], dtype=np.float64)
                    d2 = np.sum((v_xyz[:, None, :] - j_xyz[None, :, :]) ** 2, axis=2)
                    nearest = np.argmin(d2, axis=1)
                    w[z_idxs, :] = 0.0
                    w[z_idxs, nearest] = 1.0
                    zero_fixed_total += n_zero

                if n_over > 0:
                    o_idxs = np.where(over_mask)[0]
                    for vi in o_idxs:
                        row = w[vi]
                        top_k = np.argpartition(row, -max_inf)[-max_inf:]
                        kept = row[top_k].copy()
                        row[:] = 0.0
                        row[top_k] = kept
                    over_fixed_total += n_over

                rsums = w.sum(axis=1, keepdims=True)
                rsums[rsums < 1e-8] = 1.0
                w /= rsums

                comp_fn = om2.MFnSingleIndexedComponent()
                v_comp = comp_fn.create(om2.MFn.kMeshVertComponent)
                comp_fn.addElements(list(range(n_v)))
                sc_fn.setWeights(dag, v_comp, om2.MIntArray(list(range(n_inf))), om2.MDoubleArray(w.ravel().tolist()), True)
                for attr_n, val in (("maxInfluences", max_inf), ("maintainMaxInfluences", True)):
                    try:
                        if cmds.attributeQuery(attr_n, node=scs[0], exists=True) and not cmds.getAttr(f"{scs[0]}.{attr_n}", lock=True):
                            cmds.setAttr(f"{scs[0]}.{attr_n}", val)
                    except Exception:
                        pass
                repaired_meshes.append(mtr.split("|")[-1])
                ledger.append(make_rig_ledger_entry(
                    "RIG_SAN_SKIN_FIXED", mtr.split("|")[-1],
                    f"自动修复蒙皮权重（零权重 {n_zero} 点，异常和 {n_unnorm} 点，超 {max_inf} 影响骨 {n_over} 点）",
                    "nearest_bone_and_top4_renormalize",
                    severity="info", recoverable=True,
                    detail={"zero_weight_fixed": n_zero, "unnorm_fixed": n_unnorm, "over_max_inf_fixed": n_over, "max_influences": max_inf},
                ))
        except Exception as exc:
            ledger.append(make_rig_ledger_entry(
                "RIG_SAN_SKIN_ERR", mtr.split("|")[-1],
                f"网格蒙皮消毒异常：{exc}", "skip_mesh_sanitize",
                severity="error", recoverable=True,
            ))

    if out_ledger is not None:
        out_ledger.extend(ledger)

    return {
        "ok": True,
        "repaired_meshes": repaired_meshes,
        "zero_weight_verts_fixed": zero_fixed_total,
        "over4_verts_fixed": over_fixed_total,
        "negative_scale_nodes": neg_scale_nodes,
        "duplicate_joint_names": dup_joints,
        "twisted_tpose_joints": twisted_tpose_joints,
        "fallback_ledger": ledger,
    }
