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


def setup_anime_viewport(transparency_algo: int = 3, transparency_quality: float = 1.0) -> None:
    """Configure Maya Viewport 2.0 for crisp anime rendering (Depth Peeling + Textured)."""
    try:
        if cmds.objExists("hardwareRenderingGlobals"):
            cmds.setAttr("hardwareRenderingGlobals.transparencyAlgorithm", int(transparency_algo))
            if cmds.attributeQuery("transparencyQuality", node="hardwareRenderingGlobals", exists=True):
                cmds.setAttr("hardwareRenderingGlobals.transparencyQuality", max(0.0, min(1.0, float(transparency_quality))))
            cmds.setAttr("hardwareRenderingGlobals.multiSampleEnable", 1)
            if cmds.attributeQuery("lineAAEnable", node="hardwareRenderingGlobals", exists=True):
                cmds.setAttr("hardwareRenderingGlobals.lineAAEnable", 1)
    except Exception:
        pass
    try:
        for panel in cmds.getPanel(type="modelPanel") or []:
            cmds.modelEditor(panel, edit=True, displayAppearance="smoothShaded", displayTextures=True)
    except Exception:
        pass


EYE_OVERLAY_ROLES: Tuple[str, ...] = ("kage", "eyeline", "eyelash", "mayuge", "namida")

EYE_OVERLAY_SORT_CONTRACT: Dict[str, Dict[str, object]] = {
    "sirome": {"sort_order": 10, "alpha_mode": "opaque", "filter_type": 3, "filter_size": 1.0, "casts_shadows": True, "receive_shadows": False, "outline_exclude": True},
    "hitomi": {"sort_order": 20, "alpha_mode": "blend", "filter_type": 1, "filter_size": 0.35, "casts_shadows": False, "receive_shadows": False, "outline_exclude": True},
    "kage": {"sort_order": 30, "alpha_mode": "blend", "filter_type": 1, "filter_size": 0.35, "casts_shadows": False, "receive_shadows": False, "outline_exclude": True},
    "noseline": {"sort_order": 35, "alpha_mode": "blend", "filter_type": 1, "filter_size": 0.25, "casts_shadows": False, "receive_shadows": False, "outline_exclude": True},
    "eyeline": {"sort_order": 40, "alpha_mode": "cutout_soft", "filter_type": 1, "filter_size": 0.25, "casts_shadows": False, "receive_shadows": False, "outline_exclude": True},
    "eyelash": {"sort_order": 50, "alpha_mode": "cutout_soft", "filter_type": 1, "filter_size": 0.25, "casts_shadows": False, "receive_shadows": False, "outline_exclude": True},
    "mayuge": {"sort_order": 60, "alpha_mode": "cutout_soft", "filter_type": 1, "filter_size": 0.25, "casts_shadows": False, "receive_shadows": False, "outline_exclude": True},
    "gageye": {"sort_order": 65, "alpha_mode": "blend", "filter_type": 1, "filter_size": 0.35, "casts_shadows": False, "receive_shadows": False, "outline_exclude": True},
    "namida": {"sort_order": 70, "alpha_mode": "blend", "filter_type": 1, "filter_size": 0.35, "casts_shadows": False, "receive_shadows": False, "outline_exclude": True},
}

_KNOWN_STANDARD_SHADER_PREFIXES: Tuple[str, ...] = (
    "shader forge/",
    "xukmi/",
    "kkuts",
    "koikatsu",
    "standard",
    "unlit",
    "unity",
    "universal render pipeline/",
    "urp/",
    "sprites/",
)

_BAKED_TEX_SLOTS: Tuple[str, ...] = (
    "_BakedMainTex",
    "_VP2MainTex",
    "_BakedAlbedo",
    "bakedMainTex",
    "vp2MainTex",
    "bakedAlbedo",
    "_CompositeTex",
)

_LAST_FALLBACK_LEDGER: List[dict] = []


def get_eye_overlay_sort_contract() -> Dict[str, Dict[str, object]]:
    """Return a copy of the eye-overlay back-to-front sorting & shadow contract."""
    return {k: dict(v) for k, v in EYE_OVERLAY_SORT_CONTRACT.items()}


def get_last_fallback_ledger() -> List[dict]:
    """Return a copy of the fallback ledger recorded by the latest `build_materials` call."""
    out: List[dict] = []
    for item in _LAST_FALLBACK_LEDGER:
        cp = dict(item)
        if isinstance(cp.get("detail"), dict):
            cp["detail"] = dict(cp["detail"])
        out.append(cp)
    return out


_VALID_ALPHA_MODES: Tuple[str, ...] = ("opaque", "cutout_soft", "mask", "blend")

_FALLBACK_CODE_SPECS: Dict[str, Tuple[str, str, str]] = {
    "nonstandard_shader": ("MAT_NONSTANDARD_SHADER", "warn", "非标 Mod Shader，已自动回退为主贴图与透明通道基础显示"),
    "missing_texture_file": ("MAT_MISSING_TEXTURE_FILE", "warn", "清单声明的贴图文件在磁盘上缺失"),
    "missing_maintex": ("MAT_MISSING_MAINTEX", "info", "材质缺少主贴图（_MainTex）"),
    "corrupt_texture": ("MAT_CORRUPT_TEXTURE", "warn", "贴图文件损坏或无法解码"),
    "missing_alpha_channel": ("MAT_MISSING_ALPHA", "warn", "期望透明但贴图不含有效 Alpha 通道"),
    "invalid_textures_slot": ("MAT_INVALID_SLOT_TYPE", "warn", "材质 textures 槽位字段类型异常"),
    "build_exception": ("MAT_BUILD_EXCEPTION", "error", "单材质构建异常，已启用隔离兜底材质防止中断导入"),
}


def _resolve_alpha_mask_slot(textures: dict, base_dir: str, is_body_skin: bool) -> Tuple[str, str]:
    if is_body_skin or not isinstance(textures, dict):
        return "", ""
    for slot in ("_AlphaMask", "_AlphaTex"):
        rel = textures.get(slot, "")
        if isinstance(rel, str) and rel:
            full = os.path.join(base_dir, rel.replace("/", os.sep))
            if os.path.isfile(full):
                return slot, full
    return "", ""


def _inspect_tex_alpha_meta(mat: dict, slot: str) -> Tuple[Optional[bool], str]:
    """Return `(has_non_opaque_alpha_or_None, alpha_channel)` from v5.0.0 `texMeta` / `alphaTextureSlots`."""
    if not slot:
        return None, "none"
    tex_meta = mat.get("texMeta")
    slot_meta = tex_meta.get(slot) if isinstance(tex_meta, dict) else None

    channel = ""
    if isinstance(slot_meta, dict):
        ac = str(slot_meta.get("alphaChannel") or "").strip()
        if ac in ("R", "A", "none"):
            channel = ac
        elif str(slot_meta.get("channelPacking") or "").strip() == "R_mask":
            channel = "R"
    if not channel:
        channel = "R" if slot in ("_AlphaMask", "_AlphaTex") else "A"

    if isinstance(slot_meta, dict):
        if isinstance(slot_meta.get("hasNonOpaqueAlpha"), bool):
            return bool(slot_meta["hasNonOpaqueAlpha"]), channel
        if channel == "none":
            return False, "none"
        if channel == "R" and slot_meta.get("minMaskR") is not None:
            return int(slot_meta["minMaskR"]) < 254, "R"
        if channel == "A":
            if slot_meta.get("hasAlphaChannel") is False:
                return False, "A"
            if slot_meta.get("minAlpha") is not None:
                return int(slot_meta["minAlpha"]) < 254, "A"

    alpha_slots = mat.get("alphaTextureSlots")
    if isinstance(alpha_slots, list):
        return (slot in alpha_slots), channel
    return None, channel


def _resolve_cutoff_ref(mat: dict, kk_props: dict) -> float:
    atr = _safe_float(mat.get("alphaTestRef", -1.0), -1.0)
    if atr > 0.0:
        return atr
    cut = _safe_float(mat.get("cutoff", -1.0), -1.0)
    if cut > 0.0:
        return cut
    kk_cut = _safe_float(kk_props.get("_Cutoff", -1.0), -1.0)
    return kk_cut if kk_cut > 0.0 else 0.5


def _file_alpha_plug(fnode: str, channel: str) -> str:
    return f"{fnode}.outColorR" if channel == "R" else f"{fnode}.outAlpha"


def _is_zero_byte_file(full_path: str) -> bool:
    try:
        return bool(full_path) and os.path.isfile(full_path) and os.path.getsize(full_path) == 0
    except Exception:
        return False


def _strip_instance_suffix(name: str) -> str:
    return re.sub(r"(?:\s*\(instance\))+", "", str(name or ""), flags=re.I).strip(" _")


def _safe_float(val: object, default: float = 0.0) -> float:
    try:
        return float(val)
    except Exception:
        return float(default)


def _safe_rgba(val: object, default: Tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)) -> List[float]:
    if isinstance(val, (list, tuple)) and len(val) >= 3:
        try:
            r = float(val[0])
            g = float(val[1])
            b = float(val[2])
            a = float(val[3]) if len(val) >= 4 else float(default[3])
            return [r, g, b, a]
        except Exception:
            pass
    return [float(default[0]), float(default[1]), float(default[2]), float(default[3])]


def _shader_matches_prefix(node_name: str, prefix: Optional[str]) -> bool:
    if not prefix:
        return True
    if prefix.endswith(":"):
        return node_name.startswith(prefix)
    if ":" in prefix:
        return node_name.startswith(f"{prefix}_") or node_name.startswith(f"{prefix}:")
    if not node_name.startswith(f"{prefix}_"):
        return False
    return not bool(re.match(rf"^{re.escape(prefix)}_\d+_\d{{3}}_", node_name))


def _classify_eye_overlay_role(raw_name: str, shader_str: str, mat: dict) -> str:
    explicit = str(mat.get("overlayRole") or "").strip().lower()
    if explicit in EYE_OVERLAY_SORT_CONTRACT:
        return explicit
    clean = _strip_instance_suffix(raw_name).lower()
    if "sirome" in clean:
        return "sirome"
    if ("toon_eye_lod" in shader_str) or ("kkutseye" in shader_str) or ("hitomi" in clean):
        return "hitomi"
    if re.search(r"(eyeline_kage|eye_kage|face_kage|(?:^|_)cf_m_kage|(?:^|_)cm_m_kage|(?:^|_)kage(?:_\d+)?$)", clean):
        return "kage"
    if ("namida" in clean) or bool(re.search(r"(?:^|_)tears?(?:_\d+)?$", clean)):
        return "namida"
    if ("eyelash" in clean) or bool(re.search(r"(?:^|_)lash(?:es)?(?:_\d+)?$", clean)):
        return "eyelash"
    if "eyeline" in clean:
        return "eyeline"
    if ("mayuge" in clean) or bool(re.search(r"(?:^|_)(?:eye)?brows?(?:_\d+)?$", clean)):
        return "mayuge"
    if "gageye" in clean:
        return "gageye"
    if ("toon_nose" in shader_str) or ("noseline" in clean):
        return "noseline"
    return ""


def _is_known_standard_shader(shader_str: str) -> bool:
    s = (shader_str or "").strip().lower()
    return any(s.startswith(pfx) for pfx in _KNOWN_STANDARD_SHADER_PREFIXES)


