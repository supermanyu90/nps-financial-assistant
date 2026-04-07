"""
NPS Financial Assistant — Test Suite
Run: python tests/test_nps.py
"""

from __future__ import annotations
import asyncio, json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.database import DatabaseManager
from mcp.tools import MCPToolRegistry, register_nps_tools
from agents.portfolio_agent import PortfolioAgent
from agents.regulation_agent import RegulationAgent
from agents.knowledge_agent import KnowledgeAgent
from agents.advisory_workflow_agent import AdvisoryWorkflowAgent
from utils.gemini_client import GeminiClient

def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


class TestNPSDatabase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db = DatabaseManager(self.tmp.name)
        run(self.db.initialise())

    def tearDown(self):
        run(self.db.close())
        os.unlink(self.tmp.name)

    def test_seed_data_loaded(self):
        pfms = run(self.db.list_pfms())
        self.assertEqual(len(pfms), 8)
        self.assertEqual(pfms[0]["short_name"], "SBI")  # highest AUM first

    def test_latest_navs_all(self):
        navs = run(self.db.get_latest_navs())
        self.assertGreater(len(navs), 10)

    def test_latest_navs_filtered_by_pfm(self):
        navs = run(self.db.get_latest_navs(pfm_id="pfm_sbi"))
        self.assertEqual(len(navs), 4)  # E, C, G, A for SBI
        for n in navs:
            self.assertEqual(n["pfm_name"], "SBI")

    def test_latest_navs_filtered_by_scheme(self):
        navs = run(self.db.get_latest_navs(scheme_type="E"))
        self.assertGreater(len(navs), 5)
        for n in navs:
            self.assertEqual(n["scheme_type"], "E")

    def test_fund_performance(self):
        perfs = run(self.db.get_fund_performance(scheme_type="E"))
        self.assertGreater(len(perfs), 3)
        # Should be sorted by 1Y return descending
        returns = [p["return_1y"] for p in perfs]
        self.assertEqual(returns, sorted(returns, reverse=True))

    def test_circulars_loaded(self):
        circs = run(self.db.get_latest_circulars())
        self.assertGreaterEqual(len(circs), 5)

    def test_circulars_filter_by_category(self):
        tax = run(self.db.get_latest_circulars(category="tax"))
        self.assertGreaterEqual(len(tax), 1)
        for c in tax:
            self.assertEqual(c["category"], "tax")

    def test_search_circulars(self):
        results = run(self.db.search_circulars("equity"))
        self.assertGreaterEqual(len(results), 1)

    def test_knowledge_base_loaded(self):
        kb = run(self.db.search_knowledge("tax"))
        self.assertGreater(len(kb), 0)

    def test_knowledge_by_category(self):
        rules = run(self.db.get_knowledge_by_category("rules"))
        self.assertGreaterEqual(len(rules), 1)

    def test_user_profile_seeded(self):
        profile = run(self.db.get_user_profile("user_demo"))
        self.assertIsNotNone(profile)
        self.assertEqual(profile["age"], 32)
        self.assertEqual(profile["current_pfm"], "pfm_sbi")

    def test_user_portfolio_seeded(self):
        portfolio = run(self.db.get_user_portfolio("user_demo"))
        self.assertIsNotNone(portfolio)
        self.assertEqual(portfolio["scheme_e_pct"], 50)
        self.assertEqual(portfolio["total_value"], 850000)

    def test_update_user_profile(self):
        updated = run(self.db.update_user_profile("user_demo", age=33, monthly_contribution=7000))
        self.assertEqual(updated["age"], 33)
        self.assertEqual(updated["monthly_contribution"], 7000)

    def test_create_alert(self):
        alert = run(self.db.create_alert("user_demo", "nav_threshold", {"pfm": "sbi", "threshold": 55}))
        self.assertEqual(alert["alert_type"], "nav_threshold")
        alerts = run(self.db.get_user_alerts("user_demo"))
        self.assertGreaterEqual(len(alerts), 1)

    def test_agent_logs(self):
        run(self.db.log_agent_action("s1", "orchestrator", "classify", "hello", "greeting", 50))
        logs = run(self.db.get_agent_logs(session_id="s1"))
        self.assertEqual(len(logs), 1)


