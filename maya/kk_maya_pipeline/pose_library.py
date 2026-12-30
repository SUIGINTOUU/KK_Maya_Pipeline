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


def _split_ns_prefix(prefix: str) -> Tuple[str, str]:
    p = str(prefix or "").strip()
    if ":" in p:
        ns, bare = p.rsplit(":", 1)
        return ns, bare
    return "", p


def _find_char_node(prefix: str, suffix: str) -> Optional[str]:
    ns, bare = _split_ns_prefix(prefix)
    base = f"{bare}_{suffix}" if bare else suffix
    cand = f"{ns}:{base}" if ns else base
    hits = cmds.ls(cand, type="transform", long=True) or []
    if hits:
        return hits[0]
    if not ns:
        hits = cmds.ls(f"*:{base}", type="transform", long=True) or []
        if hits:
            return hits[0]
    return cand if cmds.objExists(cand) else None


def _zero_finger_masters(prefix: str, eff_scope: str) -> None:
    sides = []
    if eff_scope in ("full", "upper", "hands", "hand_l"):
        sides.append("L")
    if eff_scope in ("full", "upper", "hands", "hand_r"):
        sides.append("R")
    attrs = ("Fist", "Spread", "CurlThumb", "CurlIndex", "CurlMiddle", "CurlRing", "CurlPinky")
    for sd in sides:
        cand = _find_char_node(prefix, f"Fingers_{sd}")
        if cand and cmds.objExists(cand):
            for a in attrs:
                if cmds.attributeQuery(a, node=cand, exists=True) and not cmds.getAttr(f"{cand}.{a}", lock=True):
                    try:
                        cmds.setAttr(f"{cand}.{a}", 0.0)
                    except Exception:
                        pass


def _find_skeleton_joints(prefix: str) -> Dict[str, str]:
    jmap: Dict[str, str] = {}
    root = _find_char_node(prefix, "Skeleton_GRP")
    if not root:
        return jmap
    for j in cmds.listRelatives(root, allDescendents=True, type="joint", fullPath=True) or []:
        ck = canonical_joint_key(j)
        if ck not in jmap:
            jmap[ck] = j
    return jmap


def detect_character_rig(prefix: str) -> dict:
    """Detect built-in ADV-Style rig (or skeleton fallback) with full Reference namespace support."""
    joints = _find_skeleton_joints(prefix)
    main_c = _find_char_node(prefix, "Main")
    rootx_c = _find_char_node(prefix, "RootX_M")
    if main_c or rootx_c:
        mode = "adv_style"
        ctrls: Dict[str, str] = {}
        for k, v in _CTRL_MAP_ADV_STYLE.items():
            node = _find_char_node(prefix, v)
            if node:
                ctrls[k] = node
        sw = {}
        for s in ("Arm_L", "Arm_R", "Leg_L", "Leg_R"):
            snode = _find_char_node(prefix, f"FKIK{s}")
            if snode:
                sw[s] = snode
        ik_ctrls = {}
        pole_ctrls = {}
        for s in ("Arm_L", "Arm_R", "Leg_L", "Leg_R"):
            kind, sd = s.split("_", 1)
            ik_n = _find_char_node(prefix, f"IK{kind}_{sd}")
            pl_n = _find_char_node(prefix, f"Pole{kind}_{sd}")
            if ik_n:
                ik_ctrls[s] = ik_n
            if pl_n:
                pole_ctrls[s] = pl_n
        global_ctrls = {}
        for gk in ("head", "arm00_L", "arm00_R"):
            gc = ctrls.get(gk)
            if gc and cmds.attributeQuery("Global", node=gc, exists=True):
                global_ctrls[gk] = gc
    else:
        mode = "skeleton"
        ctrls = dict(joints)
        sw = {}
        ik_ctrls = {}
        pole_ctrls = {}
        global_ctrls = {}
    return {
        "mode": mode,
        "prefix": prefix,
        "main_ctrl": main_c or "",
        "joints": joints,
        "ctrls": ctrls,
        "switches": sw,
        "ik_ctrls": ik_ctrls,
        "pole_ctrls": pole_ctrls,
        "global_ctrls": global_ctrls,
    }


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


def _key_unlocked_attrs(node: str, attrs: Tuple[str, ...], anim_layer: Optional[str] = None) -> int:
    if not node or not cmds.objExists(node):
        return 0
    valid = [a for a in attrs if cmds.attributeQuery(a, node=node, exists=True) and not cmds.getAttr(f"{node}.{a}", lock=True)]
    if not valid:
        return 0
    if anim_layer and cmds.objExists(anim_layer):
        cmds.setKeyframe(node, attribute=valid, animLayer=anim_layer)
    else:
        cmds.setKeyframe(node, attribute=valid)
    return len(valid)


_LIMB_KEY_MAP: Dict[str, Tuple[str, ...]] = {
    "Arm_L": ("arm00_L", "forearm01_L", "hand_L"),
    "Arm_R": ("arm00_R", "forearm01_R", "hand_R"),
    "Leg_L": ("thigh00_L", "leg01_L", "leg03_L", "toes_L"),
    "Leg_R": ("thigh00_R", "leg01_R", "leg03_R", "toes_R"),
}


def _read_live_rig_states(rig: dict) -> Tuple[Dict[str, str], Dict[str, float]]:
    """Read active IK/FK blend mode per limb and Global space values without mutating them."""
    limb_modes: Dict[str, str] = {}
    for limb, sw_node in (rig.get("switches") or {}).items():
        mode = "fk"
        if sw_node and cmds.objExists(sw_node):
            for attr in ("IKFKBlend", "FKIKBlend"):
                if cmds.attributeQuery(attr, node=sw_node, exists=True):
                    try:
                        if float(cmds.getAttr(f"{sw_node}.{attr}")) >= 0.5:
                            mode = "ik"
                    except Exception:
                        pass
                    break
        limb_modes[limb] = mode
    global_spaces: Dict[str, float] = {}
    for gk, gc in (rig.get("global_ctrls") or {}).items():
        if gc and cmds.objExists(gc) and cmds.attributeQuery("Global", node=gc, exists=True):
            try:
                global_spaces[gk] = round(float(cmds.getAttr(f"{gc}.Global")), 3)
            except Exception:
                pass
    return limb_modes, global_spaces


def _mat16_mul(a: List[float], b: List[float]) -> List[float]:
    out = [0.0] * 16
    for r in range(4):
        for c in range(4):
            out[r * 4 + c] = (
                a[r * 4 + 0] * b[0 * 4 + c]
                + a[r * 4 + 1] * b[1 * 4 + c]
                + a[r * 4 + 2] * b[2 * 4 + c]
                + a[r * 4 + 3] * b[3 * 4 + c]
            )
    return out


def _mat16_inv_rigid(m: List[float]) -> List[float]:
    """Invert a rigid/uniform-scale 4x4 row-vector Maya matrix."""
    if om2 is not None:
        return list(om2.MMatrix(m).inverse())
    r = ((m[0], m[1], m[2]), (m[4], m[5], m[6]), (m[8], m[9], m[10]))
    rt = mat3_transpose(r)
    tx, ty, tz = m[12], m[13], m[14]
    itx = -(rt[0][0] * tx + rt[1][0] * ty + rt[2][0] * tz)
    ity = -(rt[0][1] * tx + rt[1][1] * ty + rt[2][1] * tz)
    itz = -(rt[0][2] * tx + rt[1][2] * ty + rt[2][2] * tz)
    return [
        rt[0][0], rt[0][1], rt[0][2], 0.0,
        rt[1][0], rt[1][1], rt[1][2], 0.0,
        rt[2][0], rt[2][1], rt[2][2], 0.0,
        itx, ity, itz, 1.0,
    ]