def _resolve_baked_texture(mat: dict, base_dir: str) -> Tuple[str, str]:
    textures = mat.get("textures")
    if isinstance(textures, dict):
        for slot in _BAKED_TEX_SLOTS:
            rel = textures.get(slot, "")
            if isinstance(rel, str) and rel:
                full = os.path.join(base_dir, rel.replace("/", os.sep))
                if os.path.isfile(full):
                    return slot, full
    baked_map = mat.get("bakedTextures")
    if isinstance(baked_map, dict):
        for slot in ("main", "albedo", "_MainTex", "_BakedMainTex"):
            rel = baked_map.get(slot, "")
            if isinstance(rel, str) and rel:
                full = os.path.join(base_dir, rel.replace("/", os.sep))
                if os.path.isfile(full):
                    return f"bakedTextures.{slot}", full
    return "", ""


def _set_file_filter(fnode: Optional[str], filter_type: int, filter_size: float) -> None:
    if not fnode or not cmds.objExists(fnode):
        return
    if cmds.attributeQuery("filterType", node=fnode, exists=True):
        cmds.setAttr(f"{fnode}.filterType", int(filter_type))
    if cmds.attributeQuery("filter", node=fnode, exists=True):
        cmds.setAttr(f"{fnode}.filter", float(filter_size))


def _is_color_management_enabled() -> bool:
    try:
        return bool(cmds.colorManagementPrefs(q=True, cmEnabled=True))
    except Exception:
        return True


def _srgb_to_linear_channel(v: float) -> float:
    x = max(0.0, float(v))
    return (x / 12.92) if x <= 0.04045 else (((x + 0.055) / 1.055) ** 2.4)


def _to_working_rgb(rgb: List[float], cm_enabled: Optional[bool] = None) -> List[float]:
    enabled = _is_color_management_enabled() if cm_enabled is None else bool(cm_enabled)
    out = [max(0.0, float(rgb[i])) if i < len(rgb) else 1.0 for i in range(3)]
    if enabled:
        return [_srgb_to_linear_channel(c) for c in out]
    return out


def _build_hair_colormask_plug(
    cm_full: str,
    shd_name: str,
    color: List[float],
    col2: List[float],
    col3: List[float],
    st_map: dict,
) -> str:
    """Synthesize Koikatsu hair albedo gradient from `_ColorMask` (R=base, G=root/sub, B=tip/grad)."""
    cm_file, _ = _create_file_node(cm_full, f"{shd_name}_colorMask", color_space="Raw", scale_offset=st_map.get("_ColorMask"))
    base_rgb = list(color[:3])
    if sum(base_rgb) < 0.05:
        if sum(col2[:3]) > 0.15:
            base_rgb = list(col2[:3])
        elif sum(col3[:3]) > 0.15:
            base_rgb = list(col3[:3])
        else:
            base_rgb = [0.65, 0.65, 0.65]
    c2_rgb = list(col2[:3]) if sum(col2[:3]) > 0.03 else list(base_rgb)
    c3_rgb = list(col3[:3]) if sum(col3[:3]) > 0.03 else list(base_rgb)

    cm_on = _is_color_management_enabled()
    base_lin = _to_working_rgb(base_rgb, cm_on)
    c2_lin = _to_working_rgb(c2_rgb, cm_on)
    c3_lin = _to_working_rgb(c3_rgb, cm_on)

    bc_g = cmds.shadingNode("blendColors", asUtility=True, name=sanitize_maya_name(f"{shd_name}_hairCol2BC"))
    cmds.setAttr(f"{bc_g}.color2", base_lin[0], base_lin[1], base_lin[2], type="double3")
    cmds.setAttr(f"{bc_g}.color1", c2_lin[0], c2_lin[1], c2_lin[2], type="double3")
    cmds.connectAttr(f"{cm_file}.outColorG", f"{bc_g}.blender", force=True)

    bc_b = cmds.shadingNode("blendColors", asUtility=True, name=sanitize_maya_name(f"{shd_name}_hairCol3BC"))
    cmds.connectAttr(f"{bc_g}.output", f"{bc_b}.color2", force=True)
    cmds.setAttr(f"{bc_b}.color1", c3_lin[0], c3_lin[1], c3_lin[2], type="double3")
    cmds.connectAttr(f"{cm_file}.outColorB", f"{bc_b}.blender", force=True)
    return f"{bc_b}.output"


def _build_soft_cutout_alpha_plug(alpha_plug: str, shd_name: str, cutoff_ref: float = 0.5) -> str:
    low = max(0.08, min(0.25, float(cutoff_ref) * 0.30))
    high = max(low + 0.15, min(0.70, float(cutoff_ref)))
    sr = cmds.shadingNode("setRange", asUtility=True, name=sanitize_maya_name(f"{shd_name}_cutoutSR"))
    cmds.setAttr(f"{sr}.oldMinX", low)
    cmds.setAttr(f"{sr}.oldMaxX", high)
    cmds.setAttr(f"{sr}.minX", 0.0)
    cmds.setAttr(f"{sr}.maxX", 1.0)
    cmds.connectAttr(alpha_plug, f"{sr}.valueX", force=True)
    return f"{sr}.outValueX"


def _register_overlay_material_group(prefix: str, role: str, shader: str) -> str:
    root_name = sanitize_maya_name(f"{prefix}_KK_EyeOverlayMatGroups")
    if not cmds.objExists(root_name):
        cmds.sets(empty=True, name=root_name)
    grp_name = sanitize_maya_name(f"{prefix}_KK_MatGrp_{role}")
    if not cmds.objExists(grp_name):
        cmds.sets(empty=True, name=grp_name)
        cmds.sets(grp_name, addElement=root_name)
    if not cmds.attributeQuery("kkOverlayGroupRole", node=grp_name, exists=True):
        cmds.addAttr(grp_name, longName="kkOverlayGroupRole", dataType="string")
    cmds.setAttr(f"{grp_name}.kkOverlayGroupRole", role, type="string")
    if not cmds.attributeQuery("kkOverlayGroupPrefix", node=grp_name, exists=True):
        cmds.addAttr(grp_name, longName="kkOverlayGroupPrefix", dataType="string")
    cmds.setAttr(f"{grp_name}.kkOverlayGroupPrefix", prefix, type="string")
    cmds.sets(shader, addElement=grp_name)
    return grp_name


def _append_fallback_entry(
    ledger: List[dict],
    idx: int,
    name: str,
    shader_name: str,
    reason: str,
    fallback_mode: str,
    detail: str = "",
    missing_slots: Optional[List[str]] = None,
) -> None:
    code, severity, default_msg = _FALLBACK_CODE_SPECS.get(
        reason, ("MAT_FALLBACK", "warn", f"材质触发降级（{reason}）")
    )
    if code == "MAT_MISSING_ALPHA":
        target_str = str(name)
        if any(e.get("code") == "MAT_MISSING_ALPHA" and e.get("target") == target_str for e in ledger):
            return
    msg = f"{default_msg}: {detail}" if detail else default_msg
    detail_dict: Dict[str, object] = {
        "index": int(idx),
        "shader": str(shader_name),
        "reason": str(reason),
    }
    if detail:
        detail_dict["info"] = str(detail)
    if missing_slots:
        detail_dict["missing_slots"] = list(missing_slots)
    ledger.append({
        "code": code,
        "severity": severity,
        "stage": "material",
        "target": str(name),
        "message": msg,
        "fallbackAction": str(fallback_mode),
        "recoverable": True,
        "detail": detail_dict,
    })


def parse_material_summary(material_summary: Optional[dict]) -> dict:
    """Parse v5.0.0 `manifest.materialSummary` into lightweight index/role maps.

    Safe on legacy manifests missing `materialSummary` (returns empty collections).
    """
    empty = {
        "material_file": "",
        "material_count": 0,
        "overlay_groups": {},
        "transparent_indices": [],
        "cutout_indices": [],
        "alpha_slots_by_index": {},
        "baked_indices": [],
    }
    if not isinstance(material_summary, dict):
        return empty
    items = material_summary.get("materials")
    if not isinstance(items, list):
        return {
            **empty,
            "material_file": str(material_summary.get("materialsFile") or ""),
            "material_count": int(_safe_float(material_summary.get("materialCount", 0), 0)),
        }

    overlay_groups: Dict[str, List[int]] = {}
    transparent_indices: List[int] = []
    cutout_indices: List[int] = []
    alpha_slots_by_index: Dict[int, List[str]] = {}
    baked_indices: List[int] = []

    for item in items:
        if not isinstance(item, dict):
            continue
        idx = int(_safe_float(item.get("index", -1), -1))
        if idx < 0:
            continue
        role = str(item.get("overlayRole") or "").strip().lower()
        if role:
            overlay_groups.setdefault(role, []).append(idx)
        am = str(item.get("alphaMode") or "").strip().lower()
        if am in ("cutout_soft", "mask"):
            cutout_indices.append(idx)
        if bool(item.get("transparent", False)) or am in ("cutout_soft", "mask", "blend"):
            transparent_indices.append(idx)
        alpha_slots = item.get("alphaTextureSlots")
        if isinstance(alpha_slots, list) and alpha_slots:
            alpha_slots_by_index[idx] = [str(s) for s in alpha_slots if s]
        tex_slots = item.get("textureSlots")
        if isinstance(tex_slots, list) and any(s in _BAKED_TEX_SLOTS for s in tex_slots):
            baked_indices.append(idx)

    return {
        "material_file": str(material_summary.get("materialsFile") or ""),
        "material_count": int(_safe_float(material_summary.get("materialCount", len(items)), len(items))),
        "overlay_groups": overlay_groups,
        "transparent_indices": transparent_indices,
        "cutout_indices": cutout_indices,
        "alpha_slots_by_index": alpha_slots_by_index,
        "baked_indices": baked_indices,
    }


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
    lr, lg, lb = _to_working_rgb([r, g, b])
    mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=sanitize_maya_name(name_hint))
    cmds.connectAttr(src_rgb_plug, f"{mul}.input1", force=True)
    cmds.setAttr(f"{mul}.input2", lr, lg, lb, type="double3")
    return f"{mul}.output"


def _probe_image_alpha_stats(full_path: str, channel: str = "A") -> Tuple[float, float, float]:
    """Return (opaque_pct, zero_pct, semi_pct) in [0..100] for a PNG channel."""
    op_pct, zr_pct, sm_pct, _ = _probe_image_alpha_and_bg(full_path, channel=channel, max_samples=4000)
    return op_pct, zr_pct, sm_pct


def _load_qimage_rgba8888(full_path: str):
    """Load an image into non-premultiplied RGBA8888 via Qt (preserves true RGB where A==0).

    Returns `(qimage, width, height, bytes_per_line, buf)` or `None` if Qt cannot decode it.
    Maya's `om2.MImage.readFromFile` premultiplies RGB by Alpha, destroying `dom_zero_rgb_pct`.
    """
    qimg_cls = None
    try:
        from PySide6.QtGui import QImage as qimg_cls  # type: ignore
    except Exception:
        try:
            from PySide2.QtGui import QImage as qimg_cls  # type: ignore
        except Exception:
            return None
    qi = qimg_cls(full_path)
    if qi.isNull():
        return None
    fmt = getattr(qimg_cls, "Format_RGBA8888", None)
    if fmt is None:
        fmt = getattr(qimg_cls.Format, "Format_RGBA8888")
    qi_rgba = qi.convertToFormat(fmt)
    if qi_rgba.isNull():
        return None
    w = int(qi_rgba.width())
    h = int(qi_rgba.height())
    stride = int(qi_rgba.bytesPerLine())
    if w <= 0 or h <= 0 or stride < w * 4:
        return None
    return qi_rgba, w, h, stride, qi_rgba.constBits()