class TestNPSMCPTools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db = DatabaseManager(self.tmp.name)
        run(self.db.initialise())
        self.reg = MCPToolRegistry()
        register_nps_tools(self.reg, self.db)

    def tearDown(self):
        run(self.db.close())
        os.unlink(self.tmp.name)

    def test_tool_count(self):
        self.assertEqual(len(self.reg.tool_names), 16)

    def test_tool_categories(self):
        cats = {t.category for t in self.reg.list_tools()}
        self.assertIn("nav", cats)
        self.assertIn("performance", cats)
        self.assertIn("circular", cats)
        self.assertIn("knowledge", cats)
        self.assertIn("portfolio", cats)
        self.assertIn("projection", cats)
        self.assertIn("alert", cats)

    def test_fetch_navs(self):
        navs = run(self.reg.call("fetch_latest_navs", pfm_name="SBI", scheme_type="E"))
        self.assertEqual(len(navs), 1)
        self.assertAlmostEqual(navs[0]["nav"], 52.34, places=1)

    def test_fund_performance(self):
        perf = run(self.reg.call("get_fund_performance", pfm_name="HDFC", scheme_type="E"))
        self.assertEqual(len(perf), 1)
        self.assertGreater(perf[0]["return_1y"], 15)

    def test_compare_funds(self):
        comparison = run(self.reg.call("compare_funds", scheme_type="E"))
        self.assertGreater(len(comparison), 3)

    def test_list_pfms(self):
        pfms = run(self.reg.call("list_pfms"))
        self.assertEqual(len(pfms), 8)

    def test_get_circulars(self):
        circs = run(self.reg.call("get_latest_circulars", limit=3))
        self.assertEqual(len(circs), 3)

    def test_search_circulars(self):
        results = run(self.reg.call("search_circulars", query="vatsalya"))
        self.assertGreaterEqual(len(results), 1)

    def test_search_knowledge(self):
        kb = run(self.reg.call("search_knowledge", query="tax benefits"))
        self.assertGreater(len(kb), 0)

    def test_get_portfolio(self):
        port = run(self.reg.call("get_user_portfolio"))
        self.assertIsNotNone(port)
        self.assertEqual(port["scheme_e_pct"], 50)

    def test_retirement_projection(self):
        proj = run(self.reg.call(
            "calculate_retirement_projection",
            current_age=30, retirement_age=60,
            monthly_contribution=5000, current_corpus=100000,
            expected_return_pct=10, annual_increment_pct=5,
        ))
        self.assertIn("projected_corpus", proj)
        self.assertGreater(proj["projected_corpus"], 1000000)
        self.assertEqual(proj["years_to_retirement"], 30)
        self.assertIn("estimated_monthly_pension", proj)

    def test_tax_benefit_calculation(self):
        tax = run(self.reg.call(
            "calculate_tax_benefit",
            annual_basic_salary=1200000,
            employee_contribution=60000,
            employer_contribution=60000,
            tax_bracket_pct=30,
        ))
        self.assertIn("total_deduction", tax)
        self.assertGreater(tax["total_deduction"], 0)
        self.assertGreater(tax["estimated_tax_saving"], 0)

    def test_set_and_list_alerts(self):
        alert = run(self.reg.call("set_alert", alert_type="nav_threshold",
                                   condition='{"pfm":"sbi","threshold":55}'))
        self.assertIsNotNone(alert)
        alerts = run(self.reg.call("list_alerts"))
        self.assertGreaterEqual(len(alerts), 1)


