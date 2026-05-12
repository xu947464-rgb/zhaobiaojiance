"""
招投标采集系统 v7.0 —— 直连官方平台 + AI精准过滤版

直连4个核心平台（覆盖全国约80%招标信息）：
  1. 中国政府采购网 ccgp.gov.cn      → 政府采购（院校/机关/事业单位）
  2. 全国公共资源交易平台 ggzy.gov.cn  → 工程+服务类大项目
  3. 必联网 bidlink.com.cn           → 企业采购（制造业/工业类）
  4. 中国招标投标公共服务平台 cebpubservice.com → 大型工程招标

流程：直连平台API → 规则粗筛 → AI精准打分 → 分类输出
"""

import requests
import time
import os
import re
import json
from datetime import datetime, timedelta
from bs4 import BeautifulSoup

# ============================================================
# 配置区（按需修改）
# ============================================================

KEYWORDS = [
    "工业机器人", "机器人实训", "智能制造实训",
    "人工智能实训", "实训室建设", "实训基地",
    "产教融合", "虚拟仿真实训", "机电一体化",
    "数字孪生", "工业视觉", "高技能人才培训",
    "具身智能", "工业互联网",
]

MIN_BUDGET_WAN  = 30    # 金额下限（万元），低于此值过滤
DATE_RANGE_DAYS = 30    # 采集近多少天
AI_SCORE_MIN    = 6     # AI相关性评分下限（0-10），低于此值过滤
MAX_PAGES       = 3     # 每个关键词每个平台最多采几页

SAVE_DIR = os.path.join(os.path.expanduser("~"), "Desktop", "招投标采集结果")

COMPANY_BIZ = """
主营：工业机器人、具身智能、工业互联网、智能制造实训室、人工智能实训平台、
产教融合基地建设、虚拟仿真、机电一体化、数字孪生、工业视觉、以旧换新改造。
客户：职业院校、高职院校、技工院校、政府培训机构、企业培训中心。
产品形态：实训设备 + 软件平台 + 整体解决方案。
"""

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Connection": "keep-alive",
}

# ============================================================
# 平台1：中国政府采购网 ccgp.gov.cn
# ============================================================

def crawl_ccgp(keyword: str, page: int = 1) -> list[dict]:
    """
    中国政府采购网搜索接口
    覆盖：政府机关、院校、事业单位采购
    """
    session = requests.Session()
    # 先访问首页获取Cookie（部分情况需要）
    try:
        session.get("https://www.ccgp.gov.cn/", headers=HEADERS, timeout=8)
        time.sleep(0.5)
    except Exception:
        pass

    url = "https://search.ccgp.gov.cn/bxsearch"
    params = {
        "searchtype": "1",
        "page_index":  str(page),
        "bidSort":     "0",
        "bidType":     "0",       # 0=全部类型
        "dbselect":    "bidx",
        "kw":          keyword,
        "start_time":  (datetime.now() - timedelta(days=DATE_RANGE_DAYS)).strftime("%Y:%m:%d"),
        "end_time":    datetime.now().strftime("%Y:%m:%d"),
        "timeType":    "6",
        "buyerName":   "",
        "projectId":   "",
        "pinMark":     "",
        "displayZone": "",
        "zoneId":      "",
        "pppStatus":   "0",
        "agentName":   "",
    }

    try:
        resp = session.get(url, params=params, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"    ccgp 状态码异常: {resp.status_code}")
            return []

        resp.encoding = resp.apparent_encoding or "utf-8"
        soup = BeautifulSoup(resp.text, "html.parser")

        # 尝试多种选择器，适配页面结构变化
        items = (
            soup.select("ul.vT-srch-result-list-bid li") or
            soup.select(".srch-result-list li") or
            soup.select("li.bid-item")
        )

        results = []
        for item in items:
            try:
                a = (
                    item.select_one("a.vT-srch-result-list-bid-title") or
                    item.select_one("h4 a") or
                    item.select_one("a[href*='cggg']") or
                    item.select_one("a")
                )
                if not a or len(a.get_text(strip=True)) < 5:
                    continue

                title = a.get_text(strip=True)
                link  = a.get("href", "")
                if link and not link.startswith("http"):
                    link = "https://www.ccgp.gov.cn" + link

                full_text = item.get_text(" ", strip=True)
                buyer, pub_date, region = "", "", ""

                for span in item.select("span, p, td"):
                    t = span.get_text(strip=True)
                    if "采购人" in t:
                        buyer = re.sub(r"采购人[：:]\s*", "", t).strip()[:40]
                    elif re.search(r"\d{4}[-/年]\d{1,2}", t):
                        pub_date = re.sub(r"[年月]", "-", t).strip()[:12]

                region = _extract_province(full_text)

                results.append(_make_record(
                    title=title, link=link, source="中国政府采购网",
                    keyword=keyword, buyer=buyer,
                    region=region, pub_date=pub_date,
                ))
            except Exception:
                continue

        return results

    except requests.exceptions.ConnectionError:
        print("    ccgp 连接失败，请检查网络")
        return []
    except Exception as e:
        print(f"    ccgp 异常: {type(e).__name__}: {e}")
        return []