def _mat3_to_mat16_row(m3: Tuple[Tuple[float, float, float], ...]) -> List[float]:
    return [
        m3[0][0], m3[1][0], m3[2][0], 0.0,
        m3[0][1], m3[1][1], m3[2][1], 0.0,
        m3[0][2], m3[1][2], m3[2][2], 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _orthonormal_rot_mat16(m: "om2.MMatrix") -> "om2.MMatrix":
    """Strip translation and scale from a 4x4 row-vector MMatrix, returning pure orthonormal rotation."""
    rows = []
    for r_idx, fb in ((0, (1.0, 0.0, 0.0)), (1, (0.0, 1.0, 0.0)), (2, (0.0, 0.0, 1.0))):
        vx, vy, vz = float(m[r_idx * 4 + 0]), float(m[r_idx * 4 + 1]), float(m[r_idx * 4 + 2])
        mag = math.sqrt(vx * vx + vy * vy + vz * vz)
        if mag > 1e-8:
            inv = 1.0 / mag
            rows.append((vx * inv, vy * inv, vz * inv))
        else:
            rows.append(fb)
    return om2.MMatrix([
        rows[0][0], rows[0][1], rows[0][2], 0.0,
        rows[1][0], rows[1][1], rows[1][2], 0.0,
        rows[2][0], rows[2][1], rows[2][2], 0.0,
        0.0, 0.0, 0.0, 1.0,
    ])


def _get_orient_constraint_offset_mat(jnt: str) -> "om2.MMatrix":
    """Read orientConstraint.offset on jnt.rotateX as a pure rotation MMatrix."""
    if not jnt or not cmds.objExists(jnt) or om2 is None:
        return om2.MMatrix()
    ocs = cmds.listConnections(f"{jnt}.rotateX", s=True, d=False, type="orientConstraint") or []
    if not ocs:
        return om2.MMatrix()
    oc = ocs[0]
    if not cmds.attributeQuery("offset", node=oc, exists=True):
        return om2.MMatrix()
    off = cmds.getAttr(f"{oc}.offset")[0]
    if abs(off[0]) < 1e-5 and abs(off[1]) < 1e-5 and abs(off[2]) < 1e-5:
        return om2.MMatrix()
    eu = om2.MEulerRotation(math.radians(off[0]), math.radians(off[1]), math.radians(off[2]), om2.MEulerRotation.kXYZ)
    return eu.asMatrix()


def _get_ctrl_to_joint_rot_offset(ctrl: str, jnt: Optional[str]) -> "om2.MMatrix":
    """Compute M_j_in_ctrl such that R_j_ws = M_j_in_ctrl * R_ctrl_ws (handles _Drv 180-flip + OC offset)."""
    if om2 is None:
        return None
    m_drv_in_ctrl = om2.MMatrix()
    if ctrl and cmds.objExists(ctrl):
        for ch in cmds.listRelatives(ctrl, children=True, type="transform", fullPath=True) or []:
            if ch.split("|")[-1].split(":")[-1].endswith("_Drv"):
                m_drv_in_ctrl = _orthonormal_rot_mat16(om2.MMatrix(cmds.getAttr(f"{ch}.matrix")))
                break
    m_oc_off = _get_orient_constraint_offset_mat(jnt) if jnt else om2.MMatrix()
    return m_oc_off * m_drv_in_ctrl


def _solve_local_euler_from_target_ws(
    ctrl: str,
    m_c_target_ws: "om2.MMatrix",
    prev_euler: Optional[Tuple[float, float, float]] = None,
) -> Tuple[float, float, float]:
    """Solve local (rx, ry, rz) for ctrl given target world rotation, respecting live parent & rotateOrder."""
    pars = cmds.listRelatives(ctrl, parent=True, fullPath=True) or []
    if pars:
        m_par_ws = _orthonormal_rot_mat16(om2.MMatrix(cmds.xform(pars[0], q=True, ws=True, matrix=True)))
        m_local = _orthonormal_rot_mat16(m_c_target_ws) * m_par_ws.inverse()
    else:
        m_local = _orthonormal_rot_mat16(m_c_target_ws)
    ro = int(cmds.getAttr(f"{ctrl}.rotateOrder"))
    eu_tgt = om2.MTransformationMatrix(m_local).rotation(asQuaternion=False).reorder(ro)
    if prev_euler is None:
        cur_r = cmds.getAttr(f"{ctrl}.rotate")[0]
        prev_euler = (float(cur_r[0]), float(cur_r[1]), float(cur_r[2]))
    eu_prev = om2.MEulerRotation(math.radians(prev_euler[0]), math.radians(prev_euler[1]), math.radians(prev_euler[2]), ro)
    eu_tgt.setToClosestSolution(eu_prev)
    return (math.degrees(eu_tgt.x), math.degrees(eu_tgt.y), math.degrees(eu_tgt.z))


def _compute_fk_target_rot_ws(
    prefix: str,
    jnt: str,
    qd: Tuple[float, float, float, float],
    bind_mat16_cache: Dict[str, List[float]],
) -> "om2.MMatrix":
    """Compute target world rotation R_j_target_ws = R_delta * R_rest_local * R_pj_live (Global-invariant)."""
    def _bp_rot(n: str) -> "om2.MMatrix":
        if n not in bind_mat16_cache:
            m = _bind_pose_world_mat16(prefix, n)
            bind_mat16_cache[n] = m if m is not None else list(cmds.xform(n, q=True, ws=True, matrix=True))
        return _orthonormal_rot_mat16(om2.MMatrix(bind_mat16_cache[n]))

    pars = cmds.listRelatives(jnt, parent=True, fullPath=True) or []
    pj = pars[0] if (pars and cmds.nodeType(pars[0]) == "joint") else None
    r_j_bp = _bp_rot(jnt)
    if pj:
        r_pj_bp = _bp_rot(pj)
        r_rest_local = r_j_bp * r_pj_bp.inverse()
        r_pj_live = _orthonormal_rot_mat16(om2.MMatrix(cmds.xform(pj, q=True, ws=True, matrix=True)))
    else:
        r_rest_local = r_j_bp
        r_pj_live = om2.MMatrix()
    r_delta = om2.MMatrix(_mat3_to_mat16_row(quat_to_mat3(qd)))
    return r_delta * r_rest_local * r_pj_live


def _compute_pole_pos_robust(
    p0: Tuple[float, float, float],
    p1: Tuple[float, float, float],
    p2: Tuple[float, float, float],
    m_j0_ws: List[float],
    m_j1_ws: List[float],
    is_arm: bool,
) -> Tuple[float, float, float]:
    """Compute anti-flip pole vector world position blending bend plane normal & local knee/elbow forward."""
    ax, ay, az = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
    alen = math.sqrt(ax * ax + ay * ay + az * az)
    # Local forward axis: +Z for legs, -Z for arms (row 2 of row-vector matrix)
    sgn = -1.0 if is_arm else 1.0
    fx = (m_j0_ws[8] + m_j1_ws[8]) * 0.5 * sgn
    fy = (m_j0_ws[9] + m_j1_ws[9]) * 0.5 * sgn
    fz = (m_j0_ws[10] + m_j1_ws[10]) * 0.5 * sgn
    flen = math.sqrt(fx * fx + fy * fy + fz * fz)
    f_dir = (fx / flen, fy / flen, fz / flen) if flen > 1e-6 else ((0.0, 0.0, -1.0) if is_arm else (0.0, 0.0, 1.0))

    if alen < 1e-5:
        dist = 20.0 if is_arm else 25.0
        return (p1[0] + f_dir[0] * dist, p1[1] + f_dir[1] * dist, p1[2] + f_dir[2] * dist)

    ux, uy, uz = ax / alen, ay / alen, az / alen
    f_dot_u = f_dir[0] * ux + f_dir[1] * uy + f_dir[2] * uz
    fpx, fpy, fpz = f_dir[0] - f_dot_u * ux, f_dir[1] - f_dot_u * uy, f_dir[2] - f_dot_u * uz
    fplen = math.sqrt(fpx * fpx + fpy * fpy + fpz * fpz)
    f_perp = (fpx / fplen, fpy / fplen, fpz / fplen) if fplen > 1e-6 else f_dir

    bx, by, bz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    proj = bx * ux + by * uy + bz * uz
    dx, dy, dz = bx - proj * ux, by - proj * uy, bz - proj * uz
    bend_dist = math.sqrt(dx * dx + dy * dy + dz * dz)

    if bend_dist > 1e-5:
        d_norm = (dx / bend_dist, dy / bend_dist, dz / bend_dist)
        if d_norm[0] * f_perp[0] + d_norm[1] * f_perp[1] + d_norm[2] * f_perp[2] < -0.5:
            d_norm = f_perp
    else:
        d_norm = f_perp

    if bend_dist >= 1.5:
        vx, vy, vz = d_norm
    elif bend_dist <= 0.3:
        vx, vy, vz = f_perp
    else:
        t = (bend_dist - 0.3) / 1.2
        vx = (1.0 - t) * f_perp[0] + t * d_norm[0]
        vy = (1.0 - t) * f_perp[1] + t * d_norm[1]
        vz = (1.0 - t) * f_perp[2] + t * d_norm[2]
        vlen = math.sqrt(vx * vx + vy * vy + vz * vz)
        if vlen > 1e-6:
            vx, vy, vz = vx / vlen, vy / vlen, vz / vlen
        else:
            vx, vy, vz = f_perp

    dist = max(20.0 if is_arm else 25.0, alen * 0.55)
    return (p1[0] + vx * dist, p1[1] + vy * dist, p1[2] + vz * dist)


def _solve_ik_limb_targets_ws(
    prefix: str,
    limb: str,
    eff_deltas: Dict[str, Tuple[float, float, float, float]],
    weight: float,
    joints: Dict[str, str],
    bind_mat16_cache: Dict[str, List[float]],
) -> Optional[Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float], List[float], List[float], List[float]]]:
    """Forward-kinematics solve of (p0, p1, p2, M_j0_ws, M_j1_ws, M_j2_ws) for an IK limb."""
    chain = _LIMB_KEY_MAP.get(limb)
    if not chain or len(chain) < 3:
        return None
    k0, k1, k2 = chain[0], chain[1], chain[2]
    j0, j1, j2 = joints.get(k0), joints.get(k1), joints.get(k2)
    if not (j0 and j1 and j2 and cmds.objExists(j0) and cmds.objExists(j1) and cmds.objExists(j2)):
        return None

    pars0 = cmds.listRelatives(j0, parent=True, fullPath=True) or []
    p_node = pars0[0] if pars0 else None
    m_p_cur = list(cmds.xform(p_node, q=True, ws=True, matrix=True)) if p_node else [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]

    def _bp16(n: str) -> List[float]:
        if n not in bind_mat16_cache:
            m = _bind_pose_world_mat16(prefix, n)
            bind_mat16_cache[n] = m if m is not None else list(cmds.xform(n, q=True, ws=True, matrix=True))
        return bind_mat16_cache[n]

    m_p_bp = _bp16(p_node) if p_node else [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]
    ident_q = (0.0, 0.0, 0.0, 1.0)
    prev_cur = m_p_cur
    prev_bp = m_p_bp
    world_mats: List[List[float]] = []

    for ck, jn in ((k0, j0), (k1, j1), (k2, j2)):
        m_j_bp = _bp16(jn)
        m_rest_loc = _mat16_mul(m_j_bp, _mat16_inv_rigid(prev_bp))
        qd = quat_slerp(ident_q, eff_deltas.get(ck, ident_q), weight)
        m_delta = _mat3_to_mat16_row(quat_to_mat3(qd))
        m_loc = _mat16_mul(m_delta, m_rest_loc)
        m_cur = _mat16_mul(m_loc, prev_cur)
        world_mats.append(m_cur)
        prev_cur = m_cur
        prev_bp = m_j_bp

    p0 = (world_mats[0][12], world_mats[0][13], world_mats[0][14])
    p1 = (world_mats[1][12], world_mats[1][13], world_mats[1][14])
    p2 = (world_mats[2][12], world_mats[2][13], world_mats[2][14])
    return p0, p1, p2, world_mats[0], world_mats[1], world_mats[2]


