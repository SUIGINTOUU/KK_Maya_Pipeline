"""Maya material, Koikatsu multi-layer anime skin/eye shading, Auto BodyAlphaMask switcher, and Viewport 2.0 helper (v4.0).

Key features:
- Built-in CJK -> Pinyin / Romaji Maya prefix converter (`name_to_maya_prefix`)
- Pixel-level alpha probe: solid MOD clothes (even if exported `transparent=True`) keep hardware Z-Write ON
- Alpha-masked emission on ALL genuinely transparent shaders (zero glowing opaque squares)
- Authentic Koikatsu `cf_m_body` & `cf_m_face` multi-layer skin shader with live `BlushIntensity` & `SweatGloss`
- Authentic Koikatsu `cf_m_hitomi_00` eye shader with live `EyeHighlightOpacity` & `EyeHighlightOffsetU/V`
- 3-Mode `BodyAlphaMask` (`Off / Auto / ForceOn`, default `Auto` requiring both upper & lower coverage)
- Viewport 2.0 Depth Peeling (`transparencyAlgorithm = 3`) + one-click Arnold SSS render preset
"""

from bisect import bisect_right
from collections import Counter
import ctypes
import os
import re
from typing import Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds


# Compact GBK Level-1 396-syllable boundary table (first GBK code -> Pinyin)
_GBK_PINYIN_TABLE: List[Tuple[int, str]] = [
    (0xB0A1, "A"), (0xB0A3, "Ai"), (0xB0B0, "An"), (0xB0B9, "Ang"), (0xB0BC, "Ao"),
    (0xB0C5, "Ba"), (0xB0D7, "Bai"), (0xB0DF, "Ban"), (0xB0EE, "Bang"), (0xB0FA, "Bao"),
    (0xB1AD, "Bei"), (0xB1BC, "Ben"), (0xB1C0, "Beng"), (0xB1C6, "Bi"), (0xB1DE, "Bian"),
    (0xB1EA, "Biao"), (0xB1EE, "Bie"), (0xB1F2, "Bin"), (0xB1F8, "Bing"), (0xB2A3, "Bo"),
    (0xB2B8, "Bu"), (0xB2C1, "Ca"), (0xB2C2, "Cai"), (0xB2CD, "Can"), (0xB2D4, "Cang"),
    (0xB2D9, "Cao"), (0xB2DE, "Ce"), (0xB2E3, "Ceng"), (0xB2E5, "Cha"), (0xB2F0, "Chai"),
    (0xB2F3, "Chan"), (0xB2FD, "Chang"), (0xB3AC, "Chao"), (0xB3B5, "Che"), (0xB3BB, "Chen"),
    (0xB3C5, "Cheng"), (0xB3D4, "Chi"), (0xB3E4, "Chong"), (0xB3E9, "Chou"), (0xB3F5, "Chu"),
    (0xB4A7, "Chuai"), (0xB4A8, "Chuan"), (0xB4AF, "Chuang"), (0xB4B5, "Chui"), (0xB4BA, "Chun"),
    (0xB4C1, "Chuo"), (0xB4C3, "Ci"), (0xB4CF, "Cong"), (0xB4D5, "Cou"), (0xB4D6, "Cu"),
    (0xB4DA, "Cuan"), (0xB4DD, "Cui"), (0xB4E5, "Cun"), (0xB4E8, "Cuo"), (0xB4EE, "Da"),
    (0xB4F4, "Dai"), (0xB5A2, "Dan"), (0xB5B1, "Dang"), (0xB5B6, "Dao"), (0xB5C2, "De"),
    (0xB5C5, "Deng"), (0xB5CC, "Di"), (0xB5DF, "Dian"), (0xB5EF, "Diao"), (0xB5F8, "Die"),
    (0xB6A1, "Ding"), (0xB6AA, "Diu"), (0xB6AB, "Dong"), (0xB6B5, "Dou"), (0xB6BC, "Du"),
    (0xB6CB, "Duan"), (0xB6D1, "Dui"), (0xB6D5, "Dun"), (0xB6DE, "Duo"), (0xB6EA, "E"),
    (0xB6F7, "En"), (0xB6F8, "Er"), (0xB7A2, "Fa"), (0xB7AA, "Fan"), (0xB7BB, "Fang"),
    (0xB7C6, "Fei"), (0xB7D2, "Fen"), (0xB7E1, "Feng"), (0xB7F0, "Fo"), (0xB7F1, "Fou"),
    (0xB7F2, "Fu"), (0xB8C1, "Ga"), (0xB8C3, "Gai"), (0xB8C9, "Gan"), (0xB8D4, "Gang"),
    (0xB8DD, "Gao"), (0xB8E7, "Ge"), (0xB8F8, "Gei"), (0xB8F9, "Gen"), (0xB8FB, "Geng"),
    (0xB9A4, "Gong"), (0xB9B3, "Gou"), (0xB9BC, "Gu"), (0xB9CE, "Gua"), (0xB9D4, "Guai"),
    (0xB9D7, "Guan"), (0xB9E2, "Guang"), (0xB9E5, "Gui"), (0xB9F5, "Gun"), (0xB9F8, "Guo"),
    (0xB9FE, "Ha"), (0xBAA1, "Hai"), (0xBAA8, "Han"), (0xBABB, "Hang"), (0xBABE, "Hao"),
    (0xBAC7, "He"), (0xBAD9, "Hei"), (0xBADB, "Hen"), (0xBADF, "Heng"), (0xBAE4, "Hong"),
    (0xBAED, "Hou"), (0xBAF4, "Hu"), (0xBBA8, "Hua"), (0xBBB1, "Huai"), (0xBBB6, "Huan"),
    (0xBBC4, "Huang"), (0xBBD2, "Hui"), (0xBBE7, "Hun"), (0xBBED, "Huo"), (0xBBF7, "Ji"),
    (0xBCCE, "Jia"), (0xBCDF, "Jian"), (0xBDA9, "Jiang"), (0xBDB6, "Jiao"), (0xBDD2, "Jie"),
    (0xBDED, "Jin"), (0xBEA3, "Jing"), (0xBEBC, "Jiong"), (0xBEBE, "Jiu"), (0xBECF, "Ju"),
    (0xBEE8, "Juan"), (0xBEEF, "Jue"), (0xBEF9, "Jun"), (0xBFA6, "Ka"), (0xBFAA, "Kai"),
    (0xBFAF, "Kan"), (0xBFB5, "Kang"), (0xBFBC, "Kao"), (0xBFC0, "Ke"), (0xBFCF, "Ken"),
    (0xBFD3, "Keng"), (0xBFD5, "Kong"), (0xBFD9, "Kou"), (0xBFDD, "Ku"), (0xBFE4, "Kua"),
    (0xBFE9, "Kuai"), (0xBFED, "Kuan"), (0xBFEF, "Kuang"), (0xBFF7, "Kui"), (0xC0A4, "Kun"),
    (0xC0A8, "Kuo"), (0xC0AC, "La"), (0xC0B3, "Lai"), (0xC0B6, "Lan"), (0xC0C5, "Lang"),
    (0xC0CC, "Lao"), (0xC0D5, "Le"), (0xC0D7, "Lei"), (0xC0E2, "Leng"), (0xC0E5, "Li"),
    (0xC1A9, "Lia"), (0xC1AA, "Lian"), (0xC1B8, "Liang"), (0xC1C3, "Liao"), (0xC1D0, "Lie"),
    (0xC1D5, "Lin"), (0xC1E1, "Ling"), (0xC1EF, "Liu"), (0xC1FA, "Long"), (0xC2A5, "Lou"),
    (0xC2AB, "Lu"), (0xC2BF, "Lv"), (0xC2CD, "Luan"), (0xC2D3, "Lue"), (0xC2D5, "Lun"),
    (0xC2DC, "Luo"), (0xC2E8, "Ma"), (0xC2F1, "Mai"), (0xC2F7, "Man"), (0xC3A2, "Mang"),
    (0xC3A8, "Mao"), (0xC3B4, "Me"), (0xC3B5, "Mei"), (0xC3C5, "Men"), (0xC3C8, "Meng"),
    (0xC3D0, "Mi"), (0xC3DE, "Mian"), (0xC3E7, "Miao"), (0xC3EF, "Mie"), (0xC3F1, "Min"),
    (0xC3F7, "Ming"), (0xC3FD, "Miu"), (0xC3FE, "Mo"), (0xC4B1, "Mou"), (0xC4B4, "Mu"),
    (0xC4C3, "Na"), (0xC4CA, "Nai"), (0xC4CF, "Nan"), (0xC4D2, "Nang"), (0xC4D3, "Nao"),
    (0xC4D8, "Ne"), (0xC4D9, "Nei"), (0xC4DB, "Nen"), (0xC4DC, "Neng"), (0xC4DD, "Ni"),
    (0xC4E8, "Nian"), (0xC4EF, "Niang"), (0xC4F1, "Niao"), (0xC4F3, "Nie"), (0xC4FA, "Nin"),
    (0xC4FB, "Ning"), (0xC5A3, "Niu"), (0xC5A7, "Nong"), (0xC5AB, "Nu"), (0xC5AE, "Nv"),
    (0xC5AF, "Nuan"), (0xC5B0, "Nue"), (0xC5B2, "Nuo"), (0xC5B6, "O"), (0xC5B7, "Ou"),
    (0xC5BE, "Pa"), (0xC5C4, "Pai"), (0xC5CA, "Pan"), (0xC5D2, "Pang"), (0xC5D7, "Pao"),
    (0xC5DE, "Pei"), (0xC5E7, "Pen"), (0xC5E9, "Peng"), (0xC5F7, "Pi"), (0xC6AA, "Pian"),
    (0xC6AE, "Piao"), (0xC6B2, "Pie"), (0xC6B4, "Pin"), (0xC6B9, "Ping"), (0xC6C2, "Po"),
    (0xC6CB, "Pu"), (0xC6DA, "Qi"), (0xC6FE, "Qia"), (0xC7A3, "Qian"), (0xC7B9, "Qiang"),
    (0xC7C1, "Qiao"), (0xC7D0, "Qie"), (0xC7D5, "Qin"), (0xC7E0, "Qing"), (0xC7ED, "Qiong"),
    (0xC7EF, "Qiu"), (0xC7F7, "Qu"), (0xC8A6, "Quan"), (0xC8B1, "Que"), (0xC8B9, "Qun"),
    (0xC8BB, "Ran"), (0xC8BF, "Rang"), (0xC8C4, "Rao"), (0xC8C7, "Re"), (0xC8C9, "Ren"),
    (0xC8D3, "Reng"), (0xC8D5, "Ri"), (0xC8D6, "Rong"), (0xC8E0, "Rou"), (0xC8E3, "Ru"),
    (0xC8ED, "Ruan"), (0xC8EF, "Rui"), (0xC8F2, "Run"), (0xC8F4, "Ruo"), (0xC8F6, "Sa"),
    (0xC8F9, "Sai"), (0xC8FD, "San"), (0xC9A3, "Sang"), (0xC9A6, "Sao"), (0xC9AA, "Se"),
    (0xC9AD, "Sen"), (0xC9AE, "Seng"), (0xC9AF, "Sha"), (0xC9B8, "Shai"), (0xC9BA, "Shan"),
    (0xC9CA, "Shang"), (0xC9D2, "Shao"), (0xC9DD, "She"), (0xC9E9, "Shen"), (0xC9F9, "Sheng"),
    (0xCAA6, "Shi"), (0xCAD5, "Shou"), (0xCADF, "Shu"), (0xCBA2, "Shua"), (0xCBA4, "Shuai"),
    (0xCBA8, "Shuan"), (0xCBAA, "Shuang"), (0xCBAD, "Shui"), (0xCBB1, "Shun"), (0xCBB5, "Shuo"),
    (0xCBB9, "Si"), (0xCBC9, "Song"), (0xCBD1, "Sou"), (0xCBD4, "Su"), (0xCBE1, "Suan"),
    (0xCBE4, "Sui"), (0xCBEF, "Sun"), (0xCBF2, "Suo"), (0xCBFA, "Ta"), (0xCCA5, "Tai"),
    (0xCCAE, "Tan"), (0xCCC0, "Tang"), (0xCCCD, "Tao"), (0xCCD8, "Te"), (0xCCD9, "Teng"),
    (0xCCDD, "Ti"), (0xCCEC, "Tian"), (0xCCF4, "Tiao"), (0xCCF9, "Tie"), (0xCCFC, "Ting"),
    (0xCDA8, "Tong"), (0xCDB5, "Tou"), (0xCDB9, "Tu"), (0xCDC4, "Tuan"), (0xCDC6, "Tui"),
    (0xCDCC, "Tun"), (0xCDCF, "Tuo"), (0xCDDA, "Wa"), (0xCDE1, "Wai"), (0xCDE3, "Wan"),
    (0xCDF4, "Wang"), (0xCDFE, "Wei"), (0xCEC1, "Wen"), (0xCECB, "Weng"), (0xCECE, "Wo"),
    (0xCED7, "Wu"), (0xCEF4, "Xi"), (0xCFB9, "Xia"), (0xCFC6, "Xian"), (0xCFE0, "Xiang"),
    (0xCFF4, "Xiao"), (0xD0A8, "Xie"), (0xD0BD, "Xin"), (0xD0C7, "Xing"), (0xD0D6, "Xiong"),
    (0xD0DD, "Xiu"), (0xD0E6, "Xu"), (0xD0F9, "Xuan"), (0xD1A5, "Xue"), (0xD1AB, "Xun"),
    (0xD1B9, "Ya"), (0xD1C9, "Yan"), (0xD1EA, "Yang"), (0xD1FB, "Yao"), (0xD2AC, "Ye"),
    (0xD2BB, "Yi"), (0xD2F0, "Yin"), (0xD3A2, "Ying"), (0xD3B4, "Yo"), (0xD3B5, "Yong"),
    (0xD3C4, "You"), (0xD3D9, "Yu"), (0xD4A7, "Yuan"), (0xD4BB, "Yue"), (0xD4C5, "Yun"),
    (0xD4D1, "Za"), (0xD4D4, "Zai"), (0xD4DB, "Zan"), (0xD4DF, "Zang"), (0xD4E2, "Zao"),
    (0xD4F0, "Ze"), (0xD4F4, "Zei"), (0xD4F5, "Zen"), (0xD4F6, "Zeng"), (0xD4FA, "Zha"),
    (0xD5A8, "Zhai"), (0xD5AE, "Zhan"), (0xD5BF, "Zhang"), (0xD5CE, "Zhao"), (0xD5D8, "Zhe"),
    (0xD5E2, "Zhen"), (0xD5F2, "Zheng"), (0xD6A1, "Zhi"), (0xD6CC, "Zhong"), (0xD6D7, "Zhou"),
    (0xD6E5, "Zhu"), (0xD7A1, "Zhua"), (0xD7A3, "Zhuai"), (0xD7A4, "Zhuan"), (0xD7AA, "Zhuang"),
    (0xD7B1, "Zhui"), (0xD7B7, "Zhun"), (0xD7B9, "Zhuo"), (0xD7C4, "Zi"), (0xD7D3, "Zong"),
    (0xD7DA, "Zou"), (0xD7DE, "Zu"), (0xD7E6, "Zuan"), (0xD7E8, "Zui"), (0xD7EC, "Zun"),
    (0xD7F0, "Zuo"),
]
_GBK_CODES = [c for c, _ in _GBK_PINYIN_TABLE]