# ============================================================
# 平台2：全国公共资源交易平台 ggzy.gov.cn
# ============================================================

def crawl_ggzy(keyword: str, page: int = 1) -> list[dict]:
    """
    全国公共资源交易平台
    覆盖：工程建设、政府采购、产权交易、土地矿产
    """
    url = "http://deal.ggzy.gov.cn/ds/deal/dealList_find.jsp"
    payload = {
        "TIMEBEGIN_SHOW": (datetime.now() - timedelta(days=DATE_RANGE_DAYS)).strftime("%Y-%m-%d"),
        "TIMEEND_SHOW":   datetime.now().strftime("%Y-%m-%d"),
        "TIMEBEGIN":      (datetime.now() - timedelta(days=DATE_RANGE_DAYS)).strftime("%Y-%m-%d"),
        "TIMEEND":        datetime.now().strftime("%Y-%m-%d"),
        "SOURCE_TYPE":    "1",
        "DEAL_TIME":      "01",
        "DEAL_TYPE":      "01",
        "DEAL_CLASSIFY":  "01",
        "DEAL_STAGE":     "0100",
        "DEAL_PROVINCE":  "0",
        "DEAL_CITY":      "00",
        "DEAL_PLATFORM":  "0",
        "DEAL_CONTENT":   keyword,
        "START":          str((page - 1) * 10 + 1),
        "END":            str(page * 10),
        "iDisplayStart":  str((page - 1) * 10),
        "iDisplayLength": "10",
    }

    try:
        resp = requests.post(url, data=payload, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            return []

        data = resp.json()
        items = data.get("data", data.get("aaData", []))
        results = []

        for item in items:
            title = (item.get("DEAL_NAME") or item.get("dealName") or
                     item.get("title") or "").strip()
            if not title:
                continue
            results.append(_make_record(
                title    = title,
                link     = item.get("DEAL_URL", item.get("dealUrl", "")),
                source   = "全国公共资源交易平台",
                keyword  = keyword,
                buyer    = item.get("DEAL_BUYER", item.get("tenderee", "")),
                region   = item.get("DEAL_PROVINCE_NAME", item.get("province", "")),
                pub_date = item.get("DEAL_TIME", item.get("publishTime", "")),
                budget   = str(item.get("DEAL_MONEY", item.get("budgetMoney", ""))),
            ))
        return results

    except Exception as e:
        print(f"    ggzy 异常: {e}")
        return []


# ============================================================
# 平台3：必联网 bidlink.com.cn（企业采购）
# ============================================================

def crawl_bidlink(keyword: str, page: int = 1) -> list[dict]:
    """
    必联网：企业采购、工业制造类项目
    支持JSON接口，数据结构化程度高
    """
    url = "https://www.bidlink.com.cn/national/app/prj/search/search.action"
    payload = {
        "condition.keyWord":          keyword,
        "condition.publishDateBegin": (datetime.now() - timedelta(days=DATE_RANGE_DAYS)).strftime("%Y-%m-%d"),
        "condition.publishDateEnd":   datetime.now().strftime("%Y-%m-%d"),
        "pageNo":    str(page),
        "pageSize":  "20",
        "condition.prjTypeFilter": "",
    }

    try:
        resp = requests.post(url, data=payload, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            return []

        data = resp.json()
        results = []
        for item in data.get("list", data.get("data", [])):
            title = (item.get("prjName") or item.get("projectName") or "").strip()
            if not title:
                continue
            prj_id = item.get("prjId", item.get("projectId", ""))
            link   = f"https://www.bidlink.com.cn/national/app/prj/detail/{prj_id}" if prj_id else ""
            results.append(_make_record(
                title    = title,
                link     = link,
                source   = "必联网",
                keyword  = keyword,
                buyer    = item.get("tenderee", item.get("buyerName", "")),
                region   = item.get("province", "") + item.get("city", ""),
                pub_date = item.get("publishDate", ""),
                budget   = str(item.get("budgetAmount", "")),
                deadline = item.get("applyEndDate", ""),
            ))
        return results

    except Exception as e:
        print(f"    bidlink 异常: {e}")
        return []


# ============================================================
# 平台4：中国招标投标公共服务平台 cebpubservice.com
# ============================================================

def crawl_cebpub(keyword: str, page: int = 1) -> list[dict]:
    """
    中国招标投标公共服务平台：大型工程、政府服务类
    """
    url = "https://www.cebpubservice.com/ctpsite/pubservice/queryForPage.do"
    params = {
        "method":               "getList",
        "selectKey":            keyword,
        "pager.currentPage":    str(page),
        "pager.pageSize":       "20",
        "publishedDateBegin":   (datetime.now() - timedelta(days=DATE_RANGE_DAYS)).strftime("%Y-%m-%d"),
        "publishedDateEnd":     datetime.now().strftime("%Y-%m-%d"),
    }

    try:
        resp = requests.get(url, params=params, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            return []

        resp.encoding = resp.apparent_encoding or "utf-8"
        soup = BeautifulSoup(resp.text, "html.parser")

        results = []
        for item in soup.select(".list-item, .bid-item, tr.item, .result-row"):
            a = item.select_one("a[href*='detail'], .title a, td.title a, h3 a")
            if not a:
                continue
            title = a.get_text(strip=True)
            if len(title) < 5:
                continue
            link = a.get("href", "")
            if link and not link.startswith("http"):
                link = "https://www.cebpubservice.com" + link

            full = item.get_text(" ", strip=True)
            results.append(_make_record(
                title    = title,
                link     = link,
                source   = "中国招标投标公共服务平台",
                keyword  = keyword,
                region   = _extract_province(full),
                pub_date = _extract_date(full),
                budget   = _extract_budget_str(full),
            ))
        return results

    except Exception as e:
        print(f"    cebpub 异常: {e}")
        return []


# ============================================================
# 规则粗筛
# ============================================================

EXCLUDE_WORDS = [
    "房屋", "道路", "绿化", "餐饮", "保洁", "安保", "印刷",
    "食堂", "物业", "保险", "审计", "医疗", "农业", "水利",
    "市政", "园林", "消防", "车辆购置", "办公家具",
]

BIZ_WORDS = [
    "机器人", "智能制造", "人工智能", "实训", "产教融合",
    "虚拟仿真", "机电一体化", "数字孪生", "工业视觉",
    "工业互联网", "自动化", "具身智能", "高技能",
    "仿真", "实验室", "培训基地",
]

def rule_filter(item: dict) -> tuple[bool, str]:
    title  = item.get("标题", "")
    budget = item.get("_budget_num", 0)

    for w in EXCLUDE_WORDS:
        if w in title:
            return False, f"含排除词:{w}"

    if budget > 0 and budget < MIN_BUDGET_WAN:
        return False, f"金额{budget:.0f}万<{MIN_BUDGET_WAN}万"

    if not any(w in title for w in BIZ_WORDS):
        return False, "标题无业务相关词"

    return True, "通过"


# ============================================================
# AI 精准过滤 + 信息提取
# ============================================================

def ai_filter_and_extract(item: dict) -> dict | None:
    """
    AI做3件事：
    1. 相关性打分（0-10）
    2. 提取/补全结构化字段
    3. 判断项目状态
    """
    prompt = f"""你是招投标专家。分析以下招标项目与我方业务的相关性，输出JSON，不要其他内容。

项目信息：
  标题：{item['标题']}
  采购单位：{item.get('采购单位', '')}
  地区：{item.get('地区', '')}
  预算：{item.get('预算金额', '')}
  截止日期：{item.get('截止日期', '')}
  来源平台：{item.get('来源', '')}

我方公司业务：{COMPANY_BIZ}

评分标准（相关性）：
  9-10分：核心业务完全匹配（如"工业机器人实训室建设"）
  7-8分：主营业务方向匹配（如"智能制造实训基地"）
  5-6分：相关但不直接（如"自动化设备采购"）
  3-4分：边缘相关（如"信息化平台"）
  0-2分：基本无关

输出JSON：
{{
  "相关性评分": 整数0到10,
  "评分理由": "一句话",
  "项目状态": "招标中"或"已结束"或"未知",
  "预算金额": "补全或修正，如'180万元'，无法判断填'未知'",
  "截止日期": "补全或修正，如'2025-06-15'，无法判断填'未知'",
  "采购单位": "补全，无法判断填'未知'",
  "地区": "补全省份，无法判断填'未知'"
}}"""

    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"Content-Type": "application/json"},
            json={
                "model":      "claude-sonnet-4-20250514",
                "max_tokens": 350,
                "messages":   [{"role": "user", "content": prompt}],
            },
            timeout=25,
        )
        if resp.status_code != 200:
            return None
        text = resp.json()["content"][0]["text"].strip()
        text = re.sub(r"```json|```", "", text).strip()
        return json.loads(text)
    except Exception:
        return None


def ai_analyze_closed(item: dict) -> dict:
    """对已结束项目做中标原因分析"""
    prompt = f"""分析以下已结束招标项目，给出中标策略分析，输出JSON，不要其他内容：

标题：{item.get('标题','')}
采购单位：{item.get('采购单位','')}
地区：{item.get('地区','')}
预算：{item.get('预算金额','')}

我方公司：{COMPANY_BIZ}

{{
  "价格策略": "中标价与预算关系及报价建议（一句话）",
  "资质门槛": "该类项目通常需要的关键资质（一句话）",
  "技术得分点": "投标文件核心加分项（一句话）",
  "我方竞争力": "强/中/弱，加一句理由",
  "核心建议": "下次遇到类似项目的行动建议（一句话）"
}}"""

    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"Content-Type": "application/json"},
            json={
                "model":      "claude-sonnet-4-20250514",
                "max_tokens": 350,
                "messages":   [{"role": "user", "content": prompt}],
            },
            timeout=20,
        )
        if resp.status_code == 200:
            text = resp.json()["content"][0]["text"].strip()
            text = re.sub(r"```json|```", "", text).strip()
            return json.loads(text)
    except Exception:
        pass
    return {"价格策略": "-", "资质门槛": "-", "技术得分点": "-", "我方竞争力": "-", "核心建议": "-"}