def _apply_ik_limb_pose(
    rig: dict,
    limb: str,
    eff_deltas: Dict[str, Tuple[float, float, float, float]],
    weight: float,
    bind_mat16_cache: Dict[str, List[float]],
    set_keyframe: bool,
    anim_layer: Optional[str],
    warns: List[str],
) -> Tuple[int, int]:
    """Drive IK controller (with Bind/OC/ikHandle offset compensation) & PoleVector in live parent space."""
    ik_c = (rig.get("ik_ctrls") or {}).get(limb)
    pole_c = (rig.get("pole_ctrls") or {}).get(limb)
    if not ik_c or not cmds.objExists(ik_c):
        return 0, 0
    solved = _solve_ik_limb_targets_ws(rig["prefix"], limb, eff_deltas, weight, rig["joints"], bind_mat16_cache)
    if not solved:
        return 0, 0
    p0, p1, p2, m_j0_ws, m_j1_ws, m_j2_ws = solved
    applied = 0
    keyed = 0
    side = limb.split("_")[-1]
    is_arm = limb.startswith("Arm_")
    j2_key = _LIMB_KEY_MAP[limb][2]
    j2 = rig["joints"].get(j2_key)

    try:
        m_oc_off = _get_orient_constraint_offset_mat(j2) if j2 else om2.MMatrix()
        m_drv_target = m_oc_off.inverse() * _orthonormal_rot_mat16(om2.MMatrix(m_j2_ws))
        m_drv_target[12], m_drv_target[13], m_drv_target[14] = p2[0], p2[1], p2[2]

        rot_drv = ik_c
        if not is_arm:
            ank_drvs = [
                ch for ch in (cmds.listRelatives(ik_c, allDescendents=True, type="transform", fullPath=True) or [])
                if ch.split("|")[-1].split(":")[-1].endswith(f"_ankleDrv_{side}")
            ]
            if ank_drvs:
                rot_drv = ank_drvs[0]

        ikhs = cmds.listRelatives(ik_c, allDescendents=True, type="ikHandle", fullPath=True) or []
        m_ref_cur = om2.MMatrix(cmds.xform(rot_drv, q=True, ws=True, matrix=True))
        if ikhs:
            ip = cmds.xform(ikhs[0], q=True, ws=True, translation=True)
            m_ref_cur[12], m_ref_cur[13], m_ref_cur[14] = float(ip[0]), float(ip[1]), float(ip[2])

        m_ik_cur = om2.MMatrix(cmds.xform(ik_c, q=True, ws=True, matrix=True))
        m_offset = m_ik_cur * m_ref_cur.inverse()
        m_ik_target_ws = m_offset * m_drv_target

        ik_pars = cmds.listRelatives(ik_c, parent=True, fullPath=True) or []
        if ik_pars:
            m_ik_par_ws = om2.MMatrix(cmds.xform(ik_pars[0], q=True, ws=True, matrix=True))
            m_ik_loc = m_ik_target_ws * m_ik_par_ws.inverse()
        else:
            m_ik_loc = m_ik_target_ws

        cmds.setAttr(f"{ik_c}.translate", float(m_ik_loc[12]), float(m_ik_loc[13]), float(m_ik_loc[14]), type="double3")
        ro = int(cmds.getAttr(f"{ik_c}.rotateOrder"))
        cur_r = cmds.getAttr(f"{ik_c}.rotate")[0]
        eu_cur = om2.MEulerRotation(math.radians(cur_r[0]), math.radians(cur_r[1]), math.radians(cur_r[2]), ro)
        eu_tgt = om2.MTransformationMatrix(_orthonormal_rot_mat16(m_ik_loc)).rotation(asQuaternion=False).reorder(ro)
        eu_tgt.setToClosestSolution(eu_cur)
        cmds.setAttr(f"{ik_c}.rotate", math.degrees(eu_tgt.x), math.degrees(eu_tgt.y), math.degrees(eu_tgt.z), type="double3")
        applied += 1
        if set_keyframe:
            keyed += _key_unlocked_attrs(ik_c, ("tx", "ty", "tz", "rx", "ry", "rz"), anim_layer=anim_layer)
    except Exception as exc:
        warns.append(f"{ik_c}: {exc}")

    if pole_c and cmds.objExists(pole_c):
        try:
            p_pole_ws = _compute_pole_pos_robust(p0, p1, p2, m_j0_ws, m_j1_ws, is_arm)
            pole_pars = cmds.listRelatives(pole_c, parent=True, fullPath=True) or []
            if pole_pars:
                # Re-evaluate live parent (includes PoleLeg_FollowSpace after IKLeg was updated!)
                m_pole_par_ws = om2.MMatrix(cmds.xform(pole_pars[0], q=True, ws=True, matrix=True))
                p_loc = om2.MPoint(p_pole_ws[0], p_pole_ws[1], p_pole_ws[2]) * m_pole_par_ws.inverse()
                cmds.setAttr(f"{pole_c}.translate", float(p_loc.x), float(p_loc.y), float(p_loc.z), type="double3")
            else:
                cmds.setAttr(f"{pole_c}.translate", p_pole_ws[0], p_pole_ws[1], p_pole_ws[2], type="double3")
            if set_keyframe:
                keyed += _key_unlocked_attrs(pole_c, ("tx", "ty", "tz"), anim_layer=anim_layer)
        except Exception as exc:
            warns.append(f"{pole_c}: {exc}")
    return applied, keyed