def _probe_image_alpha_and_bg_checked(
    full_path: str,
    channel: str = "A",
    max_samples: int = 16000,
) -> Tuple[bool, float, float, float, float, str]:
    """Probe PNG channel stats, returning `(ok, opaque_pct, zero_pct, semi_pct, dom_zero_rgb_pct, err)`."""
    try:
        ch_off = {"R": 0, "G": 1, "B": 2, "A": 3}.get(channel.upper(), 3)
        qt_data = _load_qimage_rgba8888(full_path)
        if qt_data is not None:
            _keep_alive, w, h, stride, buf = qt_data
            step = max(1, (w * h) // max(1, int(max_samples)))
            op = zr = sm = cnt = 0
            zero_buckets: Counter = Counter()
            for i in range(0, w * h, step):
                y, x = divmod(i, w)
                o = y * stride + x * 4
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
            return True, (100.0 * op / d), (100.0 * zr / d), (100.0 * sm / d), dom_pct, ""

        img = om2.MImage()
        img.readFromFile(full_path)
        w, h = img.getSize()
        if w <= 0 or h <= 0:
            return False, 100.0, 0.0, 0.0, 0.0, "empty_image_dimensions"
        buf = (ctypes.c_ubyte * (w * h * 4)).from_address(int(img.pixels()))
        step = max(1, (w * h) // max(1, int(max_samples)))
        op = zr = sm = cnt = 0
        zero_buckets = Counter()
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
        return True, (100.0 * op / d), (100.0 * zr / d), (100.0 * sm / d), dom_pct, ""
    except Exception as exc:
        return False, 100.0, 0.0, 0.0, 0.0, str(exc)


def _probe_image_alpha_and_bg(
    full_path: str,
    channel: str = "A",
    max_samples: int = 16000,
) -> Tuple[float, float, float, float]:
    """Return (opaque_pct, zero_pct, semi_pct, dom_zero_rgb_pct) in [0..100] for a PNG channel."""
    _, op_pct, zr_pct, sm_pct, dom_pct, _ = _probe_image_alpha_and_bg_checked(
        full_path, channel=channel, max_samples=max_samples
    )
    return op_pct, zr_pct, sm_pct, dom_pct


def _build_emergency_fallback_material(
    mat: dict,
    base_dir: str,
    prefix: str,
    use_std: bool,
    idx: int,
    raw_name: str,
    shader_str: str,
    err_detail: str,
    ledger: List[dict],
) -> Tuple[str, str]:
    """Create a minimal safe VP2 material when unexpected build errors occur."""
    shd_name = sanitize_maya_name(f"{prefix}_{idx:03d}_{raw_name}_fb")
    node_type = "standardSurface" if use_std else "lambert"
    shader = cmds.shadingNode(node_type, asShader=True, name=shd_name)
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=shader + "_SG")
    cmds.connectAttr(f"{shader}.outColor", f"{sg}.surfaceShader", force=True)

    color = _safe_rgba(mat.get("color") if isinstance(mat, dict) else None)
    color_attr = "baseColor" if use_std else "color"
    cmds.setAttr(f"{shader}.{color_attr}", color[0], color[1], color[2], type="double3")

    if isinstance(mat, dict) and isinstance(mat.get("textures"), dict):
        rel = mat["textures"].get("_MainTex", "")
        if isinstance(rel, str) and rel:
            full = os.path.join(base_dir, rel.replace("/", os.sep))
            if os.path.isfile(full):
                try:
                    fnode, _ = _create_file_node(full, f"{shd_name}_albedo", color_space="sRGB")
                    cmds.connectAttr(f"{fnode}.outColor", f"{shader}.{color_attr}", force=True)
                    if bool(mat.get("transparent", False)):
                        ok_img, op_pct, _, sm_pct, _, _ = _probe_image_alpha_and_bg_checked(full, channel="A")
                        if ok_img and not (op_pct >= 99.5 and sm_pct < 0.5):
                            _connect_opacity_plug(shader, f"{fnode}.outAlpha", use_std)
                except Exception:
                    pass

    if use_std:
        cmds.setAttr(f"{shader}.base", 0.78)
        cmds.setAttr(f"{shader}.specular", 0.08)
        cmds.setAttr(f"{shader}.specularRoughness", 0.55)

    if not cmds.attributeQuery("kkFallbackReason", node=shader, exists=True):
        cmds.addAttr(shader, longName="kkFallbackReason", dataType="string")
    cmds.setAttr(f"{shader}.kkFallbackReason", "build_exception", type="string")
    _append_fallback_entry(
        ledger, idx, raw_name, shader_str, "build_exception", "emergency_basic", detail=err_detail
    )
    return sg, shader


def build_materials(
    materials_data: List[dict],
    base_dir: str,
    prefix: str,
    shader_type: str = "animeToon",
    use_normal_maps: bool = True,
    out_uv_links: Optional[Dict[int, List[Tuple[str, str]]]] = None,
    hoho_aka_rate: float = 0.0,
    out_fallback_ledger: Optional[List[dict]] = None,
) -> Tuple[Dict[int, str], Dict[int, str]]:
    """Build Maya ShadingGroups for all exported materials.

    Args:
        out_uv_links: optional output dict populated with {mat_idx: [(file_node, uv_role), ...]}
                      where uv_role is 'nipple' (uv2), 'underhair' (uv3), or 'uv4'.
        out_fallback_ledger: optional output list populated with fallback records for
                             non-standard shaders, missing/corrupt textures, or missing alpha.
    """
    sg_map: Dict[int, str] = {}
    shader_map: Dict[int, str] = {}
    _LAST_FALLBACK_LEDGER.clear()
    ledger: List[dict] = out_fallback_ledger if out_fallback_ledger is not None else []

    has_std = "standardSurface" in cmds.allNodeTypes()
    is_anime = (shader_type == "animeToon") and has_std
    use_std = (shader_type in ("animeToon", "standardSurface")) and has_std

    for mat in materials_data:
        if not isinstance(mat, dict):
            continue
        idx = int(mat.get("index", -1))
        if idx < 0:
            continue

        raw_name = str(mat.get("name", f"mat_{idx}"))
        shader_raw = str(mat.get("shader", ""))
        shader_str = shader_raw.lower()
        name_low = raw_name.lower()

        try:
            shd_name = sanitize_maya_name(f"{prefix}_{idx:03d}_{raw_name}")
            node_type = "standardSurface" if use_std else "lambert"
            shader = cmds.shadingNode(node_type, asShader=True, name=shd_name)
            sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=shader + "_SG")
            cmds.connectAttr(f"{shader}.outColor", f"{sg}.surfaceShader", force=True)

            is_skin = ("main_skin" in shader_str) or ("skin" in shader_str) or ("cf_m_body" in name_low) or ("cm_m_body" in name_low) or ("cf_m_face" in name_low) or ("cm_m_face" in name_low)
            is_body_skin = (is_skin and ("body" in name_low)) or ("cf_m_body" in name_low) or ("cm_m_body" in name_low)
            is_face_skin = is_skin and (not is_body_skin)
            overlay_role = _classify_eye_overlay_role(raw_name, shader_str, mat)
            is_eye_iris = (overlay_role == "hitomi")
            is_eye_white = (overlay_role == "sirome")
            is_eye_overlay = (overlay_role in EYE_OVERLAY_ROLES)
            is_noseline = (overlay_role == "noseline")
            is_gageye = (overlay_role == "gageye")
            is_eye = is_eye_iris or is_eye_white or is_eye_overlay
            is_hair = ("hair" in shader_str) or ("toufa" in name_low) or ("kami" in name_low) or ("hair" in name_low)
            is_sheer_alpha = any(k in shader_str for k in ("main_alpha", "studio_alpha", "mainalphaplus", "toon_glasses")) and (not is_eye) and (not is_body_skin)
            is_nonstandard_shader = (
                (not _is_known_standard_shader(shader_str))
                and (not is_skin)
                and (not is_eye)
                and (not is_noseline)
                and (not is_gageye)
            )

            color = _safe_rgba(mat.get("color"))
            r, g, b = color[0], color[1], color[2]
            col2 = _safe_rgba(mat.get("color2"), (r, g, b, 1.0))
            col3 = _safe_rgba(mat.get("color3"), (r, g, b, 1.0))
            overcol1 = _safe_rgba(mat.get("overcolor1"))
            overcol2 = _safe_rgba(mat.get("overcolor2"))
            overcol3 = _safe_rgba(mat.get("overcolor3"))
            line_col = _safe_rgba(mat.get("lineColor"), (0.76, 0.54, 0.52, 1.0))
            shadow_col = _safe_rgba(mat.get("shadowColor"), (0.88, 0.75, 0.76, 1.0))
            sr, sg_c, sb = shadow_col[0], shadow_col[1], shadow_col[2]
            if sr + sg_c + sb < 0.35:
                sr, sg_c, sb = 0.88, 0.76, 0.78

            nip_size = _safe_float(mat.get("nipsize", 0.5), 0.5)
            nip_spec = _safe_float(mat.get("nipSpecular", 0.5), 0.5)
            spec_pow = _safe_float(mat.get("specularPower", 0.2), 0.2)

            is_tinted = (abs(r - 1.0) > 0.02 or abs(g - 1.0) > 0.02 or abs(b - 1.0) > 0.02)
            apply_tint = is_tinted and (not is_skin) and ((r + g + b) > 0.15)

            raw_textures = mat.get("textures")
            if raw_textures is None:
                textures: dict = {}
            elif not isinstance(raw_textures, dict):
                _append_fallback_entry(
                    ledger, idx, raw_name, shader_raw, "invalid_textures_slot", "solid_color_basic",
                    detail=f"textures type={type(raw_textures).__name__}",
                )
                textures = {}
            else:
                textures = raw_textures

            raw_st = mat.get("texScaleOffset")
            st_map: dict = raw_st if isinstance(raw_st, dict) else {}
            raw_kk = mat.get("kkShaderProps")
            kk_props: dict = raw_kk if isinstance(raw_kk, dict) else {}

            raw_alpha_slots = mat.get("alphaTextureSlots")
            declared_alpha_slots = set(str(s) for s in raw_alpha_slots if s) if isinstance(raw_alpha_slots, list) else set()
            missing_slots: List[str] = []
            for slot_k, rel_v in textures.items():
                if isinstance(rel_v, str) and rel_v:
                    cand_p = os.path.join(base_dir, rel_v.replace("/", os.sep))
                    if not os.path.isfile(cand_p):
                        missing_slots.append(str(slot_k))
            missing_alpha_slots = [s for s in missing_slots if s in declared_alpha_slots]
            if missing_slots:
                _append_fallback_entry(
                    ledger, idx, raw_name, shader_raw, "missing_texture_file", "skip_missing_slots",
                    detail=", ".join(missing_slots), missing_slots=missing_slots,
                )

            def _tex_path(prop: str) -> str:
                rel = textures.get(prop, "")
                if not isinstance(rel, str) or not rel:
                    return ""
                full = os.path.join(base_dir, rel.replace("/", os.sep))
                return full if os.path.isfile(full) else ""

            baked_slot, baked_full = _resolve_baked_texture(mat, base_dir)
            used_baked_tex = bool(baked_full)
            main_full = _tex_path("_MainTex")
            base_tex_full = baked_full or main_full
            cm_full = _tex_path("_ColorMask") if is_hair else ""
            used_hair_colormask = False
            main_file = None

            color_attr = "baseColor" if use_std else "color"
            albedo_plug = None

            if base_tex_full:
                st_key = baked_slot if (used_baked_tex and baked_slot in st_map) else "_MainTex"
                node_tag = f"{shd_name}_bakedAlbedo" if used_baked_tex else f"{shd_name}_albedo"
                main_file, _ = _create_file_node(base_tex_full, node_tag, color_space="sRGB", scale_offset=st_map.get(st_key))
                if apply_tint and not used_baked_tex:
                    has_hair_grad = (
                        is_hair
                        and cm_full
                        and (
                            any(abs(col2[i] - color[i]) > 0.02 for i in range(3))
                            or any(abs(col3[i] - color[i]) > 0.02 for i in range(3))
                        )
                    )
                    if has_hair_grad:
                        cm_plug = _build_hair_colormask_plug(cm_full, shd_name, color, col2, col3, st_map)
                        ht_mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=sanitize_maya_name(f"{shd_name}_hairTintMD"))
                        cmds.connectAttr(f"{main_file}.outColor", f"{ht_mul}.input1", force=True)
                        cmds.connectAttr(cm_plug, f"{ht_mul}.input2", force=True)
                        albedo_plug = f"{ht_mul}.output"
                    else:
                        albedo_plug = _tint_plug(f"{main_file}.outColor", [r, g, b], f"{shd_name}_tint")
                else:
                    albedo_plug = f"{main_file}.outColor"
            elif is_hair and cm_full:
                albedo_plug = _build_hair_colormask_plug(cm_full, shd_name, color, col2, col3, st_map)
                used_hair_colormask = True
            elif not is_noseline and not is_gageye:
                _append_fallback_entry(
                    ledger, idx, raw_name, shader_raw, "missing_maintex", "solid_color_basic",
                    detail="No _MainTex or baked texture available",
                )

            alpha_scalar = max(0.0, min(1.0, float(color[3])))
            for _ak in ("_alpha", "_Alpha"):
                if _ak in kk_props and kk_props.get(_ak) is not None:
                    alpha_scalar *= max(0.0, min(1.0, _safe_float(kk_props.get(_ak), 1.0)))
                    break

            fallback_reason = "nonstandard_shader" if is_nonstandard_shader else ""
            explicit_alpha_mode = str(mat.get("alphaMode") or "").strip().lower()
            if explicit_alpha_mode not in _VALID_ALPHA_MODES:
                explicit_alpha_mode = ""
            cutoff_ref = _resolve_cutoff_ref(mat, kk_props)
            base_tex_slot = baked_slot if used_baked_tex else "_MainTex"
            alpha_slot, alpha_full = _resolve_alpha_mask_slot(textures, base_dir, is_body_skin)
            alpha_meta_has, alpha_meta_ch = _inspect_tex_alpha_meta(mat, alpha_slot) if alpha_slot else (None, "R")
            main_meta_has, main_meta_ch = _inspect_tex_alpha_meta(mat, base_tex_slot) if base_tex_full else (None, "A")

            # --- Safe Fallback Path for Non-Standard Mod Shaders (e.g. KKUSS, custom shaders) ---
            if is_nonstandard_shader:
                if albedo_plug:
                    cmds.connectAttr(albedo_plug, f"{shader}.{color_attr}", force=True)
                else:
                    sr_w, sg_w, sb_w = _to_working_rgb([r, g, b])
                    cmds.setAttr(f"{shader}.{color_attr}", sr_w, sg_w, sb_w, type="double3")

                is_transparent = bool(mat.get("transparent", False))
                opacity_alpha_plug = None
                ns_alpha_mode = explicit_alpha_mode or "opaque"

                if alpha_full and alpha_meta_has is not False:
                    if alpha_meta_has is True and not _is_zero_byte_file(alpha_full):
                        alpha_file, _ = _create_file_node(alpha_full, f"{shd_name}_alpha", color_space="Raw")
                        raw_plug = _file_alpha_plug(alpha_file, alpha_meta_ch)
                        ns_alpha_mode = explicit_alpha_mode if explicit_alpha_mode in ("cutout_soft", "mask", "blend") else "mask"
                        opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref) if ns_alpha_mode in ("cutout_soft", "mask") else raw_plug
                        _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
                    else:
                        ok_a, _, z_pct, s_pct, _, err_a = _probe_image_alpha_and_bg_checked(alpha_full, channel=alpha_meta_ch)
                        if not ok_a:
                            _append_fallback_entry(ledger, idx, raw_name, shader_raw, "corrupt_texture", "opaque_basic", detail=err_a)
                        elif z_pct >= 0.5 or s_pct >= 0.5:
                            alpha_file, _ = _create_file_node(alpha_full, f"{shd_name}_alpha", color_space="Raw")
                            raw_plug = _file_alpha_plug(alpha_file, alpha_meta_ch)
                            ns_alpha_mode = explicit_alpha_mode if explicit_alpha_mode in ("cutout_soft", "mask", "blend") else "mask"
                            opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref) if ns_alpha_mode in ("cutout_soft", "mask") else raw_plug
                            _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
                elif main_file is not None:
                    rq_raw = mat.get("renderQueue")
                    render_q = int(rq_raw) if rq_raw is not None else -1
                    if explicit_alpha_mode in ("cutout_soft", "mask", "blend"):
                        if main_meta_has is False:
                            _append_fallback_entry(ledger, idx, raw_name, shader_raw, "missing_alpha_channel", "maintex_opaque_basic")
                            ns_alpha_mode = "opaque"
                        elif main_meta_has is True and not _is_zero_byte_file(base_tex_full):
                            raw_plug = _file_alpha_plug(main_file, main_meta_ch)
                            opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref) if explicit_alpha_mode in ("cutout_soft", "mask") else raw_plug
                            _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
                        else:
                            ok_m, op_pct, _, sm_pct, _, err_m = _probe_image_alpha_and_bg_checked(base_tex_full, channel=main_meta_ch)
                            if not ok_m:
                                _append_fallback_entry(ledger, idx, raw_name, shader_raw, "corrupt_texture", "maintex_opaque_basic", detail=err_m)
                            elif op_pct >= 99.5 and sm_pct < 0.5:
                                _append_fallback_entry(ledger, idx, raw_name, shader_raw, "missing_alpha_channel", "maintex_opaque_basic")
                                ns_alpha_mode = "opaque"
                            else:
                                raw_plug = _file_alpha_plug(main_file, main_meta_ch)
                                opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref) if explicit_alpha_mode in ("cutout_soft", "mask") else raw_plug
                                _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
                    elif main_meta_has is False:
                        if is_transparent:
                            _append_fallback_entry(ledger, idx, raw_name, shader_raw, "missing_alpha_channel", "maintex_opaque_basic")
                        ns_alpha_mode = "opaque"
                    elif explicit_alpha_mode == "opaque" and render_q < 2400:
                        ns_alpha_mode = "opaque"
                    else:
                        ok_m, op_pct, z_pct, sm_pct, dom_zrgb_pct, err_m = _probe_image_alpha_and_bg_checked(base_tex_full, channel=main_meta_ch)
                        if not ok_m:
                            _append_fallback_entry(ledger, idx, raw_name, shader_raw, "corrupt_texture", "maintex_opaque_basic", detail=err_m)
                        else:
                            cutoff_raw = mat.get("cutoff")
                            kk_cutoff_raw = kk_props.get("_Cutoff")
                            has_cutoff = (
                                (cutoff_raw is not None and _safe_float(cutoff_raw) > 0.0)
                                or (kk_cutoff_raw is not None and _safe_float(kk_cutoff_raw) > 0.0)
                            )
                            is_cutout_q = (render_q >= 2451) and has_cutoff and (z_pct >= 5.0)
                            is_sparse_q = (render_q >= 2400) and (z_pct > 90.0) and (dom_zrgb_pct >= 90.0)
                            has_valid_alpha = not (op_pct >= 98.5 and sm_pct < 0.5)
                            if (is_transparent and has_valid_alpha) or is_cutout_q or is_sparse_q:
                                opacity_alpha_plug = _file_alpha_plug(main_file, main_meta_ch)
                                ns_alpha_mode = "mask" if is_cutout_q else "blend"
                                _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
                            elif is_transparent and not has_valid_alpha:
                                _append_fallback_entry(ledger, idx, raw_name, shader_raw, "missing_alpha_channel", "maintex_opaque_basic")
                elif is_transparent:
                    _append_fallback_entry(ledger, idx, raw_name, shader_raw, "missing_alpha_channel", "solid_color_basic")

                if use_std:
                    cmds.setAttr(f"{shader}.base", 0.78)
                    cmds.setAttr(f"{shader}.specular", 0.08)
                    cmds.setAttr(f"{shader}.specularRoughness", 0.52)
                    cmds.setAttr(f"{shader}.emission", 0.28)
                    if albedo_plug:
                        em_rgb_plug = albedo_plug
                        if opacity_alpha_plug:
                            em_mask = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_emitAlphaMask")
                            cmds.connectAttr(em_rgb_plug, f"{em_mask}.input1", force=True)
                            for ch in ("X", "Y", "Z"):
                                cmds.connectAttr(opacity_alpha_plug, f"{em_mask}.input2{ch}", force=True)
                            em_rgb_plug = f"{em_mask}.output"
                        cmds.connectAttr(em_rgb_plug, f"{shader}.emissionColor", force=True)
                    else:
                        cmds.setAttr(f"{shader}.emissionColor", r * sr, g * sg_c, b * sb, type="double3")
                else:
                    cmds.setAttr(f"{shader}.ambientColor", 0.25, 0.25, 0.25, type="double3")

                if missing_alpha_slots and opacity_alpha_plug is None:
                    _append_fallback_entry(
                        ledger, idx, raw_name, shader_raw, "missing_alpha_channel", "maintex_opaque_basic",
                        detail=", ".join(missing_alpha_slots), missing_slots=missing_alpha_slots,
                    )
                _append_fallback_entry(
                    ledger, idx, raw_name, shader_raw, "nonstandard_shader", "maintex_alpha_basic",
                    detail=f"Fallback applied for shader '{shader_raw}'",
                )
                _store_kk_material_metadata(
                    shader, mat, base_dir, (sr, sg_c, sb),
                    overlay_role=overlay_role,
                    alpha_mode=ns_alpha_mode if opacity_alpha_plug else "opaque",
                    outline_exclude=bool(opacity_alpha_plug),
                    used_baked_tex=used_baked_tex,
                    baked_tex_path=baked_full,
                    fallback_reason=fallback_reason,
                )
                sg_map[idx] = sg
                shader_map[idx] = shader
                continue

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
            if main_full and (not used_baked_tex) and ("kkuts" in shader_str or matcap_full or emissive_full):
                mr, mg, mb, _ = _probe_image_rgba(main_full)
                is_dark_maintex = (mr + mg + mb) < 36.0
            matcap_active = bool(matcap_full and ((matcap_flag > 0.5 and not is_skin) or is_dark_maintex))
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
            skin_base_albedo_plug = albedo_plug if is_body_skin else None

            if is_body_skin or is_face_skin:
                skin_params = cmds.createNode("network", name=f"{shd_name}_skinParams")
                if is_body_skin:
                    cmds.addAttr(skin_params, longName="NippleOpacity", niceName="乳头透明度", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
                    cmds.addAttr(skin_params, longName="PubicHairOpacity", niceName="阴毛透明度", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
                    cmds.addAttr(skin_params, longName="SkinLineOpacity", niceName="肌肤线条", attributeType="double", min=0.0, max=1.0, defaultValue=0.22, keyable=True)
                blush_def = max(0.0, min(1.0, float(hoho_aka_rate))) if is_face_skin else 0.0
                cmds.addAttr(skin_params, longName="BlushIntensity", niceName="脸红强度", attributeType="double", min=0.0, max=1.0, defaultValue=blush_def, keyable=True)
                cmds.addAttr(skin_params, longName="SweatGloss", niceName="汗湿油光", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)

            if albedo_plug and ((is_body_skin and not used_baked_tex) or (is_face_skin and not used_baked_tex) or is_eye_iris):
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
                        _set_file_filter(f1, 1, 0.35)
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
                        oc2_a = max(0.0, min(1.0, float(overcol2[3]))) if len(overcol2) >= 4 else 1.0
                        if oc2_a < 0.999:
                            a2_sc = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_hlDAlphaScaleMD")
                            cmds.connectAttr(f"{f2}.outAlpha", f"{a2_sc}.input1X", force=True)
                            cmds.setAttr(f"{a2_sc}.input2X", oc2_a)
                            cmds.connectAttr(f"{a2_sc}.outputX", f"{a2_md}.input1X", force=True)
                        else:
                            cmds.connectAttr(f"{f2}.outAlpha", f"{a2_md}.input1X", force=True)
                        cmds.connectAttr(f"{eye_params}.EyeHighlightOpacity", f"{a2_md}.input2X", force=True)
                        layers.append((c2, f"{a2_md}.outputX", 1, None))
                    if ot1_full:
                        f1, p2d1 = _create_file_node(ot1_full, f"{shd_name}_eyeHLUp", color_space="sRGB", wrap=True, scale_offset=st_map.get("_overtex1"))
                        _wire_hl_p2d(p2d1, "_overtex1", "hlU")
                        c1 = _tint_plug(f"{f1}.outColor", overcol1, f"{shd_name}_hlUpTint")
                        a1_md = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_hlUAlphaMD")
                        oc1_a = max(0.0, min(1.0, float(overcol1[3]))) if len(overcol1) >= 4 else 1.0
                        if oc1_a < 0.999:
                            a1_sc = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_hlUAlphaScaleMD")
                            cmds.connectAttr(f"{f1}.outAlpha", f"{a1_sc}.input1X", force=True)
                            cmds.setAttr(f"{a1_sc}.input2X", oc1_a)
                            cmds.connectAttr(f"{a1_sc}.outputX", f"{a1_md}.input1X", force=True)
                        else:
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
                sr_w, sg_w, sb_w = _to_working_rgb([r, g, b])
                cmds.setAttr(f"{shader}.{color_attr}", sr_w, sg_w, sb_w, type="double3")

            # --- Determine Transparency / Alpha Plug BEFORE Emission so Emission is 100% Alpha-Masked! ---
            is_transparent = bool(mat.get("transparent", False))
            # Guard against opaque toon_eyew_lod0 mistakenly flagged transparent in older v3.0 exports
            if is_eye_white and not alpha_slot:
                is_transparent = False

            opacity_alpha_plug = None
            resolved_alpha_mode = "opaque"

            if is_eye_overlay:
                contract = EYE_OVERLAY_SORT_CONTRACT[overlay_role]
                _set_file_filter(main_file, int(contract["filter_type"]), float(contract["filter_size"]))
                resolved_alpha_mode = explicit_alpha_mode or str(contract["alpha_mode"])

                if alpha_full and alpha_meta_has is not False:
                    if alpha_meta_has is True and not _is_zero_byte_file(alpha_full):
                        alpha_file, _ = _create_file_node(alpha_full, f"{shd_name}_alpha", color_space="Raw")
                        _set_file_filter(alpha_file, int(contract["filter_type"]), float(contract["filter_size"]))
                        is_transparent = True
                        raw_plug = _file_alpha_plug(alpha_file, alpha_meta_ch)
                        opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref) if resolved_alpha_mode in ("cutout_soft", "mask") else raw_plug
                        _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
                    else:
                        ok_a, _, z_pct, s_pct, _, err_a = _probe_image_alpha_and_bg_checked(alpha_full, channel=alpha_meta_ch)
                        if not ok_a:
                            _append_fallback_entry(ledger, idx, raw_name, shader_raw, "corrupt_texture", "overlay_opaque", detail=err_a)
                        elif z_pct >= 0.5 or s_pct >= 0.5:
                            alpha_file, _ = _create_file_node(alpha_full, f"{shd_name}_alpha", color_space="Raw")
                            _set_file_filter(alpha_file, int(contract["filter_type"]), float(contract["filter_size"]))
                            is_transparent = True
                            raw_plug = _file_alpha_plug(alpha_file, alpha_meta_ch)
                            opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref) if resolved_alpha_mode in ("cutout_soft", "mask") else raw_plug
                            _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
                elif main_file is not None:
                    if main_meta_has is False:
                        _append_fallback_entry(ledger, idx, raw_name, shader_raw, "missing_alpha_channel", "overlay_opaque")
                        resolved_alpha_mode = "opaque"
                    elif main_meta_has is True and not _is_zero_byte_file(base_tex_full):
                        is_transparent = True
                        raw_plug = _file_alpha_plug(main_file, main_meta_ch)
                        opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref) if resolved_alpha_mode in ("cutout_soft", "mask") else raw_plug
                        _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
                    else:
                        ok_m, op_pct, _, sm_pct, _, err_m = _probe_image_alpha_and_bg_checked(base_tex_full, channel=main_meta_ch)
                        if not ok_m:
                            _append_fallback_entry(ledger, idx, raw_name, shader_raw, "corrupt_texture", "overlay_opaque", detail=err_m)
                        elif op_pct >= 99.5 and sm_pct < 0.5:
                            _append_fallback_entry(ledger, idx, raw_name, shader_raw, "missing_alpha_channel", "overlay_opaque")
                        else:
                            is_transparent = True
                            raw_plug = _file_alpha_plug(main_file, main_meta_ch)
                            if resolved_alpha_mode in ("cutout_soft", "mask") and op_pct >= 0.2:
                                opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref)
                            else:
                                opacity_alpha_plug = raw_plug
                            _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
            elif alpha_full and alpha_meta_has is not False:
                if alpha_meta_has is True and not _is_zero_byte_file(alpha_full):
                    alpha_file, _ = _create_file_node(alpha_full, f"{shd_name}_alpha", color_space="Raw")
                    raw_plug = _file_alpha_plug(alpha_file, alpha_meta_ch)
                    resolved_alpha_mode = explicit_alpha_mode if explicit_alpha_mode in ("cutout_soft", "mask", "blend") else "mask"
                    opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref) if resolved_alpha_mode == "cutout_soft" else raw_plug
                    _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
                else:
                    ok_a, _, z_pct, s_pct, _, err_a = _probe_image_alpha_and_bg_checked(alpha_full, channel=alpha_meta_ch)
                    if not ok_a:
                        _append_fallback_entry(ledger, idx, raw_name, shader_raw, "corrupt_texture", "opaque_basic", detail=err_a)
                    elif z_pct >= 0.5 or s_pct >= 0.5:
                        alpha_file, _ = _create_file_node(alpha_full, f"{shd_name}_alpha", color_space="Raw")
                        raw_plug = _file_alpha_plug(alpha_file, alpha_meta_ch)
                        resolved_alpha_mode = explicit_alpha_mode if explicit_alpha_mode in ("cutout_soft", "mask", "blend") else "mask"
                        opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref) if resolved_alpha_mode == "cutout_soft" else raw_plug
                        _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
            elif explicit_alpha_mode in ("cutout_soft", "mask", "blend") and main_file is not None and (not is_body_skin) and (not is_eye_white):
                if main_meta_has is False:
                    _append_fallback_entry(ledger, idx, raw_name, shader_raw, "missing_alpha_channel", "opaque_basic")
                    resolved_alpha_mode = "opaque"
                elif main_meta_has is True and not _is_zero_byte_file(base_tex_full):
                    is_transparent = True
                    raw_plug = _file_alpha_plug(main_file, main_meta_ch)
                    if is_noseline:
                        _set_file_filter(main_file, 1, 0.25)
                        resolved_alpha_mode = "blend"
                        opacity_alpha_plug = raw_plug
                    else:
                        resolved_alpha_mode = explicit_alpha_mode
                        opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref) if resolved_alpha_mode in ("cutout_soft", "mask") else raw_plug
                    _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
                else:
                    ok_m, op_pct, _, sm_pct, _, err_m = _probe_image_alpha_and_bg_checked(base_tex_full, channel=main_meta_ch)
                    if not ok_m:
                        _append_fallback_entry(ledger, idx, raw_name, shader_raw, "corrupt_texture", "opaque_basic", detail=err_m)
                    elif op_pct >= 99.5 and sm_pct < 0.5 and not is_eye:
                        _append_fallback_entry(ledger, idx, raw_name, shader_raw, "missing_alpha_channel", "opaque_basic")
                    else:
                        is_transparent = True
                        raw_plug = _file_alpha_plug(main_file, main_meta_ch)
                        if is_noseline:
                            _set_file_filter(main_file, 1, 0.25)
                            resolved_alpha_mode = "blend"
                            opacity_alpha_plug = raw_plug
                        else:
                            resolved_alpha_mode = explicit_alpha_mode
                            opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref) if resolved_alpha_mode in ("cutout_soft", "mask") else raw_plug
                        _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
            elif is_transparent and main_file is not None:
                if main_meta_has is False:
                    is_transparent = False
                    resolved_alpha_mode = "opaque"
                elif main_meta_has is True and not _is_zero_byte_file(base_tex_full):
                    opacity_alpha_plug = _file_alpha_plug(main_file, main_meta_ch)
                    resolved_alpha_mode = "blend"
                    _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
                else:
                    # Skip connecting opacity on solid MOD clothes/hair mistakenly exported as transparent
                    ok_m, op_pct, _, sm_pct, _, err_m = _probe_image_alpha_and_bg_checked(base_tex_full, channel=main_meta_ch)
                    if not ok_m:
                        _append_fallback_entry(ledger, idx, raw_name, shader_raw, "corrupt_texture", "opaque_basic", detail=err_m)
                        is_transparent = False
                    elif op_pct >= 98.5 and sm_pct < 0.5 and not is_eye:
                        is_transparent = False
                    else:
                        opacity_alpha_plug = _file_alpha_plug(main_file, main_meta_ch)
                        resolved_alpha_mode = "blend"
                        _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
            elif (not is_transparent) and main_file is not None and (not is_body_skin) and (not is_eye_white):
                rq_raw = mat.get("renderQueue")
                render_q = int(rq_raw) if rq_raw is not None else -1
                if main_meta_has is False:
                    resolved_alpha_mode = "opaque"
                elif explicit_alpha_mode == "opaque" and (not is_eye_iris) and render_q < 2400:
                    resolved_alpha_mode = "opaque"
                else:
                    # Auto-wire transparency for unflagged eye/cutout/sparse stylized overlays (e.g. Nisha
                    # `mf_m_primmaterial` borrowing toon_eyew_lod0, HK416 `KKUTSeye` hitomi), WITHOUT punching
                    # holes in opaque-queue clothing like Nisha `pants` (MainOpaquePlus, q=2450, random RGB).
                    ok_m, _, z_pct, _, dom_zrgb_pct, err_m = _probe_image_alpha_and_bg_checked(base_tex_full, channel=main_meta_ch, max_samples=16000)
                    if not ok_m:
                        _append_fallback_entry(ledger, idx, raw_name, shader_raw, "corrupt_texture", "opaque_basic", detail=err_m)
                    elif z_pct >= 0.5:
                        cutoff_raw = mat.get("cutoff")
                        kk_cutoff_raw = kk_props.get("_Cutoff")
                        has_cutoff = (
                            (cutoff_raw is not None and _safe_float(cutoff_raw) > 0.0)
                            or (kk_cutoff_raw is not None and _safe_float(kk_cutoff_raw) > 0.0)
                        )
                        is_cutout_queue = (render_q >= 2451) and has_cutoff and (z_pct >= 5.0)
                        is_alphatest_trim = (render_q >= 2450) and has_cutoff and (not is_face_skin) and (dom_zrgb_pct >= 65.0)
                        is_sparse_overlay = (z_pct > 90.0) and (dom_zrgb_pct >= 90.0)
                        if (is_eye_iris and z_pct >= 5.0) or is_cutout_queue or is_alphatest_trim or is_sparse_overlay:
                            is_transparent = True
                            raw_plug = _file_alpha_plug(main_file, main_meta_ch)
                            if is_alphatest_trim and (not is_eye_iris) and (not is_cutout_queue) and (not is_sparse_overlay):
                                _set_file_filter(main_file, 1, 0.35)
                                opacity_alpha_plug = _build_soft_cutout_alpha_plug(raw_plug, shd_name, cutoff_ref)
                                resolved_alpha_mode = "cutout_soft"
                            else:
                                opacity_alpha_plug = raw_plug
                                resolved_alpha_mode = "mask" if is_cutout_queue else "blend"
                            _connect_opacity_plug(shader, opacity_alpha_plug, use_std)
            elif (is_noseline and main_file is None and (r + g + b) < 0.05) or (is_gageye and main_file is None):
                # Untextured noseline or empty gageye card -> hide cleanly in VP2 and log
                if use_std:
                    cmds.setAttr(f"{shader}.opacity", 0.0, 0.0, 0.0, type="double3")
                else:
                    cmds.setAttr(f"{shader}.transparency", 1.0, 1.0, 1.0, type="double3")
                resolved_alpha_mode = "blend"
                _append_fallback_entry(ledger, idx, raw_name, shader_raw, "missing_maintex", "hidden_empty_card")

            if is_eye_iris and main_file is not None:
                _set_file_filter(main_file, 1, 0.35)

            sheer_alpha_active = False
            if is_sheer_alpha and opacity_alpha_plug is not None and resolved_alpha_mode == "blend":
                sheer_alpha_active = True
                if main_file is not None:
                    _set_file_filter(main_file, 1, 0.5)
                gamma_md = cmds.shadingNode("multiplyDivide", asUtility=True, name=sanitize_maya_name(f"{shd_name}_sheerGammaMD"))
                cmds.setAttr(f"{gamma_md}.operation", 3)  # Power: Linear vs Gamma veil translucency alignment
                cmds.connectAttr(opacity_alpha_plug, f"{gamma_md}.input1X", force=True)
                cmds.setAttr(f"{gamma_md}.input2X", 1.5)
                opacity_alpha_plug = f"{gamma_md}.outputX"
                if alpha_scalar < 0.99:
                    sc_md = cmds.shadingNode("multiplyDivide", asUtility=True, name=sanitize_maya_name(f"{shd_name}_alphaScalarMD"))
                    cmds.setAttr(f"{sc_md}.operation", 1)
                    cmds.connectAttr(opacity_alpha_plug, f"{sc_md}.input1X", force=True)
                    cmds.setAttr(f"{sc_md}.input2X", float(alpha_scalar))
                    opacity_alpha_plug = f"{sc_md}.outputX"
                _connect_opacity_plug(shader, opacity_alpha_plug, use_std)

            if missing_alpha_slots and opacity_alpha_plug is None:
                _append_fallback_entry(
                    ledger, idx, raw_name, shader_raw, "missing_alpha_channel", "opaque_basic",
                    detail=", ".join(missing_alpha_slots), missing_slots=missing_alpha_slots,
                )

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
                elif overlay_role == "namida":
                    cmds.setAttr(f"{shader}.base", 0.55)
                    cmds.setAttr(f"{shader}.specular", 0.38)
                    cmds.setAttr(f"{shader}.specularRoughness", 0.10)
                    cmds.setAttr(f"{shader}.coat", 0.40)
                    cmds.setAttr(f"{shader}.coatRoughness", 0.06)
                    emit_weight = 0.32
                elif overlay_role == "kage":
                    cmds.setAttr(f"{shader}.base", 0.85)
                    cmds.setAttr(f"{shader}.specular", 0.0)
                    cmds.setAttr(f"{shader}.specularRoughness", 0.95)
                    cmds.setAttr(f"{shader}.coat", 0.0)
                    emit_weight = 0.12
                elif overlay_role in ("eyeline", "eyelash"):
                    cmds.setAttr(f"{shader}.base", 0.78)
                    cmds.setAttr(f"{shader}.specular", 0.0)
                    cmds.setAttr(f"{shader}.specularRoughness", 0.95)
                    cmds.setAttr(f"{shader}.coat", 0.0)
                    emit_weight = 0.25
                elif overlay_role == "mayuge":
                    cmds.setAttr(f"{shader}.base", 0.78)
                    cmds.setAttr(f"{shader}.specular", 0.0)
                    cmds.setAttr(f"{shader}.specularRoughness", 0.95)
                    cmds.setAttr(f"{shader}.coat", 0.0)
                    emit_weight = 0.28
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
                    cmds.setAttr(f"{shader}.base", 0.78)
                    cmds.setAttr(f"{shader}.specular", 0.18)
                    cmds.setAttr(f"{shader}.specularRoughness", 0.32)
                    emit_weight = 0.34
                elif sheer_alpha_active:
                    cmds.setAttr(f"{shader}.base", 0.80)
                    cmds.setAttr(f"{shader}.specular", 0.0 if spec_pow <= 0.01 else min(0.18, spec_pow * 0.25))
                    cmds.setAttr(f"{shader}.specularRoughness", 0.45)
                    cmds.setAttr(f"{shader}.coat", 0.0)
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
                        vp2_skin_src = skin_base_albedo_plug if (is_body_skin and ot1_full and skin_base_albedo_plug) else albedo_plug
                        cmds.connectAttr(vp2_skin_src, f"{em_mul}.input1", force=True)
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

            if is_eye_overlay:
                _register_overlay_material_group(prefix, overlay_role, shader)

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
                overlay_role=overlay_role,
                alpha_mode=resolved_alpha_mode,
                outline_exclude=bool(is_eye or is_noseline or is_gageye or opacity_alpha_plug),
                used_baked_tex=used_baked_tex,
                baked_tex_path=baked_full,
                fallback_reason=fallback_reason,
                sheer_alpha=sheer_alpha_active,
            )

            sg_map[idx] = sg
            shader_map[idx] = shader
        except Exception as exc:
            fb_sg, fb_shd = _build_emergency_fallback_material(
                mat, base_dir, prefix, use_std, idx, raw_name, shader_raw, str(exc), ledger
            )
            sg_map[idx] = fb_sg
            shader_map[idx] = fb_shd

    _LAST_FALLBACK_LEDGER[:] = [
        {**item, "detail": dict(item["detail"])} if isinstance(item.get("detail"), dict) else dict(item)
        for item in ledger
    ]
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
    overlay_role: str = "",
    alpha_mode: str = "opaque",
    outline_exclude: bool = False,
    used_baked_tex: bool = False,
    baked_tex_path: str = "",
    fallback_reason: str = "",
    sheer_alpha: bool = False,
) -> None:
    """Persist original Koikatsu shader/PBR properties on the shader node for auto Arnold profiling.

    Forward-compatible with future exporter fields: `metallic`, `smoothness`,
    `textures._MetallicGlossMap`, and `textures._SpecGlossMap`.
    """
    spec_col = _safe_rgba(mat.get("specColor"))
    textures = mat.get("textures") if isinstance(mat.get("textures"), dict) else {}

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
        if not isinstance(rel, str) or not rel:
            return ""
        full = os.path.join(base_dir, rel.replace("/", os.sep))
        return full.replace("\\", "/") if os.path.isfile(full) else ""

    _add_str("kkShader", str(mat.get("shader", "")))
    _add_dbl("kkSpecularPower", _safe_float(mat.get("specularPower", 0.2), 0.2))
    _add_dbl("kkGloss", _safe_float(mat.get("gloss", 0.5), 0.5))
    _add_dbl("kkRimPower", _safe_float(mat.get("rimPower", 0.0), 0.0))
    _add_rgb("kkShadowColor", shadow_rgb)
    _add_rgb("kkSpecColor", (spec_col[0], spec_col[1], spec_col[2]))
    _add_dbl("kkMetallic", _safe_float(mat.get("metallic"), -1.0) if mat.get("metallic") is not None else -1.0)
    _add_dbl("kkSmoothness", _safe_float(mat.get("smoothness"), -1.0) if mat.get("smoothness") is not None else -1.0)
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
    contract_info = EYE_OVERLAY_SORT_CONTRACT.get(overlay_role, {})
    _add_str("kkOverlayRole", overlay_role)
    _add_dbl("kkSortOrder", float(contract_info.get("sort_order", 0)))
    _add_str("kkAlphaMode", alpha_mode)
    _add_dbl("kkOutlineExclude", 1.0 if outline_exclude else 0.0)
    _add_dbl("kkUsedBakedTex", 1.0 if used_baked_tex else 0.0)
    _add_str("kkBakedTexPath", baked_tex_path.replace("\\", "/") if baked_tex_path else "")
    _add_str("kkFallbackReason", fallback_reason)
    lc = _safe_rgba(mat.get("lineColor"), (0.12, 0.08, 0.10, 1.0))
    _add_rgb("kkLineColor", (lc[0], lc[1], lc[2]))
    _add_dbl("kkLineWidth", _safe_float(mat.get("lineWidth", -1.0), -1.0))
    kw_list = mat.get("shaderKeywords") or []
    has_outline_kw = isinstance(kw_list, (list, tuple)) and ("_OUTLINE_ON" in kw_list)
    _add_dbl("kkOutlineOn", 1.0 if has_outline_kw else -1.0)
    cull_val = _safe_float(mat.get("cull", -1.0), -1.0)
    _add_dbl("kkCull", cull_val)
    _add_dbl("kkDoubleSided", 1.0 if (bool(mat.get("doubleSided", False)) or cull_val == 0.0) else 0.0)
    _add_dbl("kkAlphaTestRef", _safe_float(mat.get("alphaTestRef", -1.0), -1.0))
    _add_dbl("kkSheerAlpha", 1.0 if sheer_alpha else 0.0)