# ============================================================
# 工具函数
# ============================================================

def _make_record(title="", link="", source="", keyword="",
                 buyer="", region="", pub_date="",
                 budget="", deadline="") -> dict:
    budget_num = _parse_budget(budget)
    return {
        "标题":     title,
        "来源":     source,
        "命中关键词": keyword,
        "采购单位": buyer,
        "地区":     region,
        "发布时间": pub_date,
        "预算金额": budget if budget else "未知",
        "截止日期": deadline if deadline else "未知",
        "链接":     link,
        "采集时间": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "_budget_num": budget_num,  # 内部用，不输出到Excel
    }

def _parse_budget(text: str) -> float:
    if not text:
        return 0.0
    patterns = [
        (r"(\d+(?:\.\d+)?)\s*万", 1.0),
        (r"(\d{5,})\s*元",        0.0001),
    ]
    for p, f in patterns:
        m = re.search(p, str(text))
        if m:
            try:
                return float(m.group(1).replace(",", "")) * f
            except Exception:
                pass
    return 0.0

def _extract_budget_str(text: str) -> str:
    m = re.search(r"(\d+(?:\.\d+)?)\s*万元?", text)
    return m.group(0) if m else ""

def _extract_province(text: str) -> str:
    for p in ["北京","上海","广东","江苏","浙江","山东","河南","四川","湖北","湖南",
              "福建","安徽","陕西","河北","重庆","天津","辽宁","黑龙江","吉林","云南",
              "贵州","广西","江西","山西","内蒙古","新疆","甘肃","海南","宁夏","青海"]:
        if p in text:
            return p
    return ""

