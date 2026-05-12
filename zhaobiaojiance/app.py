"""
招投标管理系统 - 后端 API
运行方式: python app.py
访问地址: http://localhost:5000
"""

from flask import Flask, jsonify, request, render_template, send_from_directory, session, redirect, url_for
from flask_cors import CORS
import sqlite3, json, threading, time, os, re, requests, csv, io
from datetime import datetime, timedelta
from bs4 import BeautifulSoup

app = Flask(__name__)
app.secret_key = "bidding_system_2026_secret_key_change_me"
CORS(app, supports_credentials=True)

# ── 账号配置（存数据库，此处仅为初始默认值）──
DEFAULT_ACCOUNTS = {
    "admin": "admin123",
}

DB_PATH = "bidding.db"
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")  # 从环境变量读取

COMPANY_BIZ = """
主营：工业机器人、具身智能、工业互联网、智能制造实训室、人工智能实训平台、
产教融合基地建设、虚拟仿真、机电一体化、数字孪生、工业视觉、以旧换新改造。
客户：职业院校、高职院校、技工院校、政府培训机构、企业培训中心。
"""

KEYWORDS = [
    "工业机器人", "机器人实训", "智能制造实训", "人工智能实训",
    "实训室建设", "实训基地", "产教融合", "虚拟仿真实训",
    "机电一体化", "数字孪生", "工业视觉", "高技能人才培训",
    "具身智能", "工业互联网",
]

