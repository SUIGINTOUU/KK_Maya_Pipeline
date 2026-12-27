"""Cross-character Koikatsu Pose & Hand Gesture Library for Maya (v4.3.0).

Pure-Python quaternion/basis math + rig-aware Maya application & capture.
"""
from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, List, Optional, Tuple

try:
    import maya.api.OpenMaya as om2
    import maya.cmds as cmds
except ImportError:  # Allow pure-Python unit testing outside Maya
    om2 = None
    cmds = None


DEFAULT_USER_POSE_LIB = r"F:\KK\KKGAME\Export_Maya\_PoseLibrary"
OPTION_VAR_POSE_LIB = "KK_Maya_PoseLibDir"

_UPPER_SUFFIXES = (
    "spine01", "spine02", "spine03", "neck", "head",
    "shoulder_L", "arm00_L", "forearm01_L", "hand_L",
    "shoulder_R", "arm00_R", "forearm01_R", "hand_R",
)
_LOWER_SUFFIXES = ("hips", "waist01", "waist02", "thigh00_L", "leg01_L", "leg03_L", "foot_L", "toes_L", "thigh00_R", "leg01_R", "leg03_R", "foot_R", "toes_R")
_FINGERS = ("thumb", "index", "middle", "ring", "little")
_FINGER_L_SUFFIXES = tuple(f"{f}0{s}_L" for f in _FINGERS for s in (1, 2, 3, 4))
_FINGER_R_SUFFIXES = tuple(f"{f}0{s}_R" for f in _FINGERS for s in (1, 2, 3, 4))
_APPLY_ORDER = (
    "hips", "waist01", "waist02", "spine01", "spine02", "spine03", "neck", "head",
    "shoulder_L", "arm00_L", "forearm01_L", "hand_L",
    "shoulder_R", "arm00_R", "forearm01_R", "hand_R",
    "thigh00_L", "leg01_L", "leg03_L", "foot_L", "toes_L",
    "thigh00_R", "leg01_R", "leg03_R", "foot_R", "toes_R",
) + _FINGER_L_SUFFIXES + _FINGER_R_SUFFIXES

_CTRL_MAP_ADV_STYLE: Dict[str, str] = {
    "hips": "RootX_M", "waist02": "HipSwinger_M",
    "spine01": "FKSpine1_M", "spine02": "FKSpine2_M", "spine03": "FKChest_M",
    "neck": "FKNeck_M", "head": "FKHead_M",
    "shoulder_L": "FKScapula_L", "arm00_L": "FKShoulder_L", "forearm01_L": "FKElbow_L", "hand_L": "FKWrist_L",
    "shoulder_R": "FKScapula_R", "arm00_R": "FKShoulder_R", "forearm01_R": "FKElbow_R", "hand_R": "FKWrist_R",
    "thigh00_L": "FKHip_L", "leg01_L": "FKKnee_L", "leg03_L": "FKAnkle_L", "toes_L": "FKToes_L",
    "thigh00_R": "FKHip_R", "leg01_R": "FKKnee_R", "leg03_R": "FKAnkle_R", "toes_R": "FKToes_R",
}
for _fn, _kk in (("Thumb", "thumb"), ("Index", "index"), ("Middle", "middle"), ("Ring", "ring"), ("Pinky", "little")):
    for _seg in (1, 2, 3):
        for _sd in ("L", "R"):
            _CTRL_MAP_ADV_STYLE[f"{_kk}0{_seg}_{_sd}"] = f"FK{_fn}{_seg}_{_sd}"

_CTRL_MAP_OFFICIAL_ADV: Dict[str, str] = dict(_CTRL_MAP_ADV_STYLE)
_CTRL_MAP_OFFICIAL_ADV.pop("spine02", None)
_CTRL_MAP_OFFICIAL_ADV["hips"] = "RootX_M"
_CTRL_MAP_OFFICIAL_ADV["spine03"] = "FKChest_M"
for _fn, _kk in (("Thumb", "thumb"), ("Index", "index"), ("Middle", "middle"), ("Ring", "ring"), ("Pinky", "little")):
    for _seg in (1, 2, 3):
        for _sd in ("L", "R"):
            _CTRL_MAP_OFFICIAL_ADV[f"{_kk}0{_seg}_{_sd}"] = f"FK{_fn}Finger{_seg}_{_sd}"

HAND_PRESET_CN_MAP: Dict[str, str] = {
    "Hand_1": "自然放松", "Hand_2": "轻握微曲", "Hand_3": "握拳", "Hand_4": "张开五指",
    "Hand_5": "食指指向", "Hand_6": "剪刀手 (V字)", "Hand_7": "OK 手势", "Hand_8": "点赞 (大拇指)",
    "Hand_9": "兰花指", "Hand_10": "轻托/托举", "Hand_11": "招手", "Hand_12": "手刀/平掌",
    "Hand_13": "抓取/捏持", "Hand_14": "半握", "Hand_15": "手枪手势", "Hand_16": "猫爪",
    "Hand_17": "轻抚", "Hand_18": "遮挡/摆手", "Hand_19": "指尖轻触", "Hand_20": "双指并拢",
    "Hand_21": "摇滚/狐狸手势",
}

POSE_PRESET_CN_MAP: Dict[str, str] = {
    "[Fist] Kick High": "高踢腿",
    "[Fist] Kick Knee": "膝击",
    "[Fist] Kick Mid": "中段踢",
    "[Fist] Punch Over": "重拳下劈",
    "[Fist] Punch Under": "上勾拳",
    "[Fist] Stance Basic": "基础格斗架势",
    "[Fist] Stance Mystic": "神秘起手式",
    "[Fist] Stance Side": "侧身格斗架势",
    "FRL - Confidence": "自信叉腰站姿",
    "FRL - FullFrontal1": "正面展示站姿",
    "FRL - Madamme": "优雅名媛站姿 1",
    "FRL - Madamme2-1": "优雅名媛站姿 2-1",
    "FRL - Madamme2-2": "优雅名媛站姿 2-2",
    "FRL - Madamme2-3": "优雅名媛站姿 2-3",
    "FRL - Madamme3": "优雅名媛站姿 3",
    "FRL - Madamme4": "优雅名媛站姿 4",
    "FRL - Madamme5": "优雅名媛站姿 5",
    "FRL - PinupSalute": "俏皮敬礼站姿",
    "FRL - RearView": "回眸背影站姿",
    "FRL - Shady": "酷飒斜倚站姿",
    "FRL - StockingsUP": "提袜站姿",
    "FRL - Stride": "大步跨步站姿 1",
    "FRL - Stride2": "大步跨步站姿 2",
    "BrolliDB's Pose": "社区精选 · BrolliDB",
    "Delgado's Pose": "社区精选 · Delgado 1",
    "Delgado's Pose2": "社区精选 · Delgado 2",
    "Eden's Pose": "社区精选 · Eden 1",
    "Eden's Pose2": "社区精选 · Eden 2",
    "Matrix's Pose": "社区精选 · 黑客帝国后仰 1",
    "Matrix's Pose2": "社区精选 · 黑客帝国后仰 2",
    "PictureT's Pose": "社区精选 · PictureT",
}


ANIM_GROUP_CN_MAP: Dict[str, str] = {
    "キャラ": "角色基础", "スタジオ": "工作室", "H愛撫": "亲密爱抚", "女H奉仕": "女方侍奉",
    "男H奉仕": "男方侍奉", "女H挿入": "女方体位", "男H挿入": "男方体位", "H特殊": "特殊互动",
    "バトル": "战斗动作", "レズ": "双女互动", "アウトドア": "户外", "サマー": "夏日",
    "H女複数": "多人互动", "アフタースクール": "放学后", "EC": "情绪特写", "Hダークネス": "暗黑互动",
}