# Level-2 & anime character kanji overrides
_EXTRA_CJK_PINYIN: Dict[str, str] = {
    "茜": "Qian", "莉": "Li", "璃": "Li", "芙": "Fu", "宁": "Ning", "琪": "Qi",
    "娅": "Ya", "琳": "Lin", "黛": "Dai", "璐": "Lu", "蕾": "Lei", "咲": "Xiao",
    "澪": "Ling", "雫": "Na", "樱": "Ying", "绫": "Ling", "凪": "Zhi", "凛": "Lin",
    "穗": "Sui", "遥": "Yao", "柚": "You", "汐": "Xi", "绯": "Fei", "茉": "Mo",
    "纱": "Sha", "绮": "Qi", "萌": "Meng", "姬": "Ji", "魅": "Mei", "瞳": "Tong",
    "莹": "Ying", "岚": "Lan", "椿": "Chun", "梓": "Zi", "乃": "Nai", "峰": "Feng",
    "穹": "Qiong", "曜": "Yao", "瑾": "Jin", "瑜": "Yu", "璇": "Xuan", "瑶": "Yao",
    "珺": "Jun", "妍": "Yan", "婉": "Wan", "婷": "Ting", "娜": "Na", "妮": "Ni",
    "雅": "Ya", "琪": "Qi", "薇": "Wei", "菲": "Fei", "伊": "Yi", "艾": "Ai",
    "露": "Lu", "丝": "Si", "雪": "Xue", "月": "Yue", "星": "Xing", "铃": "Ling",
    "音": "Yin", "羽": "Yu", "翼": "Yi", "梦": "Meng", "幻": "Huan", "影": "Ying",
    "苍": "Cang", "碧": "Bi", "翠": "Cui", "紫": "Zi", "红": "Hong", "黑": "Hei",
    "白": "Bai", "银": "Yin", "金": "Jin", "蓝": "Lan", "凛": "Lin", "香": "Xiang",
    "奈": "Nai", "美": "Mei", "优": "You", "惠": "Hui", "爱": "Ai", "怜": "Lian",
    "奏": "Zou", "响": "Xiang", "诗": "Shi", "歌": "Ge", "舞": "Wu", "花": "Hua",
}

_KANA_ROMAJI: Dict[str, str] = {
    "あ": "a", "い": "i", "う": "u", "え": "e", "お": "o",
    "か": "ka", "き": "ki", "く": "ku", "け": "ke", "こ": "ko",
    "さ": "sa", "し": "shi", "す": "su", "せ": "se", "そ": "so",
    "た": "ta", "ち": "chi", "つ": "tsu", "て": "te", "と": "to",
    "な": "na", "に": "ni", "ぬ": "nu", "ね": "ne", "の": "no",
    "は": "ha", "ひ": "hi", "ふ": "fu", "へ": "he", "ほ": "ho",
    "ま": "ma", "み": "mi", "む": "mu", "め": "me", "も": "mo",
    "や": "ya", "ゆ": "yu", "よ": "yo",
    "ら": "ra", "り": "ri", "る": "ru", "れ": "re", "ろ": "ro",
    "わ": "wa", "を": "o", "ん": "n",
    "ア": "a", "イ": "i", "ウ": "u", "エ": "e", "オ": "o",
    "カ": "ka", "キ": "ki", "ク": "ku", "ケ": "ke", "コ": "ko",
    "サ": "sa", "シ": "shi", "ス": "su", "セ": "se", "ソ": "so",
    "タ": "ta", "チ": "chi", "ツ": "tsu", "テ": "te", "ト": "to",
    "ナ": "na", "ニ": "ni", "ヌ": "nu", "ネ": "ne", "ノ": "no",
    "ハ": "ha", "ヒ": "hi", "フ": "fu", "ヘ": "he", "ホ": "ho",
    "マ": "ma", "ミ": "mi", "ム": "mu", "メ": "me", "モ": "mo",
    "ヤ": "ya", "ユ": "yu", "ヨ": "yo",
    "ラ": "ra", "リ": "ri", "ル": "ru", "レ": "re", "ロ": "ro",
    "ワ": "wa", "ヲ": "o", "ン": "n",
}


def name_to_maya_prefix(raw_name: str, fallback: str = "KK_Char") -> str:
    """Convert UTF-8 Chinese/Japanese/ASCII character name into a clean ASCII Maya prefix."""
    out: List[str] = []
    for ch in (raw_name or ""):
        if ch.isascii():
            out.append(ch if (ch.isalnum() or ch == "_") else "_")
            continue
        if ch in _EXTRA_CJK_PINYIN:
            out.append(_EXTRA_CJK_PINYIN[ch])
            continue
        if ch in _KANA_ROMAJI:
            out.append(_KANA_ROMAJI[ch].capitalize())
            continue
        try:
            gb = ch.encode("gbk")
            if len(gb) == 2:
                code = (gb[0] << 8) | gb[1]
                if 0xB0A1 <= code <= 0xD7F9:
                    idx = bisect_right(_GBK_CODES, code) - 1
                    if idx >= 0:
                        out.append(_GBK_PINYIN_TABLE[idx][1])
                        continue
        except Exception:
            pass
        out.append("_")
    joined = "".join(out)
    return sanitize_maya_name(joined, fallback=fallback)