def _connect_opacity_plug(shader: str, alpha_plug: str, use_std: bool) -> None:
    if use_std:
        cmds.connectAttr(alpha_plug, f"{shader}.opacityR", force=True)
        cmds.connectAttr(alpha_plug, f"{shader}.opacityG", force=True)
        cmds.connectAttr(alpha_plug, f"{shader}.opacityB", force=True)
    else:
        rev = cmds.shadingNode("reverse", asUtility=True, name=f"{shader}_alphaRev")
        cmds.connectAttr(alpha_plug, f"{rev}.inputX", force=True)
        cmds.connectAttr(f"{rev}.outputX", f"{shader}.transparencyR", force=True)
        cmds.connectAttr(f"{rev}.outputX", f"{shader}.transparencyG", force=True)
        cmds.connectAttr(f"{rev}.outputX", f"{shader}.transparencyB", force=True)


def _connect_opacity(shader: str, file_node: str, channel: str, use_std: bool) -> None:
    _connect_opacity_plug(shader, f"{file_node}.{channel}", use_std)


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


def apply_eye_overlay_sort_contract(
    prefix: Optional[str] = None,
    shader_map: Optional[Dict[int, str]] = None,
    configure_vp2: bool = True,
) -> dict:
    """Apply eye-overlay shadow/reflection isolation and VP2 Depth Peeling sorting contract."""
    candidates: List[str] = []
    if isinstance(shader_map, dict) and shader_map:
        candidates = [s for s in shader_map.values() if s and cmds.objExists(s)]
    else:
        candidates = cmds.ls("*.kkOverlayRole", objectsOnly=True) or []

    role_counts: Dict[str, int] = {}
    shapes_updated = 0
    seen_shapes: set = set()

    for shd in candidates:
        if not _shader_matches_prefix(shd, prefix):
            continue
        if not cmds.attributeQuery("kkOverlayRole", node=shd, exists=True):
            continue
        role = str(cmds.getAttr(f"{shd}.kkOverlayRole") or "").strip().lower()
        if role not in EYE_OVERLAY_SORT_CONTRACT:
            continue
        role_counts[role] = role_counts.get(role, 0) + 1
        contract = EYE_OVERLAY_SORT_CONTRACT[role]
        if bool(contract.get("casts_shadows", True)):
            continue
        for sg in cmds.listConnections(f"{shd}.outColor", s=False, d=True, type="shadingEngine") or []:
            for member in cmds.sets(sg, q=True) or []:
                base = member.split(".f[")[0]
                if not cmds.objExists(base):
                    continue
                shapes = [base] if cmds.nodeType(base) == "mesh" else (cmds.listRelatives(base, shapes=True, fullPath=True) or [])
                for shp in shapes:
                    if shp in seen_shapes or cmds.nodeType(shp) != "mesh":
                        continue
                    seen_shapes.add(shp)
                    for attr, val in (
                        ("castsShadows", 0),
                        ("receiveShadows", 0),
                        ("visibleInReflections", 0),
                        ("visibleInRefractions", 0),
                        ("aiOpaque", 0),
                    ):
                        if cmds.attributeQuery(attr, node=shp, exists=True):
                            try:
                                cmds.setAttr(f"{shp}.{attr}", val)
                            except Exception:
                                pass
                    shapes_updated += 1

    if configure_vp2:
        setup_anime_viewport(transparency_algo=3, transparency_quality=1.0)

    sorted_roles = sorted(EYE_OVERLAY_SORT_CONTRACT.items(), key=lambda kv: int(kv[1]["sort_order"]))
    return {
        "roles": role_counts,
        "shapes_updated": shapes_updated,
        "sort_order": [r for r, _ in sorted_roles],
    }