# ──────────────────────────────────────────
# 数据库初始化
# ──────────────────────────────────────────
def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS projects (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            title       TEXT    NOT NULL,
            url         TEXT,
            source      TEXT,
            keyword     TEXT,
            buyer       TEXT,
            region      TEXT,
            pub_date    TEXT,
            budget      TEXT,
            budget_num  REAL    DEFAULT 0,
            deadline    TEXT,
            status      TEXT    DEFAULT 'unknown',
            ai_score    INTEGER DEFAULT 0,
            ai_reason   TEXT,
            created_at  TEXT    DEFAULT (datetime('now','localtime')),
            updated_at  TEXT    DEFAULT (datetime('now','localtime')),
            deadline_days INTEGER DEFAULT -1,
            track_status  TEXT    DEFAULT '',
            note          TEXT    DEFAULT '',
            is_starred    INTEGER DEFAULT 0,
            UNIQUE(title, source)
        );

        CREATE TABLE IF NOT EXISTS ai_analysis (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id   INTEGER REFERENCES projects(id),
            price_advice TEXT,
            qualification TEXT,
            tech_points  TEXT,
            competency   TEXT,
            suggestion   TEXT,
            created_at   TEXT DEFAULT (datetime('now','localtime'))
        );

        CREATE TABLE IF NOT EXISTS crawl_logs (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT,
            finished_at TEXT,
            total_raw   INTEGER DEFAULT 0,
            total_saved INTEGER DEFAULT 0,
            total_dup   INTEGER DEFAULT 0,
            status      TEXT DEFAULT 'running'
        );

        CREATE INDEX IF NOT EXISTS idx_status    ON projects(status);
        CREATE INDEX IF NOT EXISTS idx_ai_score  ON projects(ai_score);
        CREATE INDEX IF NOT EXISTS idx_created   ON projects(created_at);
        CREATE INDEX IF NOT EXISTS idx_budget    ON projects(budget_num);
        CREATE INDEX IF NOT EXISTS idx_deadline ON projects(deadline);

        CREATE TABLE IF NOT EXISTS users (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            username   TEXT NOT NULL UNIQUE,
            password   TEXT NOT NULL,
            role       TEXT DEFAULT 'user',
            created_at TEXT DEFAULT (datetime('now','localtime')),
            last_login TEXT
        );
        """)
        # 兼容旧数据库：添加新字段
        for col_sql in [
            "ALTER TABLE projects ADD COLUMN deadline_days INTEGER DEFAULT -1",
            "ALTER TABLE projects ADD COLUMN track_status TEXT DEFAULT ''",
            "ALTER TABLE projects ADD COLUMN note TEXT DEFAULT ''",
            "ALTER TABLE projects ADD COLUMN is_starred INTEGER DEFAULT 0",
        ]:
            try: conn.execute(col_sql)
            except: pass
        # 写入默认账号（已存在则跳过）
        for uname, pwd in DEFAULT_ACCOUNTS.items():
            try:
                conn.execute("INSERT OR IGNORE INTO users (username,password,role) VALUES (?,?,'admin')",
                             (uname, pwd))
            except: pass
        conn.commit()

# ──────────────────────────────────────────
# 工具函数
# ──────────────────────────────────────────
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def parse_budget(text):
    if not text: return 0.0
    m = re.search(r"([\d,]+(?:\.\d+)?)\s*万", str(text))
    if m: return float(m.group(1).replace(",",""))
    m2 = re.search(r"([\d,]{5,})\s*元", str(text))
    if m2: return round(float(m2.group(1).replace(",","")) / 10000, 2)
    return 0.0

def extract_province(text):
    for p in ["北京","上海","广东","江苏","浙江","山东","河南","四川","湖北","湖南",
              "福建","安徽","陕西","河北","重庆","天津","辽宁","黑龙江","吉林","云南",
              "贵州","广西","江西","山西","内蒙古","新疆","甘肃","海南","宁夏","青海"]:
        if p in text: return p
    return ""

def judge_status(title):
    closed = ["中标公告","成交公告","中标结果","成交结果","中标候选人","废标","流标","终止"]
    opens  = ["招标公告","采购公告","竞争性谈判","询价公告","竞争性磋商","邀请招标","公开招标"]
    for w in closed:
        if w in title: return "closed"
    for w in opens:
        if w in title: return "open"
    return "unknown"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

# ──────────────────────────────────────────
# 爬虫模块 v2 - 8平台全覆盖
# ──────────────────────────────────────────

# ══════════════════════════════════════════════
# 爬虫模块 v2 - 多平台强化版
# ══════════════════════════════════════════════

def _get(url, params=None, headers=None, timeout=15, retries=2):
    """带重试的GET请求"""
    h = {**HEADERS, **(headers or {})}
    for i in range(retries):
        try:
            r = requests.get(url, params=params, headers=h, timeout=timeout)
            if r.status_code == 200:
                r.encoding = r.apparent_encoding or "utf-8"
                return r
            time.sleep(2)
        except Exception as e:
            if i < retries-1: time.sleep(3)
    return None

def _post(url, data=None, json_data=None, headers=None, timeout=15, retries=2):
    """带重试的POST请求"""
    h = {**HEADERS, **(headers or {})}
    for i in range(retries):
        try:
            if json_data:
                h["Content-Type"] = "application/json"
                r = requests.post(url, json=json_data, headers=h, timeout=timeout)
            else:
                r = requests.post(url, data=data, headers=h, timeout=timeout)
            if r.status_code == 200:
                r.encoding = r.apparent_encoding or "utf-8"
                return r
            time.sleep(2)
        except Exception as e:
            if i < retries-1: time.sleep(3)
    return None

# ── 平台1：中国政府采购网 ──────────────────────
def crawl_ccgp(keyword, page=1):
    session = requests.Session()
    session.headers.update(HEADERS)
    try:
        session.get("https://www.ccgp.gov.cn/", timeout=8)
        time.sleep(0.8)
    except: pass

    url = "https://search.ccgp.gov.cn/bxsearch"
    params = {
        "searchtype":"1", "page_index":str(page), "bidSort":"0",
        "bidType":"0", "dbselect":"bidx", "kw":keyword,
        "start_time":(datetime.now()-timedelta(days=30)).strftime("%Y:%m:%d"),
        "end_time":datetime.now().strftime("%Y:%m:%d"),
        "timeType":"6", "buyerName":"", "projectId":"", "pinMark":"",
        "displayZone":"", "zoneId":"", "pppStatus":"0", "agentName":"",
    }
    try:
        r = session.get(url, params=params, timeout=15)
        if r.status_code != 200: return []
        r.encoding = r.apparent_encoding or "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        items = soup.select("ul.vT-srch-result-list-bid li") or \
                [i for i in soup.select("li") if i.find("a") and len(i.get_text(strip=True))>10]
        results = []
        for item in items:
            a = item.select_one("a.vT-srch-result-list-bid-title") or item.select_one("a")
            if not a or len(a.get_text(strip=True)) < 5: continue
            title = a.get_text(strip=True)
            link = a.get("href","")
            if link and not link.startswith("http"):
                link = "https://www.ccgp.gov.cn" + link
            full = item.get_text(" ", strip=True)
            buyer = ""
            for s in item.select("span,p"):
                t = s.get_text(strip=True)
                if "采购人" in t:
                    buyer = re.sub(r"采购人[：:]?\s*","",t).strip()[:40]; break
            results.append({
                "title":title, "url":link, "source":"中国政府采购网",
                "keyword":keyword, "buyer":buyer,
                "region":extract_province(full),
                "pub_date":re.sub(r"[年月]","-",m.group(0)).rstrip("日") if (m:=re.search(r"\d{4}[-年/]\d{1,2}[-月/]\d{1,2}",full)) else "",
                "status":judge_status(title),
            })
        return results
    except Exception as e:
        return []

# ── 平台2：全国公共资源交易平台 ────────────────
def crawl_ggzy(keyword, page=1):
    url = "http://deal.ggzy.gov.cn/ds/deal/dealList_find.jsp"
    payload = {
        "TIMEBEGIN_SHOW":(datetime.now()-timedelta(days=30)).strftime("%Y-%m-%d"),
        "TIMEEND_SHOW":datetime.now().strftime("%Y-%m-%d"),
        "TIMEBEGIN":(datetime.now()-timedelta(days=30)).strftime("%Y-%m-%d"),
        "TIMEEND":datetime.now().strftime("%Y-%m-%d"),
        "SOURCE_TYPE":"1","DEAL_TIME":"01","DEAL_TYPE":"01","DEAL_CLASSIFY":"01",
        "DEAL_STAGE":"0100","DEAL_PROVINCE":"0","DEAL_CITY":"00","DEAL_PLATFORM":"0",
        "DEAL_CONTENT":keyword,
        "START":str((page-1)*10+1),"END":str(page*10),
        "iDisplayStart":str((page-1)*10),"iDisplayLength":"10",
    }
    r = _post(url, data=payload)
    if not r: return []
    try:
        data = r.json()
        results = []
        for item in data.get("data", data.get("aaData",[])):
            title = (item.get("DEAL_NAME") or item.get("dealName") or "").strip()
            if not title: continue
            results.append({
                "title":title, "url":item.get("DEAL_URL",""),
                "source":"全国公共资源交易平台", "keyword":keyword,
                "buyer":item.get("DEAL_BUYER",""),
                "region":item.get("DEAL_PROVINCE_NAME",""),
                "pub_date":item.get("DEAL_TIME",""),
                "status":judge_status(title),
            })
        return results
    except: return []

# ── 平台3：中国招标投标公共服务平台 ────────────
def crawl_cebpub(keyword, page=1):
    url = "https://www.cebpubservice.com/ctpsite/pubservice/queryForPage.do"
    params = {
        "method":"getList","selectKey":keyword,
        "pager.currentPage":str(page),"pager.pageSize":"20",
        "publishedDateBegin":(datetime.now()-timedelta(days=30)).strftime("%Y-%m-%d"),
        "publishedDateEnd":datetime.now().strftime("%Y-%m-%d"),
    }
    r = _get(url, params=params)
    if not r: return []
    soup = BeautifulSoup(r.text, "html.parser")
    results = []
    for item in soup.select(".list-item,.bid-item,tr.item,.result-row,li.clearfix"):
        a = item.select_one("a[href*='detail'],.title a,td.title a,h3 a,h4 a")
        if not a: continue
        title = a.get_text(strip=True)
        if len(title) < 5: continue
        link = a.get("href","")
        if link and not link.startswith("http"):
            link = "https://www.cebpubservice.com" + link
        full = item.get_text(" ", strip=True)
        results.append({
            "title":title,"url":link,"source":"中国招标投标公共服务平台",
            "keyword":keyword,"buyer":"",
            "region":extract_province(full),"pub_date":extract_date_from_text(full),
            "status":judge_status(title),
        })
    return results

# ── 平台4：政采云（浙江）─────────────────────
def crawl_zcygov(keyword, page=1):
    """政采云：全国最大政府采购电商平台，数据量大"""
    url = "https://www.zcygov.cn/api-auth/institutionalInformation/getPurchaseAnnouncementList"
    params = {
        "pageNum": str(page), "pageSize":"20",
        "searchVal": keyword,
        "announcementType":"",
    }
    headers_extra = {
        "Referer": "https://www.zcygov.cn/",
        "Origin":  "https://www.zcygov.cn",
    }
    r = _get(url, params=params, headers=headers_extra)
    if not r: return []
    try:
        data = r.json()
        items = data.get("data",{}).get("records", data.get("result",{}).get("records",[]))
        if not items: items = data.get("data",[])
        if isinstance(items, dict): items = items.get("list",[])
        results = []
        for item in items:
            title = (item.get("announcementName") or item.get("title") or item.get("name","")).strip()
            if not title: continue
            results.append({
                "title": title,
                "url":   item.get("announcementUrl",""),
                "source":"政采云",
                "keyword":keyword,
                "buyer": item.get("purchaserName",""),
                "region":item.get("areaName","") or extract_province(title),
                "pub_date":str(item.get("publishTime",""))[:10],
                "budget": str(item.get("budgetAmount","") or item.get("budget","")),
                "deadline":str(item.get("bidOpenTime","") or item.get("deadline",""))[:10],
                "status": judge_status(title),
            })
        return results
    except: return []

# ── 平台5：工采网（政府工程采购）────────────────
def crawl_zycg(keyword, page=1):
    """工采网/国家政府采购平台"""
    url = "https://www.zycg.gov.cn/site/cggg/dgkCggg/list"
    params = {
        "pageNo":str(page),"pageSize":"20",
        "keyword":keyword,
        "type":"",
    }
    headers_extra = {"Referer":"https://www.zycg.gov.cn/"}
    r = _get(url, params=params, headers=headers_extra)
    if not r: return []
    try:
        data = r.json()
        items = data.get("data",{}).get("list", data.get("list",[]))
        results = []
        for item in items:
            title = (item.get("title") or item.get("cgggName","")).strip()
            if not title: continue
            link = item.get("url","") or item.get("link","")
            results.append({
                "title":title,"url":link,"source":"工采网",
                "keyword":keyword,
                "buyer":item.get("purchaser","") or item.get("cgr",""),
                "region":item.get("areaName","") or extract_province(title),
                "pub_date":str(item.get("publishDate",""))[:10],
                "status":judge_status(title),
            })
        return results
    except Exception as e:
        # 尝试HTML解析
        soup = BeautifulSoup(r.text, "html.parser")
        results = []
        for a in soup.select(".list-title a, .gg-list a, td.title a, h3 a"):
            title = a.get_text(strip=True)
            if len(title) < 5: continue
            link = a.get("href","")
            if link and not link.startswith("http"):
                link = "https://www.zycg.gov.cn" + link
            results.append({
                "title":title,"url":link,"source":"工采网",
                "keyword":keyword,"buyer":"",
                "region":extract_province(title),"pub_date":"",
                "status":judge_status(title),
            })
        return results

# ── 平台6：采购云/企业采购平台 ─────────────────
def crawl_caigou(keyword, page=1):
    """企业采购平台，覆盖工业制造类采购"""
    url = "https://www.caigou.com.cn/search/notice.html"
    params = {
        "keyword":keyword,
        "page":str(page),
        "noticeType":"0",
    }
    headers_extra = {"Referer":"https://www.caigou.com.cn/"}
    r = _get(url, params=params, headers=headers_extra)
    if not r: return []
    soup = BeautifulSoup(r.text, "html.parser")
    results = []
    for item in soup.select(".notice-item,.search-item,.bid-item,li.item"):
        a = item.select_one("h3 a, h4 a, .title a, a.name")
        if not a: continue
        title = a.get_text(strip=True)
        if len(title) < 5: continue
        link = a.get("href","")
        if link and not link.startswith("http"):
            link = "https://www.caigou.com.cn" + link
        full = item.get_text(" ", strip=True)
        results.append({
            "title":title,"url":link,"source":"采购云",
            "keyword":keyword,"buyer":"",
            "region":extract_province(full),
            "pub_date":extract_date_from_text(full),
            "budget":extract_budget_str(full),
            "status":judge_status(title),
        })
    return results

# ── 平台7：Bing 全网搜索 ───────────────────────
def crawl_bing(keyword, page=1):
    """Bing搜索引擎：覆盖所有平台，包括地方政府采购网"""
    results = []
    # 构造多种精准搜索词组合
    queries = [
        f'"{keyword}" 招标公告',
        f'"{keyword}" 采购公告 site:gov.cn OR site:edu.cn',
        f'"{keyword}" 竞争性谈判 OR 询价公告',
    ]
    for query in queries:
        url = "https://www.bing.com/search"
        params = {"q":query, "first":str((page-1)*10+1), "count":"10", "mkt":"zh-CN"}
        r = _get(url, params=params, headers={"Referer":"https://www.bing.com/"})
        if not r: continue
        soup = BeautifulSoup(r.text, "html.parser")
        for item in soup.select("li.b_algo"):
            title_el = item.select_one("h2 a")
            if not title_el: continue
            title   = title_el.get_text(strip=True)
            link    = title_el.get("href","")
            snippet = item.select_one(".b_caption p,.b_algoSlug")
            snippet = snippet.get_text(strip=True) if snippet else ""
            cite    = item.select_one("cite")
            domain  = cite.get_text(strip=True) if cite else ""
            # 黑名单域名过滤
            if any(d in domain for d in [
                "zhihu.com","csdn.net","cnblogs.com","163.com","sohu.com",
                "toutiao.com","baijiahao","weixin.qq.com","wenku.baidu",
                "mbalib","360doc","docin","baike.","wiki","news.","mp.",
            ]): continue
            if len(title) < 8: continue
            results.append({
                "title":title,"url":link,
                "source":f"Bing/{domain[:25]}",
                "keyword":keyword,"buyer":"",
                "region":extract_province(title+" "+snippet),
                "pub_date":extract_date_from_text(snippet),
                "budget":extract_budget_str(snippet),
                "status":judge_status(title),
            })
        time.sleep(1.2)
    return results

# ── 平台8：百度搜索（备用）────────────────────
def crawl_baidu(keyword, page=1):
    """百度搜索：补充Bing未覆盖的国内招标信息"""
    results = []
    queries = [
        f'"{keyword}" 招标公告',
        f'"{keyword}" 采购公告',
    ]
    for query in queries:
        url = "https://www.baidu.com/s"
        params = {"wd":query, "pn":str((page-1)*10), "rn":"10"}
        r = _get(url, params=params)
        if not r: continue
        r.encoding = "utf-8"
        soup = BeautifulSoup(r.text, "html.parser")
        for item in soup.select(".result.c-container,.result-op.c-container"):
            a = item.select_one("h3 a")
            if not a: continue
            title   = a.get_text(strip=True)
            link    = a.get("href","")
            snippet = item.select_one(".c-abstract,.content-right_8Zs40")
            snippet = snippet.get_text(strip=True) if snippet else ""
            if len(title) < 8: continue
            # 过滤非招标内容
            if not any(w in title for w in ["招标","采购","竞争性","询价","磋商","中标","成交"]): continue
            results.append({
                "title":title,"url":link,
                "source":"百度全网",
                "keyword":keyword,"buyer":"",
                "region":extract_province(title+" "+snippet),
                "pub_date":extract_date_from_text(snippet),
                "budget":extract_budget_str(snippet),
                "status":judge_status(title),
            })
        time.sleep(1.5)
    return results

def extract_date_from_text(text):
    m = re.search(r"\d{4}[-年/]\d{1,2}[-月/]\d{1,2}", str(text))
    if m: return re.sub(r"[年月]","-",m.group(0)).rstrip("日")
    return ""

def extract_budget_str(text):
    m = re.search(r"[\d,]+(?:\.\d+)?\s*万元?", str(text))
    return m.group(0) if m else ""

EXCLUDE = [
    "房屋","道路","绿化","餐饮","保洁","安保","印刷","食堂","物业","保险",
    "审计","医疗","农业","水利","市政","园林","消防","车辆购置","办公家具",
    "招聘","联系我们","公司简介","新闻资讯","产品介绍","关于我们",
]
BIZ_WORDS = [
    "机器人","智能制造","人工智能","实训","产教融合","虚拟仿真",
    "机电一体化","数字孪生","工业视觉","工业互联网","自动化","具身智能",
    "高技能","仿真","实验室","培训基地","智能装备",
]
MUST_BID_WORDS = ["招标","采购","竞争性","询价","磋商","中标","成交","谈判"]

def rule_filter(title):
    if not any(w in title for w in MUST_BID_WORDS):
        return False, "无招标词"
    for w in EXCLUDE:
        if w in title: return False, f"排除:{w}"
    if not any(w in title for w in BIZ_WORDS):
        return False, "无业务词"
    return True, "通过"



def save_project(item):
    """保存一条记录，自动去重，返回(是否新增, project_id)"""
    budget_num = parse_budget(item.get("budget",""))
    with db() as conn:
        try:
            cur = conn.execute("""
                INSERT INTO projects (title,url,source,keyword,buyer,region,
                    pub_date,budget,budget_num,deadline,status,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,datetime('now','localtime'))
            """, (item.get("title",""), item.get("url",""), item.get("source",""),
                  item.get("keyword",""), item.get("buyer",""), item.get("region",""),
                  item.get("pub_date",""), item.get("budget",""), budget_num,
                  item.get("deadline",""), item.get("status","unknown")))
            return True, cur.lastrowid
        except sqlite3.IntegrityError:
            # 重复：更新 updated_at 和 status
            conn.execute("""
                UPDATE projects SET updated_at=datetime('now','localtime'), status=?
                WHERE title=? AND source=?
            """, (item.get("status","unknown"), item.get("title",""), item.get("source","")))
            row = conn.execute("SELECT id FROM projects WHERE title=? AND source=?",
                               (item.get("title",""), item.get("source",""))).fetchone()
            return False, (row["id"] if row else None)

# ──────────────────────────────────────────
# AI 分析
# ──────────────────────────────────────────
def ai_score(item):
    if not ANTHROPIC_API_KEY: return 0, "未配置API Key"
    prompt = f"""分析招标项目与我方业务相关性，输出JSON不含其他内容：