def _collect_layer_plugs(rig: dict, eff_scope: str, limb_modes: Dict[str, str], apply_expression: bool) -> List[str]:
    plugs: List[str] = []
    ctrls = rig["ctrls"]
    ik_ctrls = rig.get("ik_ctrls") or {}
    pole_ctrls = rig.get("pole_ctrls") or {}

    ik_fk_keys = set()
    for limb, mode in limb_modes.items():
        if mode == "ik":
            ik_fk_keys.update(_LIMB_KEY_MAP.get(limb, ()))
            if limb in ik_ctrls:
                for a in ("tx", "ty", "tz", "rx", "ry", "rz"):
                    plugs.append(f"{ik_ctrls[limb]}.{a}")
            if limb in pole_ctrls:
                for a in ("tx", "ty", "tz"):
                    plugs.append(f"{pole_ctrls[limb]}.{a}")

    for ck in _APPLY_ORDER:
        if not _scope_allows(ck, eff_scope) or ck in ik_fk_keys:
            continue
        c = ctrls.get(ck)
        if c and cmds.objExists(c):
            for a in ("rx", "ry", "rz"):
                if cmds.attributeQuery(a, node=c, exists=True) and not cmds.getAttr(f"{c}.{a}", lock=True):
                    plugs.append(f"{c}.{a}")

    if eff_scope in ("full", "lower") and "hips" in ctrls and cmds.objExists(ctrls["hips"]):
        hc = ctrls["hips"]
        for a in ("tx", "ty", "tz"):
            if cmds.attributeQuery(a, node=hc, exists=True) and not cmds.getAttr(f"{hc}.{a}", lock=True):
                plugs.append(f"{hc}.{a}")

    if apply_expression:
        fc = _find_char_node(rig["prefix"], "CTRL_Face")
        if fc:
            for a in ("EyebrowPattern", "EyebrowOpen", "EyesPattern", "EyesOpen", "MouthPattern", "MouthOpen"):
                if cmds.attributeQuery(a, node=fc, exists=True):
                    plugs.append(f"{fc}.{a}")
    return plugs


def _create_override_anim_layer(base_name: str, plugs: List[str]) -> Tuple[str, List[str]]:
    """Create an independent Override animLayer, add plugs, and select it."""
    prev_sel = cmds.ls(type="animLayer") or []
    prev_selected = [l for l in prev_sel if cmds.animLayer(l, q=True, selected=True)]
    clean = "".join(c if (c.isalnum() or c == "_") else "_" for c in base_name).strip("_") or "KK_PoseLayer"
    lyr = cmds.animLayer(clean, override=True, passthrough=False)
    for l in prev_sel:
        try:
            cmds.animLayer(l, edit=True, selected=False, preferred=False)
        except Exception:
            pass
    cmds.animLayer(lyr, edit=True, selected=True, preferred=True, mute=False, lock=False)
    try:
        cmds.setAttr(f"{lyr}.weight", 1.0)
    except Exception:
        pass
    if plugs:
        try:
            cmds.animLayer(lyr, edit=True, attribute=plugs)
        except Exception:
            for p in plugs:
                try:
                    cmds.animLayer(lyr, edit=True, attribute=p)
                except Exception:
                    pass
    return lyr, prev_selected


def _restore_anim_layer_selection(prev_selected: List[str], new_lyr: str) -> None:
    try:
        if new_lyr and cmds.objExists(new_lyr):
            cmds.animLayer(new_lyr, edit=True, selected=False, preferred=False)
        for l in prev_selected:
            if cmds.objExists(l):
                cmds.animLayer(l, edit=True, selected=True, preferred=True)
    except Exception:
        pass


def _apply_layer_fade_curve(lyr: str, t_start: float, t_end: float, fade_in: float, fade_out: float) -> None:
    if not lyr or not cmds.objExists(lyr):
        return
    fi = max(0.0, float(fade_in))
    fo = max(0.0, float(fade_out))
    if fi <= 0.0 and fo <= 0.0:
        return
    if fi > 0.0:
        cmds.setKeyframe(lyr, attribute="weight", time=t_start - fi, value=0.0)
        cmds.setKeyframe(lyr, attribute="weight", time=t_start, value=1.0)
    if fo > 0.0:
        cmds.setKeyframe(lyr, attribute="weight", time=t_end, value=1.0)
        cmds.setKeyframe(lyr, attribute="weight", time=t_end + fo, value=0.0)


def _euler_filter_anim_layer(lyr: str) -> int:
    if not lyr or not cmds.objExists(lyr):
        return 0
    curves = cmds.animLayer(lyr, q=True, animCurves=True) or []
    rot_groups: Dict[str, List[str]] = {}
    for crv in curves:
        plugs = cmds.listConnections(f"{crv}.output", s=False, d=True, plugs=True) or []
        for p in plugs:
            if p.endswith((".rotateX", ".rotateY", ".rotateZ")):
                node = p.rsplit(".", 1)[0]
                rot_groups.setdefault(node, []).append(crv)
    cnt = 0
    for grp_curves in rot_groups.values():
        if len(grp_curves) >= 2:
            try:
                cmds.filterCurve(*grp_curves)
                cnt += 1
            except Exception:
                pass
    return cnt


def _thin_anim_layer_keys(lyr: str, tolerance: float) -> int:
    if not lyr or not cmds.objExists(lyr) or tolerance <= 0.0:
        return 0
    curves = cmds.animLayer(lyr, q=True, animCurves=True) or []
    removed = 0
    for crv in curves:
        times = cmds.keyframe(crv, q=True, timeChange=True) or []
        vals = cmds.keyframe(crv, q=True, valueChange=True) or []
        if len(times) < 3 or len(times) != len(vals):
            continue
        to_cut: List[float] = []
        i = 0
        while i + 2 < len(times):
            t0, v0 = times[i], vals[i]
            j = i + 2
            while j < len(times):
                t2, v2 = times[j], vals[j]
                dt = max(1e-6, t2 - t0)
                max_err = 0.0
                for k in range(i + 1, j):
                    alpha = (times[k] - t0) / dt
                    interp = v0 + alpha * (v2 - v0)
                    max_err = max(max_err, abs(vals[k] - interp))
                if max_err <= tolerance:
                    to_cut.append(times[j - 1])
                    j += 1
                else:
                    break
            i = j - 1
        for t_c in to_cut:
            try:
                cmds.cutKey(crv, time=(t_c, t_c), clear=True)
                removed += 1
            except Exception:
                pass
    return removed


def _apply_fk_ctrl_from_target_ws(
    prefix: str,
    ck: str,
    c: str,
    j: Optional[str],
    qd: Tuple[float, float, float, float],
    rig_mode: str,
    bind_mat16_cache: Dict[str, List[float]],
    warns: List[str],
) -> int:
    """Solve and set local rotate for one FK controller from its target joint world rotation."""
    try:
        if j and cmds.objExists(j) and om2 is not None:
            r_j_tgt = _compute_fk_target_rot_ws(prefix, j, qd, bind_mat16_cache)
            if rig_mode == "skeleton":
                m_c_tgt = r_j_tgt
            else:
                m_j_in_c = _get_ctrl_to_joint_rot_offset(c, j)
                m_c_tgt = m_j_in_c.inverse() * r_j_tgt
            euler = _solve_local_euler_from_target_ws(c, m_c_tgt)
        else:
            euler = _mat3_to_euler_for_node(quat_to_mat3(qd), c)
        cmds.setAttr(f"{c}.rotate", euler[0], euler[1], euler[2], type="double3")
        return 1
    except Exception as exc:
        warns.append(f"{c}.rotate: {exc}")
        return 0


