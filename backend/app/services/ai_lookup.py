"""精确数据查询服务：为 AI 助手提供平台数据集的取数支持。

流程：
1. 从用户问题中提取 国家 / 年份 / 指标 关键词
2. 直接查询平台数据集（联合国 WPP 人口 + 世界银行经济）
3. 把查到的精确值格式化为中文「查询结果」文本
4. 由 ai_agent 作为 grounding 消息注入对话，模型据此直接回答精确值，
   并在结尾引导用户到对应页面查看更多信息。

查询失败时返回 None，不影响 AI 正常对话流程。
"""
import re
from functools import lru_cache

import pandas as pd

from app.config import POPULATION_FILE, ECONOMY_FILE, POPULATION_SCALE

# --------------------------------------------------------------------------- #
# 数据加载（进程内缓存，仅保留国家级数据）
# --------------------------------------------------------------------------- #
_POP_COLS = ['Location', 'Time', 'ISO3_code', 'TPopulation1July', 'PopDensity',
             'PopGrowthRate', 'CBR', 'CDR', 'TFR', 'LEx', 'IMR', 'NetMigrations']


@lru_cache(maxsize=1)
def _pop_df() -> pd.DataFrame:
    df = pd.read_csv(POPULATION_FILE, low_memory=False)
    df = df[df['LocTypeName'] == 'Country/Area']
    if df.empty:  # 兜底：LocTypeName 取值变化时不过滤
        df = pd.read_csv(POPULATION_FILE, low_memory=False)
    df = df[_POP_COLS].copy()
    # 源 CSV 人口/净迁移单位为千人，统一乘 POPULATION_SCALE 转为"人"，
    # 与 services/predict/data_loader.py 的口径保持一致
    for col in ('TPopulation1July', 'NetMigrations'):
        df[col] = df[col] * POPULATION_SCALE
    return df


@lru_cache(maxsize=1)
def _econ_df() -> pd.DataFrame:
    df = pd.read_csv(ECONOMY_FILE)
    df.columns = df.columns.str.strip()
    df = df.rename(columns={'economy': 'iso_code'})
    return df


@lru_cache(maxsize=1)
def _country_index():
    """数据集中全部国家名（小写），用于英文匹配。"""
    return set(_pop_df()['Location'].dropna().str.lower().unique())


# --------------------------------------------------------------------------- #
# 关键词定义
# --------------------------------------------------------------------------- #
# 中文别名 -> 数据集标准国名（WPP 2024 命名）
_ZH_ALIASES = {
    '中国': 'China', '美国': 'United States of America', '日本': 'Japan',
    '韩国': 'Republic of Korea', '朝鲜': "Dem. People's Republic of Korea",
    '英国': 'United Kingdom', '法国': 'France', '德国': 'Germany',
    '印度': 'India', '俄罗斯': 'Russian Federation', '巴西': 'Brazil',
    '加拿大': 'Canada', '澳大利亚': 'Australia', '意大利': 'Italy',
    '西班牙': 'Spain', '墨西哥': 'Mexico', '印尼': 'Indonesia',
    '印度尼西亚': 'Indonesia', '越南': 'Viet Nam', '泰国': 'Thailand',
    '新加坡': 'Singapore', '埃及': 'Egypt', '尼日利亚': 'Nigeria',
    '南非': 'South Africa', '沙特': 'Saudi Arabia', '阿联酋': 'United Arab Emirates',
    '巴基斯坦': 'Pakistan', '孟加拉国': 'Bangladesh', '菲律宾': 'Philippines',
    '马来西亚': 'Malaysia', '阿根廷': 'Argentina', '土耳其': 'Türkiye',
    '荷兰': 'Netherlands', '瑞士': 'Switzerland', '瑞典': 'Sweden',
    '挪威': 'Norway', '波兰': 'Poland', '乌克兰': 'Ukraine',
    '以色列': 'Israel', '新西兰': 'New Zealand', '蒙古': 'Mongolia',
    '中国香港': 'China, Hong Kong SAR', '中国澳门': 'China, Macao SAR',
    '中国台湾': 'China, Taiwan Province of China',
}