def _extract_date(text: str) -> str:
    m = re.search(r"\d{4}[-年/]\d{1,2}[-月/]\d{1,2}", text)
    if m:
        return re.sub(r"[年月]", "-", m.group(0)).rstrip("日")
    return ""

def deduplicate(items: list) -> list:
    seen, out = set(), []
    for r in items:
        key = (r.get("链接") or r.get("标题", ""))[:50]
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


# ============================================================
# 保存结果
# ============================================================

def save(open_list: list, closed_list: list):
    os.makedirs(SAVE_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M")

    try:
        import pandas as pd
        path = os.path.join(SAVE_DIR, f"招投标精准结果_{ts}.xlsx")

        open_cols = ["标题", "AI评分", "预算金额", "截止日期", "采购单位",
                     "地区", "来源", "命中关键词", "链接"]
        closed_cols = ["标题", "AI评分", "预算金额", "采购单位", "地区",
                       "价格策略", "资质门槛", "技术得分点", "我方竞争力",
                       "核心建议", "来源", "链接"]

        def to_df(data, cols):
            # 过滤掉内部字段
            clean = [{k: v for k, v in r.items() if not k.startswith("_")} for r in data]
            return pd.DataFrame([{c: r.get(c, "") for c in cols} for r in clean], columns=cols)

        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            if open_list:
                # 按AI评分从高到低排序
                sorted_open = sorted(open_list, key=lambda x: x.get("AI评分", 0), reverse=True)
                df1 = to_df(sorted_open, open_cols)
                df1.to_excel(writer, index=False, sheet_name="🔴 正在招标")
                ws = writer.sheets["🔴 正在招标"]
                ws.column_dimensions["A"].width = 52
                ws.column_dimensions["C"].width = 12
                ws.column_dimensions["D"].width = 14
                ws.column_dimensions["E"].width = 28
                ws.column_dimensions["F"].width = 10
                ws.column_dimensions["G"].width = 18
                ws.column_dimensions["H"].width = 14

            if closed_list:
                sorted_closed = sorted(closed_list, key=lambda x: x.get("AI评分", 0), reverse=True)
                df2 = to_df(sorted_closed, closed_cols)
                df2.to_excel(writer, index=False, sheet_name="✅ 已结束+AI分析")
                ws2 = writer.sheets["✅ 已结束+AI分析"]
                ws2.column_dimensions["A"].width = 45
                for c in ["F", "G", "H", "I", "J"]:
                    ws2.column_dimensions[c].width = 30

        print(f"\n✅ 结果已保存：{path}")
        print(f"   🔴 正在招标：{len(open_list)} 条（按AI评分排序）")
        print(f"   ✅ 已结束+AI分析：{len(closed_list)} 条")
        return path

    except ImportError:
        # 降级为CSV
        print("⚠ 未安装pandas，保存CSV格式")
        for name, data in [("正在招标", open_list), ("已结束", closed_list)]:
            if not data:
                continue
            cols = [k for k in data[0].keys() if not k.startswith("_")]
            p = os.path.join(SAVE_DIR, f"{name}_{ts}.csv")
            with open(p, "w", encoding="utf-8-sig") as f:
                f.write(",".join(cols) + "\n")
                for r in data:
                    f.write(",".join(str(r.get(c, "")).replace(",", "，") for c in cols) + "\n")
            print(f"✅ {name}: {p}")


# ============================================================
# 主流程
# ============================================================

CRAWLERS = [
    ("中国政府采购网",          crawl_ccgp),
    ("全国公共资源交易平台",     crawl_ggzy),
    ("必联网",                  crawl_bidlink),
    ("中国招标投标公共服务平台", crawl_cebpub),
]

def main():
    print("=" * 62)
    print("  招投标采集系统 v7.0  直连官方平台 + AI精准过滤")
    print(f"  平台数：{len(CRAWLERS)} 个  关键词：{len(KEYWORDS)} 个")
    print(f"  筛选：金额≥{MIN_BUDGET_WAN}万  |  AI评分≥{AI_SCORE_MIN}分才保留")
    print("=" * 62)

    # ---- 第一步：从4个平台采集原始数据 ----
    print("\n【第一步】直连平台采集原始数据...")
    all_raw = []

    for platform_name, crawl_fn in CRAWLERS:
        print(f"\n  平台：{platform_name}")
        for kw in KEYWORDS:
            kw_count = 0
            for pg in range(1, MAX_PAGES + 1):
                items = crawl_fn(kw, pg)
                all_raw.extend(items)
                kw_count += len(items)
                if not items:
                    break
                time.sleep(1.8)
            if kw_count > 0:
                print(f"    「{kw}」→ {kw_count} 条")

    all_raw = deduplicate(all_raw)
    print(f"\n  原始数据合计（去重后）：{len(all_raw)} 条")

    # ---- 第二步：规则粗筛 ----
    print("\n【第二步】规则粗筛（过滤无关行业/金额不足）...")
    passed = []
    rule_stats = {}
    for item in all_raw:
        ok, reason = rule_filter(item)
        rule_stats[reason] = rule_stats.get(reason, 0) + 1
        if ok:
            passed.append(item)

    print(f"  通过：{len(passed)} 条  |  被过滤：{len(all_raw)-len(passed)} 条")
    for reason, cnt in sorted(rule_stats.items(), key=lambda x: -x[1]):
        if reason != "通过":
            print(f"    {reason}：{cnt} 条")

    if not passed:
        print("\n⚠ 规则筛选后无数据，可能是各平台今日无新增，或网络不稳定")
        input("按回车退出...")
        return

    # ---- 第三步：AI精准打分 ----
    print(f"\n【第三步】AI精准打分（共 {len(passed)} 条，请稍候...）")
    open_items   = []
    closed_items = []
    ai_skip      = 0

    for i, item in enumerate(passed, 1):
        title_short = item["标题"][:38]
        print(f"  [{i}/{len(passed)}] {title_short}")

        result = ai_filter_and_extract(item)
        if not result:
            print(f"    → AI调用失败，跳过")
            ai_skip += 1
            continue

        score = result.get("相关性评分", 0)
        status = result.get("项目状态", "未知")
        print(f"    → 评分: {score}/10  状态: {status}")

        if score < AI_SCORE_MIN:
            print(f"    → 评分不足，过滤（{result.get('评分理由','')}）")
            continue

        # 用AI补全/修正字段
        record = {
            **item,
            "AI评分":   score,
            "评分理由": result.get("评分理由", ""),
            "项目状态": status,
            "预算金额": result.get("预算金额") or item.get("预算金额", "未知"),
            "截止日期": result.get("截止日期") or item.get("截止日期", "未知"),
            "采购单位": result.get("采购单位") or item.get("采购单位", "未知"),
            "地区":     result.get("地区")     or item.get("地区", "未知"),
        }

        if status == "已结束":
            print(f"    → 分析中标原因...")
            analysis = ai_analyze_closed(record)
            closed_items.append({**record, **analysis})
        else:
            open_items.append(record)

        time.sleep(0.4)

    # ---- 汇总 ----
    print(f"\n{'='*62}")
    print(f"完成！")
    print(f"  原始采集：{len(all_raw)} 条")
    print(f"  规则过滤后：{len(passed)} 条")
    print(f"  AI过滤后最终保留：{len(open_items) + len(closed_items)} 条")
    print(f"    🔴 正在招标：{len(open_items)} 条")
    print(f"    ✅ 已结束+AI分析：{len(closed_items)} 条")
    if ai_skip:
        print(f"    ⚠ AI调用失败跳过：{ai_skip} 条")

    if open_items or closed_items:
        save(open_items, closed_items)
        try:
            os.startfile(SAVE_DIR)
        except Exception:
            print(f"📂 请手动打开：{SAVE_DIR}")
    else:
        print("\n⚠ 最终无有效数据，可能原因：")
        print("  1. 各平台接口今日无返回（可隔天再试）")
        print("  2. AI评分阈值设置过高（可将 AI_SCORE_MIN 改为 5）")
        print("  3. 网络无法访问目标平台")

    input("\n按回车键退出...")


if __name__ == "__main__":
    main()