def _tag_vp2_outline_node(node: str, prefix: str) -> None:
    if not cmds.attributeQuery("kkVp2OutlineOwned", node=node, exists=True):
        cmds.addAttr(node, longName="kkVp2OutlineOwned", attributeType="bool", defaultValue=True)
    cmds.setAttr(f"{node}.kkVp2OutlineOwned", True)
    if not cmds.attributeQuery("kkVp2OutlinePrefix", node=node, exists=True):
        cmds.addAttr(node, longName="kkVp2OutlinePrefix", dataType="string")
    cmds.setAttr(f"{node}.kkVp2OutlinePrefix", prefix, type="string")


def remove_vp2_toon_outlines(prefix: Optional[str] = None) -> int:
    """Remove VP2 inverted-hull outline nodes, strictly scoped to `prefix` when provided."""
    nodes = cmds.ls("*.kkVp2OutlineOwned", objectsOnly=True, long=True) or []
    targets: List[str] = []
    for n in nodes:
        if not cmds.objExists(n):
            continue
        if prefix is not None:
            if not cmds.attributeQuery("kkVp2OutlinePrefix", node=n, exists=True):
                continue
            if str(cmds.getAttr(f"{n}.kkVp2OutlinePrefix") or "") != prefix:
                continue
        targets.append(n)
    if not targets:
        return 0
    # Delete deepest DAG paths first, then DG nodes
    targets.sort(key=lambda p: p.count("|"), reverse=True)
    deleted = 0
    for n in targets:
        if cmds.objExists(n):
            try:
                cmds.delete(n)
                deleted += 1
            except Exception:
                pass
    return deleted