# 指标关键词 -> (数据源, 列名, 显示名, 格式化器)。顺序即匹配优先级（长词优先）。
_INDICATORS = [
    (('人均gdp', '人均国内生产总值'), 'econ', 'GDP_per_capita_current_USD', '人均GDP', 'usd'),
    (('gdp增长率', 'gdp增速', '经济增长率', '经济增速'), 'econ', 'GDP_growth_pct', 'GDP增长率', 'percent'),
    (('gdp总量', '国内生产总值', '经济总量', '经济规模', 'gdp'), 'econ', 'GDP_current_USD', 'GDP', 'usd_tn'),
    (('人口密度',), 'pop', 'PopDensity', '人口密度', 'density'),
    (('总和生育率', '生育率', 'tfr'), 'pop', 'TFR', '总和生育率', 'f2'),
    (('婴儿死亡率',), 'pop', 'IMR', '婴儿死亡率', 'permille'),
    (('预期寿命', '期望寿命', '人均寿命'), 'pop', 'LEx', '预期寿命', 'years'),
    (('净移民', '移民数量'), 'pop', 'NetMigrations', '净迁移', 'migrants'),
    (('人口增长率',), 'pop', 'PopGrowthRate', '人口增长率', 'percent'),
    (('出生率',), 'pop', 'CBR', '粗出生率', 'permille'),
    (('死亡率',), 'pop', 'CDR', '粗死亡率', 'permille'),
    (('人口数量', '总人口', '人口规模', '人口总数', '人口'), 'pop', 'TPopulation1July', '总人口', 'people'),
]

# 未识别到指标时的默认查询项（人口数量 + 经济数量）
_DEFAULT_INDICATORS = [
    ('pop', 'TPopulation1July', '总人口', 'people'),
    ('econ', 'GDP_current_USD', 'GDP', 'usd_tn'),
    ('econ', 'GDP_per_capita_current_USD', '人均GDP', 'usd'),
]

_GUIDE = (
    '【回答要求】以上数值来自平台数据集（人口：联合国 WPP 2024 中位方案；'
    '经济：世界银行），请直接引用作答并注明国家与年份，不要编造未列出的数值。'
    '回答末尾用一两句话告诉用户如何查看更多信息：人口类问题推荐「人口趋势洞察」'
    '「全球人口经济对比」；经济类问题推荐「经济指标预测」「全球人口经济对比」；'
    '未来预测推荐「人口数据预测」「自定义人口预测」。禁止出现任何文件名。'
)

# --------------------------------------------------------------------------- #
# 提取与格式化
# --------------------------------------------------------------------------- #
_YEAR_RE = re.compile(r'(?<!\d)(19[5-9]\d|20[0-9]\d|2100)(?!\d)')


def _extract_years(q: str):
    years = sorted(set(int(m.group(1)) for m in _YEAR_RE.finditer(q)))
    return years[:3]


def _extract_countries(q: str, q_lower: str):
    """返回命中的标准国名列表（最多 2 个，按命中文本长度降序）。"""
    hits = {}  # 标准名 -> 命中文本长度（用于排序）
    work = q
    # 中文别名（先长后短，命中后抹除，避免"中国"抢先命中"中国香港"问题）
    for alias in sorted(_ZH_ALIASES, key=len, reverse=True):
        if alias in work:
            std = _ZH_ALIASES[alias]
            if std.lower() in _country_index():
                hits[std] = max(hits.get(std, 0), len(alias))
                work = work.replace(alias, '#')
    # 英文国名（词边界匹配，避免 oman 命中 romania、niger 命中 nigeria）
    all_names = list(_pop_df()['Location'].dropna().unique())
    for std in all_names:
        lower = std.lower()
        pat = r'(?<![a-z])' + re.escape(lower) + r'(?![a-z])'
        if re.search(pat, q_lower):
            hits[std] = max(hits.get(std, 0), len(lower))
    ordered = sorted(hits, key=lambda n: -hits[n])
    return ordered[:2]