def _apply_pose_frame_state_aware(
    prefix: str,
    rig: dict,
    eff_deltas: Dict[str, Tuple[float, float, float, float]],
    hips_delta_norm: Tuple[float, float, float],
    eff_scope: str,
    weight: float,
    mirror: bool,
    ik_fk_keys: set,
    active_ik_limbs: List[str],
    bind_mat16_cache: Dict[str, List[float]],
    set_keyframe: bool,
    anim_layer: Optional[str],
    warns: List[str],
) -> Tuple[int, int]:
    """Apply one pose/anim frame in strict parent-to-child order with Global-invariant & IK-aware solving."""
    joints, ctrls, rig_mode = rig["joints"], rig["ctrls"], rig["mode"]
    ident_q = (0.0, 0.0, 0.0, 1.0)
    applied = 0
    keyed = 0
    keyed_ctrls: List[str] = []

    def _do_fk(ck: str) -> None:
        nonlocal applied
        if not _scope_allows(ck, eff_scope) or ck in ik_fk_keys:
            return
        c = ctrls.get(ck)
        if not c or not cmds.objExists(c):
            return
        if any(cmds.getAttr(f"{c}.{a}", lock=True) for a in ("rx", "ry", "rz")):
            return
        qd = quat_slerp(ident_q, eff_deltas.get(ck, ident_q), weight)
        applied += _apply_fk_ctrl_from_target_ws(prefix, ck, c, joints.get(ck), qd, rig_mode, bind_mat16_cache, warns)
        keyed_ctrls.append(c)

    # 1. Hips (rotation + translation) -> Spine -> Neck -> Head
    _do_fk("hips")
    if eff_scope in ("full", "lower") and "hips" in ctrls and "hips" in joints:
        hips_c, hips_j = ctrls["hips"], joints["hips"]
        hy = abs(_bind_pose_world_pos(prefix, hips_j)[1]) or 72.0
        dx = (-hips_delta_norm[0] if mirror else hips_delta_norm[0]) * hy * weight
        dy, dz = hips_delta_norm[1] * hy * weight, hips_delta_norm[2] * hy * weight
        try:
            if rig_mode == "skeleton":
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
                keyed += _key_unlocked_attrs(hips_c, ("tx", "ty", "tz"), anim_layer=anim_layer)
        except Exception as exc:
            warns.append(f"{hips_c}.translate: {exc}")

    for ck in ("waist01", "waist02", "spine01", "spine02", "spine03", "neck", "head"):
        _do_fk(ck)

    # 2. Arms: 2-pass Scapula + Shoulder convergence (cancels AutoClavicle + Global drift), then Elbow/Wrist
    for sd in ("L", "R"):
        shd_k, arm_k = f"shoulder_{sd}", f"arm00_{sd}"
        if arm_k not in ik_fk_keys and _scope_allows(arm_k, eff_scope):
            c_shd, j_shd = ctrls.get(shd_k), joints.get(shd_k)
            c_arm, j_arm = ctrls.get(arm_k), joints.get(arm_k)
            if om2 is not None and c_shd and j_shd and c_arm and j_arm and cmds.objExists(c_shd) and cmds.objExists(c_arm):
                qd_shd = quat_slerp(ident_q, eff_deltas.get(shd_k, ident_q), weight)
                qd_arm = quat_slerp(ident_q, eff_deltas.get(arm_k, ident_q), weight)
                r_clav_tgt = _compute_fk_target_rot_ws(prefix, j_shd, qd_shd, bind_mat16_cache)
                m_clav_off = _get_ctrl_to_joint_rot_offset(c_shd, j_shd)
                m_arm_off = _get_ctrl_to_joint_rot_offset(c_arm, j_arm)
                for _ in range(5):
                    if not any(cmds.getAttr(f"{c_shd}.{a}", lock=True) for a in ("rx", "ry", "rz")):
                        e_c = _solve_local_euler_from_target_ws(c_shd, m_clav_off.inverse() * r_clav_tgt)
                        cmds.setAttr(f"{c_shd}.rotate", e_c[0], e_c[1], e_c[2], type="double3")
                    r_arm_tgt = _compute_fk_target_rot_ws(prefix, j_arm, qd_arm, bind_mat16_cache)
                    if not any(cmds.getAttr(f"{c_arm}.{a}", lock=True) for a in ("rx", "ry", "rz")):
                        e_a = _solve_local_euler_from_target_ws(c_arm, m_arm_off.inverse() * r_arm_tgt)
                        cmds.setAttr(f"{c_arm}.rotate", e_a[0], e_a[1], e_a[2], type="double3")
                keyed_ctrls.extend([c_shd, c_arm])
                applied += 2
            else:
                _do_fk(shd_k)
                _do_fk(arm_k)
        else:
            _do_fk(shd_k)
        _do_fk(f"forearm01_{sd}")
        _do_fk(f"hand_{sd}")

    # 3. Legs FK & Fingers FK
    for ck in ("thigh00_L", "leg01_L", "leg03_L", "foot_L", "toes_L", "thigh00_R", "leg01_R", "leg03_R", "foot_R", "toes_R"):
        _do_fk(ck)
    for ck in _FINGER_L_SUFFIXES + _FINGER_R_SUFFIXES:
        _do_fk(ck)

    if set_keyframe:
        for c in keyed_ctrls:
            try:
                keyed += _key_unlocked_attrs(c, ("rx", "ry", "rz"), anim_layer=anim_layer)
            except Exception as exc:
                warns.append(f"{c}.key: {exc}")

    # 4. IK Limbs (after torso/clavicle evaluated; IKLeg before PoleLeg)
    for limb in active_ik_limbs:
        a_ik, k_ik = _apply_ik_limb_pose(rig, limb, eff_deltas, weight, bind_mat16_cache, set_keyframe, anim_layer, warns)
        applied += a_ik
        keyed += k_ik

    return applied, keyed


def apply_pose_entry(
    prefix: str,
    entry: dict,
    scope: str = "auto",
    weight: float = 1.0,
    mirror: bool = False,
    apply_expression: bool = False,
    set_keyframe: bool = False,
    stats_out: Optional[dict] = None,
    use_override_layer: bool = True,
    layer_name: Optional[str] = None,
    fade_in: float = 0.0,
    fade_out: float = 0.0,
    euler_filter: bool = True,
) -> int:
    """Apply a normalized pose or hand preset onto a Maya character rig (state-aware + optional Override layer)."""
    if cmds is None:
        raise RuntimeError("Maya cmds is not available.")
    pose = load_pose_entry(entry)
    eff_scope = ("hands" if pose["kind"] == "hand" else "full") if scope == "auto" else scope
    rig = detect_character_rig(prefix)
    joints, ctrls = rig["joints"], rig["ctrls"]
    limb_modes, global_spaces = _read_live_rig_states(rig)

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

    ik_fk_keys = set()
    active_ik_limbs: List[str] = []
    for limb, lmode in limb_modes.items():
        if lmode == "ik":
            if (limb.startswith("Arm_") and eff_scope in ("full", "upper")) or (limb.startswith("Leg_") and eff_scope in ("full", "lower")):
                ik_fk_keys.update(_LIMB_KEY_MAP.get(limb, ()))
                active_ik_limbs.append(limb)

    anim_layer: Optional[str] = None
    prev_layers: List[str] = []
    cur_t = float(cmds.currentTime(q=True))
    if set_keyframe and use_override_layer:
        plugs = _collect_layer_plugs(rig, eff_scope, limb_modes, apply_expression)
        if plugs:
            anim_layer, prev_layers = _create_override_anim_layer(
                layer_name or f"KK_Pose_{pose['name']}", plugs
            )

    cmds.undoInfo(openChunk=True, chunkName="KK_ApplyPose")
    applied = 0
    keyed = 0
    warns: List[str] = []
    bind_mat16_cache: Dict[str, List[float]] = {}
    try:
        _zero_finger_masters(prefix, eff_scope)
        if set_keyframe:
            for sd in (("L",) if eff_scope in ("full", "upper", "hands", "hand_l") else ()) + (("R",) if eff_scope in ("full", "upper", "hands", "hand_r") else ()):
                cand = _find_char_node(prefix, f"Fingers_{sd}")
                if cand and cmds.objExists(cand):
                    keyed += _key_unlocked_attrs(cand, ("Fist", "Spread", "CurlThumb", "CurlIndex", "CurlMiddle", "CurlRing", "CurlPinky"), anim_layer=anim_layer)

        a_fr, k_fr = _apply_pose_frame_state_aware(
            prefix, rig, eff_deltas, pose["hips_delta_norm"], eff_scope, weight, mirror,
            ik_fk_keys, active_ik_limbs, bind_mat16_cache, set_keyframe, anim_layer, warns,
        )
        applied += a_fr
        keyed += k_fr

        fc = _find_char_node(prefix, "CTRL_Face") if apply_expression else None
        if fc and pose["expression"] and cmds.objExists(fc):
            ex = pose["expression"]
            for src_k, dst_a in (("eyebrowPtn", "EyebrowPattern"), ("eyebrowOpenMax", "EyebrowOpen"), ("eyesPtn", "EyesPattern"), ("eyesOpenMax", "EyesOpen"), ("mouthPtn", "MouthPattern"), ("mouthOpenMax", "MouthOpen")):
                if src_k in ex and cmds.attributeQuery(dst_a, node=fc, exists=True):
                    try:
                        cmds.setAttr(f"{fc}.{dst_a}", ex[src_k])
                        if set_keyframe:
                            keyed += _key_unlocked_attrs(fc, (dst_a,), anim_layer=anim_layer)
                    except Exception as exc:
                        warns.append(f"{fc}.{dst_a}: {exc}")

        if anim_layer:
            _apply_layer_fade_curve(anim_layer, cur_t, cur_t, fade_in, fade_out)
            if euler_filter:
                _euler_filter_anim_layer(anim_layer)
    finally:
        if anim_layer:
            _restore_anim_layer_selection(prev_layers, anim_layer)
        cmds.undoInfo(closeChunk=True)
    if stats_out is not None:
        stats_out["applied"] = applied
        stats_out["keyed"] = keyed
        stats_out["anim_layer"] = anim_layer or ""
        stats_out["limb_modes"] = limb_modes
        stats_out["global_spaces"] = global_spaces
        stats_out["warnings"] = warns
    return applied