def _build_flipped_token_set(winding_flipped_meshes: Optional[List[str]]) -> set:
    tokens = set()
    for fm in winding_flipped_meshes or []:
        if not fm:
            continue
        s = str(fm)
        tokens.add(s)
        short = s.split("|")[-1]
        tokens.add(short)
        tokens.add(short.split(":")[-1])
    return tokens


def _shape_matches_flipped(src_shape: str, parent_xform: str, flipped_tokens: set) -> bool:
    if not flipped_tokens:
        return False
    for cand in (src_shape, parent_xform):
        if not cand:
            continue
        short = cand.split("|")[-1]
        if cand in flipped_tokens or short in flipped_tokens or short.split(":")[-1] in flipped_tokens:
            return True
    return False


def _is_shader_transparent_or_cutout(shd: str) -> bool:
    if cmds.attributeQuery("kkAlphaMode", node=shd, exists=True):
        am = str(cmds.getAttr(f"{shd}.kkAlphaMode") or "").strip().lower()
        if am in ("cutout_soft", "mask", "blend"):
            return True
    return any(
        cmds.listConnections(f"{shd}.{p}", s=True, d=False)
        for p in ("opacity", "opacityR", "transparency", "transparencyR")
        if cmds.attributeQuery(p, node=shd, exists=True)
    )


