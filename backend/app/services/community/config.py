# -*- coding: utf-8 -*-
"""Community module configuration — risk thresholds, reputation zones, feature flags.

These defaults are seeded into the system_configs table on first start.
Admins can adjust them at runtime via the admin interface.
"""

# --------------------------------------------------------------------------- #
# Reputation score zones — dynamic permission tiers
# --------------------------------------------------------------------------- #
REP_ZONE_HIGH = (80, 100)       # 高信誉区：全部功能正常
REP_ZONE_MID_HIGH = (60, 79)    # 次高区：发帖需审核，评论敏感词自动折叠
REP_ZONE_MID = (40, 59)         # 中区间：禁止发帖，评论需审核
REP_ZONE_LOW = (20, 39)         # 低区间：仅可浏览，禁止互动
REP_ZONE_CRITICAL = (0, 19)     # 极低区：账号冻结，仅浏览公开内容

REP_ZONE_NAMES = {
    "high": "高信誉",
    "mid_high": "次高信誉",
    "mid": "中等信誉",
    "low": "低信誉",
    "critical": "极低信誉",
}


def get_rep_zone(score: int) -> str:
    """Get the reputation zone name for a given score."""
    if score >= REP_ZONE_HIGH[0]:
        return "high"
    elif score >= REP_ZONE_MID_HIGH[0]:
        return "mid_high"
    elif score >= REP_ZONE_MID[0]:
        return "mid"
    elif score >= REP_ZONE_LOW[0]:
        return "low"
    else:
        return "critical"


def get_zone_restrictions(zone: str) -> dict:
    """Get the permission restrictions for a reputation zone."""
    restrictions = {
        "high": {
            "can_post": True,
            "can_comment": True,
            "can_like": True,
            "can_bookmark": True,
            "post_needs_review": False,
            "comment_needs_review": False,
            "comment_auto_collapse": False,
        },
        "mid_high": {
            "can_post": True,
            "can_comment": True,
            "can_like": True,
            "can_bookmark": True,
            "post_needs_review": True,
            "comment_needs_review": False,
            "comment_auto_collapse": False,  # only if sensitive word
        },
        "mid": {
            "can_post": False,
            "can_comment": True,
            "can_like": True,
            "can_bookmark": True,
            "post_needs_review": False,
            "comment_needs_review": True,
            "comment_auto_collapse": True,
        },
        "low": {
            "can_post": False,
            "can_comment": False,
            "can_like": False,
            "can_bookmark": False,
            "post_needs_review": False,
            "comment_needs_review": False,
            "comment_auto_collapse": False,
        },
        "critical": {
            "can_post": False,
            "can_comment": False,
            "can_like": False,
            "can_bookmark": False,
            "post_needs_review": False,
            "comment_needs_review": False,
            "comment_auto_collapse": False,
        },
    }
    return restrictions.get(zone, restrictions["critical"])


# --------------------------------------------------------------------------- #
# Default penalty / recovery values
# --------------------------------------------------------------------------- #
DEFAULT_PENALTY_POST_SENSITIVE = -5     # 发布含敏感词帖子扣分
DEFAULT_PENALTY_COMMENT_SENSITIVE = -2  # 评论含敏感词扣分
DEFAULT_PENALTY_POST_BANNED = -15       # 发布含禁止词帖子扣分
DEFAULT_PENALTY_HIGH_RISK = -20        # 命中高危词扣分
DEFAULT_PENALTY_OFFENSIVE = -10        # 被举报判定违规扣分

DEFAULT_RECOVERY_AMOUNT = 2             # 每周无违规自动回血分值
DEFAULT_RECOVERY_INTERVAL_DAYS = 7     # 回血检测间隔（天）

# --------------------------------------------------------------------------- #
# Post / comment limits
# --------------------------------------------------------------------------- #
MAX_POST_IMAGES = 9
MAX_IMAGE_SIZE_MB = 5
MAX_POST_TITLE_LENGTH = 200
MAX_POST_CONTENT_LENGTH = 5000
MAX_COMMENT_LENGTH = 1000

# New user cooldown
NEW_USER_COOLDOWN_HOURS = 24           # 新用户冷却时间
NEW_USER_MAX_POSTS_DAILY = 3           # 新用户每日最大发帖数

# --------------------------------------------------------------------------- #
# Jury settings
# --------------------------------------------------------------------------- #
JURY_VOTE_COUNT = 5                    # 每轮评审人数（奇数）
JURY_VOTE_DEADLINE_HOURS = 48          # 投票时限
JURY_PASS_THRESHOLD = 0.6              # 通过门槛（60%以上）
JURY_MIN_VOTES = 3                     # 最低投票数（达到此数才能出结果）

# --------------------------------------------------------------------------- #
# Report reasons
# --------------------------------------------------------------------------- #
REPORT_REASONS = [
    ("spam", "垃圾广告"),
    ("abuse", "辱骂攻击"),
    ("pornography", "色情低俗"),
    ("violence", "暴力血腥"),
    ("fraud", "诈骗欺诈"),
    ("other", "其他违规"),
]

# --------------------------------------------------------------------------- #
# Default system configs (seeded on first init)
# --------------------------------------------------------------------------- #
DEFAULT_SYSTEM_CONFIGS = [
    # Reputation zone boundaries
    {"key": "rep_zone_high_min", "value": "80", "description": "高信誉区下限"},
    {"key": "rep_zone_mid_high_min", "value": "60", "description": "次高信誉区下限"},
    {"key": "rep_zone_mid_min", "value": "40", "description": "中等信誉区下限"},
    {"key": "rep_zone_low_min", "value": "20", "description": "低信誉区下限"},

    # Penalty values
    {"key": "penalty_post_sensitive", "value": "-5", "description": "发帖含普通敏感词扣分"},
    {"key": "penalty_comment_sensitive", "value": "-2", "description": "评论含普通敏感词扣分"},
    {"key": "penalty_post_banned", "value": "-15", "description": "发帖含禁止词扣分"},
    {"key": "penalty_high_risk", "value": "-20", "description": "命中高危词扣分"},
    {"key": "penalty_offensive", "value": "-10", "description": "被判定违规扣分"},

    # Recovery
    {"key": "recovery_amount", "value": "2", "description": "每周自动回血分值"},
    {"key": "recovery_interval_days", "value": "7", "description": "回血检测间隔（天）"},

    # Post limits
    {"key": "max_post_images", "value": "9", "description": "每帖最大图片数"},
    {"key": "max_image_size_mb", "value": "5", "description": "单张图片最大MB"},
    {"key": "new_user_cooldown_hours", "value": "24", "description": "新用户冷却时间（小时）"},
    {"key": "new_user_max_posts_daily", "value": "3", "description": "新用户每日最大发帖数"},

    # Jury
    {"key": "jury_vote_count", "value": "5", "description": "每轮评审人数"},
    {"key": "jury_vote_deadline_hours", "value": "48", "description": "投票时限（小时）"},
    {"key": "jury_pass_threshold", "value": "0.6", "description": "评审通过门槛"},
    {"key": "jury_min_votes", "value": "3", "description": "最低投票数"},

    # Feature flags
    {"key": "enable_jury_system", "value": "true", "description": "启用大众评审系统"},
    {"key": "enable_recovery", "value": "true", "description": "启用信誉自动回血"},
    {"key": "enable_new_user_limit", "value": "true", "description": "启用新用户发帖限制"},
    {"key": "enable_third_party_audit", "value": "false", "description": "启用第三方内容安全接口"},
]