def _collect_reset_targets(rig: dict, eff_scope: str) -> List[Tuple[str, Tuple[str, ...]]]:
    """Collect all FK, IK, Pole, FootRoll, per-foot HeelOffset, and Finger Master pose targets (never IKFKBlend/Global/Follow/Main Heel)."""
    targets: List[Tuple[str, Tuple[str, ...]]] = []
    seen_nodes = set()
    ctrls = rig.get("ctrls") or {}
    for ck in _APPLY_ORDER:
        if not _scope_allows(ck, eff_scope):
            continue
        c = ctrls.get(ck)
        if c and cmds.objExists(c) and c not in seen_nodes:
            seen_nodes.add(c)
            attrs = ("tx", "ty", "tz", "rx", "ry", "rz") if ck == "hips" else ("rx", "ry", "rz")
            targets.append((c, attrs))

    ik_ctrls = rig.get("ik_ctrls") or {}
    pole_ctrls = rig.get("pole_ctrls") or {}
    for limb in ("Arm_L", "Arm_R", "Leg_L", "Leg_R"):
        if limb.startswith("Arm_") and eff_scope not in ("full", "upper"):
            continue
        if limb.startswith("Leg_") and eff_scope not in ("full", "lower"):
            continue
        ik_c = ik_ctrls.get(limb)
        if ik_c and cmds.objExists(ik_c) and ik_c not in seen_nodes:
            seen_nodes.add(ik_c)
            base_attrs: List[str] = ["tx", "ty", "tz", "rx", "ry", "rz"]
            if limb.startswith("Leg_"):
                for fa in ("FootRoll", "ToeTap", "HeelPivot", "Bank", "Roll", "HeelPitchOffset", "ToeCounterOffset"):
                    if cmds.attributeQuery(fa, node=ik_c, exists=True):
                        base_attrs.append(fa)
            targets.append((ik_c, tuple(base_attrs)))
        pole_c = pole_ctrls.get(limb)
        if pole_c and cmds.objExists(pole_c) and pole_c not in seen_nodes:
            seen_nodes.add(pole_c)
            targets.append((pole_c, ("tx", "ty", "tz")))

    prefix = rig.get("prefix", "")
    sides = []
    if eff_scope in ("full", "upper", "hands", "hand_l"):
        sides.append("L")
    if eff_scope in ("full", "upper", "hands", "hand_r"):
        sides.append("R")
    f_attrs = ("Fist", "Spread", "CurlThumb", "CurlIndex", "CurlMiddle", "CurlRing", "CurlPinky")
    for sd in sides:
        fc = _find_char_node(prefix, f"Fingers_{sd}")
        if fc and cmds.objExists(fc) and fc not in seen_nodes:
            seen_nodes.add(fc)
            targets.append((fc, f_attrs))
    return targets


def _handle_override_layers_for_reset(
    targets: List[Tuple[str, Tuple[str, ...]]],
    set_keyframe: bool,
    mute_override_layers: bool,
) -> Tuple[List[str], List[str]]:
    """Mute character-exclusive Pose/Anim override layers or zero/key shared layers so T-Pose is never masked."""
    muted_layers: List[str] = []
    cleared_layers: List[str] = []
    all_layers = cmds.ls(type="animLayer") or []
    if not all_layers:
        return muted_layers, cleared_layers

    _ATTR_ALIAS = {
        "translateX": "tx", "translateY": "ty", "translateZ": "tz",
        "rotateX": "rx", "rotateY": "ry", "rotateZ": "rz",
    }
    target_short_map: Dict[str, Tuple[str, Tuple[str, ...]]] = {}
    for node, attrs in targets:
        short = node.split("|")[-1]
        target_short_map[short] = (node, attrs)

    for lyr in all_layers:
        if lyr == "BaseAnimation":
            continue
        try:
            if cmds.animLayer(lyr, q=True, mute=True):
                continue
        except Exception:
            continue
        lyr_attrs = cmds.animLayer(lyr, q=True, attribute=True) or []
        matched: List[Tuple[str, str]] = []
        others: List[str] = []
        for pa in lyr_attrs:
            node_part, _, attr_part = str(pa).rpartition(".")
            node_short = node_part.split("|")[-1]
            canon_attr = _ATTR_ALIAS.get(attr_part, attr_part)
            if node_short in target_short_map and canon_attr in target_short_map[node_short][1]:
                matched.append((target_short_map[node_short][0], canon_attr))
            else:
                others.append(pa)
        if not matched:
            continue

        if (not others) and mute_override_layers and (not set_keyframe):
            try:
                cmds.animLayer(lyr, edit=True, mute=True)
                muted_layers.append(lyr)
                continue
            except Exception:
                pass

        try:
            for other_l in all_layers:
                try:
                    cmds.animLayer(other_l, edit=True, selected=(other_l == lyr), preferred=(other_l == lyr))
                except Exception:
                    pass
            for node, attr in matched:
                if cmds.attributeQuery(attr, node=node, exists=True) and not cmds.getAttr(f"{node}.{attr}", lock=True):
                    cmds.setAttr(f"{node}.{attr}", 0.0)
                    has_keys = bool(cmds.keyframe(f"{node}.{attr}", q=True, keyframeCount=True))
                    if set_keyframe or has_keys:
                        cmds.setKeyframe(node, attribute=attr, animLayer=lyr)
            cleared_layers.append(lyr)
        except Exception:
            pass
    return muted_layers, cleared_layers


