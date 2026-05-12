"""
招投标采集系统 - 数据库模块
使用 SQLite 本地存储，无需配置服务器
"""

import sqlite3
import pandas as pd
import logging
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

DB_PATH = "bidding_data.db"


class Database:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _conn(self):
        return sqlite3.connect(self.db_path)

    def _init_db(self):
        """初始化数据库表结构"""
        with self._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS bids (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    url TEXT,
                    source TEXT,
                    keyword TEXT,
                    buyer TEXT,
                    agent TEXT,
                    region TEXT,
                    pub_date TEXT,
                    budget TEXT,
                    deadline TEXT,
                    status TEXT DEFAULT 'open',
                    crawl_time TEXT,
                    created_at TEXT DEFAULT (datetime('now','localtime')),
                    UNIQUE(title, source)
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_keyword ON bids(keyword);
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_pub_date ON bids(pub_date);
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_region ON bids(region);
            """)
            conn.commit()

    def save_batch(self, records: list[dict]) -> int:
        """批量保存，自动去重（相同标题+来源不重复入库）"""
        saved = 0
        with self._conn() as conn:
            for r in records:
                try:
                    conn.execute("""
                        INSERT OR IGNORE INTO bids
                        (title, url, source, keyword, buyer, agent, region,
                         pub_date, budget, deadline, crawl_time)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        r.get('title', ''),
                        r.get('url', ''),
                        r.get('source', ''),
                        r.get('keyword', ''),
                        r.get('buyer', ''),
                        r.get('agent', ''),
                        r.get('region', ''),
                        r.get('pub_date', ''),
                        r.get('budget', ''),
                        r.get('deadline', ''),
                        r.get('crawl_time', datetime.now().strftime('%Y-%m-%d %H:%M:%S')),
                    ))
                    if conn.execute("SELECT changes()").fetchone()[0]:
                        saved += 1
                except Exception as e:
                    log.debug(f"入库失败: {e} | {r.get('title','')[:30]}")
            conn.commit()
        return saved

    def query(self, keyword: str = None, region: str = None,
              days: int = 30, status: str = None,
              min_budget_wan: float = 0) -> list[dict]:
        """查询数据"""
        sql = "SELECT * FROM bids WHERE 1=1"
        params = []

        if keyword:
            sql += " AND (title LIKE ? OR keyword LIKE ?)"
            params.extend([f'%{keyword}%', f'%{keyword}%'])
        if region:
            sql += " AND region LIKE ?"
            params.append(f'%{region}%')
        if status:
            sql += " AND status = ?"
            params.append(status)
        if days:
            sql += " AND created_at >= datetime('now', ?, 'localtime')"
            params.append(f'-{days} days')

        sql += " ORDER BY created_at DESC"

        with self._conn() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(sql, params).fetchall()
            results = [dict(r) for r in rows]

        # 金额过滤（数据库中金额为文本，这里做后过滤）
        if min_budget_wan > 0:
            import re
            filtered = []
            for r in results:
                budget_str = r.get('budget', '')
                m = re.search(r'(\d+(?:\.\d+)?)', budget_str)
                if m and float(m.group(1)) >= min_budget_wan:
                    filtered.append(r)
                elif not budget_str:
                    filtered.append(r)  # 预算未知的也保留
            results = filtered

        return results

    def get_stats(self) -> dict:
        """获取统计数据"""
        with self._conn() as conn:
            total = conn.execute("SELECT COUNT(*) FROM bids").fetchone()[0]
            today = conn.execute(
                "SELECT COUNT(*) FROM bids WHERE date(created_at) = date('now','localtime')"
            ).fetchone()[0]
            by_source = conn.execute(
                "SELECT source, COUNT(*) as cnt FROM bids GROUP BY source ORDER BY cnt DESC"
            ).fetchall()
            by_region = conn.execute(
                "SELECT region, COUNT(*) as cnt FROM bids WHERE region != '' GROUP BY region ORDER BY cnt DESC LIMIT 10"
            ).fetchall()

        return {
            'total': total,
            'today': today,
            'by_source': dict(by_source),
            'by_region': dict(by_region),
        }

    def export_excel(self, filepath: str = None) -> str:
        """导出所有数据到Excel"""
        if not filepath:
            filepath = f"招投标数据_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"

        records = self.query(days=90)
        if not records:
            log.warning("无数据可导出")
            return ''

        df = pd.DataFrame(records)
        # 重命名列为中文
        col_map = {
            'id': 'ID', 'title': '项目名称', 'url': '链接', 'source': '数据来源',
            'keyword': '命中关键词', 'buyer': '采购单位', 'agent': '代理机构',
            'region': '地区', 'pub_date': '发布日期', 'budget': '预算金额',
            'deadline': '截止日期', 'status': '状态', 'crawl_time': '采集时间',
            'created_at': '入库时间',
        }
        df.rename(columns={k: v for k, v in col_map.items() if k in df.columns}, inplace=True)

        with pd.ExcelWriter(filepath, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='招投标数据', index=False)

            # 统计sheet
            stats = self.get_stats()
            stats_df = pd.DataFrame([
                {'统计项': '总条数', '数值': stats['total']},
                {'统计项': '今日新增', '数值': stats['today']},
            ])
            stats_df.to_excel(writer, sheet_name='统计', index=False)

        log.info(f"已导出 {len(records)} 条数据到: {filepath}")
        return filepath

    def export_csv(self, filepath: str = None) -> str:
        """导出CSV格式"""
        if not filepath:
            filepath = f"招投标数据_{datetime.now().strftime('%Y%m%d')}.csv"
        records = self.query(days=90)
        df = pd.DataFrame(records)
        df.to_csv(filepath, index=False, encoding='utf-8-sig')
        log.info(f"已导出CSV: {filepath}")
        return filepath
