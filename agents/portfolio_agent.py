"""
PortfolioAgent — tracks NAVs, fund performance, user portfolio, and projections.
"""

from __future__ import annotations
import json
import time
from agents.base import BaseAgent

SCHEME_LABELS = {"E": "Equity", "C": "Corporate Debt", "G": "Govt Securities", "A": "Alternative"}


class PortfolioAgent(BaseAgent):
    name = "portfolio_agent"
    system_prompt = (
        "You are an NPS portfolio and fund performance specialist. You provide NAV data, "
        "fund comparisons, portfolio analysis, and retirement projections. Always cite specific "
        "numbers and dates. Frame insights as informational — never as investment advice. "
        "Use Indian Rupee (₹) formatting."
    )

    async def process(self, message: str, entities: dict = None, session_id: str = "") -> dict:
        entities = entities or {}
        intent = entities.get("_intent", "")
        actions, t0 = [], time.time()

        try:
            if intent == "check_nav":
                result = await self.tools.call(
                    "fetch_latest_navs",
                    pfm_name=entities.get("pfm_name", ""),
                    scheme_type=entities.get("scheme_type", ""),
                )
                actions.append(f"fetched_navs:{len(result)}")
                response = self._format_navs(result)

            elif intent == "fund_performance":
                result = await self.tools.call(
                    "get_fund_performance",
                    pfm_name=entities.get("pfm_name", ""),
                    scheme_type=entities.get("scheme_type", ""),
                )
                actions.append(f"fetched_performance:{len(result)}")
                response = self._format_performance(result)

            elif intent == "compare_funds":
                scheme = entities.get("scheme_type", "E")
                result = await self.tools.call("compare_funds", scheme_type=scheme)
                actions.append(f"compared_funds:{scheme}")
                response = self._format_comparison(result, scheme)

            elif intent == "portfolio_review":
                profile = await self.tools.call("get_user_profile")
                portfolio = await self.tools.call("get_user_portfolio")
                actions.append("portfolio_review")
                response = await self._review_portfolio(profile, portfolio, message)

            elif intent == "retirement_projection":
                profile = await self.tools.call("get_user_profile")
                result = await self.tools.call(
                    "calculate_retirement_projection",
                    current_age=entities.get("age", profile.get("age", 30) if profile else 30),
                    retirement_age=entities.get("retirement_age", 60),
                    monthly_contribution=entities.get("amount",
                        profile.get("monthly_contribution", 5000) if profile else 5000),
                    current_corpus=profile.get("total_corpus", 0) if profile else 0,
                    expected_return_pct=entities.get("expected_return_pct", 10),
                    annual_increment_pct=entities.get("annual_increment_pct", 5),
                )
                actions.append("retirement_projection")
                response = self._format_projection(result)

            elif intent == "rebalance_suggestion":
                profile = await self.tools.call("get_user_profile")
                portfolio = await self.tools.call("get_user_portfolio")
                actions.append("rebalance_suggestion")
                response = await self._suggest_rebalance(profile, portfolio, message)

            elif intent == "tax_benefits":
                result = await self.tools.call(
                    "calculate_tax_benefit",
                    annual_basic_salary=entities.get("amount", 1200000),
                    employee_contribution=entities.get("employee_contribution", 60000),
                    employer_contribution=entities.get("employer_contribution", 60000),
                    tax_bracket_pct=entities.get("tax_bracket_pct", 30),
                )
                actions.append("tax_calculation")
                response = self._format_tax(result)

            elif intent in ("check_profile", "update_profile"):
                if intent == "update_profile":
                    update_kw = {k: v for k, v in entities.items() if k not in ("_intent",) and v}
                    result = await self.tools.call("update_user_profile", **update_kw)
                    actions.append("updated_profile")
                else:
                    result = await self.tools.call("get_user_profile")
                    actions.append("fetched_profile")
                response = self._format_profile(result)

            else:
                pfms = await self.tools.call("list_pfms")
                llm_resp = await self._call_llm(
                    f"User question about NPS portfolio: {message}\n"
                    f"Available PFMs: {json.dumps([p['short_name'] for p in pfms])}\n"
                    f"Entities: {json.dumps(entities)}"
                )
                response = llm_resp.get("text", "I can help with NAVs, fund performance, portfolio review, and retirement projections.")
                actions.append("llm_fallback")

        except Exception as exc:
            response = f"Sorry, I encountered an error: {exc}"
            actions.append(f"error:{exc}")

        await self._log(session_id, intent or "portfolio_query", message, response[:500], int((time.time() - t0) * 1000))
        return {"response": response, "actions_taken": actions}

    # -- Formatters --
    def _format_navs(self, navs: list) -> str:
        if not navs:
            return "No NAV data found for the specified criteria."
        lines = [f"📊 Latest NAV Data ({navs[0].get('nav_date', 'N/A')}):\n"]
        for n in navs:
            scheme = SCHEME_LABELS.get(n["scheme_type"], n["scheme_type"])
            chg = n.get("daily_change_pct", 0)
            arrow = "🟢" if chg >= 0 else "🔴"
            lines.append(f"  {arrow} {n['pfm_name']} — Scheme {n['scheme_type']} ({scheme}): "
                         f"₹{n['nav']:.2f}  ({chg:+.2f}%)")
        return "\n".join(lines)

    def _format_performance(self, perfs: list) -> str:
        if not perfs:
            return "No performance data found."
        lines = ["📈 Fund Performance (Returns %):\n"]
        for p in perfs:
            scheme = SCHEME_LABELS.get(p["scheme_type"], p["scheme_type"])
            lines.append(f"  {p['pfm_name']} — Scheme {p['scheme_type']} ({scheme}):")
            lines.append(f"    1M: {p['return_1m']:.1f}%  |  3M: {p['return_3m']:.1f}%  |  "
                         f"6M: {p['return_6m']:.1f}%  |  1Y: {p['return_1y']:.1f}%")
            lines.append(f"    3Y: {p['return_3y']:.1f}%  |  5Y: {p['return_5y']:.1f}%  |  "
                         f"Since Inception: {p['return_inception']:.1f}%")
        return "\n".join(lines)

    def _format_comparison(self, perfs: list, scheme: str) -> str:
        if not perfs:
            return "No comparison data available."
        label = SCHEME_LABELS.get(scheme, scheme)
        lines = [f"📊 PFM Comparison — Scheme {scheme} ({label}):\n",
                 f"  {'PFM':<8} {'1Y':>6} {'3Y':>6} {'5Y':>6} {'Incep':>6}"]
        lines.append("  " + "─" * 36)
        for p in perfs:
            lines.append(f"  {p['pfm_name']:<8} {p['return_1y']:>5.1f}% {p['return_3y']:>5.1f}% "
                         f"{p['return_5y']:>5.1f}% {p['return_inception']:>5.1f}%")
        lines.append(f"\n  Top performer (1Y): {perfs[0]['pfm_name']} at {perfs[0]['return_1y']:.1f}%")
        return "\n".join(lines)

    def _format_projection(self, proj: dict) -> str:
        if "error" in proj:
            return f"Projection error: {proj['error']}"
        lines = [
            "🎯 Retirement Corpus Projection:\n",
            f"  Projected corpus at retirement: ₹{proj['projected_corpus']:,.0f}",
            f"  Years to retirement: {proj['years_to_retirement']}",
            f"  Lump sum (60%): ₹{proj['lump_sum_60pct']:,.0f}",
            f"  Annuity purchase (40%): ₹{proj['annuity_40pct']:,.0f}",
            f"  Estimated monthly pension: ₹{proj['estimated_monthly_pension']:,.0f}",
            f"\n  Assumptions: {proj['assumptions']['annual_return']} annual return, "
            f"{proj['assumptions']['annual_contribution_increase']} annual contribution increase",
        ]
        milestones = proj.get("yearly_milestones", [])
        if milestones:
            lines.append("\n  Key milestones:")
            for m in milestones[:6]:
                lines.append(f"    Age {m['age']}: ₹{m['corpus']:,.0f} (contributing ₹{m['monthly_contribution']:,}/mo)")
        return "\n".join(lines)

    def _format_tax(self, tax: dict) -> str:
        lines = [
            "💰 NPS Tax Benefit Calculation:\n",
            f"  80CCD(1):  ₹{tax['section_80CCD1']['deduction']:,.0f} — {tax['section_80CCD1']['note']}",
            f"  80CCD(1B): ₹{tax['section_80CCD1B']['deduction']:,.0f} — {tax['section_80CCD1B']['note']}",
            f"  80CCD(2):  ₹{tax['section_80CCD2']['deduction']:,.0f} — {tax['section_80CCD2']['note']}",
            f"\n  Total deduction: ₹{tax['total_deduction']:,.0f}",
            f"  Estimated tax saving: ₹{tax['estimated_tax_saving']:,.0f}",
            f"  Effective return boost: {tax['effective_return_boost']}",
        ]
        return "\n".join(lines)

    def _format_profile(self, profile: dict) -> str:
        if not profile:
            return "No user profile found."
        return (
            f"👤 Your NPS Profile:\n"
            f"  Name: {profile.get('name', 'N/A')}\n"
            f"  Age: {profile.get('age', 'N/A')}\n"
            f"  PRAN: {profile.get('pran_number', 'N/A')}\n"
            f"  PFM: {profile.get('current_pfm', 'N/A')}\n"
            f"  Risk Profile: {profile.get('risk_profile', 'N/A')}\n"
            f"  Investment Choice: {profile.get('investment_choice', 'N/A')}\n"
            f"  Monthly Contribution: ₹{profile.get('monthly_contribution', 0):,.0f}\n"
            f"  Current Corpus: ₹{profile.get('total_corpus', 0):,.0f}\n"
            f"  Retirement Age: {profile.get('retirement_age', 60)}"
        )

    async def _review_portfolio(self, profile, portfolio, message) -> str:
        if not profile or not portfolio:
            return "No portfolio data found. Please set up your profile first."
        context = json.dumps({"profile": profile, "portfolio": portfolio}, default=str)
        prompt = (
            f"Review this NPS portfolio and provide observations (NOT advice):\n{context}\n"
            f"User question: {message}\n"
            "Mention allocation percentages, whether they align with the subscriber's age and "
            "risk profile, and any observations about concentration risk. Use Indian Rupee formatting."
        )
        result = await self._call_llm(prompt)
        return result.get("text", "Unable to review portfolio at this time.")

    async def _suggest_rebalance(self, profile, portfolio, message) -> str:
        if not profile or not portfolio:
            return "No portfolio data found."
        context = json.dumps({"profile": profile, "portfolio": portfolio}, default=str)
        prompt = (
            f"Based on this NPS subscriber profile and portfolio, suggest rebalancing observations:\n{context}\n"
            f"User question: {message}\n"
            "Consider their age, risk profile, and NPS allocation rules (max 75% equity in Active, "
            "lifecycle rules for Auto). Present as observations and educational information, NOT advice. "
            "Remind them to consult a financial advisor."
        )
        result = await self._call_llm(prompt)
        return result.get("text", "Unable to generate rebalancing observations.")