标题：{item['title']}
采购单位：{item.get('buyer','')}
地区：{item.get('region','')}
来源：{item.get('source','')}

我方业务：{COMPANY_BIZ}

{{"相关性评分":0到10整数,"评分理由":"一句话","项目状态":"招标中或已结束或未知"}}"""
    try:
        r = requests.post("https://api.anthropic.com/v1/messages",
            headers={"Content-Type":"application/json","x-api-key":ANTHROPIC_API_KEY,
                     "anthropic-version":"2023-06-01"},
            json={"model":"claude-sonnet-4-20250514","max_tokens":200,
                  "messages":[{"role":"user","content":prompt}]}, timeout=20)
        if r.status_code == 200:
            text = re.sub(r"```json|```","", r.json()["content"][0]["text"]).strip()
            d = json.loads(text)
            return d.get("相关性评分",0), d.get("评分理由","")
    except: pass
    return 0, "AI分析失败"

def ai_analyze_closed(project_id, item):
    if not ANTHROPIC_API_KEY: return
    prompt = f"""分析已结束招标项目中标策略，输出JSON不含其他内容：

标题：{item['title']}
采购单位：{item.get('buyer','')}
地区：{item.get('region','')}
预算：{item.get('budget','')}
我方：{COMPANY_BIZ}

