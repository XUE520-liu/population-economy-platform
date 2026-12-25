# -*- coding: utf-8 -*-
"""Sensitive word filter with 3-tier classification for the community module.

Tiers:
    1. BANNED  — 禁止词: reject content entirely, penalty applied
    2. HIGH    — 高危词: auto-submit for admin review or high-severity report
    3. NORMAL  — 普通敏感词: mask characters, allow publish with penalty

Usage:
    from app.utils.sensitive import SensitiveFilter
    result = SensitiveFilter.check(content)
    # result: {"level": "banned"|"high"|"normal"|"clean", "words": [...], "masked": "..."}
"""

import re
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Tier 1: BANNED — 禁止词 (reject)
# --------------------------------------------------------------------------- #
BANNED_WORDS: List[str] = [
    "法轮功", "法轮大法", "真善忍",
    "自杀", "轻生", "自残",
    "毒品交易", "贩毒",
    "色情网站", "pornhub",
    "枪支买卖",
]

# --------------------------------------------------------------------------- #
# Tier 2: HIGH — 高危词 (auto-submit review)
# --------------------------------------------------------------------------- #
HIGH_RISK_WORDS: List[str] = [
    "赌博", "博彩", "六合彩",
    "吸毒", "大麻", "冰毒", "海洛因", "摇头丸",
    "色情", "黄色", "裸聊", "一夜情", "援交",
    "诈骗", "传销",
    "翻墙", "VPN翻墙",
    "代练", "代打",
    "代刷单",
]

# --------------------------------------------------------------------------- #
# Tier 3: NORMAL — 普通敏感词 (mask + penalty)
# --------------------------------------------------------------------------- #
NORMAL_SENSITIVE_WORDS: List[str] = [
    "操", "草泥马", "傻逼", "煞笔", "傻B", "sb", "SB", "Sb",
    "fuck", "Fuck", "FUCK", "shit", "Shit", "SHIT",
    "妈的", "他妈", "他娘", "狗日", "王八蛋", "婊子",
    "贱人", "贱货", "滚蛋", "去死", "找死",
    "黄色", "裸体",
    "管理员", "admin", "Admin", "ADMIN",
    "官方", "客服", "系统",
    "广告", "加微信", "加QQ", "私信我",
    "低价", "便宜卖",
]

# Combine for fast lookup
ALL_SENSITIVE = BANNED_WORDS + HIGH_RISK_WORDS + NORMAL_SENSITIVE_WORDS


class SensitiveCheckResult:
    """Result of a sensitive word check."""

    def __init__(self, level: str, words: List[str], masked_text: str = ""):
        self.level = level          # "clean" | "normal" | "high" | "banned"
        self.words = words          # matched words
        self.masked_text = masked_text  # text with normal words masked

    @property
    def is_clean(self) -> bool:
        return self.level == "clean"

    @property
    def is_normal(self) -> bool:
        return self.level == "normal"

    @property
    def is_high(self) -> bool:
        return self.level == "high"

    @property
    def is_banned(self) -> bool:
        return self.level == "banned"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "level": self.level,
            "words": self.words,
            "masked_text": self.masked_text,
        }


class SensitiveFilter:
    """3-tier sensitive word filter."""

    _banned_set = set(w.lower() for w in BANNED_WORDS)
    _high_set = set(w.lower() for w in HIGH_RISK_WORDS)
    _normal_set = set(w.lower() for w in NORMAL_SENSITIVE_WORDS)

    @classmethod
    def check(cls, text: str) -> SensitiveCheckResult:
        """Check text against all tiers, return the highest severity found.

        Priority: banned > high > normal > clean
        """
        if not text:
            return SensitiveCheckResult("clean", [])

        text_lower = text.lower()

        # Check banned first (highest priority)
        banned_matches = []
        for word in BANNED_WORDS:
            if word.lower() in text_lower:
                banned_matches.append(word)
        if banned_matches:
            return SensitiveCheckResult("banned", banned_matches, text)

        # Check high-risk
        high_matches = []
        for word in HIGH_RISK_WORDS:
            if word.lower() in text_lower:
                high_matches.append(word)
        if high_matches:
            return SensitiveCheckResult("high", high_matches, text)

        # Check normal sensitive
        normal_matches = []
        for word in NORMAL_SENSITIVE_WORDS:
            if word.lower() in text_lower:
                normal_matches.append(word)

        if normal_matches:
            masked = cls._mask_words(text, normal_matches)
            return SensitiveCheckResult("normal", normal_matches, masked)

        return SensitiveCheckResult("clean", [], text)

    @classmethod
    def check_nickname(cls, text: str) -> SensitiveCheckResult:
        """Filter for nickname — only check banned + high tiers."""
        if not text:
            return SensitiveCheckResult("clean", [])

        text_lower = text.lower()

        banned_matches = [w for w in BANNED_WORDS if w.lower() in text_lower]
        if banned_matches:
            return SensitiveCheckResult("banned", banned_matches)

        high_matches = [w for w in HIGH_RISK_WORDS if w.lower() in text_lower]
        if high_matches:
            return SensitiveCheckResult("high", high_matches)

        return SensitiveCheckResult("clean", [])

    @classmethod
    def _mask_words(cls, text: str, words: List[str], mask_char: str = "*") -> str:
        """Replace sensitive words in text with mask characters."""
        result = text
        for word in words:
            pattern = re.compile(re.escape(word), re.IGNORECASE)
            result = pattern.sub(mask_char * len(word), result)
        return result

    @classmethod
    def contains_banned(cls, text: str) -> bool:
        """Quick check: does text contain any banned word?"""
        if not text:
            return False
        text_lower = text.lower()
        return any(w.lower() in text_lower for w in BANNED_WORDS)

    @classmethod
    def contains_high(cls, text: str) -> bool:
        """Quick check: does text contain any high-risk word?"""
        if not text:
            return False
        text_lower = text.lower()
        return any(w.lower() in text_lower for w in HIGH_RISK_WORDS)

    @classmethod
    def find_all_matches(cls, text: str) -> List[Dict[str, Any]]:
        """Find all matched words with their tier classification."""
        if not text:
            return []

        text_lower = text.lower()
        matches = []

        for word in BANNED_WORDS:
            if word.lower() in text_lower:
                matches.append({"word": word, "tier": "banned"})
        for word in HIGH_RISK_WORDS:
            if word.lower() in text_lower:
                matches.append({"word": word, "tier": "high"})
        for word in NORMAL_SENSITIVE_WORDS:
            if word.lower() in text_lower:
                matches.append({"word": word, "tier": "normal"})

        return matches


# Backward compatibility
def contains_sensitive(text: str) -> bool:
    """Check if text contains any sensitive word (any tier)."""
    return not SensitiveFilter.check(text).is_clean


def find_sensitive_words(text: str) -> List[str]:
    """Find all sensitive words in text."""
    return [m["word"] for m in SensitiveFilter.find_all_matches(text)]


def mask_sensitive(text: str, mask_char: str = "*") -> str:
    """Mask all sensitive words (only normal tier, banned/high should be rejected)."""
    result = SensitiveFilter.check(text)
    if result.level == "normal":
        return result.masked_text
    return text