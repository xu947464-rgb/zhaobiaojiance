"""
招投标采集系统 - 配置文件
根据您的业务方向定制的关键词库和数据源配置
"""

# ============================================================
# 核心关键词配置（根据您的业务三大方向）
# ============================================================

KEYWORDS = [
    # 方向一：核心产品与服务
    "工业机器人", "机器人实训", "具身智能", "工业互联网", "智能制造",
    "实训室建设", "实训基地建设", "人工智能实训", "以旧换新",
    "国家级高技能人才培训基地",

    # 方向二：院校场景（高频采购方向）
    "机器人实训室", "智能制造实训", "虚拟仿真实训", "机电一体化实训",
    "工业机器人应用编程", "智能制造应用平台", "职业院校实训",
    "高职院校智能制造", "产教融合实训",

    # 方向三：技术专项
    "数字孪生", "工业视觉", "自动化产线", "仿真平台",
    "产线仿真", "工业实验室", "国际化实训", "科研平台建设",
    "质量提升项目", "奖补资金申报", "高技能人才培训",
    "电气自动化实训", "产教融合基地",
]

# 关键词分组（用于过滤和统计）
KEYWORD_GROUPS = {
    "机器人类": ["工业机器人", "机器人实训", "具身智能", "机器人实训室"],
    "智能制造类": ["智能制造", "智能制造实训", "职业院校实训", "高职院校智能制造"],
    "人工智能类": ["人工智能实训", "人工智能"],
    "院校项目": ["职业院校实训", "高职院校智能制造", "产教融合实训", "产教融合基地"],
    "政策项目": ["国家级高技能人才培训基地", "质量提升项目", "奖补资金申报"],
}

# ============================================================
# 数据源配置
# ============================================================

SOURCES = {
    "ccgp": {
        "name": "中国政府采购网",
        "url": "https://search.ccgp.gov.cn/bxsearch",
        "enabled": True,
        "priority": 1,
        "notes": "官方平台，数据权威，覆盖全国政府采购项目",
    },
    "caimao": {
        "name": "采招网",
        "url": "https://www.cebpubservice.com",
        "enabled": True,
        "priority": 2,
        "notes": "综合招标信息平台",
    },
    "bidlink": {
        "name": "必联网",
        "url": "https://www.bidlink.com.cn",
        "enabled": True,
        "priority": 2,
        "notes": "支持JSON接口，数据结构化好",
    },
    "chinabidding": {
        "name": "中国招投标公共服务平台",
        "url": "https://www.chinabidding.mofcom.gov.cn",
        "enabled": False,  # 需要登录
        "priority": 3,
        "notes": "需要账号，可手动导出",
    },
}

# ============================================================
# 反爬配置
# ============================================================

HEADERS_POOL = [
    {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
    },
    {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.8",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
    },
    {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/121.0",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.8,zh-TW;q=0.7",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
    },
]

# ============================================================
# 过滤规则
# ============================================================

# 排除词（含这些词的标题不采集）
EXCLUDE_KEYWORDS = ["房屋维修", "道路施工", "绿化", "餐饮", "保洁", "安保", "印刷"]

# 金额过滤（万元，低于此金额不采集，0=不过滤）
MIN_BUDGET_WAN = 0

# 采集时间范围（天）
CRAWL_DATE_RANGE_DAYS = 30

# 请求间隔（秒）
REQUEST_DELAY_MIN = 1.5
REQUEST_DELAY_MAX = 3.5

# 每个关键词每个源最多采集页数
MAX_PAGES_PER_QUERY = 5