{{"价格策略":"一句话","资质门槛":"一句话","技术得分点":"一句话","我方竞争力":"强/中/弱+理由","核心建议":"一句话"}}"""
    try:
        r = requests.post("https://api.anthropic.com/v1/messages",
            headers={"Content-Type":"application/json","x-api-key":ANTHROPIC_API_KEY,
                     "anthropic-version":"2023-06-01"},
            json={"model":"claude-sonnet-4-20250514","max_tokens":400,
                  "messages":[{"role":"user","content":prompt}]}, timeout=25)
        if r.status_code == 200:
            text = re.sub(r"```json|```","", r.json()["content"][0]["text"]).strip()
            d = json.loads(text)
            with db() as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO ai_analysis
                    (project_id,price_advice,qualification,tech_points,competency,suggestion)
                    VALUES (?,?,?,?,?,?)
                """, (project_id, d.get("价格策略",""), d.get("资质门槛",""),
                      d.get("技术得分点",""), d.get("我方竞争力",""), d.get("核心建议","")))
    except: pass

# ──────────────────────────────────────────
# 采集任务（后台线程）
# ──────────────────────────────────────────
crawl_status = {"running": False, "progress": 0, "total": 0, "log": []}

def run_crawl_task(keywords=None):
    global crawl_status
    kws = keywords or KEYWORDS
    crawlers = [
        ("政府采购网",    crawl_ccgp),
        ("公共资源交易",  crawl_ggzy),
        ("招标投标平台",  crawl_cebpub),
        ("政采云",       crawl_zcygov),
        ("工采网",       crawl_zycg),
        ("采购云",       crawl_caigou),
        ("省级采购网",   crawl_all_provinces),
        ("Bing全网",     crawl_bing),
        ("百度全网",     crawl_baidu),
    ]
    total_steps = len(kws) * len(crawlers)
    crawl_status = {
        "running": True, "progress": 0,
        "total": total_steps,
        "total_kw": len(kws),
        "total_src": len(crawlers),
        "log": [f"启动采集：{len(kws)}个关键词 × {len(crawlers)}个平台 = {total_steps}步"],
        "new": 0, "dup": 0, "raw": 0,
        "current_kw": "", "current_source": "",
        "started_at": datetime.now().strftime("%H:%M:%S"),
    }
    crawl_status["total"] = total_steps
    crawl_status["total_kw"] = len(kws)
    crawl_status["total_src"] = len(crawlers)
    step = 0

    log_id = None
    with db() as conn:
        cur = conn.execute("INSERT INTO crawl_logs (started_at,status) VALUES (datetime('now','localtime'),'running')")
        log_id = cur.lastrowid

    new_count, dup_count, raw_count = 0, 0, 0

    for kw in kws:
        crawl_status["current_kw"] = kw
        for name, fn in crawlers:
            step += 1
            crawl_status["progress"]       = int(step / total_steps * 100)
            crawl_status["current_source"] = name
            msg = f"[{step}/{total_steps}] {name} ← 「{kw}」"
            crawl_status["log"] = (crawl_status["log"] + [msg])[-50:]  # 只保留最近50条

            pg_new = 0
            print(f"  [{step}/{total_steps}] {name} ← {kw}", flush=True)
            for pg in range(1, 3):
                try:
                    items = fn(kw, pg)
                    print(f"    页{pg}: {len(items)}条", flush=True)
                except Exception as e:
                    err_msg = f"  ⚠ {name}异常:{str(e)[:60]}"
                    print(f"    {err_msg}", flush=True)
                    crawl_status["log"] = (crawl_status["log"] + [err_msg])[-50:]
                    break
                raw_count += len(items)
                crawl_status["raw"] = raw_count
                if not items: break
                for item in items:
                    ok, reason = rule_filter(item.get("title",""))
                    if not ok: continue
                    is_new, pid = save_project(item)
                    if is_new:
                        new_count += 1
                        pg_new += 1
                        crawl_status["new"] = new_count
                        if ANTHROPIC_API_KEY:
                            score, reason_text = ai_score(item)
                            if score > 0:
                                with db() as conn:
                                    conn.execute("UPDATE projects SET ai_score=?,ai_reason=? WHERE id=?",
                                                 (score, reason_text, pid))
                            if item.get("status") == "closed":
                                ai_analyze_closed(pid, item)
                    else:
                        dup_count += 1
                        crawl_status["dup"] = dup_count
                time.sleep(1.5)

            if pg_new > 0:
                crawl_status["log"] = (crawl_status["log"] + [f"  ✓ 新增 {pg_new} 条"])[-50:]

    crawl_status["running"]  = False
    crawl_status["progress"] = 100
    crawl_status["new"]      = new_count
    crawl_status["dup"]      = dup_count
    summary = f"✅ 采集完成！原始{raw_count}条 → 新增{new_count}条 去重{dup_count}条"
    print(f"\n{summary}", flush=True)
    crawl_status["log"] = (crawl_status["log"] + [summary])[-50:]
    crawl_status["summary"] = summary

    with db() as conn:
        conn.execute("""UPDATE crawl_logs SET finished_at=datetime('now','localtime'),
            total_raw=?,total_saved=?,total_dup=?,status='done' WHERE id=?""",
            (raw_count, new_count, dup_count, log_id))

# ──────────────────────────────────────────
# 定时自动采集
# ──────────────────────────────────────────
schedule_config = {"enabled": False, "hour": "08", "interval_hours": 0}