def sanitize_maya_name(name: str, fallback: str = "node") -> str:
    clean = re.sub(r"[^0-9A-Za-z_]", "_", name or "")
    clean = re.sub(r"_+", "_", clean).strip("_")
    if not clean:
        clean = re.sub(r"[^0-9A-Za-z_]", "_", fallback).strip("_") or "kk_node"
    if clean[0].isdigit():
        clean = "kk_" + clean
    return clean


def setup_anime_viewport(transparency_algo: int = 3) -> None:
    """Configure Maya Viewport 2.0 for crisp anime rendering (Depth Peeling + Textured)."""
    try:
        if cmds.objExists("hardwareRenderingGlobals"):
            cmds.setAttr("hardwareRenderingGlobals.transparencyAlgorithm", int(transparency_algo))
            cmds.setAttr("hardwareRenderingGlobals.multiSampleEnable", 1)
    except Exception:
        pass
    try:
        for panel in cmds.getPanel(type="modelPanel") or []:
            cmds.modelEditor(panel, edit=True, displayAppearance="smoothShaded", displayTextures=True)
    except Exception:
        pass


def _create_file_node(
    tex_path: str,
    name_hint: str,
    color_space: str = "sRGB",
    wrap: bool = True,
    scale_offset: Optional[List[float]] = None,
) -> Tuple[str, str]:
    fnode = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=sanitize_maya_name(name_hint) + "_file")
    p2d = cmds.shadingNode("place2dTexture", asUtility=True, name=sanitize_maya_name(name_hint) + "_p2d")
    for attr in (
        "coverage", "translateFrame", "rotateFrame", "mirrorU", "mirrorV",
        "stagger", "wrapU", "wrapV", "repeatUV", "offset", "rotateUV",
        "noiseUV", "vertexUvOne", "vertexUvTwo", "vertexUvThree", "vertexCameraOne",
    ):
        try:
            cmds.connectAttr(f"{p2d}.{attr}", f"{fnode}.{attr}", force=True)
        except Exception:
            pass
    cmds.connectAttr(f"{p2d}.outUV", f"{fnode}.uvCoord", force=True)
    cmds.connectAttr(f"{p2d}.outUvFilterSize", f"{fnode}.uvFilterSize", force=True)

    if not wrap:
        cmds.setAttr(f"{p2d}.wrapU", 0)
        cmds.setAttr(f"{p2d}.wrapV", 0)
        cmds.setAttr(f"{fnode}.defaultColor", 0.0, 0.0, 0.0, type="double3")
        cmds.setAttr(f"{fnode}.alphaGain", 1.0)
        cmds.setAttr(f"{fnode}.alphaOffset", 0.0)
        try:
            cmds.setAttr(f"{fnode}.alphaIsLuminance", 0)
        except Exception:
            pass

    if scale_offset and len(scale_offset) >= 4:
        sx, sy, ox, oy = float(scale_offset[0]), float(scale_offset[1]), float(scale_offset[2]), float(scale_offset[3])
        if abs(sx) > 1e-4 and abs(sy) > 1e-4:
            cmds.setAttr(f"{p2d}.repeatU", sx)
            cmds.setAttr(f"{p2d}.repeatV", sy)
        cmds.setAttr(f"{p2d}.offsetU", ox)
        cmds.setAttr(f"{p2d}.offsetV", oy)

    cmds.setAttr(f"{fnode}.fileTextureName", tex_path.replace("\\", "/"), type="string")
    try:
        cmds.setAttr(f"{fnode}.colorSpace", color_space, type="string")
    except Exception:
        pass
    return fnode, p2d


def _create_matcap_uv_file_node(tex_path: str, name_hint: str) -> Tuple[str, str, str]:
    """Create a spherical MatCap file node driven by view-space normalCamera -> [0,1] UV."""
    base = sanitize_maya_name(name_hint)
    fnode = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=f"{base}_mcFile")
    cmds.setAttr(f"{fnode}.fileTextureName", tex_path.replace("\\", "/"), type="string")
    try:
        cmds.setAttr(f"{fnode}.colorSpace", "sRGB", type="string")
    except Exception:
        pass
    cmds.setAttr(f"{fnode}.wrapU", 0)
    cmds.setAttr(f"{fnode}.wrapV", 0)
    cmds.setAttr(f"{fnode}.defaultColor", 0.0, 0.0, 0.0, type="double3")

    si = cmds.shadingNode("samplerInfo", asUtility=True, name=f"{base}_mcSI")
    sr = cmds.shadingNode("setRange", asUtility=True, name=f"{base}_mcSR")
    cmds.setAttr(f"{sr}.oldMin", -1.0, -1.0, 0.0, type="double3")
    cmds.setAttr(f"{sr}.oldMax", 1.0, 1.0, 0.0, type="double3")
    cmds.setAttr(f"{sr}.min", 0.0, 0.0, 0.0, type="double3")
    cmds.setAttr(f"{sr}.max", 1.0, 1.0, 0.0, type="double3")
    cmds.connectAttr(f"{si}.normalCameraX", f"{sr}.valueX", force=True)
    cmds.connectAttr(f"{si}.normalCameraY", f"{sr}.valueY", force=True)
    cmds.connectAttr(f"{sr}.outValueX", f"{fnode}.uvCoord.uCoord", force=True)
    cmds.connectAttr(f"{sr}.outValueY", f"{fnode}.uvCoord.vCoord", force=True)
    return fnode, si, sr


def _probe_image_rgba(full_path: str) -> Tuple[float, float, float, float]:
    """Return quick approximate (mean_r, mean_g, mean_b, mean_a) in [0..255] for a PNG file."""
    try:
        img = om2.MImage()
        img.readFromFile(full_path)
        w, h = img.getSize()
        if w <= 0 or h <= 0:
            return 255.0, 255.0, 255.0, 255.0
        buf = (ctypes.c_ubyte * (w * h * 4)).from_address(int(img.pixels()))
        step = max(1, (w * h) // 4000)
        r_sum = g_sum = b_sum = a_sum = cnt = 0
        for i in range(0, w * h, step):
            o = i * 4
            r_sum += buf[o]
            g_sum += buf[o + 1]
            b_sum += buf[o + 2]
            a_sum += buf[o + 3]
            cnt += 1
        d = float(max(1, cnt))
        return (r_sum / d), (g_sum / d), (b_sum / d), (a_sum / d)
    except Exception:
        return 255.0, 255.0, 255.0, 255.0


def _tint_plug(src_rgb_plug: str, col: List[float], name_hint: str) -> str:
    r, g, b = float(col[0]), float(col[1]), float(col[2])
    if abs(r - 1.0) <= 0.02 and abs(g - 1.0) <= 0.02 and abs(b - 1.0) <= 0.02:
        return src_rgb_plug
    mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=sanitize_maya_name(name_hint))
    cmds.connectAttr(src_rgb_plug, f"{mul}.input1", force=True)
    cmds.setAttr(f"{mul}.input2", r, g, b, type="double3")
    return f"{mul}.output"


def _probe_image_alpha_stats(full_path: str, channel: str = "A") -> Tuple[float, float, float]:
    """Return (opaque_pct, zero_pct, semi_pct) in [0..100] for a PNG channel."""
    op_pct, zr_pct, sm_pct, _ = _probe_image_alpha_and_bg(full_path, channel=channel, max_samples=4000)
    return op_pct, zr_pct, sm_pct