def _match_indicators(q_lower: str):
    """长词优先匹配指标；命中的关键词从问题中抹除，避免'人口增长率'
    同时触发'人口'与'增长率'。返回 [(source, col, label, fmt)]。"""
    matched, work = [], q_lower
    for kws, source, col, label, fmt in _INDICATORS:
        for kw in sorted(kws, key=len, reverse=True):
            if kw in work:
                matched.append((source, col, label, fmt))
                work = work.replace(kw, '#')
                break
    return matched


def _fmt(value, kind: str) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return ''
    if kind == 'people':
        raw = f'（{v:,.0f}人）' if v >= 1e4 else ''
        if abs(v) >= 1e8:
            return f'{v / 1e8:.2f}亿人{raw}'
        if abs(v) >= 1e4:
            return f'{v / 1e4:.1f}万人{raw}'
        return f'{v:.0f}人'
    if kind == 'usd_tn':
        raw = f'（{v:,.0f}美元）'
        if abs(v) >= 1e12:
            return f'{v / 1e12:.2f}万亿美元{raw}'
        if abs(v) >= 1e8:
            return f'{v / 1e8:.0f}亿美元{raw}'
        return f'{v:,.0f}美元'
    if kind == 'usd':
        return f'{v:,.0f}美元'
    if kind == 'percent':
        return f'{v:.2f}%'
    if kind == 'density':
        return f'{v:.1f}人/平方公里'
    if kind == 'permille':
        return f'{v:.1f}‰'
    if kind == 'years':
        return f'{v:.1f}岁'
    if kind == 'f2':
        return f'{v:.2f}'
    if kind == 'migrants':  # df 中已乘 POPULATION_SCALE 转为"人"，此处仅换算为万人
        return f'{v / 1e4:+.1f}万人'
    return f'{v:g}'


# --------------------------------------------------------------------------- #
# 主入口
# --------------------------------------------------------------------------- #
def lookup_facts(question: str):
    """从问题中提取国家/年份/指标并查询精确值。

    返回供 LLM 引用的「查询结果」文本；问题不是精确数据查询时返回 None。
    任何内部异常都吞掉并返回 None，保证聊天主流程不受影响。
    """
    try:
        return _lookup(question)
    except Exception:
        return None


def _lookup(question: str):
    q_lower = question.lower()
    years = _extract_years(question)
    countries = _extract_countries(question, q_lower)
    if not countries or not years:
        return None

    indicators = _match_indicators(q_lower) or _DEFAULT_INDICATORS
    pdf, edf = _pop_df(), _econ_df()

    lines = ['【平台数据库查询结果（已核实，可直接引用）】']
    found_any = False
    for loc in countries:
        pdf_loc = pdf[pdf['Location'] == loc]
        iso3 = pdf_loc['ISO3_code'].dropna().iloc[0] if not pdf_loc.empty else None
        for year in years:
            block = [f'{loc} {year}年：']
            block_hit = False
            # 人口类指标
            prow = pdf_loc[pdf_loc['Time'] == year]
            if not prow.empty:
                prow = prow.iloc[0]
                for src, col, label, fmt in indicators:
                    if src != 'pop' or col not in prow.index:
                        continue
                    text = _fmt(prow[col], fmt)
                    if text:
                        block.append(f'- {label}：{text}')
                        block_hit = True
            # 经济类指标
            if iso3:
                erow = edf[(edf['iso_code'] == iso3) & (edf['year'] == year)]
                if not erow.empty:
                    erow = erow.iloc[0]
                    for src, col, label, fmt in indicators:
                        if src != 'econ' or col not in erow.index:
                            continue
                        text = _fmt(erow[col], fmt)
                        if text:
                            block.append(f'- {label}：{text}')
                            block_hit = True
            if block_hit:
                lines.extend(block)
                found_any = True
            else:
                lines.append(f'{loc} {year}年：数据集未收录该年份数据')
    if not found_any:
        return None
    lines.append(_GUIDE)
    return '\n'.join(lines)