def apply_material_cull_flags(
    prefix: Optional[str] = None,
    shader_map: Optional[Dict[int, str]] = None,
    winding_flipped_meshes: Optional[List[str]] = None,
) -> dict:
    """Sync Unity `CullMode` (`0=Off/doubleSided`, `1=Front`, `2=Back/singleSided`) to mesh shapes.

    - `kkDoubleSided == 1` or `kkCull == 0` always enables `doubleSided=1`.
    - `kkCull == 2` only disables `doubleSided` on non-overlay, non-transparent, non-flipped meshes.
    - Resolves targets via `shadingEngine` membership (safe with Maya `:` namespaces).
    """
    candidates: List[str] = []
    if isinstance(shader_map, dict) and shader_map:
        candidates = [s for s in shader_map.values() if s and cmds.objExists(s)]
    else:
        candidates = cmds.ls("*.kkCull", objectsOnly=True) or []

    flipped_tokens = _build_flipped_token_set(winding_flipped_meshes)
    force_double: set = set()
    single_candidates: set = set()
    sheer_shapes: set = set()
    non_sheer_shapes: set = set()
    skipped: Dict[str, int] = {"overlay": 0, "transparent": 0, "winding_flipped": 0, "multi_mat_double": 0}

    for shd in candidates:
        if (shader_map is None or not shader_map) and not _shader_matches_prefix(shd, prefix):
            continue
        if not cmds.objExists(shd):
            continue
        cull_val = int(round(_safe_float(cmds.getAttr(f"{shd}.kkCull"), -1.0))) if cmds.attributeQuery("kkCull", node=shd, exists=True) else -1
        is_ds = (cmds.attributeQuery("kkDoubleSided", node=shd, exists=True) and _safe_float(cmds.getAttr(f"{shd}.kkDoubleSided"), 0.0) >= 0.5)
        is_sheer = (cmds.attributeQuery("kkSheerAlpha", node=shd, exists=True) and _safe_float(cmds.getAttr(f"{shd}.kkSheerAlpha"), 0.0) >= 0.5)
        overlay_role = str(cmds.getAttr(f"{shd}.kkOverlayRole") or "").strip() if cmds.attributeQuery("kkOverlayRole", node=shd, exists=True) else ""
        is_trans = _is_shader_transparent_or_cutout(shd)

        if not (is_ds or is_sheer or cull_val == 0 or cull_val == 2):
            for sg in cmds.listConnections(f"{shd}.outColor", s=False, d=True, type="shadingEngine") or []:
                for member in cmds.sets(sg, q=True) or []:
                    base = member.split(".f[")[0]
                    if not cmds.objExists(base):
                        continue
                    shapes = [base] if cmds.nodeType(base) == "mesh" else (cmds.listRelatives(base, shapes=True, noIntermediate=True, fullPath=True) or [])
                    for shp in shapes:
                        if cmds.nodeType(shp) == "mesh":
                            non_sheer_shapes.add(shp)
            continue

        for sg in cmds.listConnections(f"{shd}.outColor", s=False, d=True, type="shadingEngine") or []:
            for member in cmds.sets(sg, q=True) or []:
                base = member.split(".f[")[0]
                if not cmds.objExists(base):
                    continue
                shapes = [base] if cmds.nodeType(base) == "mesh" else (cmds.listRelatives(base, shapes=True, noIntermediate=True, fullPath=True) or [])
                for shp in shapes:
                    if cmds.nodeType(shp) != "mesh":
                        continue
                    if is_sheer:
                        sheer_shapes.add(shp)
                        force_double.add(shp)
                    else:
                        non_sheer_shapes.add(shp)
                    if is_ds or cull_val == 0:
                        force_double.add(shp)
                    elif cull_val == 2 and not is_sheer:
                        parent_xf = (cmds.listRelatives(shp, parent=True, fullPath=True) or [""])[0]
                        is_opp = cmds.attributeQuery("opposite", node=shp, exists=True) and bool(cmds.getAttr(f"{shp}.opposite"))
                        if overlay_role:
                            skipped["overlay"] += 1
                        elif is_trans:
                            skipped["transparent"] += 1
                        elif is_opp or _shape_matches_flipped(shp, parent_xf, flipped_tokens):
                            skipped["winding_flipped"] += 1
                        else:
                            single_candidates.add(shp)

    for shp in sheer_shapes:
        if shp in non_sheer_shapes:
            continue
        for attr, val in (("castsShadows", 0), ("receiveShadows", 0), ("aiOpaque", 0)):
            if cmds.attributeQuery(attr, node=shp, exists=True):
                try:
                    cmds.setAttr(f"{shp}.{attr}", val)
                except Exception:
                    pass

    ds_count = 0
    for shp in force_double:
        try:
            cmds.setAttr(f"{shp}.doubleSided", 1)
            if cmds.attributeQuery("backfaceCulling", node=shp, exists=True):
                cmds.setAttr(f"{shp}.backfaceCulling", 0)
            ds_count += 1
        except Exception:
            pass

    ss_count = 0
    for shp in single_candidates:
        if shp in force_double:
            skipped["multi_mat_double"] += 1
            continue
        try:
            cmds.setAttr(f"{shp}.doubleSided", 0)
            if cmds.attributeQuery("backfaceCulling", node=shp, exists=True):
                cmds.setAttr(f"{shp}.backfaceCulling", 3)
            ss_count += 1
        except Exception:
            pass

    return {"double_sided": ds_count, "single_sided": ss_count, "skipped": skipped}