class TestNPSAgents(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db = DatabaseManager(self.tmp.name)
        run(self.db.initialise())
        self.reg = MCPToolRegistry()
        register_nps_tools(self.reg, self.db)
        self.llm = GeminiClient(api_key="test-key")

    def tearDown(self):
        run(self.db.close())
        os.unlink(self.tmp.name)

    def test_portfolio_agent_check_nav(self):
        agent = PortfolioAgent(self.db, self.llm, self.reg)
        result = run(agent.process("Show NAVs", entities={"_intent": "check_nav", "pfm_name": "SBI"}, session_id="t"))
        self.assertIn("SBI", result["response"])
        self.assertIn("₹", result["response"])

    def test_portfolio_agent_fund_performance(self):
        agent = PortfolioAgent(self.db, self.llm, self.reg)
        result = run(agent.process("Performance", entities={"_intent": "fund_performance", "pfm_name": "HDFC", "scheme_type": "E"}, session_id="t"))
        self.assertIn("HDFC", result["response"])
        self.assertIn("%", result["response"])

    def test_portfolio_agent_compare(self):
        agent = PortfolioAgent(self.db, self.llm, self.reg)
        result = run(agent.process("Compare", entities={"_intent": "compare_funds", "scheme_type": "E"}, session_id="t"))
        self.assertIn("Comparison", result["response"])
        self.assertIn("Top performer", result["response"])

    def test_portfolio_agent_projection(self):
        agent = PortfolioAgent(self.db, self.llm, self.reg)
        result = run(agent.process("Project retirement", entities={"_intent": "retirement_projection"}, session_id="t"))
        self.assertIn("Projected corpus", result["response"])
        self.assertIn("monthly pension", result["response"])

    def test_portfolio_agent_tax(self):
        agent = PortfolioAgent(self.db, self.llm, self.reg)
        result = run(agent.process("Tax benefit", entities={"_intent": "tax_benefits", "amount": 1200000}, session_id="t"))
        self.assertIn("80CCD", result["response"])
        self.assertIn("tax saving", result["response"].lower())

    def test_portfolio_agent_profile(self):
        agent = PortfolioAgent(self.db, self.llm, self.reg)
        result = run(agent.process("My profile", entities={"_intent": "check_profile"}, session_id="t"))
        self.assertIn("Demo User", result["response"])
        self.assertIn("32", result["response"])

    def test_regulation_agent_circulars(self):
        agent = RegulationAgent(self.db, self.llm, self.reg)
        result = run(agent.process("Show circulars", entities={"_intent": "get_circulars"}, session_id="t"))
        self.assertIn("PFRDA", result["response"])

    def test_regulation_agent_search(self):
        agent = RegulationAgent(self.db, self.llm, self.reg)
        result = run(agent.process("Search vatsalya", entities={"_intent": "search_circulars", "query": "vatsalya"}, session_id="t"))
        self.assertIn("Vatsalya", result["response"])

    def test_workflow_agent_list(self):
        agent = AdvisoryWorkflowAgent(self.db, self.llm, self.reg)
        result = run(agent.process("List workflows", entities={"_intent": "list_workflows"}, session_id="t"))
        self.assertIn("Portfolio Review", result["response"])
        self.assertIn("Retirement Planning", result["response"])


class TestEndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db = DatabaseManager(self.tmp.name)
        run(self.db.initialise())
        self.reg = MCPToolRegistry()
        register_nps_tools(self.reg, self.db)
        self.llm = GeminiClient(api_key="test-key")

    def tearDown(self):
        run(self.db.close())
        os.unlink(self.tmp.name)

    def test_full_portfolio_review_flow(self):
        """Profile → Portfolio → Performance → all data accessible."""
        profile = run(self.reg.call("get_user_profile"))
        self.assertEqual(profile["age"], 32)

        portfolio = run(self.reg.call("get_user_portfolio"))
        self.assertEqual(portfolio["scheme_e_pct"], 50)

        perf = run(self.reg.call("get_fund_performance", pfm_name="SBI", scheme_type="E"))
        self.assertGreater(perf[0]["return_1y"], 0)

    def test_projection_with_profile_data(self):
        """Use real profile data for projection."""
        profile = run(self.reg.call("get_user_profile"))
        proj = run(self.reg.call(
            "calculate_retirement_projection",
            current_age=profile["age"],
            monthly_contribution=profile["monthly_contribution"],
            current_corpus=profile["total_corpus"],
        ))
        self.assertGreater(proj["projected_corpus"], profile["total_corpus"])
        self.assertEqual(proj["years_to_retirement"], 60 - profile["age"])

    def test_circular_then_knowledge_cross_reference(self):
        """Circulars and KB both return relevant data for the same topic."""
        circulars = run(self.reg.call("search_circulars", query="tax"))
        kb = run(self.reg.call("search_knowledge", query="tax benefits"))
        self.assertGreater(len(circulars), 0)
        self.assertGreater(len(kb), 0)

    def test_audit_trail(self):
        agent = PortfolioAgent(self.db, self.llm, self.reg)
        run(agent.process("NAVs", entities={"_intent": "check_nav"}, session_id="audit"))
        logs = run(self.db.get_agent_logs(session_id="audit"))
        self.assertGreaterEqual(len(logs), 1)
        self.assertEqual(logs[0]["agent_name"], "portfolio_agent")


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.set_event_loop(asyncio.new_event_loop())
    print("=" * 60)
    print("  NPS Financial Assistant — Test Suite")
    print("=" * 60)
    unittest.main(verbosity=2)