ANIM_TERM_CN_RULES: List[Tuple[str, str]] = [
    ("初期ポーズ", "初始姿势"), ("立ち", "站姿"), ("座り", "坐姿"), ("しゃがみ", "蹲姿"),
    ("歩き", "行走"), ("走り", "奔跑"), ("寝転び", "躺姿"), ("仰向け", "仰卧"),
    ("うつ伏せ", "俯卧"), ("四つん這い", "跪爬"), ("正座", "正坐"), ("体育座り", "抱膝坐"),
    ("待機", "待机"), ("お辭儀", "鞠躬"), ("お辞儀", "鞠躬"), ("挨拶", "问候"),
    ("手を振る", "挥手"), ("ジャンプ", "跳跃"), ("キック", "踢击"), ("パンチ", "出拳"),
    ("攻撃", "攻击"), ("構え", "架势"), ("ダンス", "舞蹈"), ("泳ぎ", "游泳"),
    ("抱きつき", "拥抱"), ("キス", "亲吻"), ("喜び", "开心"), ("怒り", "生气"),
    ("悲しみ", "悲伤"), ("驚き", "惊讶"), ("照れ", "害羞"), ("息切れ", "喘息"),
]


def translate_anim_text(raw: str) -> str:
    """Translate Japanese Studio animation group/clip names to Chinese (preserving raw IDs/numbers)."""
    txt = str(raw or "").strip()
    if not txt:
        return txt
    if txt in ANIM_GROUP_CN_MAP:
        return ANIM_GROUP_CN_MAP[txt]
    out = txt
    for jp, cn in ANIM_TERM_CN_RULES:
        if jp in out:
            out = out.replace(jp, cn)
    return out


def get_display_name(raw_name: str, kind: str = "pose") -> str:
    """Return bilingual Chinese display name while preserving underlying JSON IDs."""
    rn = str(raw_name or "")
    if kind == "hand" and rn in HAND_PRESET_CN_MAP:
        return f"{HAND_PRESET_CN_MAP[rn]} ({rn})"
    if kind == "anim":
        tr = translate_anim_text(rn)
        return f"{tr} ({rn})" if (tr and tr != rn) else rn
    if rn in POSE_PRESET_CN_MAP:
        return f"{POSE_PRESET_CN_MAP[rn]} ({rn})"
    return rn


# =============================================================================
# Pure-Python Quaternion & Basis-Agnostic Mirror Math
# =============================================================================