def scheduler_loop():
    """后台定时线程"""
    while True:
        time.sleep(60)
        if not schedule_config["enabled"]: continue
        now = datetime.now()
        # 按固定小时触发
        if schedule_config["interval_hours"] > 0:
            last_run = schedule_config.get("last_run")
            if last_run:
                diff = (now - datetime.strptime(last_run, "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600
                if diff >= schedule_config["interval_hours"]:
                    schedule_config["last_run"] = now.strftime("%Y-%m-%d %H:%M:%S")
                    if not crawl_status.get("running"):
                        threading.Thread(target=run_crawl_task, daemon=True).start()
            else:
                schedule_config["last_run"] = now.strftime("%Y-%m-%d %H:%M:%S")
        else:
            # 按每天固定时间触发
            target_hour = int(schedule_config.get("hour", 8))
            if now.hour == target_hour and now.minute < 2:
                last_run = schedule_config.get("last_run","")
                if last_run[:10] != now.strftime("%Y-%m-%d"):
                    schedule_config["last_run"] = now.strftime("%Y-%m-%d %H:%M:%S")
                    if not crawl_status.get("running"):
                        threading.Thread(target=run_crawl_task, daemon=True).start()

threading.Thread(target=scheduler_loop, daemon=True).start()

# ──────────────────────────────────────────
# API 路由
# ──────────────────────────────────────────
def login_required(f):
    """登录验证装饰器"""
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("logged_in"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "未登录", "code": 401}), 401
            return redirect(url_for("login_page"))
        return f(*args, **kwargs)
    return decorated

@app.route("/login", methods=["GET"])
def login_page():
    if session.get("logged_in"):
        return redirect(url_for("index"))
    return render_template("login.html")

@app.route("/api/login", methods=["POST"])
def do_login():
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE username=? AND password=?",
                           (username, password)).fetchone()
        if row:
            conn.execute("UPDATE users SET last_login=datetime('now','localtime') WHERE username=?",
                         (username,))
    if row:
        session["logged_in"] = True
        session["username"] = username
        session["role"] = row["role"]
        session.permanent = True
        return jsonify({"message": "登录成功", "username": username, "role": row["role"]})
    return jsonify({"error": "用户名或密码错误"}), 401

@app.route("/api/logout", methods=["POST"])
def do_logout():
    session.clear()
    return jsonify({"message": "已退出"})

@app.route("/api/me")
def get_me():
    if session.get("logged_in"):
        return jsonify({"logged_in": True, "username": session.get("username"), "role": session.get("role","user")})
    return jsonify({"logged_in": False}), 401

@app.route("/")
@login_required
def index():
    return render_template("index.html")

@app.route("/api/stats")
@login_required
def stats():
    with db() as conn:
        total   = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        open_c  = conn.execute("SELECT COUNT(*) FROM projects WHERE status='open'").fetchone()[0]
        closed  = conn.execute("SELECT COUNT(*) FROM projects WHERE status='closed'").fetchone()[0]
        today   = conn.execute("SELECT COUNT(*) FROM projects WHERE date(created_at)=date('now','localtime')").fetchone()[0]
        high    = conn.execute("SELECT COUNT(*) FROM projects WHERE ai_score>=7").fetchone()[0]
        by_src  = conn.execute("SELECT source,COUNT(*) c FROM projects GROUP BY source ORDER BY c DESC").fetchall()
        by_reg  = conn.execute("SELECT region,COUNT(*) c FROM projects WHERE region!='' GROUP BY region ORDER BY c DESC LIMIT 8").fetchall()
        last_log = conn.execute("SELECT * FROM crawl_logs ORDER BY id DESC LIMIT 1").fetchone()
    return jsonify({
        "total":total,"open":open_c,"closed":closed,"today":today,"high_score":high,
        "by_source":[{"name":r["source"],"count":r["c"]} for r in by_src],
        "by_region":[{"name":r["region"],"count":r["c"]} for r in by_reg],
        "last_crawl": dict(last_log) if last_log else None,
    })

@app.route("/api/projects")
@login_required
def projects():
    status      = request.args.get("status","")
    keyword     = request.args.get("keyword","")
    region      = request.args.get("region","")
    min_score   = int(request.args.get("min_score",0))
    min_budget  = float(request.args.get("min_budget",0))
    sort        = request.args.get("sort","created_at")
    page        = int(request.args.get("page",1))
    size        = int(request.args.get("size",20))
    date_filter = request.args.get("date_filter","")   # today / week

    allowed_sorts = {"created_at","ai_score","budget_num","pub_date"}
    if sort not in allowed_sorts: sort = "created_at"

    sql  = """SELECT p.*, a.price_advice,a.qualification,a.tech_points,a.competency,a.suggestion
              FROM projects p LEFT JOIN ai_analysis a ON p.id=a.project_id WHERE 1=1"""
    args = []
    if status:      sql += " AND p.status=?";                        args.append(status)
    if keyword:     sql += " AND (p.title LIKE ? OR p.keyword LIKE ?)"; args += [f"%{keyword}%"]*2
    if region:      sql += " AND p.region LIKE ?";                   args.append(f"%{region}%")
    if min_score:   sql += " AND p.ai_score>=?";                     args.append(min_score)
    if min_budget:  sql += " AND p.budget_num>=?";                   args.append(min_budget)
    if date_filter == "today":
        sql += " AND date(p.created_at)=date('now','localtime')"
    elif date_filter == "week":
        sql += " AND p.created_at >= datetime('now','-7 days','localtime')"

    with db() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM ({sql})", args).fetchone()[0]
        sql  += f" ORDER BY p.{sort} DESC LIMIT ? OFFSET ?"
        args += [size, (page-1)*size]
        rows  = conn.execute(sql, args).fetchall()

    return jsonify({
        "total": total, "page": page, "size": size,
        "pages": (total + size - 1) // size,
        "items": [dict(r) for r in rows],
    })

@app.route("/api/project/<int:pid>")
@login_required
def project_detail(pid):
    with db() as conn:
        p = conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        a = conn.execute("SELECT * FROM ai_analysis WHERE project_id=?", (pid,)).fetchone()
    if not p: return jsonify({"error":"not found"}), 404
    result = dict(p)
    if a: result["analysis"] = dict(a)
    return jsonify(result)

@app.route("/api/crawl/start", methods=["POST"])
@login_required
def start_crawl():
    data = request.get_json(silent=True) or {}
    force = data.get("force", False)
    if crawl_status.get("running") and not force:
        return jsonify({"error":"采集任务正在运行中，如需强制重启请传入force:true"}), 400
    keywords = data.get("keywords") or None
    t = threading.Thread(target=run_crawl_task, args=(keywords,), daemon=True)
    t.start()
    return jsonify({"message":"采集任务已启动"})

@app.route("/api/crawl/reset", methods=["POST"])
@login_required
def reset_crawl():
    """强制重置采集状态（服务异常中断后使用）"""
    global crawl_status
    crawl_status = {"running": False, "progress": 0, "total": 0,
                    "log": ["⚠ 状态已手动重置"], "new": 0, "dup": 0, "raw": 0,
                    "current_kw": "", "current_source": ""}
    return jsonify({"message": "采集状态已重置"})

@app.route("/api/crawl/status")
@login_required
def crawl_status_api():
    return jsonify(crawl_status)

@app.route("/api/crawl/logs")
@login_required
def crawl_logs():
    with db() as conn:
        rows = conn.execute("SELECT * FROM crawl_logs ORDER BY id DESC LIMIT 10").fetchall()
    return jsonify([dict(r) for r in rows])

@app.route("/api/export/csv")
@login_required
def export_csv():
    status_filter = request.args.get("status","")
    with db() as conn:
        sql = """SELECT p.title,p.status,p.region,p.budget,p.deadline,p.buyer,p.source,
                        p.ai_score,p.ai_reason,a.price_advice,a.qualification,
                        a.tech_points,a.competency,a.suggestion,p.url,p.pub_date,p.created_at
                 FROM projects p LEFT JOIN ai_analysis a ON p.id=a.project_id"""
        if status_filter: sql += f" WHERE p.status='{status_filter}'"
        sql += " ORDER BY p.ai_score DESC,p.created_at DESC"
        rows = conn.execute(sql).fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["标题","状态","地区","预算","截止日期","采购单位","来源",
                "AI评分","评分理由","价格策略","资质门槛","技术得分点","竞争力","核心建议",
                "链接","发布时间","采集时间"])
    for r in rows: w.writerow(list(r))
    from flask import Response
    fname = f"招投标数据_{datetime.now().strftime('%Y%m%d')}.csv"
    return Response(buf.getvalue(), mimetype="text/csv;charset=utf-8-sig",
                    headers={"Content-Disposition":f"attachment;filename={fname}"})