def reset_character_to_tpose(
    prefix: str,
    scope: str = "full",
    set_keyframe: bool = False,
    mute_override_layers: bool = True,
    stats_out: Optional[dict] = None,
) -> int:
    """Reset FK, IK, Pole, FootRoll, per-foot HeelOffset, and Finger controls to T-Pose across all modes without touching IKFKBlend/Global/Main Heels."""
    if cmds is None:
        return 0
    eff_scope = "full" if scope in ("auto", "", None) else scope
    rig = detect_character_rig(prefix)
    targets = _collect_reset_targets(rig, eff_scope)

    all_layers = cmds.ls(type="animLayer") or []
    prev_selected = [l for l in all_layers if cmds.animLayer(l, q=True, selected=True)]

    cmds.undoInfo(openChunk=True, chunkName="KK_ResetTPose")
    cnt = 0
    muted_layers: List[str] = []
    cleared_layers: List[str] = []
    try:
        muted_layers, cleared_layers = _handle_override_layers_for_reset(
            targets, set_keyframe=set_keyframe, mute_override_layers=mute_override_layers
        )
        if "BaseAnimation" in all_layers:
            for l in all_layers:
                try:
                    cmds.animLayer(l, edit=True, selected=(l == "BaseAnimation"), preferred=(l == "BaseAnimation"))
                except Exception:
                    pass

        if rig["mode"] == "skeleton":
            for node, _attrs in targets:
                if not cmds.objExists(node):
                    continue
                pars = cmds.listRelatives(node, parent=True, fullPath=True) or []
                m_p_b = _bind_pose_world_mat3(prefix, pars[0]) if (pars and cmds.nodeType(pars[0]) == "joint") else ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
                m_j_b = _bind_pose_world_mat3(prefix, node)
                re = _mat3_to_euler_for_node(mat3_mul(mat3_transpose(m_p_b), m_j_b), node)
                if not any(cmds.getAttr(f"{node}.{a}", lock=True) for a in ("rx", "ry", "rz")):
                    cmds.setAttr(f"{node}.rotate", re[0], re[1], re[2], type="double3")
                    if set_keyframe:
                        _key_unlocked_attrs(node, ("rx", "ry", "rz"))
                cnt += 1
            if eff_scope == "full":
                bp = _find_char_node(prefix, "bindPose")
                if not bp and rig["joints"].get("hips"):
                    dps = cmds.listConnections(f"{rig['joints']['hips']}.message", s=False, d=True, type="dagPose") or []
                    bp = dps[0] if dps else None
                if bp and cmds.objExists(bp):
                    try:
                        cmds.dagPose(bp, restore=True)
                    except Exception:
                        pass
        else:
            for node, attrs in targets:
                if not cmds.objExists(node):
                    continue
                reset_attrs: List[str] = []
                for a in attrs:
                    if cmds.attributeQuery(a, node=node, exists=True) and not cmds.getAttr(f"{node}.{a}", lock=True):
                        cmds.setAttr(f"{node}.{a}", 0.0)
                        reset_attrs.append(a)
                if set_keyframe and reset_attrs:
                    _key_unlocked_attrs(node, tuple(reset_attrs))
                if reset_attrs:
                    cnt += 1
    finally:
        for l in all_layers:
            try:
                cmds.animLayer(l, edit=True, selected=(l in prev_selected), preferred=(l in prev_selected))
            except Exception:
                pass
        cmds.undoInfo(closeChunk=True)

    if stats_out is not None:
        stats_out["reset_count"] = cnt
        stats_out["muted_layers"] = muted_layers
        stats_out["cleared_layers"] = cleared_layers
        stats_out["scope"] = eff_scope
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
        res = apply_render_style_preset("kk_native", prefix=prefix, render_profile_path=file_path)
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
        fc = apply_animation_clip(prefix, {"kind": "anim", "file": file_path, "name": data.get("name", os.path.basename(file_path))}, scope=sc, weight=weight, mirror=mirror, apply_expression=apply_expression, stats_out=st)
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


def _get_maya_scene_fps() -> float:
    """Return active Maya scene frame rate (FPS), accurately mapping 24/25/30/48/50/60/custom fps."""
    if cmds is None:
        return 30.0
    preset_map = {
        "game": 15.0,
        "film": 24.0,
        "pal": 25.0,
        "ntsc": 30.0,
        "show": 48.0,
        "palf": 50.0,
        "ntscf": 60.0,
    }
    try:
        unit = str(cmds.currentUnit(q=True, time=True) or "").strip().lower()
        if unit in preset_map:
            return preset_map[unit]
        if unit.endswith("fps"):
            val = float(unit[:-3])
            if val > 0.0:
                return val
    except Exception:
        pass
    try:
        import maya.mel as mel
        fps = float(mel.eval("currentTimeUnitToFPS"))
        if fps > 0.0:
            return fps
    except Exception:
        pass
    return 30.0


def _pose_frames_close(fr_a: dict, fr_b: dict, rot_tol: float = 0.015, hips_tol: float = 0.005) -> bool:
    """Return True if two animation frames share nearly identical deltaRot and hipsDeltaNorm."""
    dr_a = fr_a.get("deltaRot") or {}
    dr_b = fr_b.get("deltaRot") or {}
    keys = set(dr_a.keys()) | set(dr_b.keys())
    ident = (0.0, 0.0, 0.0, 1.0)
    for k in keys:
        qa = dr_a.get(k) or ident
        qb = dr_b.get(k) or ident
        if len(qa) < 4 or len(qb) < 4:
            continue
        dot = abs(
            float(qa[0]) * float(qb[0])
            + float(qa[1]) * float(qb[1])
            + float(qa[2]) * float(qb[2])
            + float(qa[3]) * float(qb[3])
        )
        # 1 - |dot| ~ 0.0001 for ~1 deg, 0.001 for ~3.6 deg, 0.015 for ~14 deg; also cap raw quat diff
        if (1.0 - min(1.0, dot)) > (rot_tol * rot_tol * 0.5):
            return False
    ha = fr_a.get("hipsDeltaNorm") or [0.0, 0.0, 0.0]
    hb = fr_b.get("hipsDeltaNorm") or [0.0, 0.0, 0.0]
    for i in range(3):
        va = float(ha[i]) if i < len(ha) else 0.0
        vb = float(hb[i]) if i < len(hb) else 0.0
        if abs(va - vb) > hips_tol:
            return False
    return True