def build_vp2_toon_outlines(
    prefix: str,
    meshes: Optional[List[str]] = None,
    thickness: float = 0.08,
    color: Tuple[float, float, float] = (0.12, 0.08, 0.10),
    respect_material_line: bool = True,
    skip_transparent: bool = True,
    skip_eye_overlays: bool = True,
    skip_body_when_masked: bool = True,
    winding_flipped_meshes: Optional[List[str]] = None,
    shader_map: Optional[Dict[int, str]] = None,
) -> dict:
    """Build live-deforming VP2 inverted-hull outline shells for a character.

    Skips eye overlays, transparent/alpha-cutout cards, masked body meshes, and
    materials with explicit `kkLineWidth == 0.0`. Resolves targets via `shadingEngine`
    membership (safe with Maya `:` namespaces).
    """
    remove_vp2_toon_outlines(prefix=prefix)
    grp_name = sanitize_maya_name(f"{prefix}_KK_VP2Outlines_GRP")
    grp = cmds.createNode("transform", name=grp_name)
    _tag_vp2_outline_node(grp, prefix)
    cmds.addAttr(grp, longName="outlineThickness", attributeType="double", min=0.0, defaultValue=max(0.0, float(thickness)), keyable=True)
    cmds.addAttr(grp, longName="outlineEnabled", attributeType="bool", defaultValue=True, keyable=True)
    cmds.connectAttr(f"{grp}.outlineEnabled", f"{grp}.visibility", force=True)

    flipped_tokens = _build_flipped_token_set(winding_flipped_meshes)

    candidate_shapes: List[str] = []
    seen_shapes: set = set()
    if meshes:
        for m in meshes:
            if not cmds.objExists(m):
                continue
            shps = [m] if cmds.nodeType(m) == "mesh" else (cmds.listRelatives(m, shapes=True, noIntermediate=True, fullPath=True) or [])
            for s in shps:
                if s not in seen_shapes and cmds.nodeType(s) == "mesh":
                    seen_shapes.add(s)
                    candidate_shapes.append(s)
    else:
        if isinstance(shader_map, dict) and shader_map:
            shd_iter = [s for s in shader_map.values() if s and cmds.objExists(s)]
        else:
            shd_iter = [s for s in (cmds.ls(type=("standardSurface", "lambert")) or []) if _shader_matches_prefix(s, prefix)]
        for shd in shd_iter:
            for sg in cmds.listConnections(f"{shd}.outColor", s=False, d=True, type="shadingEngine") or []:
                for member in cmds.sets(sg, q=True) or []:
                    base = member.split(".f[")[0]
                    if not cmds.objExists(base):
                        continue
                    shps = [base] if cmds.nodeType(base) == "mesh" else (cmds.listRelatives(base, shapes=True, noIntermediate=True, fullPath=True) or [])
                    for s in shps:
                        if s not in seen_shapes and cmds.nodeType(s) == "mesh":
                            seen_shapes.add(s)
                            candidate_shapes.append(s)

    skipped: Dict[str, int] = {"owned": 0, "eye_overlay": 0, "transparent": 0, "masked_body": 0, "no_outline": 0}
    outline_shaders: List[str] = []
    created = 0

    default_shd = cmds.shadingNode("surfaceShader", asShader=True, name=sanitize_maya_name(f"{prefix}_kkOutline_shd"))
    cmds.setAttr(f"{default_shd}.outColor", float(color[0]), float(color[1]), float(color[2]), type="double3")
    default_sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=f"{default_shd}_SG")
    cmds.connectAttr(f"{default_shd}.outColor", f"{default_sg}.surfaceShader", force=True)
    _tag_vp2_outline_node(default_shd, prefix)
    _tag_vp2_outline_node(default_sg, prefix)
    outline_shaders.append(default_shd)
    color_sg_cache: Dict[Tuple[float, float, float], str] = {}

    def _get_outline_sg(rgb: Tuple[float, float, float]) -> str:
        key = (round(rgb[0], 3), round(rgb[1], 3), round(rgb[2], 3))
        if key in color_sg_cache:
            return color_sg_cache[key]
        shd = cmds.shadingNode("surfaceShader", asShader=True, name=sanitize_maya_name(f"{prefix}_kkOutline_c{len(color_sg_cache)}_shd"))
        cmds.setAttr(f"{shd}.outColor", key[0], key[1], key[2], type="double3")
        sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=f"{shd}_SG")
        cmds.connectAttr(f"{shd}.outColor", f"{sg}.surfaceShader", force=True)
        _tag_vp2_outline_node(shd, prefix)
        _tag_vp2_outline_node(sg, prefix)
        outline_shaders.append(shd)
        color_sg_cache[key] = sg
        return sg

    for src_shape in candidate_shapes:
        if cmds.attributeQuery("kkVp2OutlineOwned", node=src_shape, exists=True):
            skipped["owned"] += 1
            continue
        if cmds.getAttr(f"{src_shape}.intermediateObject"):
            continue

        assigned_shds: List[str] = []
        for sg in cmds.listConnections(src_shape, s=False, d=True, type="shadingEngine") or []:
            for s in cmds.listConnections(f"{sg}.surfaceShader", s=True, d=False) or []:
                if s not in assigned_shds:
                    assigned_shds.append(s)

        exclude_reason = ""
        for s in assigned_shds:
            if skip_eye_overlays and cmds.attributeQuery("kkOutlineExclude", node=s, exists=True):
                if float(cmds.getAttr(f"{s}.kkOutlineExclude")) >= 0.5:
                    exclude_reason = "eye_overlay"
                    break
            if skip_transparent:
                if any(cmds.listConnections(f"{s}.{p}", s=True, d=False) for p in ("opacity", "opacityR", "transparency", "transparencyR") if cmds.attributeQuery(p, node=s, exists=True)):
                    if skip_body_when_masked and any(k in s.lower() for k in ("cf_m_body", "cm_m_body")):
                        exclude_reason = "masked_body"
                    else:
                        exclude_reason = "transparent"
                    break
        if exclude_reason:
            skipped[exclude_reason] = skipped.get(exclude_reason, 0) + 1
            continue

        short_base = sanitize_maya_name(src_shape.split("|")[-1])
        parent_xform = (cmds.listRelatives(src_shape, parent=True, fullPath=True) or [""])[0]
        is_winding_flipped = _shape_matches_flipped(src_shape, parent_xform, flipped_tokens)
        extrude_sign = -1.0 if is_winding_flipped else 1.0
        thick_scale = 1.0
        target_sg = default_sg
        if respect_material_line and assigned_shds:
            pri_shd = assigned_shds[0]
            if cmds.attributeQuery("kkLineWidth", node=pri_shd, exists=True):
                lw = float(cmds.getAttr(f"{pri_shd}.kkLineWidth"))
                if 0.0 <= lw < 1e-6:
                    skipped["no_outline"] = skipped.get("no_outline", 0) + 1
                    continue
                if lw > 0.0:
                    thick_scale = max(0.25, min(3.0, lw / 0.005)) if lw <= 0.05 else max(0.25, min(3.0, lw))
            if cmds.attributeQuery("kkLineColor", node=pri_shd, exists=True):
                lc_vals = cmds.getAttr(f"{pri_shd}.kkLineColor")
                if lc_vals and len(lc_vals[0]) >= 3:
                    lr, lg, lb = float(lc_vals[0][0]), float(lc_vals[0][1]), float(lc_vals[0][2])
                    if not (lr > 0.98 and lg > 0.98 and lb > 0.98):
                        target_sg = _get_outline_sg((lr, lg, lb))

        out_xform = cmds.createNode("transform", parent=grp, name=f"{short_base}_kkOutline")
        out_shape = cmds.createNode("mesh", parent=out_xform, name=f"{short_base}_kkOutlineShape")
        pmv = cmds.createNode("polyMoveVertex", name=f"{short_base}_kkOutlinePush")
        cmds.setAttr(f"{pmv}.inputComponents", 1, "vtx[*]", type="componentList")

        total_scale = extrude_sign * thick_scale
        if abs(total_scale - 1.0) > 1e-4:
            md_w = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{short_base}_kkOutlineWMD")
            cmds.connectAttr(f"{grp}.outlineThickness", f"{md_w}.input1X", force=True)
            cmds.setAttr(f"{md_w}.input2X", total_scale)
            cmds.connectAttr(f"{md_w}.outputX", f"{pmv}.localTranslateZ", force=True)
            _tag_vp2_outline_node(md_w, prefix)
        else:
            cmds.connectAttr(f"{grp}.outlineThickness", f"{pmv}.localTranslateZ", force=True)

        cmds.connectAttr(f"{src_shape}.worldMesh[0]", f"{pmv}.inputPolymesh", force=True)
        if is_winding_flipped:
            cmds.connectAttr(f"{pmv}.output", f"{out_shape}.inMesh", force=True)
            created_nodes = (out_xform, out_shape, pmv)
        else:
            pn = cmds.createNode("polyNormal", name=f"{short_base}_kkOutlineFlip")
            cmds.setAttr(f"{pn}.inputComponents", 1, "f[*]", type="componentList")
            cmds.setAttr(f"{pn}.normalMode", 0)
            cmds.setAttr(f"{pn}.userNormalMode", 0)
            cmds.connectAttr(f"{pmv}.output", f"{pn}.inputPolymesh", force=True)
            cmds.connectAttr(f"{pn}.output", f"{out_shape}.inMesh", force=True)
            created_nodes = (out_xform, out_shape, pmv, pn)

        cmds.setAttr(f"{out_shape}.doubleSided", 0)
        cmds.setAttr(f"{out_shape}.opposite", 0)
        if cmds.attributeQuery("backfaceCulling", node=out_shape, exists=True):
            cmds.setAttr(f"{out_shape}.backfaceCulling", 3)
        for attr, val in (("castsShadows", 0), ("receiveShadows", 0), ("overrideEnabled", 1), ("overrideDisplayType", 2)):
            if cmds.attributeQuery(attr, node=out_shape, exists=True):
                cmds.setAttr(f"{out_shape}.{attr}", val)

        cmds.sets(out_shape, edit=True, forceElement=target_sg)
        for n in created_nodes:
            _tag_vp2_outline_node(n, prefix)
        created += 1

    return {
        "group": grp,
        "created": created,
        "skipped": skipped,
        "thickness": float(thickness),
        "shaders": outline_shaders,
    }


def set_vp2_outline_params(
    prefix: str,
    thickness: Optional[float] = None,
    color: Optional[Tuple[float, float, float]] = None,
    enabled: Optional[bool] = None,
) -> dict:
    """Update VP2 inverted-hull outline thickness, color, or visibility for `prefix`."""
    grp = sanitize_maya_name(f"{prefix}_KK_VP2Outlines_GRP")
    updated_grp = False
    updated_shaders = 0
    if cmds.objExists(grp):
        if thickness is not None and cmds.attributeQuery("outlineThickness", node=grp, exists=True):
            cmds.setAttr(f"{grp}.outlineThickness", max(0.0, float(thickness)))
            updated_grp = True
        if enabled is not None and cmds.attributeQuery("outlineEnabled", node=grp, exists=True):
            cmds.setAttr(f"{grp}.outlineEnabled", bool(enabled))
            updated_grp = True

    if color is not None:
        for n in cmds.ls("*.kkVp2OutlineOwned", objectsOnly=True, long=True) or []:
            if cmds.nodeType(n) != "surfaceShader":
                continue
            if cmds.attributeQuery("kkVp2OutlinePrefix", node=n, exists=True):
                if str(cmds.getAttr(f"{n}.kkVp2OutlinePrefix") or "") != prefix:
                    continue
                cmds.setAttr(f"{n}.outColor", float(color[0]), float(color[1]), float(color[2]), type="double3")
                updated_shaders += 1

    return {"group": grp, "updated_group": updated_grp, "updated_shaders": updated_shaders}