@app.route("/api/export/excel")
@login_required
def export_excel():
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
    except ImportError:
        return jsonify({"error":"请先安装 openpyxl: pip install openpyxl"}), 500

    status_filter = request.args.get("status","")
    with db() as conn:
        sql = """SELECT p.title,p.status,p.region,p.budget,p.deadline,p.buyer,p.source,
                        p.ai_score,p.ai_reason,a.price_advice,a.qualification,
                        a.tech_points,a.competency,a.suggestion,p.url,p.pub_date,p.created_at
                 FROM projects p LEFT JOIN ai_analysis a ON p.id=a.project_id"""
        if status_filter: sql += f" WHERE p.status='{status_filter}'"
        sql += " ORDER BY p.ai_score DESC,p.created_at DESC"
        rows = conn.execute(sql).fetchall()

    wb = openpyxl.Workbook()

    # Sheet1: 全部数据
    ws = wb.active
    ws.title = "招投标数据"
    headers = ["标题","状态","地区","预算","截止日期","采购单位","来源",
               "AI评分","评分理由","价格策略","资质门槛","技术得分点","竞争力","核心建议",
               "原文链接","发布时间","采集时间"]
    # 表头样式
    header_fill = PatternFill("solid", fgColor="1E40AF")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    for ci, h in enumerate(headers, 1):
        cell = ws.cell(1, ci, h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    status_map = {"open":"招标中","closed":"已结束","unknown":"待确认"}
    for ri, row in enumerate(rows, 2):
        row = list(row)
        row[1] = status_map.get(row[1], row[1])
        for ci, val in enumerate(row, 1):
            cell = ws.cell(ri, ci, val or "")
            if ci == 8 and isinstance(val, int) and val >= 7:  # AI评分高亮
                cell.fill = PatternFill("solid", fgColor="FEF3C7")
            if ci == 1:  # 标题列加链接
                cell.alignment = Alignment(wrap_text=True)

    # 列宽
    col_widths = [50,8,8,10,12,25,20,8,20,25,25,25,15,25,40,12,16]
    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[ws.cell(1,i).column_letter].width = w
    ws.row_dimensions[1].height = 20

    # Sheet2: 正在招标
    ws2 = wb.create_sheet("正在招标")
    open_rows = [r for r in rows if r[1]=="open"]
    ws2.append(headers)
    for row in open_rows: ws2.append([v or "" for v in row])

    # Sheet3: 已结束+AI分析
    ws3 = wb.create_sheet("已结束AI分析")
    closed_rows = [r for r in rows if r[1]=="closed"]
    ws3.append(headers)
    for row in closed_rows: ws3.append([v or "" for v in row])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    from flask import Response
    fname = f"招投标数据_{datetime.now().strftime('%Y%m%d')}.xlsx"
    return Response(buf.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition":f"attachment;filename={fname}"})

@app.route("/api/schedule/config", methods=["GET","POST"])
@login_required
def schedule_config_api():
    global schedule_config
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        schedule_config.update({
            "enabled":       data.get("enabled", False),
            "hour":          str(data.get("hour","8")),
            "interval_hours": int(data.get("interval_hours", 0)),
        })
        return jsonify({"message":"定时配置已保存", "config": schedule_config})
    return jsonify(schedule_config)

@app.route("/api/projects/delete/<int:pid>", methods=["DELETE"])
@login_required
def delete_project(pid):
    with db() as conn:
        conn.execute("DELETE FROM ai_analysis WHERE project_id=?", (pid,))
        conn.execute("DELETE FROM projects WHERE id=?", (pid,))
    return jsonify({"message":"已删除"})

@app.route("/api/projects/delete_all", methods=["DELETE"])
@login_required
def delete_all():
    with db() as conn:
        conn.execute("DELETE FROM ai_analysis")
        conn.execute("DELETE FROM projects")
        conn.execute("DELETE FROM crawl_logs")
    return jsonify({"message":"已清空所有数据"})

@app.route("/api/config/keywords", methods=["GET","POST"])
@login_required
def keywords_api():
    global KEYWORDS
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        kws = data.get("keywords",[])
        if kws and isinstance(kws, list):
            KEYWORDS = kws
            return jsonify({"message":f"已更新 {len(kws)} 个关键词"})
        return jsonify({"error":"格式错误"}), 400
    return jsonify({"keywords": KEYWORDS})

@app.route("/api/config/apikey", methods=["POST"])
@login_required
def set_apikey():
    global ANTHROPIC_API_KEY
    data = request.get_json(silent=True) or {}
    key = data.get("key","").strip()
    if key.startswith("sk-ant"):
        ANTHROPIC_API_KEY = key
        return jsonify({"message":"API Key 设置成功"})
    return jsonify({"error":"Key 格式不正确"}), 400


# ──────────────────────────────────────────
# 项目跟踪标记 API
# ──────────────────────────────────────────
@app.route("/api/project/<int:pid>/track", methods=["POST"])
@login_required
def track_project(pid):
    """设置项目跟踪状态和备注"""
    data = request.get_json(silent=True) or {}
    track_status = data.get("track_status", "")
    note = data.get("note", "")
    is_starred = int(data.get("is_starred", 0))
    with db() as conn:
        conn.execute("""UPDATE projects SET track_status=?,note=?,is_starred=?,
                        updated_at=datetime('now','localtime') WHERE id=?""",
                     (track_status, note, is_starred, pid))
    return jsonify({"message": "已更新"})

@app.route("/api/projects/tracked")
@login_required
def tracked_projects():
    """获取已跟踪/标星的项目"""
    filter_type = request.args.get("type", "starred")
    with db() as conn:
        if filter_type == "starred":
            rows = conn.execute("""SELECT p.*,a.price_advice,a.qualification,
                a.tech_points,a.competency,a.suggestion FROM projects p
                LEFT JOIN ai_analysis a ON p.id=a.project_id
                WHERE p.is_starred=1 ORDER BY p.updated_at DESC""").fetchall()
        else:
            rows = conn.execute("""SELECT p.*,a.price_advice,a.qualification,
                a.tech_points,a.competency,a.suggestion FROM projects p
                LEFT JOIN ai_analysis a ON p.id=a.project_id
                WHERE p.track_status!='' ORDER BY p.updated_at DESC""").fetchall()
    return jsonify({"items": [dict(r) for r in rows]})

# ──────────────────────────────────────────
# 数据质量优化 API
# ──────────────────────────────────────────
@app.route("/api/projects/reanalyze", methods=["POST"])
@login_required
def reanalyze_projects():
    """对未评分项目批量补跑AI评分（后台异步）"""
    def _run():
        with db() as conn:
            rows = conn.execute(
                "SELECT * FROM projects WHERE ai_score=0 LIMIT 30"
            ).fetchall()
        for row in rows:
            item = dict(row)
            score, reason = ai_score(item)
            if score > 0:
                with db() as conn:
                    conn.execute("UPDATE projects SET ai_score=?,ai_reason=? WHERE id=?",
                                 (score, reason, item["id"]))
            if item.get("status") == "closed":
                ai_analyze_closed(item["id"], item)
            time.sleep(0.8)
    threading.Thread(target=_run, daemon=True).start()
    return jsonify({"message": "已启动补充AI分析，请稍后刷新查看"})

@app.route("/api/projects/update_status", methods=["POST"])
@login_required
def update_project_status():
    """重新判断项目状态（访问原链接确认是否还在招标）"""
    def _run():
        with db() as conn:
            rows = conn.execute(
                "SELECT id,title,url,status FROM projects WHERE status='open' OR status='unknown' LIMIT 20"
            ).fetchall()
        updated = 0
        for row in rows:
            new_status = judge_status(row["title"])
            if new_status != row["status"]:
                with db() as conn:
                    conn.execute("UPDATE projects SET status=? WHERE id=?",
                                 (new_status, row["id"]))
                updated += 1
            time.sleep(0.3)
    threading.Thread(target=_run, daemon=True).start()
    return jsonify({"message": "已启动状态更新"})

@app.route("/api/stats/quality")
@login_required
def stats_quality():
    """数据质量统计"""
    with db() as conn:
        total = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        has_budget = conn.execute("SELECT COUNT(*) FROM projects WHERE budget_num>0").fetchone()[0]
        has_deadline = conn.execute("SELECT COUNT(*) FROM projects WHERE deadline!='' AND deadline!='未知'").fetchone()[0]
        has_buyer = conn.execute("SELECT COUNT(*) FROM projects WHERE buyer!=''").fetchone()[0]
        has_region = conn.execute("SELECT COUNT(*) FROM projects WHERE region!=''").fetchone()[0]
        has_ai = conn.execute("SELECT COUNT(*) FROM projects WHERE ai_score>0").fetchone()[0]
        starred = conn.execute("SELECT COUNT(*) FROM projects WHERE is_starred=1").fetchone()[0]
        tracked = conn.execute("SELECT COUNT(*) FROM projects WHERE track_status!=''").fetchone()[0]
        no_score = conn.execute("SELECT COUNT(*) FROM projects WHERE ai_score=0").fetchone()[0]
    return jsonify({
        "total": total,
        "has_budget": has_budget,
        "has_deadline": has_deadline,
        "has_buyer": has_buyer,
        "has_region": has_region,
        "has_ai": has_ai,
        "starred": starred,
        "tracked": tracked,
        "no_score": no_score,
        "quality_score": round((has_budget+has_deadline+has_buyer+has_region+has_ai)/(total*5)*100) if total>0 else 0,
    })

@app.route("/api/deadline/warning")
@login_required
def deadline_warning():
    """获取即将截止的项目（3天内）"""
    days = int(request.args.get("days", 3))
    with db() as conn:
        rows = conn.execute("""
            SELECT * FROM projects
            WHERE status='open'
              AND deadline != '' AND deadline != '未知'
              AND deadline >= date('now','localtime')
              AND deadline <= date('now', ?,'localtime')
            ORDER BY deadline ASC
        """, (f"+{days} days",)).fetchall()
    return jsonify({"items": [dict(r) for r in rows], "days": days})


# ──────────────────────────────────────────
# 数据统计增强 API
# ──────────────────────────────────────────
@app.route("/api/stats/trend")
@login_required
def stats_trend():
    """最近7天每天新增数量趋势"""
    with db() as conn:
        rows = conn.execute("""
            SELECT date(created_at,'localtime') as day, COUNT(*) as cnt
            FROM projects
            WHERE created_at >= datetime('now','-7 days','localtime')
            GROUP BY day ORDER BY day
        """).fetchall()
        kw_rows = conn.execute("""
            SELECT keyword, COUNT(*) as cnt
            FROM projects
            GROUP BY keyword ORDER BY cnt DESC LIMIT 10
        """).fetchall()
        score_rows = conn.execute("""
            SELECT
              SUM(CASE WHEN ai_score>=9 THEN 1 ELSE 0 END) as s9,
              SUM(CASE WHEN ai_score>=7 AND ai_score<9 THEN 1 ELSE 0 END) as s7,
              SUM(CASE WHEN ai_score>=5 AND ai_score<7 THEN 1 ELSE 0 END) as s5,
              SUM(CASE WHEN ai_score>0 AND ai_score<5 THEN 1 ELSE 0 END) as s3,
              SUM(CASE WHEN ai_score=0 THEN 1 ELSE 0 END) as s0
            FROM projects
        """).fetchone()
    return jsonify({
        "trend":    [{"day": r["day"], "count": r["cnt"]} for r in rows],
        "by_keyword": [{"keyword": r["keyword"], "count": r["cnt"]} for r in kw_rows],
        "score_dist": dict(score_rows) if score_rows else {},
    })


@app.route("/api/stats/sources")
@login_required
def stats_sources():
    """各来源今日/本周/本月采集量"""
    with db() as conn:
        rows = conn.execute("""
            SELECT source,
              COUNT(*) as total,
              SUM(CASE WHEN date(created_at,'localtime')=date('now','localtime') THEN 1 ELSE 0 END) as today,
              SUM(CASE WHEN created_at >= datetime('now','-7 days','localtime') THEN 1 ELSE 0 END) as week
            FROM projects GROUP BY source ORDER BY total DESC
        """).fetchall()
    return jsonify({"items": [dict(r) for r in rows]})

# ──────────────────────────────────────────
# 账号管理 API（仅 admin 角色可用）
# ──────────────────────────────────────────
def admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("logged_in"):
            return jsonify({"error": "未登录"}), 401
        if session.get("role") != "admin":
            return jsonify({"error": "需要管理员权限"}), 403
        return f(*args, **kwargs)
    return decorated

@app.route("/api/users", methods=["GET"])
@login_required
def list_users():
    with db() as conn:
        rows = conn.execute(
            "SELECT id,username,role,created_at,last_login FROM users ORDER BY id"
        ).fetchall()
    return jsonify({"users": [dict(r) for r in rows]})

@app.route("/api/users", methods=["POST"])
@admin_required
def create_user():
    data = request.get_json(silent=True) or {}
    username = data.get("username","").strip()
    password = data.get("password","").strip()
    role     = data.get("role","user")
    if not username or not password:
        return jsonify({"error": "用户名和密码不能为空"}), 400
    if len(username) < 2:
        return jsonify({"error": "用户名至少2个字符"}), 400
    if len(password) < 6:
        return jsonify({"error": "密码至少6位"}), 400
    if role not in ("admin","user"):
        role = "user"
    try:
        with db() as conn:
            conn.execute("INSERT INTO users (username,password,role) VALUES (?,?,?)",
                         (username, password, role))
        return jsonify({"message": f"用户 {username} 创建成功"})
    except Exception:
        return jsonify({"error": "用户名已存在"}), 400

@app.route("/api/users/<int:uid>", methods=["PUT"])
@login_required
def update_user(uid):
    data = request.get_json(silent=True) or {}
    # 普通用户只能改自己的密码
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        return jsonify({"error": "用户不存在"}), 404
    # 非admin只能改自己
    if session.get("role") != "admin" and row["username"] != session.get("username"):
        return jsonify({"error": "无权限修改他人信息"}), 403

    new_password = data.get("password","").strip()
    new_role     = data.get("role", row["role"])
    if new_password:
        if len(new_password) < 6:
            return jsonify({"error": "密码至少6位"}), 400
        with db() as conn:
            conn.execute("UPDATE users SET password=?,role=? WHERE id=?",
                         (new_password, new_role, uid))
    else:
        if session.get("role") == "admin":
            with db() as conn:
                conn.execute("UPDATE users SET role=? WHERE id=?", (new_role, uid))
    return jsonify({"message": "已更新"})

@app.route("/api/users/<int:uid>", methods=["DELETE"])
@admin_required
def delete_user(uid):
    with db() as conn:
        row = conn.execute("SELECT username FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        return jsonify({"error": "用户不存在"}), 404
    if row["username"] == session.get("username"):
        return jsonify({"error": "不能删除当前登录的账号"}), 400
    with db() as conn:
        conn.execute("DELETE FROM users WHERE id=?", (uid,))
    return jsonify({"message": f"用户已删除"})

@app.route("/api/users/change_password", methods=["POST"])
@login_required
def change_my_password():
    """修改自己的密码"""
    data = request.get_json(silent=True) or {}
    old_pwd = data.get("old_password","").strip()
    new_pwd = data.get("new_password","").strip()
    if not old_pwd or not new_pwd:
        return jsonify({"error": "请填写完整"}), 400
    if len(new_pwd) < 6:
        return jsonify({"error": "新密码至少6位"}), 400
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE username=? AND password=?",
                           (session["username"], old_pwd)).fetchone()
        if not row:
            return jsonify({"error": "原密码错误"}), 400
        conn.execute("UPDATE users SET password=? WHERE username=?",
                     (new_pwd, session["username"]))
    return jsonify({"message": "密码修改成功，请重新登录"})

@app.route("/favicon.ico")
def favicon():
    return "", 204  # 返回空响应，避免404

PROVINCE_SITES = [
    {
        "name": "广东省政府采购网",
        "search_url": "http://gdgpo.czt.gd.gov.cn/freecms/rest/v1/notice/selectInfoMoreColumnNew.do",
        "method": "get",
        "params": lambda kw, pg: {"channelCode":"004001001","pageNum":str(pg),"pageSize":"15","keyword":kw},
        "parser": "json_gdgpo",
    },
    {
        "name": "江苏省政府采购网",
        "search_url": "http://www.ccgp-jiangsu.gov.cn/site/notice/list",
        "method": "get",
        "params": lambda kw, pg: {"pageNo":str(pg),"pageSize":"15","keyword":kw,"noticeType":""},
        "parser": "json_generic",
    },
    {
        "name": "浙江省政府采购网",
        "search_url": "https://zfcg.czt.zj.gov.cn/noticeSearch/search",
        "method": "post_json",
        "params": lambda kw, pg: {"keyword":kw,"pageNum":pg,"pageSize":15,"noticeType":""},
        "parser": "json_generic",
    },
    {
        "name": "山东省政府采购网",
        "search_url": "http://www.ccgp-shandong.gov.cn/site/cggg/list",
        "method": "get",
        "params": lambda kw, pg: {"pageNo":str(pg),"pageSize":"15","keyword":kw},
        "parser": "html_generic",
    },
    {
        "name": "四川省政府采购网",
        "search_url": "http://www.ccgp-sichuan.gov.cn/site/notice/list",
        "method": "get",
        "params": lambda kw, pg: {"pageNo":str(pg),"pageSize":"15","keyword":kw},
        "parser": "html_generic",
    },
    {
        "name": "湖北省政府采购网",
        "search_url": "http://www.ccgp-hubei.gov.cn/site/notice/list",
        "method": "get",
        "params": lambda kw, pg: {"pageNo":str(pg),"pageSize":"15","keyword":kw},
        "parser": "html_generic",
    },
    {
        "name": "河南省政府采购网",
        "search_url": "http://www.ccgp-henan.gov.cn/site/notice/list",
        "method": "get",
        "params": lambda kw, pg: {"pageNo":str(pg),"pageSize":"15","keyword":kw},
        "parser": "html_generic",
    },
    {
        "name": "湖南省政府采购网",
        "search_url": "http://www.ccgp-hunan.gov.cn/site/notice/list",
        "method": "get",
        "params": lambda kw, pg: {"pageNo":str(pg),"pageSize":"15","keyword":kw},
        "parser": "html_generic",
    },
]

def _parse_province_json(data, source_name, keyword):
    """通用JSON解析"""
    results = []
    # 尝试多种JSON结构
    items = (data.get("data",{}).get("list") or
             data.get("data",{}).get("records") or
             data.get("result",{}).get("list") or
             data.get("rows") or data.get("list") or
             data.get("data") if isinstance(data.get("data"), list) else [] or [])
    for item in items:
        title = (item.get("cggg_name") or item.get("title") or
                 item.get("noticeTitle") or item.get("name") or "").strip()
        if not title: continue
        link = (item.get("url") or item.get("link") or
                item.get("noticeUrl") or item.get("href") or "")
        pub_date = str(item.get("publish_time") or item.get("publishTime") or
                      item.get("createTime") or "")[:10]
        buyer = (item.get("purchaser") or item.get("buyerName") or
                 item.get("tenderee") or "")
        results.append({
            "title": title, "url": link, "source": source_name,
            "keyword": keyword, "buyer": buyer,
            "region": extract_province(source_name + title),
            "pub_date": pub_date, "status": judge_status(title),
        })
    return results

def crawl_province(site_config, keyword, page=1):
    """爬取省级政府采购网"""
    name   = site_config["name"]
    url    = site_config["search_url"]
    method = site_config["method"]
    params = site_config["params"](keyword, page)
    parser = site_config["parser"]

    headers_extra = {"Referer": url, "Origin": "/".join(url.split("/")[:3])}

    try:
        if method == "get":
            r = _get(url, params=params, headers=headers_extra)
        elif method == "post_json":
            r = _post(url, json_data=params, headers=headers_extra)
        else:
            r = _post(url, data=params, headers=headers_extra)

        if not r:
            return []

        # JSON解析
        if parser in ("json_generic", "json_gdgpo"):
            try:
                data = r.json()
                return _parse_province_json(data, name, keyword)
            except:
                pass

        # HTML解析（通用）
        soup = BeautifulSoup(r.text, "html.parser")
        results = []
        # 尝试多种列表选择器
        selectors = [
            ".notice-list li a", ".cggg-list li a", ".list-content li a",
            ".result-list li a", "table.list-table td a", ".bid-list a",
            ".content-list li a", "ul.list li a",
        ]
        for sel in selectors:
            links = soup.select(sel)
            if links:
                for a in links:
                    title = a.get_text(strip=True)
                    if len(title) < 6: continue
                    link = a.get("href","")
                    if link and not link.startswith("http"):
                        base = "/".join(url.split("/")[:3])
                        link = base + "/" + link.lstrip("/")
                    results.append({
                        "title": title, "url": link, "source": name,
                        "keyword": keyword, "buyer": "",
                        "region": extract_province(name),
                        "pub_date": "", "status": judge_status(title),
                    })
                break
        return results

    except Exception as e:
        return []


def crawl_all_provinces(keyword, page=1):
    """并发爬取所有省级采购网"""
    import concurrent.futures
    all_results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        futures = {executor.submit(crawl_province, site, keyword, page): site["name"]
                   for site in PROVINCE_SITES}
        for future in concurrent.futures.as_completed(futures, timeout=20):
            try:
                results = future.result()
                all_results.extend(results)
            except:
                pass
    return all_results


# ──────────────────────────────────────────
# 截止日期预警 API
# ──────────────────────────────────────────
if __name__ == "__main__":
    init_db()
    print("=" * 50)
    print("  招投标管理系统启动")
    print("  访问地址: http://localhost:5000")
    print("=" * 50)
    app.run(host="0.0.0.0", port=5000, debug=False)

# ──────────────────────────────────────────
# 省级政府采购网直连（12个主要省份）
# ──────────────────────────────────────────

# 各省采购网配置：(名称, 搜索URL模板, 结果解析方式)