def _prepare_frame_deltas(
    prefix: str,
    raw_deltas: Dict[str, Tuple[float, float, float, float]],
    joints: Dict[str, str],
    ctrls: Dict[str, str],
    eff_scope: str,
    mirror: bool,
    heel_pitch_deg: float,
    bind_mat_cache: Dict[str, Tuple[Tuple[float, float, float], ...]],
) -> Dict[str, Tuple[float, float, float, float]]:
    """Mirror, remap missing spine02/waist01/foot bones, and apply active heel pitch compensation."""
    if mirror:
        mir_d: Dict[str, Tuple[float, float, float, float]] = {}
        for ck, qd in raw_deltas.items():
            dst_k = mirror_joint_name(ck)
            sj, dj = joints.get(ck), joints.get(dst_k)
            if sj and dj and cmds.objExists(sj) and cmds.objExists(dj):
                if sj not in bind_mat_cache:
                    bind_mat_cache[sj] = _bind_pose_world_mat3(prefix, sj)
                if dj not in bind_mat_cache:
                    bind_mat_cache[dj] = _bind_pose_world_mat3(prefix, dj)
                mir_d[dst_k] = mirror_delta_in_local_frames(qd, bind_mat_cache[sj], bind_mat_cache[dj])
            else:
                mir_d[dst_k] = (-qd[0], qd[1], qd[2], qd[3])
        eff_deltas = mir_d
    else:
        eff_deltas = dict(raw_deltas)

    ident_q = (0.0, 0.0, 0.0, 1.0)
    if "waist01" not in ctrls and "waist02" in ctrls and ("waist01" in eff_deltas or "waist02" in eff_deltas):
        eff_deltas["waist02"] = quat_mul(eff_deltas.get("waist01", ident_q), eff_deltas.get("waist02", ident_q))
    for sd in ("L", "R"):
        fk_k, ak_k = f"foot_{sd}", f"leg03_{sd}"
        if fk_k not in ctrls and ak_k in ctrls and (fk_k in eff_deltas or ak_k in eff_deltas):
            eff_deltas[ak_k] = quat_mul(eff_deltas.get(ak_k, ident_q), eff_deltas.get(fk_k, ident_q))
    if eff_scope in ("full", "lower") and abs(heel_pitch_deg) > 1.0:
        rad_h = math.radians(heel_pitch_deg) * 0.5
        q_heel = (math.sin(rad_h), 0.0, 0.0, math.cos(rad_h))
        q_toe = (-math.sin(rad_h), 0.0, 0.0, math.cos(rad_h))
        for sd in ("L", "R"):
            ak_k = f"foot_{sd}" if f"foot_{sd}" in ctrls else f"leg03_{sd}"
            if ak_k in ctrls:
                eff_deltas[ak_k] = quat_mul(eff_deltas.get(ak_k, ident_q), q_heel)
            if f"toes_{sd}" in ctrls:
                eff_deltas[f"toes_{sd}"] = quat_mul(eff_deltas.get(f"toes_{sd}", ident_q), q_toe)
    if "spine02" not in ctrls and "spine02" in eff_deltas:
        q_half = quat_slerp(ident_q, eff_deltas["spine02"], 0.5)
        if "spine01" in ctrls:
            eff_deltas["spine01"] = quat_mul(eff_deltas.get("spine01", ident_q), q_half)
        if "spine03" in ctrls:
            eff_deltas["spine03"] = quat_mul(q_half, eff_deltas.get("spine03", ident_q))
    return eff_deltas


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
    apply_expression: bool = False,
    stats_out: Optional[dict] = None,
    use_override_layer: bool = True,
    layer_name: Optional[str] = None,
    fade_in: float = 0.0,
    fade_out: float = 0.0,
    thin_tolerance: float = 0.0,
    euler_filter: bool = True,
) -> int:
    """Apply a kk_maya_anim_v1 clip onto a Maya character rig with state-aware keying & Override animLayer."""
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
    src_fps = float((data or {}).get("fps", 30.0)) or 30.0
    maya_fps = _get_maya_scene_fps()
    step_scale = (maya_fps / src_fps) / max(0.05, float(speed))
    n_loops = max(1, int(loops))
    skip_dup_frame = n_loops > 1 and len(frames) >= 2 and _pose_frames_close(frames[0], frames[-1])

    rig = detect_character_rig(prefix)
    joints, ctrls = rig["joints"], rig["ctrls"]
    limb_modes, global_spaces = _read_live_rig_states(rig)
    bind_mat_cache: Dict[str, Tuple[Tuple[float, float, float], ...]] = {}
    bind_mat16_cache: Dict[str, List[float]] = {}
    ident_m = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    ident_q = (0.0, 0.0, 0.0, 1.0)

    ik_fk_keys = set()
    active_ik_limbs: List[str] = []
    for limb, lmode in limb_modes.items():
        if lmode == "ik":
            if (limb.startswith("Arm_") and scope in ("full", "upper")) or (limb.startswith("Leg_") and scope in ("full", "lower")):
                ik_fk_keys.update(_LIMB_KEY_MAP.get(limb, ()))
                active_ik_limbs.append(limb)

    heel_pitch_deg = 0.0
    if scope in ("full", "lower"):
        try:
            from .heel_fix import read_root_heel_state
            hs = read_root_heel_state(prefix)
            if hs.get("enabled"):
                heel_pitch_deg = float(hs.get("pitch_deg", 0.0))
        except Exception:
            pass

    total_keyed = 0
    applied_frames = 0
    end_frame = t0
    warns: List[str] = []
    face_ctrl = _find_char_node(prefix, "CTRL_Face") if apply_expression else None
    if face_ctrl and not cmds.objExists(face_ctrl):
        face_ctrl = ""
    expr_map = (
        ("eyebrowPtn", "EyebrowPattern"),
        ("eyebrowOpenMax", "EyebrowOpen"),
        ("eyesPtn", "EyesPattern"),
        ("eyesOpenMax", "EyesOpen"),
        ("mouthPtn", "MouthPattern"),
        ("mouthOpenMax", "MouthOpen"),
    )

    anim_layer: Optional[str] = None
    prev_layers: List[str] = []
    if use_override_layer:
        plugs = _collect_layer_plugs(rig, scope, limb_modes, bool(face_ctrl))
        if plugs:
            anim_layer, prev_layers = _create_override_anim_layer(
                layer_name or f"KK_Anim_{entry.get('name', 'Clip')}", plugs
            )

    thinned_keys = 0
    euler_filtered = 0
    cmds.undoInfo(openChunk=True, chunkName="KK_ApplyAnimClip")
    try:
        _zero_finger_masters(prefix, scope)
        for sd in (("L",) if scope in ("full", "upper", "hands", "hand_l") else ()) + (("R",) if scope in ("full", "upper", "hands", "hand_r") else ()):
            cand = _find_char_node(prefix, f"Fingers_{sd}")
            if cand and cmds.objExists(cand):
                total_keyed += _key_unlocked_attrs(cand, ("Fist", "Spread", "CurlThumb", "CurlIndex", "CurlMiddle", "CurlRing", "CurlPinky"), anim_layer=anim_layer)

        scoped_items: List[Tuple[str, str, Optional[str], Optional[str], Tuple[float, float, float]]] = []
        for ck in _APPLY_ORDER:
            if not _scope_allows(ck, scope) or ck in ik_fk_keys:
                continue
            c = ctrls.get(ck)
            if not c or not cmds.objExists(c):
                continue
            if any(cmds.getAttr(f"{c}.{a}", lock=True) for a in ("rx", "ry", "rz")):
                continue
            pars = cmds.listRelatives(c, parent=True, fullPath=True) or []
            p_node = pars[0] if pars else None
            if rig["mode"] == "skeleton":
                m_p_b = _bind_pose_world_mat3(prefix, p_node) if (p_node and cmds.nodeType(p_node) == "joint") else ident_m
                m_j_b = _bind_pose_world_mat3(prefix, c)
                rest_e = _mat3_to_euler_for_node(mat3_mul(mat3_transpose(m_p_b), m_j_b), c)
            else:
                rest_e = (0.0, 0.0, 0.0)
            scoped_items.append((ck, c, joints.get(ck), p_node, rest_e))

        hips_c = ctrls.get("hips") if (scope in ("full", "lower") and "hips" in ctrls and "hips" in joints) else None
        hips_j = joints.get("hips") if hips_c else None
        hips_rest_pos = _bind_pose_world_pos(prefix, hips_j) if (hips_j and cmds.objExists(hips_j)) else (0.0, 72.0, 0.0)
        hips_y_cm = abs(hips_rest_pos[1]) or 72.0
        hips_parent = None
        if hips_c and cmds.objExists(hips_c):
            hp = cmds.listRelatives(hips_c, parent=True, fullPath=True) or []
            hips_parent = hp[0] if hp else None

        frame_cursor = t0
        for lp_idx in range(n_loops):
            loop_frames = frames[:-1] if (skip_dup_frame and lp_idx < n_loops - 1) else frames
            for fi, fr in enumerate(loop_frames):
                ft = frame_cursor + fi * step_scale
                cmds.currentTime(ft, edit=True)
                end_frame = ft

                norm_p = load_pose_entry({
                    "kind": "pose",
                    "data": {
                        "kind": "pose",
                        "name": (data or {}).get("name", "Anim"),
                        "deltaRot": fr.get("deltaRot") or {},
                        "hipsDeltaNorm": fr.get("hipsDeltaNorm") or [0.0, 0.0, 0.0],
                        "expression": fr.get("expression") or {},
                    },
                })
                eff_deltas = _prepare_frame_deltas(
                    prefix, norm_p["delta_maya"], joints, ctrls, scope, mirror, heel_pitch_deg, bind_mat_cache
                )

                _a_fr, k_fr = _apply_pose_frame_state_aware(
                    prefix, rig, eff_deltas, norm_p["hips_delta_norm"], scope, weight, mirror,
                    ik_fk_keys, active_ik_limbs, bind_mat16_cache, True, anim_layer, warns,
                )
                total_keyed += k_fr

                if face_ctrl and norm_p["expression"]:
                    ex = norm_p["expression"]
                    for src_k, dst_a in expr_map:
                        if src_k in ex and cmds.attributeQuery(dst_a, node=face_ctrl, exists=True):
                            try:
                                cmds.setAttr(f"{face_ctrl}.{dst_a}", ex[src_k])
                                total_keyed += _key_unlocked_attrs(face_ctrl, (dst_a,), anim_layer=anim_layer)
                            except Exception as exc:
                                warns.append(f"{face_ctrl}.{dst_a}@{ft:g}: {exc}")

                applied_frames += 1
            frame_cursor += len(loop_frames) * step_scale

        if anim_layer:
            if euler_filter:
                euler_filtered = _euler_filter_anim_layer(anim_layer)
            if thin_tolerance > 0.0:
                thinned_keys = _thin_anim_layer_keys(anim_layer, thin_tolerance)
            _apply_layer_fade_curve(anim_layer, t0, end_frame, fade_in, fade_out)

        if post_infinity_loop:
            for _ck, c, _j, _p, _rest_e in scoped_items:
                try:
                    cmds.setInfinity(c, poi="cycle", pri="constant")
                except Exception:
                    pass
        cmds.currentTime(orig_time, edit=True)
    finally:
        if anim_layer:
            _restore_anim_layer_selection(prev_layers, anim_layer)
        cmds.undoInfo(closeChunk=True)

    if stats_out is not None:
        stats_out["frames"] = applied_frames
        stats_out["keyed"] = total_keyed
        stats_out["start_frame"] = round(t0, 2)
        stats_out["end_frame"] = round(end_frame, 2)
        stats_out["maya_fps"] = round(maya_fps, 3)
        stats_out["source_fps"] = round(src_fps, 3)
        stats_out["skipped_dup_frame"] = bool(skip_dup_frame)
        stats_out["anim_layer"] = anim_layer or ""
        stats_out["limb_modes"] = limb_modes
        stats_out["global_spaces"] = global_spaces
        stats_out["thinned_keys"] = thinned_keys
        stats_out["euler_filtered"] = euler_filtered
        stats_out["warnings"] = warns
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