def _probe_image_alpha_and_bg(
    full_path: str,
    channel: str = "A",
    max_samples: int = 16000,
) -> Tuple[float, float, float, float]:
    """Return (opaque_pct, zero_pct, semi_pct, dom_zero_rgb_pct) in [0..100] for a PNG channel.

    `dom_zero_rgb_pct` measures how uniform RGB values are across fully transparent pixels
    (quantized to 32 levels per channel) so stylized sparse overlays with white/uniform bleed
    are separated cleanly from opaque-queue cloth textures with random hidden RGB noise.
    """
    try:
        img = om2.MImage()
        img.readFromFile(full_path)
        w, h = img.getSize()
        if w <= 0 or h <= 0:
            return 100.0, 0.0, 0.0, 0.0
        buf = (ctypes.c_ubyte * (w * h * 4)).from_address(int(img.pixels()))
        ch_off = {"R": 0, "G": 1, "B": 2, "A": 3}.get(channel.upper(), 3)
        step = max(1, (w * h) // max(1, int(max_samples)))
        op = zr = sm = cnt = 0
        zero_buckets: Counter = Counter()
        for i in range(0, w * h, step):
            o = i * 4
            v = buf[o + ch_off]
            if v >= 250:
                op += 1
            elif v <= 5:
                zr += 1
                if ch_off == 3:
                    zero_buckets[(buf[o] >> 3, buf[o + 1] >> 3, buf[o + 2] >> 3)] += 1
            else:
                sm += 1
            cnt += 1
        d = float(max(1, cnt))
        dom_pct = (100.0 * zero_buckets.most_common(1)[0][1] / float(zr)) if (zr > 0 and zero_buckets) else 0.0
        return (100.0 * op / d), (100.0 * zr / d), (100.0 * sm / d), dom_pct
    except Exception:
        return 100.0, 0.0, 0.0, 0.0


def build_materials(
    materials_data: List[dict],
    base_dir: str,
    prefix: str,
    shader_type: str = "animeToon",
    use_normal_maps: bool = True,
    out_uv_links: Optional[Dict[int, List[Tuple[str, str]]]] = None,
    hoho_aka_rate: float = 0.0,
) -> Tuple[Dict[int, str], Dict[int, str]]:
    """Build Maya ShadingGroups for all exported materials.

    Args:
        out_uv_links: optional output dict populated with {mat_idx: [(file_node, uv_role), ...]}
                      where uv_role is 'nipple' (uv2), 'underhair' (uv3), or 'uv4'.
    """
    sg_map: Dict[int, str] = {}
    shader_map: Dict[int, str] = {}

    has_std = "standardSurface" in cmds.allNodeTypes()
    is_anime = (shader_type == "animeToon") and has_std
    use_std = (shader_type in ("animeToon", "standardSurface")) and has_std

    for mat in materials_data:
        idx = int(mat.get("index", -1))
        if idx < 0:
            continue

        raw_name = str(mat.get("name", f"mat_{idx}"))
        shader_str = str(mat.get("shader", "")).lower()
        name_low = raw_name.lower()

        shd_name = sanitize_maya_name(f"{prefix}_{idx:03d}_{raw_name}")
        node_type = "standardSurface" if use_std else "lambert"
        shader = cmds.shadingNode(node_type, asShader=True, name=shd_name)
        sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=shader + "_SG")
        cmds.connectAttr(f"{shader}.outColor", f"{sg}.surfaceShader", force=True)

        is_skin = ("main_skin" in shader_str) or ("skin" in shader_str) or ("cf_m_body" in name_low) or ("cm_m_body" in name_low) or ("cf_m_face" in name_low) or ("cm_m_face" in name_low)
        is_body_skin = (is_skin and ("body" in name_low)) or ("cf_m_body" in name_low) or ("cm_m_body" in name_low)
        is_face_skin = is_skin and (not is_body_skin)
        is_eye_iris = ("toon_eye_lod" in shader_str) or ("kkutseye" in shader_str) or ("hitomi" in name_low)
        is_eyeline_or_brow = any(k in name_low for k in ("eyeline", "mayuge", "lash", "brow"))
        # Narrow sclera check to explicit `sirome` so accessories borrowing `toon_eyew_lod0` keep alpha!
        is_eye_white = "sirome" in name_low
        is_eye = is_eye_iris or is_eye_white or is_eyeline_or_brow
        is_noseline = ("toon_nose" in shader_str) or ("noseline" in name_low)
        is_hair = ("hair" in shader_str) or ("toufa" in name_low) or ("kami" in name_low) or ("hair" in name_low)

        color = mat.get("color", [1.0, 1.0, 1.0, 1.0])
        r, g, b = float(color[0]), float(color[1]), float(color[2])
        overcol1 = mat.get("overcolor1", [1.0, 1.0, 1.0, 1.0])
        overcol2 = mat.get("overcolor2", [1.0, 1.0, 1.0, 1.0])
        overcol3 = mat.get("overcolor3", [1.0, 1.0, 1.0, 1.0])
        line_col = mat.get("lineColor", [0.76, 0.54, 0.52, 1.0])
        shadow_col = mat.get("shadowColor", [0.88, 0.75, 0.76, 1.0])
        sr, sg_c, sb = float(shadow_col[0]), float(shadow_col[1]), float(shadow_col[2])
        if sr + sg_c + sb < 0.35:
            sr, sg_c, sb = 0.88, 0.76, 0.78

        nip_size = float(mat.get("nipsize", 0.5))
        nip_spec = float(mat.get("nipSpecular", 0.5))
        spec_pow = float(mat.get("specularPower", 0.2))

        is_tinted = (abs(r - 1.0) > 0.02 or abs(g - 1.0) > 0.02 or abs(b - 1.0) > 0.02)
        apply_tint = is_tinted and (not is_skin) and ((r + g + b) > 0.15)

        textures = mat.get("textures", {}) or {}
        st_map = mat.get("texScaleOffset", {}) or {}

        def _tex_path(prop: str) -> str:
            rel = textures.get(prop, "")
            if not rel:
                return ""
            full = os.path.join(base_dir, rel.replace("/", os.sep))
            return full if os.path.isfile(full) else ""

        main_full = _tex_path("_MainTex")
        main_file = None

        color_attr = "baseColor" if use_std else "color"
        albedo_plug = None

        if main_full:
            main_file, _ = _create_file_node(main_full, f"{shd_name}_albedo", color_space="sRGB", scale_offset=st_map.get("_MainTex"))
            if apply_tint:
                albedo_plug = _tint_plug(f"{main_file}.outColor", [r, g, b], f"{shd_name}_tint")
            else:
                albedo_plug = f"{main_file}.outColor"

        kk_props = mat.get("kkShaderProps") or {}
        matcap_flag = float(kk_props.get("_MatCap", 0.0) or 0.0)
        matcap_full = _tex_path("_MatCap_Sampler") or _tex_path("_MatCap")
        matcap_mask_full = _tex_path("_Set_MatcapMask") or _tex_path("_MatCapMask")
        matcap_col = kk_props.get("_MatCapColor") or [1.0, 1.0, 1.0, 1.0]
        matcap_blend_add = float(kk_props.get("_Is_BlendAddToMatCap", 1.0) or 1.0)
        emissive_flag = float(kk_props.get("_EMISSIVE", 0.0) or 0.0)
        emissive_full = _tex_path("_Emissive_Tex") or _tex_path("_EmissionMap")
        emissive_col = kk_props.get("_Emissive_Color") or mat.get("emissionColor") or [0.0, 0.0, 0.0, 1.0]
        high_col = kk_props.get("_HighColor") or mat.get("specColor") or [1.0, 1.0, 1.0, 1.0]
        rim_col = kk_props.get("_RimLightColor") or [1.0, 1.0, 1.0, 1.0]

        is_dark_maintex = False
        if main_full and ("kkuts" in shader_str or matcap_full or emissive_full):
            mr, mg, mb, _ = _probe_image_rgba(main_full)
            is_dark_maintex = (mr + mg + mb) < 36.0
        matcap_active = bool(matcap_full and (matcap_flag > 0.5 or is_dark_maintex))
        matcap_plug = None
        if matcap_active:
            mc_file, _, _ = _create_matcap_uv_file_node(matcap_full, shd_name)
            matcap_plug = _tint_plug(f"{mc_file}.outColor", matcap_col[:3], f"{shd_name}_mcTint")
            if matcap_mask_full:
                mc_mask, _ = _create_file_node(matcap_mask_full, f"{shd_name}_mcMask", color_space="Raw")
                mc_mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_mcMaskMD")
                cmds.connectAttr(matcap_plug, f"{mc_mul}.input1", force=True)
                for ch in ("X", "Y", "Z"):
                    cmds.connectAttr(f"{mc_mask}.outColorR", f"{mc_mul}.input2{ch}", force=True)
                matcap_plug = f"{mc_mul}.output"
            if is_dark_maintex:
                albedo_plug = matcap_plug
            elif matcap_blend_add < 0.5 and albedo_plug:
                bc_mc = cmds.shadingNode("blendColors", asUtility=True, name=f"{shd_name}_mcMulBC")
                cmds.connectAttr(matcap_plug, f"{bc_mc}.color1", force=True)
                cmds.connectAttr(albedo_plug, f"{bc_mc}.color2", force=True)
                cmds.setAttr(f"{bc_mc}.blender", 0.45)
                albedo_plug = f"{bc_mc}.output"
        elif is_dark_maintex and ("kkuts" in shader_str):
            # Legacy export fallback (e.g. v4.5 without _MatCap_Sampler): build Fresnel crystal ramp from card colors
            c_hint = None
            for cand in (emissive_col, matcap_col, rim_col, kk_props.get("_Color2"), shadow_col):
                if cand and len(cand) >= 3 and (float(cand[0]) + float(cand[1]) + float(cand[2])) > 0.15:
                    if not (abs(cand[0] - 1.0) < 0.02 and abs(cand[1] - 1.0) < 0.02 and abs(cand[2] - 1.0) < 0.02):
                        c_hint = (float(cand[0]), float(cand[1]), float(cand[2]))
                        break
            c_core = c_hint or (0.28, 0.46, 0.85)
            c_rim = (min(1.0, c_core[0] * 0.65 + 0.35), min(1.0, c_core[1] * 0.65 + 0.35), min(1.0, c_core[2] * 0.55 + 0.45))
            c_si = cmds.shadingNode("samplerInfo", asUtility=True, name=f"{shd_name}_gemSI")
            c_rmp = cmds.shadingNode("ramp", asTexture=True, name=f"{shd_name}_gemRamp")
            cmds.setAttr(f"{c_rmp}.type", 0)
            cmds.setAttr(f"{c_rmp}.colorEntryList[0].position", 0.0)
            cmds.setAttr(f"{c_rmp}.colorEntryList[0].color", c_rim[0], c_rim[1], c_rim[2], type="double3")
            cmds.setAttr(f"{c_rmp}.colorEntryList[1].position", 0.72)
            cmds.setAttr(f"{c_rmp}.colorEntryList[1].color", c_core[0], c_core[1], c_core[2], type="double3")
            cmds.connectAttr(f"{c_si}.facingRatio", f"{c_rmp}.vCoord", force=True)
            albedo_plug = f"{c_rmp}.outColor"
            matcap_plug = albedo_plug

        # --- Multi-layer Albedo Compositing for Koikatsu Body/Face Skin & Eyes (Highlights) ---
        ot1_full = _tex_path("_overtex1") or _tex_path("_OverTex1")
        ot2_full = _tex_path("_overtex2") or _tex_path("_OverTex2")
        ot3_full = _tex_path("_overtex3") or _tex_path("_OverTex3")
        line_full = _tex_path("_LineMask") if is_body_skin else ""
        nip_alpha_plug = None
        skin_params = None
        eye_params = None

        if is_body_skin or is_face_skin:
            skin_params = cmds.createNode("network", name=f"{shd_name}_skinParams")
            if is_body_skin:
                cmds.addAttr(skin_params, longName="NippleOpacity", niceName="乳头透明度", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
                cmds.addAttr(skin_params, longName="PubicHairOpacity", niceName="阴毛透明度", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
                cmds.addAttr(skin_params, longName="SkinLineOpacity", niceName="肌肤线条", attributeType="double", min=0.0, max=1.0, defaultValue=0.22, keyable=True)
            blush_def = max(0.0, min(1.0, float(hoho_aka_rate))) if is_face_skin else 0.0
            cmds.addAttr(skin_params, longName="BlushIntensity", niceName="脸红强度", attributeType="double", min=0.0, max=1.0, defaultValue=blush_def, keyable=True)
            cmds.addAttr(skin_params, longName="SweatGloss", niceName="汗湿油光", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)

        if albedo_plug and (is_body_skin or is_face_skin or is_eye_iris):
            layers: List[Tuple[str, Optional[str], int, Optional[Tuple[float, float, float]]]] = []

            if is_body_skin and skin_params is not None:
                if ot3_full:
                    f3, _ = _create_file_node(ot3_full, f"{shd_name}_ot3", color_space="sRGB", wrap=True, scale_offset=st_map.get("_overtex3"))
                    c3 = _tint_plug(f"{f3}.outColor", overcol3, f"{shd_name}_ot3Tint")
                    layers.append((c3, f"{f3}.outAlpha", 1, None))
                    if out_uv_links is not None:
                        out_uv_links.setdefault(idx, []).append((f3, "uv4"))

                if ot2_full:
                    # Pubic hair / Underhair (_overtex2 on uv3, wrap=True to prevent out-of-bounds defaultColor=(0,0,0) alpha=1.0 darkening)
                    f2, _ = _create_file_node(ot2_full, f"{shd_name}_underhair", color_space="sRGB", wrap=True, scale_offset=st_map.get("_overtex2"))
                    c2 = _tint_plug(f"{f2}.outColor", overcol2, f"{shd_name}_uhTint")
                    a2_md = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_uhAlphaMD")
                    cmds.connectAttr(f"{f2}.outAlpha", f"{a2_md}.input1X", force=True)
                    cmds.connectAttr(f"{skin_params}.PubicHairOpacity", f"{a2_md}.input2X", force=True)
                    layers.append((c2, f"{a2_md}.outputX", 1, None))
                    if out_uv_links is not None:
                        out_uv_links.setdefault(idx, []).append((f2, "underhair"))

                if ot1_full:
                    # Nipples (_overtex1 on uv2, wrap=True to prevent out-of-bounds defaultColor=(0,0,0) alpha=1.0 darkening)
                    f1, p2d1 = _create_file_node(ot1_full, f"{shd_name}_nipple", color_space="sRGB", wrap=True)
                    nip_rep = max(0.70, min(1.08, 1.35 - 0.55 * nip_size))
                    nip_off = 0.5 * (1.0 - nip_rep)
                    cmds.setAttr(f"{p2d1}.repeatU", nip_rep)
                    cmds.setAttr(f"{p2d1}.repeatV", nip_rep)
                    cmds.setAttr(f"{p2d1}.offsetU", nip_off)
                    cmds.setAttr(f"{p2d1}.offsetV", nip_off)

                    c1 = _tint_plug(f"{f1}.outColor", overcol1, f"{shd_name}_nipTint")
                    a1_md = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_nipAlphaMD")
                    cmds.connectAttr(f"{f1}.outAlpha", f"{a1_md}.input1X", force=True)
                    cmds.connectAttr(f"{skin_params}.NippleOpacity", f"{a1_md}.input2X", force=True)
                    nip_alpha_plug = f"{a1_md}.outputX"
                    layers.append((c1, nip_alpha_plug, 1, None))
                    if out_uv_links is not None:
                        out_uv_links.setdefault(idx, []).append((f1, "nipple"))

                if line_full:
                    f_ln, _ = _create_file_node(line_full, f"{shd_name}_lineMask", color_space="Raw")
                    mean_r, _, mean_b, _ = _probe_image_rgba(line_full)
                    a_ln = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_lineAlphaMD")
                    if mean_r < 3.0 and mean_b > 5.0:
                        cmds.connectAttr(f"{f_ln}.outColorB", f"{a_ln}.input1X", force=True)
                    elif mean_r > 128.0:
                        rev_ln = cmds.shadingNode("reverse", asUtility=True, name=f"{shd_name}_lineRev")
                        cmds.connectAttr(f"{f_ln}.outColorR", f"{rev_ln}.inputX", force=True)
                        cmds.connectAttr(f"{rev_ln}.outputX", f"{a_ln}.input1X", force=True)
                    else:
                        cmds.connectAttr(f"{f_ln}.outColorR", f"{a_ln}.input1X", force=True)
                    cmds.connectAttr(f"{skin_params}.SkinLineOpacity", f"{a_ln}.input2X", force=True)
                    lr = max(0.35, min(0.85, float(line_col[0])))
                    lg = max(0.25, min(0.68, float(line_col[1])))
                    lb = max(0.25, min(0.68, float(line_col[2])))
                    layers.append(("", f"{a_ln}.outputX", 1, (lr, lg, lb)))

            elif is_face_skin and skin_params is not None:
                if ot3_full and len(overcol3) >= 4 and float(overcol3[3]) > 0.01:
                    f3, _ = _create_file_node(ot3_full, f"{shd_name}_eyeshadow", color_space="sRGB", wrap=True, scale_offset=st_map.get("_overtex3"))
                    c3 = _tint_plug(f"{f3}.outColor", overcol3, f"{shd_name}_esTint")
                    a3_md = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_esAlphaMD")
                    cmds.connectAttr(f"{f3}.outAlpha", f"{a3_md}.input1X", force=True)
                    cmds.setAttr(f"{a3_md}.input2X", float(overcol3[3]))
                    layers.append((c3, f"{a3_md}.outputX", 1, None))

                if ot2_full:
                    f2, _ = _create_file_node(ot2_full, f"{shd_name}_blush", color_space="sRGB", wrap=True, scale_offset=st_map.get("_overtex2"))
                    bcol = overcol2 if (sum(overcol2[:3]) > 0.1 and sum(overcol2[:3]) < 2.95) else [1.0, 0.58, 0.62, 1.0]
                    c2 = _tint_plug(f"{f2}.outColor", bcol, f"{shd_name}_blushTint")
                    a2_md = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_blushAlphaMD")
                    cmds.connectAttr(f"{f2}.outAlpha", f"{a2_md}.input1X", force=True)
                    cmds.connectAttr(f"{skin_params}.BlushIntensity", f"{a2_md}.input2X", force=True)
                    layers.append((c2, f"{a2_md}.outputX", 1, None))
                else:
                    a2_md = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_blushFallbackMD")
                    cmds.connectAttr(f"{skin_params}.BlushIntensity", f"{a2_md}.input1X", force=True)
                    cmds.setAttr(f"{a2_md}.input2X", 0.25)
                    layers.append(("", f"{a2_md}.outputX", 1, (1.0, 0.72, 0.74)))

            elif is_eye_iris and (ot1_full or ot2_full):
                eye_params = cmds.createNode("network", name=f"{shd_name}_eyeParams")
                cmds.addAttr(eye_params, longName="EyeHighlightOpacity", niceName="眼神光透明度", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
                cmds.addAttr(eye_params, longName="EyeHighlightOffsetU", niceName="眼神光偏移U", attributeType="double", min=-0.5, max=0.5, defaultValue=0.0, keyable=True)
                cmds.addAttr(eye_params, longName="EyeHighlightOffsetV", niceName="眼神光偏移V", attributeType="double", min=-0.5, max=0.5, defaultValue=0.0, keyable=True)

                def _wire_hl_p2d(p2d_node: str, st_key: str, tag_hl: str) -> None:
                    so = st_map.get(st_key) or [1.0, 1.0, 0.0, 0.0]
                    base_ou = float(so[2]) if len(so) >= 4 else 0.0
                    base_ov = float(so[3]) if len(so) >= 4 else 0.0
                    pma_u = cmds.shadingNode("plusMinusAverage", asUtility=True, name=f"{shd_name}_{tag_hl}_offU")
                    cmds.setAttr(f"{pma_u}.input1D[0]", base_ou)
                    cmds.connectAttr(f"{eye_params}.EyeHighlightOffsetU", f"{pma_u}.input1D[1]", force=True)
                    cmds.connectAttr(f"{pma_u}.output1D", f"{p2d_node}.offsetU", force=True)

                    pma_v = cmds.shadingNode("plusMinusAverage", asUtility=True, name=f"{shd_name}_{tag_hl}_offV")
                    cmds.setAttr(f"{pma_v}.input1D[0]", base_ov)
                    cmds.connectAttr(f"{eye_params}.EyeHighlightOffsetV", f"{pma_v}.input1D[1]", force=True)
                    cmds.connectAttr(f"{pma_v}.output1D", f"{p2d_node}.offsetV", force=True)

                if ot2_full:
                    f2, p2d2 = _create_file_node(ot2_full, f"{shd_name}_eyeHLDown", color_space="sRGB", wrap=True, scale_offset=st_map.get("_overtex2"))
                    _wire_hl_p2d(p2d2, "_overtex2", "hlD")
                    c2 = _tint_plug(f"{f2}.outColor", overcol2, f"{shd_name}_hlDownTint")
                    a2_md = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_hlDAlphaMD")
                    cmds.connectAttr(f"{f2}.outAlpha", f"{a2_md}.input1X", force=True)
                    cmds.connectAttr(f"{eye_params}.EyeHighlightOpacity", f"{a2_md}.input2X", force=True)
                    layers.append((c2, f"{a2_md}.outputX", 1, None))
                if ot1_full:
                    f1, p2d1 = _create_file_node(ot1_full, f"{shd_name}_eyeHLUp", color_space="sRGB", wrap=True, scale_offset=st_map.get("_overtex1"))
                    _wire_hl_p2d(p2d1, "_overtex1", "hlU")
                    c1 = _tint_plug(f"{f1}.outColor", overcol1, f"{shd_name}_hlUpTint")
                    a1_md = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_hlUAlphaMD")
                    cmds.connectAttr(f"{f1}.outAlpha", f"{a1_md}.input1X", force=True)
                    cmds.connectAttr(f"{eye_params}.EyeHighlightOpacity", f"{a1_md}.input2X", force=True)
                    layers.append((c1, f"{a1_md}.outputX", 1, None))

            if layers:
                # Use blendColors cascade instead of layeredTexture (VP2 OGS-safe)
                cur_plug = albedo_plug
                for li, (c_plug, a_plug, _bmode, const_rgb) in enumerate(reversed(layers)):
                    bc = cmds.shadingNode("blendColors", asUtility=True, name=f"{shd_name}_blend{li}")
                    cmds.connectAttr(cur_plug, f"{bc}.color2", force=True)
                    if c_plug:
                        cmds.connectAttr(c_plug, f"{bc}.color1", force=True)
                    elif const_rgb:
                        cmds.setAttr(f"{bc}.color1", const_rgb[0], const_rgb[1], const_rgb[2], type="double3")
                    if a_plug:
                        cmds.connectAttr(a_plug, f"{bc}.blender", force=True)
                    else:
                        cmds.setAttr(f"{bc}.blender", 1.0)
                    cur_plug = f"{bc}.output"
                albedo_plug = cur_plug

        if albedo_plug:
            cmds.connectAttr(albedo_plug, f"{shader}.{color_attr}", force=True)
        else:
            cmds.setAttr(f"{shader}.{color_attr}", r, g, b, type="double3")

        # --- Determine Transparency / Alpha Plug BEFORE Emission so Emission is 100% Alpha-Masked! ---
        is_transparent = bool(mat.get("transparent", False))
        # Guard against opaque toon_eyew_lod0 mistakenly flagged transparent in older v3.0 exports
        if is_eye_white and not _tex_path("_AlphaMask"):
            is_transparent = False
        if is_eyeline_or_brow and main_full and not is_eye_white:
            _, _, _, mean_a = _probe_image_rgba(main_full)
            if mean_a < 250.0:
                is_transparent = True

        alpha_full = "" if is_body_skin else _tex_path("_AlphaMask")
        opacity_alpha_plug = None

        if alpha_full:
            _, z_pct, s_pct = _probe_image_alpha_stats(alpha_full, channel="R")
            if z_pct >= 0.5 or s_pct >= 0.5:
                alpha_file, _ = _create_file_node(alpha_full, f"{shd_name}_alpha", color_space="Raw")
                opacity_alpha_plug = f"{alpha_file}.outColorR"
                _connect_opacity(shader, alpha_file, "outColorR", use_std)
        elif is_transparent and main_file is not None:
            # Skip connecting opacity on solid MOD clothes/hair mistakenly exported as transparent
            op_pct, _, sm_pct = _probe_image_alpha_stats(main_full, channel="A")
            if op_pct >= 98.5 and sm_pct < 0.5 and not is_eye:
                is_transparent = False
            else:
                opacity_alpha_plug = f"{main_file}.outAlpha"
                _connect_opacity(shader, main_file, "outAlpha", use_std)
        elif (not is_transparent) and main_file is not None and (not is_body_skin) and (not is_eye_white):
            # Auto-wire transparency for unflagged eye/cutout/sparse stylized overlays (e.g. Nisha
            # `mf_m_primmaterial` borrowing toon_eyew_lod0, HK416 `KKUTSeye` hitomi), WITHOUT punching
            # holes in opaque-queue clothing like Nisha `pants` (MainOpaquePlus, q=2450, random RGB).
            _, z_pct, _, dom_zrgb_pct = _probe_image_alpha_and_bg(main_full, channel="A", max_samples=16000)
            if z_pct >= 5.0:
                rq_raw = mat.get("renderQueue")
                render_q = int(rq_raw) if rq_raw is not None else -1
                cutoff_raw = mat.get("cutoff")
                kk_cutoff_raw = kk_props.get("_Cutoff")
                has_cutoff = (
                    (cutoff_raw is not None and float(cutoff_raw) > 0.0)
                    or (kk_cutoff_raw is not None and float(kk_cutoff_raw) > 0.0)
                )
                is_cutout_queue = (render_q >= 2451) and has_cutoff
                is_sparse_overlay = (z_pct > 90.0) and (dom_zrgb_pct >= 90.0)
                if is_eye_iris or is_eyeline_or_brow or is_cutout_queue or is_sparse_overlay:
                    is_transparent = True
                    opacity_alpha_plug = f"{main_file}.outAlpha"
                    _connect_opacity(shader, main_file, "outAlpha", use_std)
        elif is_noseline and main_file is None and (r + g + b) < 0.05:
            # Untextured pure-black noseline mesh card would show as solid black bar across nose -> hide cleanly
            if use_std:
                cmds.setAttr(f"{shader}.opacity", 0.0, 0.0, 0.0, type="double3")
            else:
                cmds.setAttr(f"{shader}.transparency", 1.0, 1.0, 1.0, type="double3")

        # --- Configure Koikatsu Anime Surface Shading ---
        if is_anime:
            if is_eye_iris:
                cmds.setAttr(f"{shader}.base", 0.52)
                cmds.setAttr(f"{shader}.specular", 0.30)
                cmds.setAttr(f"{shader}.specularRoughness", 0.14)
                cmds.setAttr(f"{shader}.coat", 0.35)
                cmds.setAttr(f"{shader}.coatRoughness", 0.08)
                emit_weight = 0.58
                if eye_params is not None:
                    sr_eye = cmds.shadingNode("setRange", asUtility=True, name=f"{shd_name}_eyeGlowSR")
                    cmds.setAttr(f"{sr_eye}.oldMinX", 0.0); cmds.setAttr(f"{sr_eye}.oldMaxX", 1.0)
                    cmds.setAttr(f"{sr_eye}.minX", 0.04); cmds.setAttr(f"{sr_eye}.maxX", 0.35)
                    cmds.setAttr(f"{sr_eye}.oldMinY", 0.0); cmds.setAttr(f"{sr_eye}.oldMaxY", 1.0)
                    cmds.setAttr(f"{sr_eye}.minY", 0.26); cmds.setAttr(f"{sr_eye}.maxY", 0.58)
                    cmds.connectAttr(f"{eye_params}.EyeHighlightOpacity", f"{sr_eye}.valueX", force=True)
                    cmds.connectAttr(f"{eye_params}.EyeHighlightOpacity", f"{sr_eye}.valueY", force=True)
                    cmds.connectAttr(f"{sr_eye}.outValueX", f"{shader}.coat", force=True)
                    cmds.connectAttr(f"{sr_eye}.outValueY", f"{shader}.emission", force=True)
            elif is_eye:
                cmds.setAttr(f"{shader}.base", 0.65)
                cmds.setAttr(f"{shader}.specular", 0.12)
                cmds.setAttr(f"{shader}.specularRoughness", 0.35)
                emit_weight = 0.42
            elif is_skin:
                # Bright, luminous, silky Koikatsu anime skin (VP2-safe: NO dark VP2 SSS and NO broken DXT5nm bump2d!)
                base_rough = max(0.34, min(0.50, 0.45 - 0.12 * spec_pow))
                base_coat = (0.06 + 0.08 * max(0.0, min(1.0, nip_spec))) if is_body_skin else 0.04
                cmds.setAttr(f"{shader}.base", 0.88)
                cmds.setAttr(f"{shader}.diffuseRoughness", 0.0)
                cmds.setAttr(f"{shader}.specular", 0.16)
                cmds.setAttr(f"{shader}.specularRoughness", base_rough)
                cmds.setAttr(f"{shader}.subsurface", 0.0)
                cmds.setAttr(f"{shader}.coat", base_coat)
                cmds.setAttr(f"{shader}.coatRoughness", 0.32)
                emit_weight = 0.40
                if skin_params is not None:
                    sr_sw = cmds.shadingNode("setRange", asUtility=True, name=f"{shd_name}_sweatSR")
                    cmds.setAttr(f"{sr_sw}.oldMin", 0.0, 0.0, 0.0, type="double3")
                    cmds.setAttr(f"{sr_sw}.oldMax", 1.0, 1.0, 1.0, type="double3")
                    cmds.setAttr(f"{sr_sw}.min", base_rough, base_coat, 0.32, type="double3")
                    cmds.setAttr(f"{sr_sw}.max", 0.14, 0.68, 0.08, type="double3")
                    for ax in ("X", "Y", "Z"):
                        cmds.connectAttr(f"{skin_params}.SweatGloss", f"{sr_sw}.value{ax}", force=True)
                    cmds.connectAttr(f"{sr_sw}.outValueX", f"{shader}.specularRoughness", force=True)
                    cmds.connectAttr(f"{sr_sw}.outValueY", f"{shader}.coat", force=True)
                    cmds.connectAttr(f"{sr_sw}.outValueZ", f"{shader}.coatRoughness", force=True)
            elif is_hair:
                cmds.setAttr(f"{shader}.base", 0.72)
                cmds.setAttr(f"{shader}.specular", 0.18)
                cmds.setAttr(f"{shader}.specularRoughness", 0.32)
                emit_weight = 0.30
            elif is_dark_maintex and matcap_plug is not None:
                cmds.setAttr(f"{shader}.base", 0.60)
                cmds.setAttr(f"{shader}.specular", 0.78)
                cmds.setAttr(f"{shader}.specularRoughness", 0.12)
                cmds.setAttr(f"{shader}.coat", 0.85)
                cmds.setAttr(f"{shader}.coatRoughness", 0.06)
                if sum(float(x) for x in high_col[:3]) > 0.05:
                    cmds.setAttr(f"{shader}.specularColor", float(high_col[0]), float(high_col[1]), float(high_col[2]), type="double3")
                emit_weight = 0.75
            else:
                cmds.setAttr(f"{shader}.base", 0.74)
                cmds.setAttr(f"{shader}.specular", 0.08)
                cmds.setAttr(f"{shader}.specularRoughness", 0.58)
                emit_weight = 0.28

            if not cmds.listConnections(f"{shader}.emission", s=True, d=False):
                cmds.setAttr(f"{shader}.emission", emit_weight)
            emit_rgb_plug = None
            if albedo_plug:
                if is_skin:
                    # Warm peach facingRatio rim/shadow tint (gives authentic Koikatsu studio skin glow!)
                    si = cmds.shadingNode("samplerInfo", asUtility=True, name=f"{shd_name}_rimSI")
                    rmp = cmds.shadingNode("ramp", asTexture=True, name=f"{shd_name}_skinRimRamp")
                    cmds.setAttr(f"{rmp}.type", 0)  # V ramp
                    cmds.setAttr(f"{rmp}.colorEntryList[0].position", 0.0)
                    cmds.setAttr(f"{rmp}.colorEntryList[0].color", 1.0, 0.86, 0.84, type="double3")  # grazing peach rim
                    cmds.setAttr(f"{rmp}.colorEntryList[1].position", 0.55)
                    cmds.setAttr(f"{rmp}.colorEntryList[1].color", max(0.76, sr), max(0.68, sg_c), max(0.66, sb), type="double3")
                    cmds.connectAttr(f"{si}.facingRatio", f"{rmp}.vCoord", force=True)

                    em_mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_animeFill")
                    cmds.connectAttr(albedo_plug, f"{em_mul}.input1", force=True)
                    cmds.connectAttr(f"{rmp}.outColor", f"{em_mul}.input2", force=True)
                    emit_rgb_plug = f"{em_mul}.output"
                else:
                    em_mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_animeFill")
                    cmds.connectAttr(albedo_plug, f"{em_mul}.input1", force=True)
                    cmds.setAttr(f"{em_mul}.input2", max(0.68, sr), max(0.68, sg_c), max(0.68, sb), type="double3")
                    emit_rgb_plug = f"{em_mul}.output"

                if matcap_plug is not None and not is_dark_maintex and matcap_blend_add >= 0.5:
                    mc_sc = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_mcAddScale")
                    cmds.connectAttr(matcap_plug, f"{mc_sc}.input1", force=True)
                    cmds.setAttr(f"{mc_sc}.input2", 0.45, 0.45, 0.45, type="double3")
                    pma_mc = cmds.shadingNode("plusMinusAverage", asUtility=True, name=f"{shd_name}_mcAddSum")
                    cmds.setAttr(f"{pma_mc}.operation", 1)
                    cmds.connectAttr(emit_rgb_plug, f"{pma_mc}.input3D[0]", force=True)
                    cmds.connectAttr(f"{mc_sc}.output", f"{pma_mc}.input3D[1]", force=True)
                    emit_rgb_plug = f"{pma_mc}.output3D"

                # CRITICAL: Mask emissionColor by alpha on ALL transparent shaders so Viewport 2.0
                # NEVER renders bright opaque squares over eyes / lace / tears!
                if opacity_alpha_plug:
                    em_mask = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_emitAlphaMask")
                    cmds.connectAttr(emit_rgb_plug, f"{em_mask}.input1", force=True)
                    for ch in ("X", "Y", "Z"):
                        cmds.connectAttr(opacity_alpha_plug, f"{em_mask}.input2{ch}", force=True)
                    emit_rgb_plug = f"{em_mask}.output"

                cmds.connectAttr(emit_rgb_plug, f"{shader}.emissionColor", force=True)
            else:
                cmds.setAttr(f"{shader}.emissionColor", r * sr, g * sg_c, b * sb, type="double3")
        elif use_std:
            cmds.setAttr(f"{shader}.base", 1.0)
            cmds.setAttr(f"{shader}.specular", 0.12)
            cmds.setAttr(f"{shader}.specularRoughness", 0.55)
        else:
            cmds.setAttr(f"{shader}.ambientColor", 0.25, 0.25, 0.25, type="double3")

        # NOTE: Do NOT feed Unity DXT5nm _NormalMap.outAlpha into bump2d(bumpInterp=1) on anime skin!
        # Unity's DXT5nm stores X in Alpha and Y in Green (with B=0.25), and feeding scalar outAlpha into
        # Tangent Space bump2d bends every body normal ~90 deg sideways -> pitch-black skin in Maya Viewport 2.0!

        _store_kk_material_metadata(
            shader, mat, base_dir, (sr, sg_c, sb),
            matcap_enabled=matcap_active,
            matcap_path=matcap_full,
            matcap_mask_path=matcap_mask_full,
            matcap_col=matcap_col,
            matcap_blend_add=matcap_blend_add,
            is_dark_maintex=is_dark_maintex,
            emissive_path=emissive_full,
            emissive_col=emissive_col,
            rim_col=rim_col,
            high_col=high_col,
        )

        sg_map[idx] = sg
        shader_map[idx] = shader

    return sg_map, shader_map


def _store_kk_material_metadata(
    shader: str,
    mat: dict,
    base_dir: str,
    shadow_rgb: Tuple[float, float, float],
    matcap_enabled: bool = False,
    matcap_path: str = "",
    matcap_mask_path: str = "",
    matcap_col: Optional[List[float]] = None,
    matcap_blend_add: float = 1.0,
    is_dark_maintex: bool = False,
    emissive_path: str = "",
    emissive_col: Optional[List[float]] = None,
    rim_col: Optional[List[float]] = None,
    high_col: Optional[List[float]] = None,
) -> None:
    """Persist original Koikatsu shader/PBR properties on the shader node for auto Arnold profiling.

    Forward-compatible with future exporter fields: `metallic`, `smoothness`,
    `textures._MetallicGlossMap`, and `textures._SpecGlossMap`.
    """
    spec_col = mat.get("specColor", [1.0, 1.0, 1.0, 1.0]) or [1.0, 1.0, 1.0]
    textures = mat.get("textures", {}) or {}

    def _add_str(attr: str, val: str) -> None:
        if not cmds.attributeQuery(attr, node=shader, exists=True):
            cmds.addAttr(shader, longName=attr, dataType="string")
        cmds.setAttr(f"{shader}.{attr}", str(val or ""), type="string")

    def _add_dbl(attr: str, val: float) -> None:
        if not cmds.attributeQuery(attr, node=shader, exists=True):
            cmds.addAttr(shader, longName=attr, attributeType="double", defaultValue=float(val))
        cmds.setAttr(f"{shader}.{attr}", float(val))

    def _add_rgb(attr: str, rgb: Tuple[float, float, float]) -> None:
        if not cmds.attributeQuery(attr, node=shader, exists=True):
            cmds.addAttr(shader, longName=attr, usedAsColor=True, attributeType="float3")
            for ch in ("R", "G", "B"):
                cmds.addAttr(shader, longName=f"{attr}{ch}", attributeType="float", parent=attr)
        cmds.setAttr(f"{shader}.{attr}", float(rgb[0]), float(rgb[1]), float(rgb[2]), type="float3")

    def _resolve_tex(key: str) -> str:
        rel = textures.get(key, "")
        if not rel:
            return ""
        full = os.path.join(base_dir, rel.replace("/", os.sep))
        return full.replace("\\", "/") if os.path.isfile(full) else ""

    _add_str("kkShader", str(mat.get("shader", "")))
    _add_dbl("kkSpecularPower", float(mat.get("specularPower", 0.2)))
    _add_dbl("kkGloss", float(mat.get("gloss", 0.5)))
    _add_dbl("kkRimPower", float(mat.get("rimPower", 0.0)))
    _add_rgb("kkShadowColor", shadow_rgb)
    _add_rgb("kkSpecColor", (float(spec_col[0]), float(spec_col[1]), float(spec_col[2])))
    _add_dbl("kkMetallic", float(mat["metallic"]) if mat.get("metallic") is not None else -1.0)
    _add_dbl("kkSmoothness", float(mat["smoothness"]) if mat.get("smoothness") is not None else -1.0)
    _add_str("kkMetallicMapPath", _resolve_tex("_MetallicGlossMap"))
    _add_str("kkSpecGlossMapPath", _resolve_tex("_SpecGlossMap"))
    _add_dbl("kkMatCapEnabled", 1.0 if matcap_enabled else 0.0)
    _add_str("kkMatCapMapPath", matcap_path.replace("\\", "/") if matcap_path else "")
    _add_str("kkMatCapMaskPath", matcap_mask_path.replace("\\", "/") if matcap_mask_path else "")
    mc_c = matcap_col or [1.0, 1.0, 1.0]
    _add_rgb("kkMatCapColor", (float(mc_c[0]), float(mc_c[1]), float(mc_c[2])))
    _add_dbl("kkMatCapBlendAdd", float(matcap_blend_add))
    _add_dbl("kkDarkMainTex", 1.0 if is_dark_maintex else 0.0)
    _add_str("kkEmissiveMapPath", emissive_path.replace("\\", "/") if emissive_path else "")
    em_c = emissive_col or [0.0, 0.0, 0.0]
    _add_rgb("kkEmissiveColor", (float(em_c[0]), float(em_c[1]), float(em_c[2])))
    rm_c = rim_col or [1.0, 1.0, 1.0]
    _add_rgb("kkRimLightColor", (float(rm_c[0]), float(rm_c[1]), float(rm_c[2])))
    hi_c = high_col or [1.0, 1.0, 1.0]
    _add_rgb("kkHighColor", (float(hi_c[0]), float(hi_c[1]), float(hi_c[2])))


def _connect_opacity(shader: str, file_node: str, channel: str, use_std: bool) -> None:
    if use_std:
        cmds.connectAttr(f"{file_node}.{channel}", f"{shader}.opacityR", force=True)
        cmds.connectAttr(f"{file_node}.{channel}", f"{shader}.opacityG", force=True)
        cmds.connectAttr(f"{file_node}.{channel}", f"{shader}.opacityB", force=True)
    else:
        rev = cmds.shadingNode("reverse", asUtility=True, name=f"{shader}_alphaRev")
        cmds.connectAttr(f"{file_node}.{channel}", f"{rev}.inputX", force=True)
        cmds.connectAttr(f"{rev}.outputX", f"{shader}.transparencyR", force=True)
        cmds.connectAttr(f"{rev}.outputX", f"{shader}.transparencyG", force=True)
        cmds.connectAttr(f"{rev}.outputX", f"{shader}.transparencyB", force=True)


def wire_body_alpha_mask_switcher(
    body_shaders: List[str],
    outfit_masks: List[Tuple[int, str]],
    base_dir: str,
    outfit_ctrl: str,
    prefix: str,
    has_lower_garments: bool = True,
) -> Optional[str]:
    """Wire per-outfit body alpha masks using 100% Viewport 2.0 GPU-native `blendColors` nodes!

    CRITICAL: Never route `file` textures through `choice` nodes into `standardSurface.opacity`,
    because `choice` has NO Viewport 2.0 hardware shader fragment and collapses opacity to (0, 0, 0)!
    Using `blendColors` (GPU-native) with scalar `blender` uniforms guarantees crisp per-pixel
    GPU mask evaluation in Viewport 2.0 & Arnold across all 3 modes:
    - Off (0):     blender = 0.0 -> (1, 1, 1) 100% solid nude skin
    - Auto (1):    blender = 1.0 when Top > 0 OR Bra > 0 (anti-clip mask); 0.0 when nude -> (1, 1, 1) solid!
    - ForceOn (2): blender = 1.0 -> always applies active slot's anti-clip mask
    """
    if not body_shaders or not outfit_masks:
        return None

    valid_masks: List[Tuple[int, str]] = []
    for sel_idx, rel in outfit_masks:
        full = os.path.join(base_dir, rel.replace("/", os.sep)) if rel else ""
        if full and os.path.isfile(full):
            valid_masks.append((sel_idx, full))

    if not valid_masks:
        return None

    # 1. Cascade per-slot alpha mask textures through VP2-native `blendColors` (grayscale from Red channel!)
    slot_mask_rgb_plug: Optional[str] = None
    for sel_idx, full_path in valid_masks:
        fnode, _ = _create_file_node(full_path, f"{prefix}_bodyMask_{sel_idx}", color_space="Raw")
        bc_slot = cmds.shadingNode("blendColors", asUtility=True, name=sanitize_maya_name(f"{prefix}_bodyMaskSlot_{sel_idx}_bc"))
        # Koikatsu _AlphaMask stores the primary mask in Red (Blue is 0!) -> fan R to R/G/B for true grayscale opacity
        cmds.connectAttr(f"{fnode}.outColorR", f"{bc_slot}.color1R", force=True)
        cmds.connectAttr(f"{fnode}.outColorR", f"{bc_slot}.color1G", force=True)
        cmds.connectAttr(f"{fnode}.outColorR", f"{bc_slot}.color1B", force=True)
        if slot_mask_rgb_plug:
            cmds.connectAttr(slot_mask_rgb_plug, f"{bc_slot}.color2", force=True)
        else:
            cmds.setAttr(f"{bc_slot}.color2", 1.0, 1.0, 1.0, type="double3")

        slot_eq = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_bodyMaskSlot_{sel_idx}_eq"))
        cmds.setAttr(f"{slot_eq}.operation", 0)  # Equal
        cmds.setAttr(f"{slot_eq}.secondTerm", sel_idx)
        cmds.setAttr(f"{slot_eq}.colorIfTrueR", 1.0)
        cmds.setAttr(f"{slot_eq}.colorIfFalseR", 0.0)
        cmds.connectAttr(f"{outfit_ctrl}.OutfitSlot", f"{slot_eq}.firstTerm", force=True)
        cmds.connectAttr(f"{slot_eq}.outColorR", f"{bc_slot}.blender", force=True)
        slot_mask_rgb_plug = f"{bc_slot}.output"

    # 2. Pure scalar DG weight `use_mask` in {0.0, 1.0}:
    #    Off (0) -> 0.0
    #    Auto (1) -> ONLY when upper (Top/Bra) is On(2) AND lower (Bottom/Shorts, if present) is On(2)!
    #                Removing Bottom/Shorts immediately restores 100% solid opaque lower body!
    #    ForceOn (2) -> 1.0
    dressed_sum = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_upperDressedSum"))
    idx_in = 0
    for attr in ("Top", "Bra"):
        if cmds.attributeQuery(attr, node=outfit_ctrl, exists=True):
            c_on = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_mask{attr}OnCond"))
            cmds.setAttr(f"{c_on}.operation", 0)  # Equal 2 (On ONLY, NOT Half=1!)
            cmds.setAttr(f"{c_on}.secondTerm", 2.0)
            cmds.setAttr(f"{c_on}.colorIfTrueR", 1.0)
            cmds.setAttr(f"{c_on}.colorIfFalseR", 0.0)
            cmds.connectAttr(f"{outfit_ctrl}.{attr}", f"{c_on}.firstTerm", force=True)
            cmds.connectAttr(f"{c_on}.outColorR", f"{dressed_sum}.input1D[{idx_in}]", force=True)
            idx_in += 1

    is_upper = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_BodyAlphaMask_isUpper"))
    cmds.setAttr(f"{is_upper}.operation", 2)  # Greater Than 0
    cmds.setAttr(f"{is_upper}.secondTerm", 0.0)
    cmds.setAttr(f"{is_upper}.colorIfTrueR", 1.0)
    cmds.setAttr(f"{is_upper}.colorIfFalseR", 0.0)
    cmds.connectAttr(f"{dressed_sum}.output1D", f"{is_upper}.firstTerm", force=True)

    if has_lower_garments:
        lower_sum = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_lowerDressedSum"))
        l_in = 0
        for attr in ("Bottom", "Shorts"):
            if cmds.attributeQuery(attr, node=outfit_ctrl, exists=True):
                c_on = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_mask{attr}OnCond"))
                cmds.setAttr(f"{c_on}.operation", 0)
                cmds.setAttr(f"{c_on}.secondTerm", 2.0)
                cmds.setAttr(f"{c_on}.colorIfTrueR", 1.0)
                cmds.setAttr(f"{c_on}.colorIfFalseR", 0.0)
                cmds.connectAttr(f"{outfit_ctrl}.{attr}", f"{c_on}.firstTerm", force=True)
                cmds.connectAttr(f"{c_on}.outColorR", f"{lower_sum}.input1D[{l_in}]", force=True)
                l_in += 1
        is_lower = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_BodyAlphaMask_isLower"))
        cmds.setAttr(f"{is_lower}.operation", 2)
        cmds.setAttr(f"{is_lower}.secondTerm", 0.0)
        cmds.setAttr(f"{is_lower}.colorIfTrueR", 1.0)
        cmds.setAttr(f"{is_lower}.colorIfFalseR", 0.0)
        cmds.connectAttr(f"{lower_sum}.output1D", f"{is_lower}.firstTerm", force=True)

        is_dressed = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_BodyAlphaMask_isDressed"))
        cmds.connectAttr(f"{is_upper}.outColorR", f"{is_dressed}.input1X", force=True)
        cmds.connectAttr(f"{is_lower}.outColorR", f"{is_dressed}.input2X", force=True)
        dressed_plug = f"{is_dressed}.outputX"
    else:
        dressed_plug = f"{is_upper}.outColorR"

    is_auto = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_BodyAlphaMask_autoGate"))
    cmds.setAttr(f"{is_auto}.operation", 0)  # Equal 1 (Auto)
    cmds.setAttr(f"{is_auto}.secondTerm", 1.0)
    cmds.setAttr(f"{is_auto}.colorIfFalseR", 0.0)
    cmds.connectAttr(f"{outfit_ctrl}.BodyAlphaMask", f"{is_auto}.firstTerm", force=True)
    cmds.connectAttr(dressed_plug, f"{is_auto}.colorIfTrueR", force=True)

    is_force = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_BodyAlphaMask_forceGate"))
    cmds.setAttr(f"{is_force}.operation", 0)  # Equal 2 (ForceOn)
    cmds.setAttr(f"{is_force}.secondTerm", 2.0)
    cmds.setAttr(f"{is_force}.colorIfTrueR", 1.0)
    cmds.setAttr(f"{is_force}.colorIfFalseR", 0.0)
    cmds.connectAttr(f"{outfit_ctrl}.BodyAlphaMask", f"{is_force}.firstTerm", force=True)

    use_mask_sum = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_BodyAlphaMask_weight"))
    cmds.connectAttr(f"{is_auto}.outColorR", f"{use_mask_sum}.input1D[0]", force=True)
    cmds.connectAttr(f"{is_force}.outColorR", f"{use_mask_sum}.input1D[1]", force=True)

    # 3. Final VP2-native `blendColors`: blender=1 -> active slot mask, blender=0 -> pure white (1,1,1) solid!
    final_bc = cmds.shadingNode("blendColors", asUtility=True, name=sanitize_maya_name(f"{prefix}_BodyAlphaMask_finalBC"))
    cmds.connectAttr(slot_mask_rgb_plug, f"{final_bc}.color1", force=True)
    cmds.setAttr(f"{final_bc}.color2", 1.0, 1.0, 1.0, type="double3")
    cmds.connectAttr(f"{use_mask_sum}.output1D", f"{final_bc}.blender", force=True)

    for shd in body_shaders:
        use_std = cmds.nodeType(shd) == "standardSurface"
        if use_std:
            # Compound float3 connection -> compiles cleanly in Maya Viewport 2.0!
            cmds.connectAttr(f"{final_bc}.output", f"{shd}.opacity", force=True)
            # Also multiply emissionColor by final_bc.output so masked-out nipple pixels NEVER ghost-glow under clothes!
            em_in = cmds.listConnections(f"{shd}.emissionColor", s=True, d=False, p=True) or []
            if em_in:
                em_mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=sanitize_maya_name(f"{shd}_bodyEmitMask"))
                cmds.connectAttr(em_in[0], f"{em_mul}.input1", force=True)
                cmds.connectAttr(f"{final_bc}.output", f"{em_mul}.input2", force=True)
                cmds.connectAttr(f"{em_mul}.output", f"{shd}.emissionColor", force=True)
        else:
            rev = cmds.shadingNode("reverse", asUtility=True, name=f"{shd}_bodyMaskRev")
            cmds.connectAttr(f"{final_bc}.output", f"{rev}.input", force=True)
            cmds.connectAttr(f"{rev}.output", f"{shd}.transparency", force=True)

        # Ensure Arnold evaluates BodyAlphaMask transparency on shadow rays (no-op if mtoa unloaded).
        for sg in cmds.listConnections(f"{shd}.outColor", s=False, d=True, type="shadingEngine") or []:
            for member in cmds.sets(sg, q=True) or []:
                base = member.split(".f[")[0]
                if not cmds.objExists(base):
                    continue
                shapes = [base] if cmds.nodeType(base) == "mesh" else (cmds.listRelatives(base, shapes=True, fullPath=True) or [])
                for shp in shapes:
                    if cmds.nodeType(shp) == "mesh" and cmds.attributeQuery("aiOpaque", node=shp, exists=True):
                        try:
                            cmds.setAttr(f"{shp}.aiOpaque", 0)
                        except Exception:
                            pass

    return final_bc


def switch_skin_render_preset(prefix: Optional[str] = None, mode: str = "arnold") -> int:
    """Switch skin standardSurface shaders between 'arnold' (SSS render) and 'vp2' (fast preview)."""
    count = 0
    is_arnold = (mode or "").lower() == "arnold"
    for shd in cmds.ls(type="standardSurface") or []:
        if prefix and not shd.startswith(f"{prefix}_"):
            continue
        low = shd.lower()
        if not any(k in low for k in ("cf_m_body", "cf_m_face", "cm_m_body", "cm_m_face")):
            continue
        try:
            if is_arnold:
                cmds.setAttr(f"{shd}.subsurface", 0.28)
                cmds.setAttr(f"{shd}.subsurfaceColor", 1.0, 0.72, 0.62, type="double3")
                cmds.setAttr(f"{shd}.subsurfaceRadius", 1.0, 0.35, 0.20, type="double3")
                cmds.setAttr(f"{shd}.subsurfaceScale", 0.6)
                cmds.setAttr(f"{shd}.emission", 0.05)
            else:
                cmds.setAttr(f"{shd}.subsurface", 0.0)
                cmds.setAttr(f"{shd}.emission", 0.40)
                cmds.setAttr(f"{shd}.base", 0.88)
            count += 1
        except Exception:
            pass
    return count