def quat_normalize(q: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    x, y, z, w = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    m = math.sqrt(x * x + y * y + z * z + w * w)
    if m < 1e-8:
        return (0.0, 0.0, 0.0, 1.0)
    inv = 1.0 / m
    return (x * inv, y * inv, z * inv, w * inv)


def quat_conj(q: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    return (-q[0], -q[1], -q[2], q[3])


def quat_mul(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def quat_slerp(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float], t: float) -> Tuple[float, float, float, float]:
    t = max(0.0, min(1.0, float(t)))
    ax, ay, az, aw = quat_normalize(a)
    bx, by, bz, bw = quat_normalize(b)
    dot = ax * bx + ay * by + az * bz + aw * bw
    if dot < 0.0:
        bx, by, bz, bw = -bx, -by, -bz, -bw
        dot = -dot
    if dot > 0.9995:
        return quat_normalize((ax + t * (bx - ax), ay + t * (by - ay), az + t * (bz - az), aw + t * (bw - aw)))
    theta0 = math.acos(max(-1.0, min(1.0, dot)))
    theta = theta0 * t
    sin_t0 = math.sin(theta0)
    s0 = math.cos(theta) - dot * math.sin(theta) / sin_t0
    s1 = math.sin(theta) / sin_t0
    return (s0 * ax + s1 * bx, s0 * ay + s1 * by, s0 * az + s1 * bz, s0 * aw + s1 * bw)


def quat_to_mat3(q: Tuple[float, float, float, float]) -> Tuple[Tuple[float, float, float], ...]:
    x, y, z, w = quat_normalize(q)
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return (
        (1.0 - 2.0 * (yy + zz), 2.0 * (xy - wz), 2.0 * (xz + wy)),
        (2.0 * (xy + wz), 1.0 - 2.0 * (xx + zz), 2.0 * (yz - wx)),
        (2.0 * (xz - wy), 2.0 * (yz + wx), 1.0 - 2.0 * (xx + yy)),
    )


def mat3_to_quat(m: Tuple[Tuple[float, float, float], ...]) -> Tuple[float, float, float, float]:
    tr = m[0][0] + m[1][1] + m[2][2]
    if tr > 0.0:
        s = math.sqrt(tr + 1.0) * 2.0
        return quat_normalize(((m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s, 0.25 * s))
    if m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2.0
        return quat_normalize((0.25 * s, (m[0][1] + m[1][0]) / s, (m[0][2] + m[2][0]) / s, (m[2][1] - m[1][2]) / s))
    if m[1][1] > m[2][2]:
        s = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2.0
        return quat_normalize(((m[0][1] + m[1][0]) / s, 0.25 * s, (m[1][2] + m[2][1]) / s, (m[0][2] - m[2][0]) / s))
    s = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2.0
    return quat_normalize(((m[0][2] + m[2][0]) / s, (m[1][2] + m[2][1]) / s, 0.25 * s, (m[1][0] - m[0][1]) / s))


def mat3_mul(a: Tuple[Tuple[float, float, float], ...], b: Tuple[Tuple[float, float, float], ...]) -> Tuple[Tuple[float, float, float], ...]:
    return tuple(
        tuple(a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j] for j in range(3))
        for i in range(3)
    )


def mat3_transpose(m: Tuple[Tuple[float, float, float], ...]) -> Tuple[Tuple[float, float, float], ...]:
    return tuple(tuple(m[j][i] for j in range(3)) for i in range(3))


def mat3_to_euler_xyz_deg(m: Tuple[Tuple[float, float, float], ...]) -> Tuple[float, float, float]:
    sy = max(-1.0, min(1.0, -m[2][0]))
    ry = math.asin(sy)
    if abs(abs(sy) - 1.0) > 1e-6:
        rx = math.atan2(m[2][1], m[2][2])
        rz = math.atan2(m[1][0], m[0][0])
    else:
        rx = math.atan2(-m[1][2], m[1][1])
        rz = 0.0
    return (math.degrees(rx), math.degrees(ry), math.degrees(rz))


def unity_delta_to_maya_quat(q: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    return quat_normalize((float(q[0]), -float(q[1]), -float(q[2]), float(q[3])))


def maya_quat_to_unity_delta(q: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    return quat_normalize((float(q[0]), -float(q[1]), -float(q[2]), float(q[3])))


def canonical_joint_key(name: str) -> str:
    short = str(name or "").split("|")[-1].split(":")[-1]
    for pref in ("cf_j_", "cm_j_"):
        if short.startswith(pref):
            return short[len(pref):]
    return short


def mirror_joint_name(key: str) -> str:
    if key.endswith("_L"):
        return key[:-2] + "_R"
    if key.endswith("_R"):
        return key[:-2] + "_L"
    return key


def mirror_delta_in_local_frames(
    q_delta_src_maya: Tuple[float, float, float, float],
    mat_src_rest_w: Tuple[Tuple[float, float, float], ...],
    mat_dst_rest_w: Tuple[Tuple[float, float, float], ...],
) -> Tuple[float, float, float, float]:
    """Mirror a Maya local delta rotation across YZ plane (X -> -X) using rest world bases."""
    r_delta = quat_to_mat3(q_delta_src_maya)
    r_w_src = mat3_mul(mat_src_rest_w, mat3_mul(r_delta, mat3_transpose(mat_src_rest_w)))
    sx = ((-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    r_w_mir = mat3_mul(sx, mat3_mul(r_w_src, sx))
    r_delta_dst = mat3_mul(mat3_transpose(mat_dst_rest_w), mat3_mul(r_w_mir, mat3_transpose(mat3_transpose(mat_dst_rest_w))))
    return mat3_to_quat(r_delta_dst)


# =============================================================================
# Library Discovery & Normalized Loading
# =============================================================================

def get_builtin_presets_dir() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "presets")


def get_user_library_dir() -> str:
    if cmds is not None:
        try:
            if cmds.optionVar(exists=OPTION_VAR_POSE_LIB):
                val = str(cmds.optionVar(q=OPTION_VAR_POSE_LIB) or "").strip()
                if val:
                    return val
        except Exception:
            pass
    return DEFAULT_USER_POSE_LIB


def set_user_library_dir(path: str) -> None:
    if cmds is not None and path:
        try:
            cmds.optionVar(sv=(OPTION_VAR_POSE_LIB, str(path)))
        except Exception:
            pass


def list_library_entries(
    kind: str = "all",
    source: str = "all",
    user_dir: Optional[str] = None,
    builtin_dir: Optional[str] = None,
) -> Tuple[List[dict], List[str]]:
    """Scan built-in & user pose/hand libraries. Returns (entries, warnings)."""
    entries: List[dict] = []
    warnings: List[str] = []
    roots: List[Tuple[str, str]] = []
    if source in ("all", "builtin"):
        roots.append(("builtin", builtin_dir or get_builtin_presets_dir()))
    if source in ("all", "user"):
        roots.append(("user", user_dir or get_user_library_dir()))

    for src_tag, root in roots:
        if not root or not os.path.isdir(root):
            continue
        if kind in ("all", "hand"):
            hdir = os.path.join(root, "hand_presets")
            if os.path.isdir(hdir):
                for fn in sorted(os.listdir(hdir)):
                    if not fn.lower().endswith(".json"):
                        continue
                    fp = os.path.join(hdir, fn)
                    try:
                        with open(fp, "r", encoding="utf-8-sig") as f:
                            data = json.load(f)
                        if isinstance(data, dict) and isinstance(data.get("presets"), list):
                            sex = str(data.get("sex", "female"))
                            for idx, p in enumerate(data["presets"]):
                                if not isinstance(p, dict):
                                    continue
                                entries.append({
                                    "kind": "hand", "source": src_tag, "file": fp,
                                    "name": str(p.get("name", f"Hand_{idx}")),
                                    "category": f"手势 ({sex})", "preset_index": idx, "data": p,
                                })
                        elif isinstance(data, dict) and data.get("format") == "kk_maya_pose_v1":
                            entries.append({
                                "kind": "hand", "source": src_tag, "file": fp,
                                "name": str(data.get("name", os.path.splitext(fn)[0])),
                                "category": str(data.get("category", "手势")), "preset_index": None, "data": data,
                            })
                    except Exception as exc:
                        warnings.append(f"Skipped invalid hand JSON {fp}: {exc}")

        if kind in ("all", "pose"):
            pdir = os.path.join(root, "poses")
            if os.path.isdir(pdir):
                for dirpath, _, filenames in os.walk(pdir):
                    for fn in sorted(filenames):
                        if not fn.lower().endswith(".json"):
                            continue
                        fp = os.path.join(dirpath, fn)
                        try:
                            with open(fp, "r", encoding="utf-8-sig") as f:
                                data = json.load(f)
                            if not isinstance(data, dict) or "deltaRot" not in data:
                                continue
                            rel_cat = os.path.relpath(dirpath, pdir)
                            cat = str(data.get("category") or ("默认" if rel_cat == "." else rel_cat))
                            entries.append({
                                "kind": "pose", "source": src_tag, "file": fp,
                                "name": str(data.get("name", os.path.splitext(fn)[0])),
                                "category": cat, "preset_index": None, "data": data,
                            })
                        except Exception as exc:
                            warnings.append(f"Skipped invalid pose JSON {fp}: {exc}")

        if kind in ("all", "anim"):
            adir = os.path.join(root, "animations")
            if os.path.isdir(adir):
                for dirpath, _, filenames in os.walk(adir):
                    for fn in sorted(filenames):
                        if not fn.lower().endswith(".json"):
                            continue
                        fp = os.path.join(dirpath, fn)
                        try:
                            with open(fp, "r", encoding="utf-8-sig") as f:
                                data = json.load(f)
                            if not isinstance(data, dict) or data.get("format") != "kk_maya_anim_v1":
                                continue
                            entries.append({
                                "kind": "anim", "source": src_tag, "file": fp,
                                "name": str(data.get("name", os.path.splitext(fn)[0])),
                                "category": str(data.get("category", "动作片段")),
                                "preset_index": None, "data": data,
                            })
                        except Exception as exc:
                            warnings.append(f"Skipped invalid anim JSON {fp}: {exc}")
    return entries, warnings


def load_pose_entry(entry: dict) -> dict:
    data = entry.get("data")
    if data is None and entry.get("file"):
        with open(entry["file"], "r", encoding="utf-8-sig") as f:
            raw = json.load(f)
        idx = entry.get("preset_index")
        data = raw["presets"][idx] if (idx is not None and "presets" in raw) else raw
    data = data or {}
    if entry.get("kind") == "hand" and ("left" in data or "right" in data):
        left = {canonical_joint_key(k): unity_delta_to_maya_quat(v) for k, v in (data.get("left") or {}).items()}
        right = {canonical_joint_key(k): unity_delta_to_maya_quat(v) for k, v in (data.get("right") or {}).items()}
        merged = dict(left)
        merged.update(right)
        return {"kind": "hand", "name": entry.get("name", "Hand"), "delta_maya": merged, "left_maya": left, "right_maya": right, "hips_delta_norm": (0.0, 0.0, 0.0), "expression": {}}

    d_maya = {canonical_joint_key(k): unity_delta_to_maya_quat(v) for k, v in (data.get("deltaRot") or {}).items()}
    hd = data.get("hipsDeltaNorm") or [0.0, 0.0, 0.0]
    return {
        "kind": str(data.get("kind", entry.get("kind", "pose"))),
        "name": str(data.get("name", entry.get("name", "Pose"))),
        "delta_maya": d_maya,
        "left_maya": {k: v for k, v in d_maya.items() if k in _FINGER_L_SUFFIXES},
        "right_maya": {k: v for k, v in d_maya.items() if k in _FINGER_R_SUFFIXES},
        "hips_delta_norm": (-float(hd[0]), float(hd[1]), float(hd[2])) if len(hd) >= 3 else (0.0, 0.0, 0.0),
        "expression": data.get("expression") or {},
    }


# =============================================================================
# Maya Rig Detection, Application & Capture
# =============================================================================

def _mat16_to_orthonormal_mat3(m: List[float]) -> Tuple[Tuple[float, float, float], ...]:
    cols = []
    for base, fallback in ((0, (1.0, 0.0, 0.0)), (4, (0.0, 1.0, 0.0)), (8, (0.0, 0.0, 1.0))):
        vx, vy, vz = float(m[base]), float(m[base + 1]), float(m[base + 2])
        mag = math.sqrt(vx * vx + vy * vy + vz * vz)
        if mag > 1e-8:
            inv = 1.0 / mag
            cols.append((vx * inv, vy * inv, vz * inv))
        else:
            cols.append(fallback)
    return (
        (cols[0][0], cols[1][0], cols[2][0]),
        (cols[0][1], cols[1][1], cols[2][1]),
        (cols[0][2], cols[1][2], cols[2][2]),
    )


def _node_world_mat3(node: str) -> Tuple[Tuple[float, float, float], ...]:
    m = cmds.xform(node, q=True, ws=True, matrix=True)
    return _mat16_to_orthonormal_mat3(m)


def _bind_pose_world_mat16(prefix: str, node: str) -> Optional[List[float]]:
    if not cmds.objExists(node):
        return None
    conns = cmds.listConnections(f"{node}.message", s=False, d=True, plugs=True, type="dagPose") or []
    bp_pref = f"{prefix}_bindPose.members["
    ordered = [c for c in conns if c.startswith(bp_pref)] + [c for c in conns if not c.startswith(bp_pref)]
    for c in ordered:
        if ".members[" in c and c.endswith("]"):
            dp_node, rest = c.split(".members[", 1)
            idx = rest[:-1]
            try:
                m = cmds.getAttr(f"{dp_node}.worldMatrix[{idx}]")
                if m and len(m) >= 16:
                    return list(m)
            except Exception:
                continue
    return None


def _bind_pose_world_mat3(prefix: str, node: str) -> Tuple[Tuple[float, float, float], ...]:
    m = _bind_pose_world_mat16(prefix, node)
    if m is not None:
        return _mat16_to_orthonormal_mat3(m)
    return _node_world_mat3(node)


def _bind_pose_world_pos(prefix: str, node: str) -> Tuple[float, float, float]:
    m = _bind_pose_world_mat16(prefix, node)
    if m is not None:
        return (float(m[12]), float(m[13]), float(m[14]))
    p = cmds.xform(node, q=True, ws=True, translation=True)
    return (float(p[0]), float(p[1]), float(p[2]))


def _mat3_to_euler_for_node(m3: Tuple[Tuple[float, float, float], ...], node: Optional[str] = None) -> Tuple[float, float, float]:
    if om2 is not None and cmds is not None and node and cmds.objExists(node):
        try:
            mm = om2.MMatrix([
                m3[0][0], m3[1][0], m3[2][0], 0.0,
                m3[0][1], m3[1][1], m3[2][1], 0.0,
                m3[0][2], m3[1][2], m3[2][2], 0.0,
                0.0, 0.0, 0.0, 1.0,
            ])
            ro = int(cmds.getAttr(f"{node}.rotateOrder"))
            er = om2.MTransformationMatrix(mm).rotation(asQuaternion=False).reorder(ro)
            return (math.degrees(er.x), math.degrees(er.y), math.degrees(er.z))
        except Exception:
            pass
    return mat3_to_euler_xyz_deg(m3)


def _zero_finger_masters(prefix: str, eff_scope: str) -> None:
    sides = []
    if eff_scope in ("full", "upper", "hands", "hand_l"):
        sides.append("L")
    if eff_scope in ("full", "upper", "hands", "hand_r"):
        sides.append("R")
    attrs = ("Fist", "Spread", "CurlThumb", "CurlIndex", "CurlMiddle", "CurlRing", "CurlPinky")
    for sd in sides:
        for cand in (f"{prefix}_Fingers_{sd}", f"{prefix}_ADV:Fingers_{sd}"):
            if cmds.objExists(cand):
                for a in attrs:
                    if cmds.attributeQuery(a, node=cand, exists=True) and not cmds.getAttr(f"{cand}.{a}", lock=True):
                        try:
                            cmds.setAttr(f"{cand}.{a}", 0.0)
                        except Exception:
                            pass


def _find_skeleton_joints(prefix: str) -> Dict[str, str]:
    jmap: Dict[str, str] = {}
    skel_grp = f"{prefix}_Skeleton_GRP"
    roots = cmds.ls(skel_grp, type="transform", long=True) or []
    if not roots:
        return jmap
    for j in cmds.listRelatives(roots[0], allDescendents=True, type="joint", fullPath=True) or []:
        ck = canonical_joint_key(j)
        if ck not in jmap:
            jmap[ck] = j
    return jmap


def detect_character_rig(prefix: str) -> dict:
    joints = _find_skeleton_joints(prefix)
    adv_ns = f"{prefix}_ADV"
    if cmds.objExists(f"{adv_ns}:Main"):
        mode = "adv_official"
        ctrls = {}
        for k, v in _CTRL_MAP_OFFICIAL_ADV.items():
            if cmds.objExists(f"{adv_ns}:{v}"):
                ctrls[k] = f"{adv_ns}:{v}"
            elif v.startswith("FK") and "Finger" in v and cmds.objExists(f"{adv_ns}:{v[2:]}"):
                ctrls[k] = f"{adv_ns}:{v[2:]}"
        sw = {s: f"{adv_ns}:FKIK{s}" for s in ("Arm_L", "Arm_R", "Leg_L", "Leg_R") if cmds.objExists(f"{adv_ns}:FKIK{s}")}
    elif cmds.objExists(f"{prefix}_Main") or cmds.objExists(f"{prefix}_RootX_M"):
        mode = "adv_style"
        ctrls = {k: f"{prefix}_{v}" for k, v in _CTRL_MAP_ADV_STYLE.items() if cmds.objExists(f"{prefix}_{v}")}
        sw = {s: f"{prefix}_FKIK{s}" for s in ("Arm_L", "Arm_R", "Leg_L", "Leg_R") if cmds.objExists(f"{prefix}_FKIK{s}")}
    else:
        mode = "skeleton"
        ctrls = dict(joints)
        sw = {}
    return {"mode": mode, "joints": joints, "ctrls": ctrls, "switches": sw}


def _scope_allows(ck: str, scope: str) -> bool:
    if scope == "full":
        return True
    if scope == "upper":
        return ck in _UPPER_SUFFIXES or ck in _FINGER_L_SUFFIXES or ck in _FINGER_R_SUFFIXES
    if scope == "lower":
        return ck in _LOWER_SUFFIXES
    if scope == "hand_l":
        return ck in _FINGER_L_SUFFIXES
    if scope == "hand_r":
        return ck in _FINGER_R_SUFFIXES
    if scope == "hands":
        return ck in _FINGER_L_SUFFIXES or ck in _FINGER_R_SUFFIXES
    return True


def _key_unlocked_attrs(node: str, attrs: Tuple[str, ...]) -> int:
    if not node or not cmds.objExists(node):
        return 0
    valid = [a for a in attrs if cmds.attributeQuery(a, node=node, exists=True) and not cmds.getAttr(f"{node}.{a}", lock=True)]
    if not valid:
        return 0
    cmds.setKeyframe(node, attribute=valid)
    return len(valid)


def apply_pose_entry(
    prefix: str,
    entry: dict,
    scope: str = "auto",
    weight: float = 1.0,
    mirror: bool = False,
    apply_expression: bool = False,
    set_keyframe: bool = False,
    stats_out: Optional[dict] = None,
) -> int:
    """Apply a normalized pose or hand preset onto a Maya character rig."""
    if cmds is None:
        raise RuntimeError("Maya cmds is not available.")
    pose = load_pose_entry(entry)
    eff_scope = ("hands" if pose["kind"] == "hand" else "full") if scope == "auto" else scope
    rig = detect_character_rig(prefix)
    joints, ctrls, switches = rig["joints"], rig["ctrls"], rig["switches"]

    raw_deltas = dict(pose["delta_maya"])
    if mirror:
        mir_d: Dict[str, Tuple[float, float, float, float]] = {}
        for ck, qd in raw_deltas.items():
            dst_k = mirror_joint_name(ck)
            sj, dj = joints.get(ck), joints.get(dst_k)
            if sj and dj and cmds.objExists(sj) and cmds.objExists(dj):
                mir_d[dst_k] = mirror_delta_in_local_frames(qd, _bind_pose_world_mat3(prefix, sj), _bind_pose_world_mat3(prefix, dj))
            else:
                mir_d[dst_k] = (-qd[0], qd[1], qd[2], qd[3])
        raw_deltas = mir_d

    ident_q = (0.0, 0.0, 0.0, 1.0)
    eff_deltas = dict(raw_deltas)
    if "waist01" not in ctrls and "waist02" in ctrls and ("waist01" in eff_deltas or "waist02" in eff_deltas):
        eff_deltas["waist02"] = quat_mul(eff_deltas.get("waist01", ident_q), eff_deltas.get("waist02", ident_q))
    for sd in ("L", "R"):
        fk_k, ak_k = f"foot_{sd}", f"leg03_{sd}"
        if fk_k not in ctrls and ak_k in ctrls and (fk_k in eff_deltas or ak_k in eff_deltas):
            eff_deltas[ak_k] = quat_mul(eff_deltas.get(ak_k, ident_q), eff_deltas.get(fk_k, ident_q))
    if eff_scope in ("full", "lower"):
        try:
            from .heel_fix import read_root_heel_state
            hs = read_root_heel_state(prefix)
            if hs.get("enabled") and abs(hs.get("pitch_deg", 0.0)) > 1.0:
                rad_h = math.radians(hs["pitch_deg"]) * 0.5
                q_heel = (math.sin(rad_h), 0.0, 0.0, math.cos(rad_h))
                q_toe = (-math.sin(rad_h), 0.0, 0.0, math.cos(rad_h))
                for sd in ("L", "R"):
                    ak_k = f"foot_{sd}" if f"foot_{sd}" in ctrls else f"leg03_{sd}"
                    if ak_k in ctrls:
                        eff_deltas[ak_k] = quat_mul(eff_deltas.get(ak_k, ident_q), q_heel)
                    if f"toes_{sd}" in ctrls:
                        eff_deltas[f"toes_{sd}"] = quat_mul(eff_deltas.get(f"toes_{sd}", ident_q), q_toe)
        except Exception:
            pass
    if "spine02" not in ctrls and "spine02" in eff_deltas:
        q_half = quat_slerp(ident_q, eff_deltas["spine02"], 0.5)
        if "spine01" in ctrls:
            eff_deltas["spine01"] = quat_mul(eff_deltas.get("spine01", ident_q), q_half)
        if "spine03" in ctrls:
            eff_deltas["spine03"] = quat_mul(q_half, eff_deltas.get("spine03", ident_q))

    cmds.undoInfo(openChunk=True, chunkName="KK_ApplyPose")
    applied = 0
    keyed = 0
    warns: List[str] = []
    try:
        if rig["mode"] in ("adv_official", "adv_style"):
            for sw_k in (("Arm_L", "Arm_R") if eff_scope in ("full", "upper") else ()) + (("Leg_L", "Leg_R") if eff_scope in ("full", "lower") else ()):
                sw_node = switches.get(sw_k)
                if not sw_node or not cmds.objExists(sw_node):
                    continue
                for blend_attr in ("FKIKBlend", "IKFKBlend"):
                    if cmds.attributeQuery(blend_attr, node=sw_node, exists=True):
                        try:
                            if not cmds.getAttr(f"{sw_node}.{blend_attr}", lock=True):
                                cmds.setAttr(f"{sw_node}.{blend_attr}", 0.0)
                            if set_keyframe:
                                keyed += _key_unlocked_attrs(sw_node, (blend_attr,))
                        except Exception as exc:
                            warns.append(f"{sw_node}.{blend_attr}: {exc}")

        _zero_finger_masters(prefix, eff_scope)
        if set_keyframe:
            for sd in (("L",) if eff_scope in ("full", "upper", "hands", "hand_l") else ()) + (("R",) if eff_scope in ("full", "upper", "hands", "hand_r") else ()):
                for cand in (f"{prefix}_Fingers_{sd}", f"{prefix}_ADV:Fingers_{sd}"):
                    if cmds.objExists(cand):
                        keyed += _key_unlocked_attrs(cand, ("Fist", "Spread", "CurlThumb", "CurlIndex", "CurlMiddle", "CurlRing", "CurlPinky"))

        if rig["mode"] == "adv_style" and eff_scope in ("full", "upper") and ("shoulder_L" in eff_deltas or "shoulder_R" in eff_deltas):
            if cmds.objExists(f"{prefix}_Main") and cmds.attributeQuery("AutoClavicle", node=f"{prefix}_Main", exists=True):
                try:
                    cmds.setAttr(f"{prefix}_Main.AutoClavicle", 0.0)
                    if set_keyframe:
                        keyed += _key_unlocked_attrs(f"{prefix}_Main", ("AutoClavicle",))
                except Exception as exc:
                    warns.append(f"{prefix}_Main.AutoClavicle: {exc}")

        scoped_ctrls: List[str] = []
        for ck in _APPLY_ORDER:
            if not _scope_allows(ck, eff_scope):
                continue
            c = ctrls.get(ck)
            if not c or not cmds.objExists(c):
                continue
            if rig["mode"] == "skeleton":
                pars = cmds.listRelatives(c, parent=True, fullPath=True) or []
                m_p_b = _bind_pose_world_mat3(prefix, pars[0]) if (pars and cmds.nodeType(pars[0]) == "joint") else ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
                m_j_b = _bind_pose_world_mat3(prefix, c)
                r_rest_loc = mat3_mul(mat3_transpose(m_p_b), m_j_b)
                re = _mat3_to_euler_for_node(r_rest_loc, c)
                if not any(cmds.getAttr(f"{c}.{a}", lock=True) for a in ("rx", "ry", "rz")):
                    cmds.setAttr(f"{c}.rotate", re[0], re[1], re[2], type="double3")
                    scoped_ctrls.append(c)
            else:
                for a in ("rx", "ry", "rz"):
                    if not cmds.getAttr(f"{c}.{a}", lock=True):
                        cmds.setAttr(f"{c}.{a}", 0.0)
                scoped_ctrls.append(c)

        for ck in _APPLY_ORDER:
            if not _scope_allows(ck, eff_scope) or ck not in eff_deltas:
                continue
            c, j = ctrls.get(ck), joints.get(ck)
            if not c or not cmds.objExists(c):
                continue
            qd = quat_slerp(ident_q, eff_deltas[ck], weight)
            if not j or not cmds.objExists(j):
                euler = _mat3_to_euler_for_node(quat_to_mat3(qd), c)
            else:
                pars = cmds.listRelatives(c, parent=True, fullPath=True) or []
                m_p = _node_world_mat3(pars[0]) if pars else ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
                m_c0 = _node_world_mat3(c)
                m_j0 = _node_world_mat3(j)
                r_w = mat3_mul(m_j0, mat3_mul(quat_to_mat3(qd), mat3_transpose(m_j0)))
                r_c_w = mat3_mul(r_w, m_c0)
                r_c_loc = mat3_mul(mat3_transpose(m_p), r_c_w)
                euler = _mat3_to_euler_for_node(r_c_loc, c)
            try:
                cmds.setAttr(f"{c}.rotate", euler[0], euler[1], euler[2], type="double3")
                applied += 1
            except Exception as exc:
                warns.append(f"{c}.rotate: {exc}")

        if set_keyframe:
            for c in scoped_ctrls:
                try:
                    keyed += _key_unlocked_attrs(c, ("rx", "ry", "rz"))
                except Exception as exc:
                    warns.append(f"{c}.key: {exc}")

        if eff_scope in ("full", "lower") and "hips" in ctrls and "hips" in joints:
            hips_c, hips_j = ctrls["hips"], joints["hips"]
            hd = pose["hips_delta_norm"]
            hy = abs(_bind_pose_world_pos(prefix, hips_j)[1]) or 72.0
            dx = (-hd[0] if mirror else hd[0]) * hy * weight
            dy, dz = hd[1] * hy * weight, hd[2] * hy * weight
            try:
                if rig["mode"] == "skeleton":
                    rp = _bind_pose_world_pos(prefix, hips_j)
                    cmds.xform(hips_j, ws=True, translation=(rp[0] + dx, rp[1] + dy, rp[2] + dz))
                else:
                    pars = cmds.listRelatives(hips_c, parent=True, fullPath=True) or []
                    m_p = _node_world_mat3(pars[0]) if pars else ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
                    m_pt = mat3_transpose(m_p)
                    lx = m_pt[0][0] * dx + m_pt[0][1] * dy + m_pt[0][2] * dz
                    ly = m_pt[1][0] * dx + m_pt[1][1] * dy + m_pt[1][2] * dz
                    lz = m_pt[2][0] * dx + m_pt[2][1] * dy + m_pt[2][2] * dz
                    cmds.setAttr(f"{hips_c}.translate", lx, ly, lz, type="double3")
                if set_keyframe:
                    keyed += _key_unlocked_attrs(hips_c, ("tx", "ty", "tz"))
            except Exception as exc:
                warns.append(f"{hips_c}.translate: {exc}")

        if apply_expression and pose["expression"] and cmds.objExists(f"{prefix}_CTRL_Face"):
            fc = f"{prefix}_CTRL_Face"
            ex = pose["expression"]
            for src_k, dst_a in (("eyebrowPtn", "EyebrowPattern"), ("eyebrowOpenMax", "EyebrowOpen"), ("eyesPtn", "EyesPattern"), ("eyesOpenMax", "EyesOpen"), ("mouthPtn", "MouthPattern"), ("mouthOpenMax", "MouthOpen")):
                if src_k in ex and cmds.attributeQuery(dst_a, node=fc, exists=True):
                    try:
                        cmds.setAttr(f"{fc}.{dst_a}", ex[src_k])
                        if set_keyframe:
                            keyed += _key_unlocked_attrs(fc, (dst_a,))
                    except Exception as exc:
                        warns.append(f"{fc}.{dst_a}: {exc}")
    finally:
        cmds.undoInfo(closeChunk=True)
    if stats_out is not None:
        stats_out["applied"] = applied
        stats_out["keyed"] = keyed
        stats_out["warnings"] = warns
    return applied


def reset_character_to_tpose(prefix: str, scope: str = "full") -> int:
    if cmds is None:
        return 0
    rig = detect_character_rig(prefix)
    cmds.undoInfo(openChunk=True, chunkName="KK_ResetTPose")
    cnt = 0
    try:
        _zero_finger_masters(prefix, scope)
        for ck in _APPLY_ORDER:
            c = rig["ctrls"].get(ck)
            if not c or not _scope_allows(ck, scope) or not cmds.objExists(c):
                continue
            if rig["mode"] == "skeleton":
                pars = cmds.listRelatives(c, parent=True, fullPath=True) or []
                m_p_b = _bind_pose_world_mat3(prefix, pars[0]) if (pars and cmds.nodeType(pars[0]) == "joint") else ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
                m_j_b = _bind_pose_world_mat3(prefix, c)
                re = _mat3_to_euler_for_node(mat3_mul(mat3_transpose(m_p_b), m_j_b), c)
                if not any(cmds.getAttr(f"{c}.{a}", lock=True) for a in ("rx", "ry", "rz")):
                    cmds.setAttr(f"{c}.rotate", re[0], re[1], re[2], type="double3")
            else:
                for a in ("rx", "ry", "rz"):
                    if not cmds.getAttr(f"{c}.{a}", lock=True):
                        cmds.setAttr(f"{c}.{a}", 0.0)
                if ck == "hips":
                    for a in ("tx", "ty", "tz"):
                        if not cmds.getAttr(f"{c}.{a}", lock=True):
                            cmds.setAttr(f"{c}.{a}", 0.0)
            cnt += 1
        if rig["mode"] == "skeleton" and scope == "full":
            bp = f"{prefix}_bindPose" if cmds.objExists(f"{prefix}_bindPose") else None
            if not bp and rig["joints"].get("hips"):
                dps = cmds.listConnections(f"{rig['joints']['hips']}.message", s=False, d=True, type="dagPose") or []
                bp = dps[0] if dps else None
            if bp and cmds.objExists(bp):
                try:
                    cmds.dagPose(bp, restore=True)
                except Exception:
                    pass
    finally:
        cmds.undoInfo(closeChunk=True)
    if scope in ("full", "lower"):
        try:
            from .heel_fix import apply_high_heel_grounding, read_root_heel_state
            hs = read_root_heel_state(prefix)
            if hs.get("enabled") and hs.get("is_high_heel"):
                apply_high_heel_grounding(prefix, enable=True)
        except Exception:
            pass
    return cnt


def import_local_json_config(
    file_path: str,
    prefix: Optional[str] = None,
    scope: str = "auto",
    weight: float = 1.0,
    mirror: bool = False,
    apply_expression: bool = False,
    set_keyframe: bool = False,
) -> dict:
    """Auto-detect and apply a local KK JSON config (render_profile/camera/layout/anim/pose/hand)."""
    if not file_path or not os.path.isfile(file_path):
        return {"ok": False, "error": f"文件不存在: {file_path}"}
    try:
        with open(file_path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except Exception as exc:
        return {"ok": False, "error": f"JSON 解析失败: {exc}"}
    if not isinstance(data, dict):
        return {"ok": False, "error": "JSON 根节点必须是对象"}

    fmt = str(data.get("format", "")).lower()
    if fmt == "kk_render_profile" or ("toon" in data and "lights" in data):
        from .render_arnold import apply_render_style_preset
        res = apply_render_style_preset("kk_native", prefix=prefix, profile_path=file_path)
        return {"ok": True, "detectedType": "render_profile", "summary": f"已应用恋活渲染配置 ({file_path})", "detail": res}
    if "characters" in data and "camera" in data:
        res = apply_studio_layout(data, import_camera=True)
        return {"ok": True, "detectedType": "layout", "summary": f"已同步舞台布局 (匹配 {res.get('matched_characters', 0)} 个角色)", "detail": res}
    if ("camera" in data and isinstance(data["camera"], dict) and ("fieldOfView" in data["camera"] or "wpos" in data["camera"])) or ("fieldOfView" in data and "wpos" in data) or ("fov" in data and "position" in data):
        cam = import_studio_camera(data)
        return {"ok": True, "detectedType": "camera", "summary": f"已同步摄影机: {cam}", "detail": {"camera": cam}}
    if "frames" in data:
        if not prefix:
            return {"ok": False, "error": "套用动作片段需要先选择目标角色"}
        sc = "full" if scope == "auto" else scope
        st: dict = {}
        fc = apply_animation_clip(prefix, {"kind": "anim", "file": file_path, "name": data.get("name", os.path.basename(file_path))}, scope=sc, weight=weight, mirror=mirror, stats_out=st)
        return {"ok": True, "detectedType": "anim", "summary": f"已套用动作片段 ({fc} 帧，范围 {st.get('start_frame', 0):.0f}-{st.get('end_frame', 0):.0f})", "detail": st}
    if "presets" in data:
        return {"ok": True, "detectedType": "hand_presets_bundle", "summary": f"检测到手势合集 ({len(data.get('presets', []))} 个)，请放入 _PoseLibrary 目录后刷新列表使用", "detail": {}}
    if "deltaRot" in data:
        if not prefix:
            return {"ok": False, "error": "套用姿势/手势需要先选择目标角色"}
        knd = str(data.get("kind", "pose")).lower()
        cnt = apply_pose_entry(prefix, {"kind": knd, "file": file_path, "name": data.get("name", os.path.basename(file_path))}, scope=scope, weight=weight, mirror=mirror, apply_expression=apply_expression, set_keyframe=set_keyframe)
        return {"ok": True, "detectedType": knd, "summary": f"已套用本地 {knd}（驱动 {cnt} 个控制器）", "detail": {"count": cnt}}
    return {"ok": False, "error": "未能识别的 KK JSON 配置格式"}


def capture_pose_from_maya(
    prefix: str,
    name: str,
    category: str = "Custom",
    scope: str = "full",
    out_dir: Optional[str] = None,
    include_expression: bool = True,
) -> str:
    """Capture current Maya pose into a cross-character kk_maya_pose_v1 JSON file."""
    if cmds is None:
        raise RuntimeError("Maya cmds is not available.")
    joints = _find_skeleton_joints(prefix)
    ident = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))

    delta_rot: Dict[str, List[float]] = {}
    for ck in _APPLY_ORDER:
        if not _scope_allows(ck, scope) or ck not in joints:
            continue
        j = joints[ck]
        if not cmds.objExists(j):
            continue
        pars = cmds.listRelatives(j, parent=True, fullPath=True) or []
        pj = pars[0] if (pars and cmds.nodeType(pars[0]) == "joint") else None
        m_j_bind = _bind_pose_world_mat3(prefix, j)
        m_p_bind = _bind_pose_world_mat3(prefix, pj) if pj else ident
        r_rest_local = mat3_mul(mat3_transpose(m_p_bind), m_j_bind)

        m_j_cur = _node_world_mat3(j)
        m_p_cur = _node_world_mat3(pj) if pj else ident
        r_cur_local = mat3_mul(mat3_transpose(m_p_cur), m_j_cur)

        r_delta_maya = mat3_mul(mat3_transpose(r_rest_local), r_cur_local)
        q_u = maya_quat_to_unity_delta(mat3_to_quat(r_delta_maya))
        if q_u[3] < 0.0:
            q_u = (-q_u[0], -q_u[1], -q_u[2], -q_u[3])
        if abs(q_u[3]) < 0.9999999:
            delta_rot[f"cf_j_{ck}"] = [round(v, 6) for v in q_u]

    rest_hips_y_cm = 72.0
    hips_delta_norm = [0.0, 0.0, 0.0]
    if _scope_allows("hips", scope) and "hips" in joints and cmds.objExists(joints["hips"]):
        hips_j = joints["hips"]
        rp = _bind_pose_world_pos(prefix, hips_j)
        cp = cmds.xform(hips_j, q=True, ws=True, translation=True)
        rest_hips_y_cm = max(10.0, abs(float(rp[1])))
        hd_m = ((float(cp[0]) - rp[0]) / rest_hips_y_cm, (float(cp[1]) - rp[1]) / rest_hips_y_cm, (float(cp[2]) - rp[2]) / rest_hips_y_cm)
        if max(abs(hd_m[0]), abs(hd_m[1]), abs(hd_m[2])) >= 1e-4:
            hips_delta_norm = [round(-hd_m[0], 6), round(hd_m[1], 6), round(hd_m[2], 6)]

    expr = {}
    if include_expression and cmds.objExists(f"{prefix}_CTRL_Face"):
        fc = f"{prefix}_CTRL_Face"
        for k, a in (("eyebrowPtn", "EyebrowPattern"), ("eyebrowOpenMax", "EyebrowOpen"), ("eyesPtn", "EyesPattern"), ("eyesOpenMax", "EyesOpen"), ("mouthPtn", "MouthPattern"), ("mouthOpenMax", "MouthOpen")):
            if cmds.attributeQuery(a, node=fc, exists=True):
                expr[k] = cmds.getAttr(f"{fc}.{a}")

    lib_root = out_dir or get_user_library_dir()
    sub = "hand_presets" if scope in ("hand_l", "hand_r", "hands") else os.path.join("poses", category or "Custom")
    target_dir = os.path.join(lib_root, sub)
    os.makedirs(target_dir, exist_ok=True)
    safe_n = "".join(c if (c.isalnum() or c in "_-") else "_" for c in name).strip("_") or "Pose"
    out_path = os.path.join(target_dir, f"{safe_n}.json")
    payload = {
        "format": "kk_maya_pose_v1",
        "kind": "hand" if scope in ("hand_l", "hand_r", "hands") else "pose",
        "name": name,
        "category": category or "Custom",
        "sex": "female",
        "coordinateSpace": "unity_left_handed_y_up_meters",
        "restHipsY": round(rest_hips_y_cm / 100.0, 6),
        "hipsDeltaNorm": hips_delta_norm,
        "expression": expr,
        "deltaRot": delta_rot,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return out_path



# =============================================================================
# Animation Clip, Studio Camera & Stage Layout (v4.5.0)
# =============================================================================

def _get_timeline_selection_start() -> Optional[float]:
    """Return start frame of Maya's highlighted timeline range if selected, else None."""
    if cmds is None:
        return None
    try:
        if cmds.about(batch=True):
            return None
        import maya.mel as mel
        slider = mel.eval("global string $gPlayBackSlider; string $_kk_s = $gPlayBackSlider; $_kk_s;")
        if slider and cmds.timeControl(slider, q=True, exists=True) and cmds.timeControl(slider, q=True, rangeVisible=True):
            rng = cmds.timeControl(slider, q=True, rangeArray=True)
            if rng and len(rng) >= 2 and float(rng[1]) > float(rng[0]):
                return float(rng[0])
    except Exception:
        pass
    return None


def apply_animation_clip(
    prefix: str,
    entry: dict,
    start_frame: Optional[float] = None,
    scope: str = "full",
    weight: float = 1.0,
    mirror: bool = False,
    loops: int = 1,
    speed: float = 1.0,
    post_infinity_loop: bool = False,
    stats_out: Optional[dict] = None,
) -> int:
    """Apply a kk_maya_anim_v1 clip onto a Maya character rig with keyframes across frames."""
    if cmds is None:
        raise RuntimeError("Maya cmds is not available.")
    data = entry.get("data")
    if data is None and entry.get("file"):
        with open(entry["file"], "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    frames = list((data or {}).get("frames") or [])
    if not frames:
        return 0

    orig_time = float(cmds.currentTime(q=True))
    tl_start = _get_timeline_selection_start() if start_frame is None else None
    t0 = float(start_frame) if start_frame is not None else (tl_start if tl_start is not None else orig_time)
    fps = float((data or {}).get("fps", 30.0)) or 30.0
    maya_fps = 30.0
    step_scale = (maya_fps / fps) / max(0.05, float(speed))
    total_keyed = 0
    applied_frames = 0
    end_frame = t0

    cmds.undoInfo(openChunk=True, chunkName="KK_ApplyAnimClip")
    try:
        frame_cursor = t0
        for _lp in range(max(1, int(loops))):
            for fi, fr in enumerate(frames):
                ft = frame_cursor + fi * step_scale
                cmds.currentTime(ft, edit=True)
                end_frame = ft
                st: dict = {}
                apply_pose_entry(
                    prefix,
                    {"kind": "pose", "data": {"name": (data or {}).get("name", "Anim"), "deltaRot": fr.get("deltaRot") or {}, "hipsDeltaNorm": fr.get("hipsDeltaNorm") or [0.0, 0.0, 0.0]}},
                    scope=scope,
                    weight=weight,
                    mirror=mirror,
                    apply_expression=False,
                    set_keyframe=True,
                    stats_out=st,
                )
                total_keyed += int(st.get("keyed", 0))
                applied_frames += 1
            frame_cursor += len(frames) * step_scale
        if post_infinity_loop:
            rig = detect_character_rig(prefix)
            for ck, ctrl in rig["ctrls"].items():
                if _scope_allows(ck, scope) and ctrl and cmds.objExists(ctrl):
                    try:
                        cmds.setInfinity(ctrl, poi="cycle", pri="constant")
                    except Exception:
                        pass
        cmds.currentTime(orig_time, edit=True)
    finally:
        cmds.undoInfo(closeChunk=True)

    if stats_out is not None:
        stats_out["frames"] = applied_frames
        stats_out["keyed"] = total_keyed
        stats_out["start_frame"] = round(t0, 2)
        stats_out["end_frame"] = round(end_frame, 2)
    return applied_frames


def import_studio_camera(cam_data: dict, name: str = "KK_StudioCamera") -> str:
    """Create or update a Maya camera matching Unity Studio Camera.main position, rotation, FOV, and DOF."""
    if cmds is None:
        raise RuntimeError("Maya cmds is not available.")
    cam_info = cam_data.get("camera") if "camera" in cam_data else cam_data
    cam_info = cam_info or {}

    if cmds.objExists(name) and cmds.nodeType(name) == "transform":
        cam_tr = cmds.ls(name, long=True)[0]
        shps = cmds.listRelatives(cam_tr, shapes=True, type="camera", fullPath=True) or []
        cam_shp = shps[0] if shps else cmds.createNode("camera", parent=cam_tr)
    else:
        cam_tr, cam_shp = cmds.camera()
        cam_tr = cmds.rename(cam_tr, name)
        cam_tr = cmds.ls(cam_tr, long=True)[0]
        shps = cmds.listRelatives(cam_tr, shapes=True, type="camera", fullPath=True) or []
        cam_shp = shps[0] if shps else cam_shp

    pos = cam_info.get("wpos") or [0.0, 1.4, 2.0]
    rot_q = cam_info.get("wrot") or [0.0, 1.0, 0.0, 0.0]
    cmds.setAttr(f"{cam_tr}.translate", -float(pos[0]) * 100.0, float(pos[1]) * 100.0, float(pos[2]) * 100.0, type="double3")

    # Unity camera looks along +Z; Maya camera looks along -Z -> multiply by Ry(180) = (0, 1, 0, 0)
    q_m = quat_mul(unity_delta_to_maya_quat(tuple(rot_q[:4])), (0.0, 1.0, 0.0, 0.0))
    euler = _mat3_to_euler_for_node(quat_to_mat3(q_m), cam_tr)
    cmds.setAttr(f"{cam_tr}.rotate", euler[0], euler[1], euler[2], type="double3")

    v_fov = max(5.0, min(160.0, float(cam_info.get("fieldOfView", 23.0))))
    aspect = max(0.2, min(4.0, float(cam_info.get("aspect", 16.0 / 9.0))))
    v_ap_in = 0.8
    h_ap_in = v_ap_in * aspect
    focal_mm = (v_ap_in * 25.4) / (2.0 * math.tan(math.radians(v_fov) * 0.5))
    cmds.setAttr(f"{cam_shp}.verticalFilmAperture", v_ap_in)
    cmds.setAttr(f"{cam_shp}.horizontalFilmAperture", h_ap_in)
    cmds.setAttr(f"{cam_shp}.focalLength", focal_mm)
    cmds.setAttr(f"{cam_shp}.nearClipPlane", max(1.0, float(cam_info.get("near", 0.05)) * 100.0))
    cmds.setAttr(f"{cam_shp}.farClipPlane", max(10000.0, float(cam_info.get("far", 1000.0)) * 100.0))

    if bool(cam_info.get("enableDepth", False)):
        cmds.setAttr(f"{cam_shp}.depthOfField", 1)
        cmds.setAttr(f"{cam_shp}.focusDistance", max(10.0, float(cam_info.get("depthFocalSize", 2.0)) * 100.0))
        cmds.setAttr(f"{cam_shp}.fStop", max(1.0, min(32.0, float(cam_info.get("depthAperture", 5.6)))))
    else:
        cmds.setAttr(f"{cam_shp}.depthOfField", 0)
    return cam_tr


def apply_studio_layout(layout_data: dict, import_camera: bool = True) -> dict:
    """Position Maya characters to match Studio world transforms and optionally sync Studio camera."""
    if cmds is None:
        raise RuntimeError("Maya cmds is not available.")
    from .materials import name_to_maya_prefix

    matched = 0
    cmds.undoInfo(openChunk=True, chunkName="KK_ApplyStudioLayout")
    try:
        for ch in layout_data.get("characters") or []:
            raw_n = str(ch.get("name", ""))
            cand_pref = name_to_maya_prefix(raw_n, "")
            target = None
            for p in (cand_pref, raw_n.strip().replace(" ", "_")):
                if not p:
                    continue
                for n in (f"{p}_Main", f"{p}_ADV:Main", f"{p}_ROOT"):
                    if cmds.objExists(n):
                        target = n
                        break
                if target:
                    break
            if not target:
                continue
            wp = ch.get("wpos") or [0.0, 0.0, 0.0]
            wr = ch.get("wrot") or [0.0, 0.0, 0.0, 1.0]
            cmds.setAttr(f"{target}.translate", -float(wp[0]) * 100.0, float(wp[1]) * 100.0, float(wp[2]) * 100.0, type="double3")
            q_m = unity_delta_to_maya_quat(tuple(wr[:4]))
            euler = _mat3_to_euler_for_node(quat_to_mat3(q_m), target)
            cmds.setAttr(f"{target}.rotate", euler[0], euler[1], euler[2], type="double3")
            matched += 1
    finally:
        cmds.undoInfo(closeChunk=True)

    cam_tr = ""
    if import_camera and layout_data.get("camera"):
        cam_tr = import_studio_camera(layout_data["camera"])
    return {"matched_characters": matched, "camera": cam_tr}
