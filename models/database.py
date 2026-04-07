"""
NPS Financial Assistant — Database Manager

Tables
------
pension_fund_managers  — SBI, LIC, HDFC, UTI, Kotak, Aditya Birla, ICICI, Tata
scheme_nav_history     — daily NAV data per scheme per PFM
user_profiles          — subscriber details: age, risk profile, PRAN
user_portfolios        — current allocation across schemes
pfrda_circulars        — regulatory updates, scheme changes
knowledge_base         — NPS rules, tax benefits, FAQs
alerts                 — user-subscribed alerts for NAV thresholds / circulars
agent_logs             — audit trail of every agent action
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import datetime, date
from typing import Any, Optional

import aiosqlite

logger = logging.getLogger("nps.db")


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> str:
    return datetime.utcnow().isoformat()


class DatabaseManager:
    """Async database manager for the NPS assistant."""

    def __init__(self, url: str):
        self._path = url.replace("sqlite+aiosqlite:///", "").replace("sqlite:///", "")
        self._conn: Optional[aiosqlite.Connection] = None

    async def initialise(self):
        os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
        self._conn = await aiosqlite.connect(self._path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        await self._create_tables()
        await self._seed_data()
        logger.info("NPS database initialised at %s", self._path)

    async def close(self):
        if self._conn:
            await self._conn.close()

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------
    async def _create_tables(self):
        await self._conn.executescript("""
        CREATE TABLE IF NOT EXISTS pension_fund_managers (
            id          TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            short_name  TEXT NOT NULL,
            aum_crores  REAL DEFAULT 0,
            active      INTEGER DEFAULT 1,
            created_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS scheme_nav_history (
            id          TEXT PRIMARY KEY,
            pfm_id      TEXT NOT NULL REFERENCES pension_fund_managers(id),
            scheme_type TEXT NOT NULL
                        CHECK(scheme_type IN ('E','C','G','A','tier2_E','tier2_C','tier2_G')),
            tier        TEXT DEFAULT 'I' CHECK(tier IN ('I','II')),
            nav         REAL NOT NULL,
            nav_date    TEXT NOT NULL,
            daily_change_pct REAL DEFAULT 0,
            created_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS fund_performance (
            id          TEXT PRIMARY KEY,
            pfm_id      TEXT NOT NULL REFERENCES pension_fund_managers(id),
            scheme_type TEXT NOT NULL,
            tier        TEXT DEFAULT 'I',
            return_1m   REAL DEFAULT 0,
            return_3m   REAL DEFAULT 0,
            return_6m   REAL DEFAULT 0,
            return_1y   REAL DEFAULT 0,
            return_3y   REAL DEFAULT 0,
            return_5y   REAL DEFAULT 0,
            return_inception REAL DEFAULT 0,
            as_of_date  TEXT NOT NULL,
            updated_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS user_profiles (
            id              TEXT PRIMARY KEY,
            name            TEXT NOT NULL,
            age             INTEGER NOT NULL,
            pran_number     TEXT DEFAULT '',
            employer_type   TEXT DEFAULT 'private'
                            CHECK(employer_type IN ('central_govt','state_govt','corporate','all_citizens','nri')),
            risk_profile    TEXT DEFAULT 'moderate'
                            CHECK(risk_profile IN ('conservative','moderate','aggressive')),
            current_pfm     TEXT DEFAULT '',
            investment_choice TEXT DEFAULT 'auto'
                            CHECK(investment_choice IN ('auto','active')),
            tier1_active    INTEGER DEFAULT 1,
            tier2_active    INTEGER DEFAULT 0,
            monthly_contribution REAL DEFAULT 0,
            total_corpus    REAL DEFAULT 0,
            retirement_age  INTEGER DEFAULT 60,
            created_at      TEXT NOT NULL,
            updated_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS user_portfolios (
            id              TEXT PRIMARY KEY,
            user_id         TEXT NOT NULL REFERENCES user_profiles(id),
            tier            TEXT DEFAULT 'I',
            scheme_e_pct    REAL DEFAULT 0,
            scheme_c_pct    REAL DEFAULT 0,
            scheme_g_pct    REAL DEFAULT 0,
            scheme_a_pct    REAL DEFAULT 0,
            scheme_e_value  REAL DEFAULT 0,
            scheme_c_value  REAL DEFAULT 0,
            scheme_g_value  REAL DEFAULT 0,
            scheme_a_value  REAL DEFAULT 0,
            total_value     REAL DEFAULT 0,
            last_rebalanced TEXT DEFAULT '',
            updated_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS pfrda_circulars (
            id              TEXT PRIMARY KEY,
            circular_number TEXT NOT NULL,
            title           TEXT NOT NULL,
            summary         TEXT DEFAULT '',
            category        TEXT DEFAULT 'general'
                            CHECK(category IN ('general','scheme_change','regulatory',
                                               'tax','withdrawal','contribution','vatsalya','atal')),
            impact_level    TEXT DEFAULT 'low'
                            CHECK(impact_level IN ('low','medium','high','critical')),
            effective_date  TEXT DEFAULT '',
            published_date  TEXT NOT NULL,
            source_url      TEXT DEFAULT '',
            created_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS knowledge_base (
            id          TEXT PRIMARY KEY,
            topic       TEXT NOT NULL,
            category    TEXT NOT NULL
                        CHECK(category IN ('rules','tax','withdrawal','annuity','schemes',
                                           'contribution','portability','vatsalya','atal','faq')),
            content     TEXT NOT NULL,
            tags        TEXT DEFAULT '[]',
            updated_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS alerts (
            id              TEXT PRIMARY KEY,
            user_id         TEXT NOT NULL REFERENCES user_profiles(id),
            alert_type      TEXT NOT NULL
                            CHECK(alert_type IN ('nav_threshold','circular_update','performance_drop',
                                                 'rebalance_due','contribution_reminder')),
            condition_json  TEXT DEFAULT '{}',
            is_active       INTEGER DEFAULT 1,
            last_triggered  TEXT DEFAULT '',
            created_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agent_logs (
            id          TEXT PRIMARY KEY,
            session_id  TEXT NOT NULL,
            agent_name  TEXT NOT NULL,
            action      TEXT NOT NULL,
            input_data  TEXT DEFAULT '',
            output_data TEXT DEFAULT '',
            duration_ms INTEGER DEFAULT 0,
            created_at  TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_nav_pfm_scheme ON scheme_nav_history(pfm_id, scheme_type, nav_date);
        CREATE INDEX IF NOT EXISTS idx_nav_date ON scheme_nav_history(nav_date);
        CREATE INDEX IF NOT EXISTS idx_circular_date ON pfrda_circulars(published_date);
        CREATE INDEX IF NOT EXISTS idx_kb_category ON knowledge_base(category);
        """)
        await self._conn.commit()

    # ------------------------------------------------------------------
    # Seed data — PFMs, sample NAVs, knowledge base, circulars
    # ------------------------------------------------------------------
    async def _seed_data(self):
        existing = await self.fetch_one("SELECT COUNT(*) as cnt FROM pension_fund_managers")
        if existing and existing["cnt"] > 0:
            return

        logger.info("Seeding NPS reference data …")
        now = _now()

        # -- Pension Fund Managers --
        pfms = [
            ("pfm_sbi",    "SBI Pension Funds Pvt Ltd",              "SBI",    398000),
            ("pfm_lic",    "LIC Pension Fund Ltd",                   "LIC",    195000),
            ("pfm_uti",    "UTI Retirement Solutions Ltd",           "UTI",    72000),
            ("pfm_hdfc",   "HDFC Pension Management Co Ltd",         "HDFC",   85000),
            ("pfm_icici",  "ICICI Prudential Pension Fund Mgmt",     "ICICI",  62000),
            ("pfm_kotak",  "Kotak Mahindra Pension Fund Ltd",        "Kotak",  48000),
            ("pfm_birla",  "Aditya Birla Sun Life Pension Mgmt",     "ABSL",   28000),
            ("pfm_tata",   "Tata Pension Management Ltd",            "Tata",   8000),
        ]
        for pid, name, short, aum in pfms:
            await self.execute(
                "INSERT INTO pension_fund_managers (id,name,short_name,aum_crores,created_at) VALUES (?,?,?,?,?)",
                (pid, name, short, aum, now),
            )

        # -- Sample NAV data (realistic as of early 2026) --
        nav_data = [
            # (pfm_id, scheme, tier, nav, date, change%)
            ("pfm_sbi", "E", "I", 52.34, "2026-04-01", 0.45),
            ("pfm_sbi", "C", "I", 34.21, "2026-04-01", 0.12),
            ("pfm_sbi", "G", "I", 41.87, "2026-04-01", -0.08),
            ("pfm_sbi", "A", "I", 28.15, "2026-04-01", 0.22),
            ("pfm_lic", "E", "I", 48.92, "2026-04-01", 0.38),
            ("pfm_lic", "C", "I", 32.45, "2026-04-01", 0.15),
            ("pfm_lic", "G", "I", 39.67, "2026-04-01", -0.05),
            ("pfm_hdfc", "E", "I", 55.18, "2026-04-01", 0.52),
            ("pfm_hdfc", "C", "I", 35.90, "2026-04-01", 0.18),
            ("pfm_hdfc", "G", "I", 43.12, "2026-04-01", -0.03),
            ("pfm_icici", "E", "I", 50.76, "2026-04-01", 0.41),
            ("pfm_icici", "C", "I", 33.28, "2026-04-01", 0.14),
            ("pfm_icici", "G", "I", 40.55, "2026-04-01", -0.06),
            ("pfm_kotak", "E", "I", 49.45, "2026-04-01", 0.39),
            ("pfm_kotak", "C", "I", 31.80, "2026-04-01", 0.11),
            ("pfm_kotak", "G", "I", 38.90, "2026-04-01", -0.04),
            ("pfm_uti", "E", "I", 47.63, "2026-04-01", 0.36),
            ("pfm_uti", "C", "I", 30.92, "2026-04-01", 0.10),
            ("pfm_uti", "G", "I", 37.45, "2026-04-01", -0.07),
            ("pfm_birla", "E", "I", 46.88, "2026-04-01", 0.42),
            ("pfm_tata", "E", "I", 44.20, "2026-04-01", 0.35),
        ]
        for pfm, scheme, tier, nav, dt, chg in nav_data:
            await self.execute(
                """INSERT INTO scheme_nav_history
                   (id,pfm_id,scheme_type,tier,nav,nav_date,daily_change_pct,created_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (_uuid(), pfm, scheme, tier, nav, dt, chg, now),
            )

        # -- Fund performance data --
        perf_data = [
            ("pfm_sbi",  "E", "I", 2.1, 5.8, 12.4, 18.7, 14.2, 12.8, 11.5),
            ("pfm_sbi",  "C", "I", 0.8, 2.4, 4.9, 8.2, 7.8, 7.1, 8.5),
            ("pfm_sbi",  "G", "I", 0.6, 1.8, 3.5, 7.1, 7.5, 7.9, 9.2),
            ("pfm_hdfc", "E", "I", 2.4, 6.2, 13.1, 19.5, 15.1, 13.4, 12.1),
            ("pfm_hdfc", "C", "I", 0.9, 2.6, 5.2, 8.8, 8.2, 7.5, 8.8),
            ("pfm_hdfc", "G", "I", 0.7, 1.9, 3.7, 7.4, 7.8, 8.1, 9.4),
            ("pfm_lic",  "E", "I", 1.9, 5.4, 11.8, 17.2, 13.5, 12.1, 10.8),
            ("pfm_icici","E", "I", 2.0, 5.6, 12.0, 18.1, 14.0, 12.5, 11.2),
            ("pfm_kotak","E", "I", 1.8, 5.2, 11.5, 17.8, 13.8, 12.3, 11.0),
            ("pfm_uti",  "E", "I", 1.7, 5.0, 11.2, 16.9, 13.2, 11.9, 10.6),
        ]
        for pfm, sch, tier, r1m, r3m, r6m, r1y, r3y, r5y, ri in perf_data:
            await self.execute(
                """INSERT INTO fund_performance
                   (id,pfm_id,scheme_type,tier,return_1m,return_3m,return_6m,return_1y,
                    return_3y,return_5y,return_inception,as_of_date,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (_uuid(), pfm, sch, tier, r1m, r3m, r6m, r1y, r3y, r5y, ri, "2026-04-01", now),
            )

        # -- PFRDA Circulars (sample realistic entries) --
        circulars = [
            ("PFRDA/2026/04/CIR/01", "Revision of equity cap under NPS Auto Choice",
             "PFRDA has revised the equity allocation cap under LC-75 Auto Choice lifecycle "
             "fund from 75% to 80% for subscribers below 35 years of age, effective 01 July 2026.",
             "scheme_change", "high", "2026-07-01", "2026-03-15"),
            ("PFRDA/2026/03/CIR/08", "NPS Vatsalya — operational guidelines update",
             "Updated guidelines for NPS Vatsalya scheme: minimum annual contribution reduced "
             "to Rs 500 from Rs 1000. Account can be opened for minors from birth.",
             "vatsalya", "medium", "2026-04-01", "2026-03-01"),
            ("PFRDA/2026/02/CIR/05", "Systematic Lump Sum Withdrawal (SLW) facility expansion",
             "SLW facility extended to all NPS subscribers post-superannuation. Subscribers can "
             "now withdraw up to 60% corpus in up to 10 annual instalments instead of lump sum.",
             "withdrawal", "high", "2026-03-01", "2026-02-10"),
            ("PFRDA/2026/01/CIR/02", "Enhancement of Atal Pension Yojana monthly pension slabs",
             "APY monthly pension slabs enhanced: new slab of Rs 10,000/month introduced. "
             "Existing subscribers can upgrade their pension amount.",
             "atal", "medium", "2026-02-01", "2026-01-20"),
            ("PFRDA/2025/12/CIR/15", "Tax treatment clarification — 80CCD(2) for private sector",
             "Clarification that employer contribution under NPS up to 14% of basic salary "
             "(increased from 10%) is deductible under 80CCD(2) for private sector employees, "
             "bringing parity with central government employees.",
             "tax", "critical", "2026-01-01", "2025-12-18"),
            ("PFRDA/2025/11/CIR/12", "Online exit and withdrawal process simplification",
             "Complete digitisation of NPS exit process. Subscribers can now initiate "
             "superannuation, premature exit, and partial withdrawal entirely online through CRA portal.",
             "withdrawal", "medium", "2025-12-01", "2025-11-25"),
        ]
        for cnum, title, summary, cat, impact, eff, pub in circulars:
            await self.execute(
                """INSERT INTO pfrda_circulars
                   (id,circular_number,title,summary,category,impact_level,effective_date,published_date,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (_uuid(), cnum, title, summary, cat, impact, eff, pub, now),
            )

        # -- Knowledge Base --
        kb_entries = [
            ("NPS Account Types", "rules",
             "NPS has two account types. Tier I is a mandatory pension account with restrictions on "
             "withdrawal — contributions are locked until age 60, with limited partial withdrawal "
             "allowed after 3 years for specific purposes (education, medical, housing). At maturity, "
             "minimum 40% must be used to purchase an annuity, and up to 60% can be withdrawn as lump sum "
             "(tax-free). Tier II is a voluntary savings account with complete withdrawal flexibility "
             "and no lock-in, but no additional tax benefits (except for government employees)."),

            ("Investment Choices — Auto vs Active", "schemes",
             "NPS offers two investment choices. Auto Choice (Lifecycle Fund) automatically adjusts "
             "asset allocation based on subscriber age — equity reduces as you approach retirement. "
             "Three lifecycle funds: LC-75 (aggressive, starts 75% equity), LC-50 (moderate, starts "
             "50% equity), LC-25 (conservative, starts 25% equity). Active Choice allows subscribers "
             "to set their own allocation across Scheme E (equity, max 75%), Scheme C (corporate bonds), "
             "Scheme G (government securities), and Scheme A (alternative investments, max 5%)."),

            ("Scheme Types Explained", "schemes",
             "Scheme E (Equity): Invests in equity markets — highest risk, highest potential returns. "
             "Cap of 75% in Tier I Active Choice. Scheme C (Corporate Debt): Invests in corporate "
             "bonds rated AA and above — moderate risk, stable returns. Scheme G (Government Securities): "
             "Invests in central and state government bonds — lowest risk, steady income. Scheme A "
             "(Alternative): Invests in REITs, InvITs, CMBS, and similar instruments — max 5% allocation."),

            ("Tax Benefits under NPS", "tax",
             "NPS offers tax benefits under three sections. Section 80CCD(1): Employee contribution "
             "up to 10% of salary (basic + DA) deductible, within 80C limit of Rs 1.5 lakh. "
             "Section 80CCD(1B): Additional deduction of Rs 50,000 exclusively for NPS, over and "
             "above 80C limit. Section 80CCD(2): Employer contribution up to 14% of salary for "
             "central/state govt employees (10% for others, proposed increase to 14%) — no upper "
             "cap, not part of 80C limit. At maturity, 60% lump sum withdrawal is completely tax-free. "
             "The 40% annuity purchase amount is tax-exempt at the time of purchase, but annuity "
             "income is taxable as per income slab."),

            ("Partial Withdrawal Rules", "withdrawal",
             "After 3 years of NPS membership, partial withdrawal of up to 25% of own contributions "
             "(not employer's) is allowed for: children's higher education, children's marriage, "
             "purchase/construction of residential house, treatment of critical illness, skill "
             "development/re-skilling. Maximum 3 partial withdrawals allowed during entire tenure. "
             "Partial withdrawal is tax-exempt under Section 10(12A)."),

            ("Superannuation and Exit Rules", "withdrawal",
             "Normal exit at 60: Minimum 40% must purchase annuity from PFRDA-empanelled annuity "
             "service providers (ASPs). Up to 60% can be withdrawn as tax-free lump sum, or opted "
             "for Systematic Lump Sum Withdrawal over 10 years. If total corpus is below Rs 5 lakh, "
             "entire amount can be withdrawn. Premature exit (before 60): Minimum 80% must purchase "
             "annuity, only 20% lump sum allowed. If corpus below Rs 2.5 lakh, full withdrawal permitted."),

            ("Annuity Options", "annuity",
             "At superannuation, subscribers must purchase annuity from PFRDA-empanelled ASPs: "
             "LIC, SBI Life, ICICI Prudential Life, HDFC Life, Star Union Dai-ichi, IndiaFirst Life, "
             "Tata AIA, Max Life. Annuity variants: Life annuity (for subscriber's life), Joint life "
             "(continues to spouse), Return of purchase price (corpus returned to nominee on death), "
             "Annuity certain (guaranteed payments for 5/10/15/20 years). Higher annuity rate for "
             "longer deferral. Annuity income is taxable as per income tax slab."),

            ("NPS Vatsalya", "vatsalya",
             "NPS Vatsalya is a pension scheme for minors launched in 2024. Parents/guardians can "
             "open an NPS account for children from birth to 18 years. Minimum contribution: Rs 1000 "
             "(proposed reduction to Rs 500). Same investment options as regular NPS. On turning 18, "
             "the account seamlessly converts to a regular NPS Tier I account. Benefits: early start "
             "for compounding, locked savings for child's future, same tax benefits for contributing parent."),

            ("Atal Pension Yojana (APY)", "atal",
             "APY is a government-backed pension scheme for unorganised sector workers aged 18-40. "
             "Guaranteed monthly pension of Rs 1,000 to Rs 5,000 (proposed Rs 10,000 slab) after "
             "age 60. Contribution depends on entry age — earlier entry means lower monthly payment. "
             "Government co-contributes 50% for eligible subscribers who joined before March 2016. "
             "Spouse receives same pension after subscriber's death. Entire corpus returned to nominee "
             "after both deaths."),

            ("Choosing a Pension Fund Manager", "faq",
             "All 8 PFMs invest in broadly similar instruments, but returns vary. Key factors: "
             "1) Historical returns across 3-5 year periods (short-term variations are normal). "
             "2) AUM size — larger AUM generally indicates trust but not necessarily better returns. "
             "3) Consistency — look for PFMs that consistently rank in top 3-4 across schemes. "
             "4) You can change PFM once per financial year through the CRA portal. "
             "Currently, SBI PF and HDFC Pension have shown strong equity scheme performance."),
        ]
        for topic, cat, content in kb_entries:
            await self.execute(
                """INSERT INTO knowledge_base (id,topic,category,content,updated_at)
                   VALUES (?,?,?,?,?)""",
                (_uuid(), topic, cat, content, now),
            )

        # -- Sample user profile --
        user_id = "user_demo"
        await self.execute(
            """INSERT INTO user_profiles
               (id,name,age,pran_number,employer_type,risk_profile,current_pfm,
                investment_choice,monthly_contribution,total_corpus,retirement_age,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (user_id, "Demo User", 32, "1101234567890", "corporate", "moderate",
             "pfm_sbi", "active", 5000, 850000, 60, now, now),
        )
        await self.execute(
            """INSERT INTO user_portfolios
               (id,user_id,tier,scheme_e_pct,scheme_c_pct,scheme_g_pct,scheme_a_pct,
                scheme_e_value,scheme_c_value,scheme_g_value,scheme_a_value,total_value,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (_uuid(), user_id, "I", 50, 30, 15, 5,
             425000, 255000, 127500, 42500, 850000, now),
        )

        await self._conn.commit()
        logger.info("Seed data loaded: %d PFMs, %d NAVs, %d circulars, %d KB articles",
                     len(pfms), len(nav_data), len(circulars), len(kb_entries))

    # ------------------------------------------------------------------
    # Generic helpers
    # ------------------------------------------------------------------
    async def execute(self, sql: str, params: tuple = ()):
        cursor = await self._conn.execute(sql, params)
        await self._conn.commit()
        return cursor

    async def fetch_one(self, sql: str, params: tuple = ()) -> Optional[dict]:
        cursor = await self._conn.execute(sql, params)
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def fetch_all(self, sql: str, params: tuple = ()) -> list[dict]:
        cursor = await self._conn.execute(sql, params)
        return [dict(r) for r in await cursor.fetchall()]

    # ------------------------------------------------------------------
    # NAV & Performance
    # ------------------------------------------------------------------
    async def get_latest_navs(self, pfm_id: str = None, scheme_type: str = None) -> list[dict]:
        sql = """SELECT n.*, p.short_name as pfm_name FROM scheme_nav_history n
                 JOIN pension_fund_managers p ON n.pfm_id = p.id
                 WHERE n.nav_date = (SELECT MAX(nav_date) FROM scheme_nav_history)"""
        params = []
        if pfm_id:
            sql += " AND n.pfm_id=?"
            params.append(pfm_id)
        if scheme_type:
            sql += " AND n.scheme_type=?"
            params.append(scheme_type)
        sql += " ORDER BY p.short_name, n.scheme_type"
        return await self.fetch_all(sql, tuple(params))

    async def get_fund_performance(self, pfm_id: str = None, scheme_type: str = None) -> list[dict]:
        sql = """SELECT f.*, p.short_name as pfm_name FROM fund_performance f
                 JOIN pension_fund_managers p ON f.pfm_id = p.id WHERE 1=1"""
        params = []
        if pfm_id:
            sql += " AND f.pfm_id=?"
            params.append(pfm_id)
        if scheme_type:
            sql += " AND f.scheme_type=?"
            params.append(scheme_type)
        sql += " ORDER BY f.return_1y DESC"
        return await self.fetch_all(sql, tuple(params))

    async def get_nav_history(self, pfm_id: str, scheme_type: str, limit: int = 30) -> list[dict]:
        return await self.fetch_all(
            """SELECT * FROM scheme_nav_history
               WHERE pfm_id=? AND scheme_type=?
               ORDER BY nav_date DESC LIMIT ?""",
            (pfm_id, scheme_type, limit),
        )

    async def list_pfms(self) -> list[dict]:
        return await self.fetch_all("SELECT * FROM pension_fund_managers WHERE active=1 ORDER BY aum_crores DESC")

    # ------------------------------------------------------------------
    # Circulars
    # ------------------------------------------------------------------
    async def get_latest_circulars(self, category: str = None, limit: int = 10) -> list[dict]:
        sql = "SELECT * FROM pfrda_circulars WHERE 1=1"
        params = []
        if category:
            sql += " AND category=?"
            params.append(category)
        sql += " ORDER BY published_date DESC LIMIT ?"
        params.append(limit)
        return await self.fetch_all(sql, tuple(params))

    async def search_circulars(self, query: str, limit: int = 10) -> list[dict]:
        return await self.fetch_all(
            """SELECT * FROM pfrda_circulars
               WHERE title LIKE ? OR summary LIKE ?
               ORDER BY published_date DESC LIMIT ?""",
            (f"%{query}%", f"%{query}%", limit),
        )

    # ------------------------------------------------------------------
    # Knowledge Base
    # ------------------------------------------------------------------
    async def search_knowledge(self, query: str, category: str = None, limit: int = 5) -> list[dict]:
        sql = "SELECT * FROM knowledge_base WHERE (topic LIKE ? OR content LIKE ?)"
        params = [f"%{query}%", f"%{query}%"]
        if category:
            sql += " AND category=?"
            params.append(category)
        sql += " LIMIT ?"
        params.append(limit)
        return await self.fetch_all(sql, tuple(params))

    async def get_knowledge_by_category(self, category: str) -> list[dict]:
        return await self.fetch_all(
            "SELECT * FROM knowledge_base WHERE category=? ORDER BY topic", (category,),
        )

    # ------------------------------------------------------------------
    # User profiles & portfolios
    # ------------------------------------------------------------------
    async def get_user_profile(self, user_id: str = "user_demo") -> Optional[dict]:
        return await self.fetch_one("SELECT * FROM user_profiles WHERE id=?", (user_id,))

    async def update_user_profile(self, user_id: str, **kw) -> Optional[dict]:
        sets, vals = [], []
        for col in ("name", "age", "risk_profile", "current_pfm", "investment_choice",
                     "monthly_contribution", "total_corpus", "retirement_age"):
            if col in kw:
                sets.append(f"{col}=?")
                vals.append(kw[col])
        if not sets:
            return await self.get_user_profile(user_id)
        sets.append("updated_at=?")
        vals.extend([_now(), user_id])
        await self.execute(f"UPDATE user_profiles SET {','.join(sets)} WHERE id=?", tuple(vals))
        return await self.get_user_profile(user_id)

    async def get_user_portfolio(self, user_id: str = "user_demo") -> Optional[dict]:
        return await self.fetch_one(
            "SELECT * FROM user_portfolios WHERE user_id=? ORDER BY updated_at DESC LIMIT 1",
            (user_id,),
        )

    # ------------------------------------------------------------------
    # Alerts
    # ------------------------------------------------------------------
    async def create_alert(self, user_id: str, alert_type: str, condition: dict) -> dict:
        aid = _uuid()
        await self.execute(
            """INSERT INTO alerts (id,user_id,alert_type,condition_json,created_at)
               VALUES (?,?,?,?,?)""",
            (aid, user_id, alert_type, json.dumps(condition), _now()),
        )
        return await self.fetch_one("SELECT * FROM alerts WHERE id=?", (aid,))

    async def get_user_alerts(self, user_id: str) -> list[dict]:
        return await self.fetch_all(
            "SELECT * FROM alerts WHERE user_id=? AND is_active=1 ORDER BY created_at DESC",
            (user_id,),
        )

    # ------------------------------------------------------------------
    # Agent logs
    # ------------------------------------------------------------------
    async def log_agent_action(self, session_id: str, agent_name: str, action: str,
                                input_data: str = "", output_data: str = "", duration_ms: int = 0):
        await self.execute(
            """INSERT INTO agent_logs (id,session_id,agent_name,action,input_data,output_data,duration_ms,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (_uuid(), session_id, agent_name, action, input_data, output_data[:2000], duration_ms, _now()),
        )

    async def get_agent_logs(self, session_id: str = None, limit: int = 100) -> list[dict]:
        if session_id:
            return await self.fetch_all(
                "SELECT * FROM agent_logs WHERE session_id=? ORDER BY created_at DESC LIMIT ?",
                (session_id, limit),
            )
        return await self.fetch_all("SELECT * FROM agent_logs ORDER BY created_at DESC LIMIT ?", (limit,))
