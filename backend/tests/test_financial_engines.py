"""Unit tests for monetary arithmetic, loans, investments, health, ML, optimisation & stress testing."""

from __future__ import annotations

import math
from decimal import Decimal

import pytest

from app.document_processing.statement_parser import parse_csv_statement
from app.financial_engine.health import assess_financial_health
from app.financial_engine.investments import (
    calculate_emergency_fund,
    calculate_fd,
    calculate_goal_metrics,
    calculate_lumpsum,
    calculate_rd,
    calculate_sip,
    calculate_swp,
)
from app.financial_engine.loans import (
    analyze_loan,
    build_amortization_schedule,
    calculate_emi,
    evaluate_affordability,
)
from app.ml_engine.analytics_and_forecast import analyze_spending, forecast_expenses
from app.ml_engine.categorizer import TransactionCategorizer, detect_possible_internal_transfers
from app.optimisation_engine.optimizer import optimise_loan_investment_strategies
from app.stress_testing.simulator import run_stress_test
from app.utils.money import format_inr, paise_to_rupees, parse_indian_amount, rupees_to_paise


class TestMoneyAndParsing:
    def test_exact_paise_conversion(self):
        assert rupees_to_paise("100.25") == 10025
        assert rupees_to_paise(0.1) + rupees_to_paise(0.2) == 30
        assert paise_to_rupees(123456) == Decimal("1234.56")

    def test_indian_amount_parsing(self):
        assert parse_indian_amount("₹1,23,456.78") == Decimal("123456.78")
        assert parse_indian_amount("(500.00)") == Decimal("-500.00")
        assert parse_indian_amount("Rs. 10,000 Dr") == Decimal("10000.00")

    def test_indian_formatting(self):
        assert format_inr(1234567.5) == "₹12,34,567.50"
        assert format_inr(-500) == "-₹500.00"


class TestLoans:
    def test_standard_emi_verified(self):
        # ₹10,00,000 at 9% p.a. for 60 months = ₹20,758.36
        emi = calculate_emi(1_000_000, 9.0, 60)
        assert float(emi) == pytest.approx(20758.36, abs=0.05)

    def test_zero_interest_emi(self):
        emi = calculate_emi(120_000, 0.0, 12)
        assert float(emi) == pytest.approx(10000.00, abs=0.01)

    def test_amortization_closes_to_zero(self):
        res = build_amortization_schedule(500_000, 10.5, 36)
        assert res["schedule"][-1]["closing_balance"] == 0.0
        assert res["actual_tenure_months"] == 36
        assert res["total_repayment"] > 500_000

    def test_prepayment_saves_interest_and_tenure(self):
        res = analyze_loan(
            purchase_amount=1_000_000,
            down_payment=200_000,
            annual_interest_rate=9.5,
            tenure_months=60,
            monthly_prepayment=5000,
            prepayment_mode="reduce_tenure",
        )
        assert res["prepayment_benefits"]["interest_saved"] > 0
        assert res["prepayment_benefits"]["months_saved"] > 0

    def test_prepayment_reduce_emi_mode(self):
        res = analyze_loan(
            purchase_amount=1_000_000,
            down_payment=0,
            annual_interest_rate=9.0,
            tenure_months=120,
            lump_sum_prepayment=200_000,
            prepayment_month=12,
            prepayment_mode="reduce_emi",
        )
        assert res["revised_emi"] < res["monthly_emi"]

    def test_affordability_zero_income_safe(self):
        res = evaluate_affordability(15000, 0, 20000, 0)
        assert res["classification"] == "insufficient_information"
        assert res["projected_monthly_surplus"] is None


class TestInvestments:
    def test_cumulative_fd_formula(self):
        # ₹1,00,000 at 7% compounded quarterly for 12 months
        res = calculate_fd(100_000, 7.0, 12, compounding="quarterly", payout="cumulative")
        expected = 100_000 * ((1 + 0.07 / 4) ** 4)
        assert res["gross_maturity_amount"] == pytest.approx(expected, abs=0.5)

    def test_non_cumulative_fd(self):
        res = calculate_fd(120_000, 8.0, 12, payout="monthly", tax_slab_percent=10.0)
        assert res["gross_interest"] == pytest.approx(9600.0, abs=1.0)
        assert res["net_interest"] == pytest.approx(8640.0, abs=1.0)
        assert len(res["payout_schedule"]) == 12

    def test_rd_calculator(self):
        res = calculate_rd(5000, 7.0, 12, compounding="quarterly", timing="beginning")
        assert res["total_deposits"] == 60000.0
        assert res["gross_maturity_amount"] > 60000.0

    def test_sip_zero_return(self):
        res = calculate_sip(10_000, 0.0, 24, timing="end")
        assert res["total_invested"] == 240_000.0
        assert res["projected_value"] == 240_000.0

    def test_sip_beginning_gt_end(self):
        end_res = calculate_sip(10_000, 12.0, 60, timing="end")
        beg_res = calculate_sip(10_000, 12.0, 60, timing="beginning")
        assert beg_res["projected_value"] > end_res["projected_value"]

    def test_swp_depletion_stops_cleanly(self):
        res = calculate_swp(initial_corpus=100_000, monthly_withdrawal=25_000, expected_annual_return=6.0, tenure_months=12)
        assert res["is_depleted"] is True
        assert res["depletion_month"] is not None
        assert res["remaining_corpus"] == 0.0
        assert res["total_shortfall"] > 0

    def test_swp_negative_return(self):
        res = calculate_swp(initial_corpus=200_000, monthly_withdrawal=10_000, expected_annual_return=-10.0, tenure_months=24)
        assert res["is_depleted"] is True
        assert math.isfinite(res["total_withdrawn"])

    def test_lumpsum_scenarios(self):
        res = calculate_lumpsum(100_000, 5, conservative_return=6, moderate_return=10, optimistic_return=14)
        assert res["scenarios"]["optimistic"]["projected_value"] > res["scenarios"]["moderate"]["projected_value"]
        assert res["scenarios"]["moderate"]["projected_value"] > res["scenarios"]["conservative"]["projected_value"]

    def test_goal_and_emergency_fund(self):
        goal = calculate_goal_metrics(500_000, 100_000, 36, expected_inflation=6.0, expected_return=10.0)
        assert goal["inflation_adjusted_target"] > 500_000
        assert goal["required_monthly_savings"] > 0

        ef = calculate_emergency_fund(30_000, 10_000, 6, 120_000)
        assert ef["emergency_fund_target"] == 240_000.0
        assert ef["months_covered"] == 3.0
        assert ef["shortfall"] == 120_000.0


class TestOptimisationAndStress:
    def test_optimisation_respects_capital_and_emergency_reserve(self):
        res = optimise_loan_investment_strategies(
            purchase_name="Car Purchase",
            purchase_cost=1_000_000,
            available_capital=600_000,
            monthly_income=120_000,
            monthly_expenses=45_000,
            existing_emi=10_000,
            emergency_reserve_required=300_000,
            min_liquid_reserve=250_000,
            loan_annual_interest_rate=9.2,
            loan_tenure_months=60,
            fd_annual_rate=7.0,
            sip_expected_return=11.0,
            swp_expected_return=8.0,
        )
        assert res["total_strategies_evaluated"] == 6
        for strat in res["strategies"]:
            # No double allocation ever allowed
            assert strat["allocation"]["total_allocated"] == pytest.approx(600_000.0, abs=0.1)
            assert strat["allocation"]["emergency_reserve"] >= 300_000.0 - 0.1
        # Strategy A should have lowest total loan interest
        strat_a = next(s for s in res["strategies"] if s["strategy_key"] == "strategy_a_max_down_payment")
        strat_b = next(s for s in res["strategies"] if s["strategy_key"] == "strategy_b_loan_fd")
        assert strat_a["loan"]["total_interest_full_tenure"] < strat_b["loan"]["total_interest_full_tenure"]

    def test_stress_test_detects_job_loss_depletion(self):
        res = run_stress_test(
            name="Job Loss 6m",
            duration_months=12,
            monthly_income=80_000,
            monthly_expenses=45_000,
            monthly_emi=15_000,
            emergency_fund=150_000,
            investment_corpus=200_000,
            job_loss_months=6,
            medical_emergency_amount=50_000,
            medical_emergency_month=2,
            market_loss_percent=20.0,
        )
        assert res["sustainable"] is False
        assert res["emergency_fund_depletion_month"] is not None
        assert res["total_cash_flow_shortage"] > 0
        assert res["revised_investment_corpus"] == 160_000.0


class TestMLAndStatements:
    def test_categorizer_predicts_known_patterns(self):
        cat = TransactionCategorizer()
        assert cat.is_loaded is True
        res = cat.predict("UPI SWIGGY ORDER BANGALORE", "expense")
        assert res["category"] == "Food"
        assert "needs_review" in res

    def test_production_forbids_dev_auth_bypass(self):
        from app.config.settings import Settings

        with pytest.raises(ValueError, match="ALLOW_DEV_AUTH"):
            Settings(app_env="production", allow_dev_auth=True, storage_backend="firestore")

    def test_production_forbids_local_sqlite(self):
        from app.config.settings import Settings

        with pytest.raises(ValueError, match="STORAGE_BACKEND"):
            Settings(app_env="production", allow_dev_auth=False, storage_backend="local")

    def test_firebase_cert_loader_env_variants(self):
        import base64
        import json

        from app.config.settings import Settings
        from app.security.auth import _load_firebase_certificate

        class _FakeCred:
            @staticmethod
            def Certificate(val):
                return val

        sample = {"project_id": "spendwise-ai-fin2026", "type": "service_account"}
        raw = json.dumps(sample)
        s_json = Settings(firebase_credentials_json=raw)
        assert _load_firebase_certificate(s_json, _FakeCred) == sample

        b64 = base64.b64encode(raw.encode("utf-8")).decode("utf-8")
        s_b64 = Settings(firebase_credentials_base64=b64)
        assert _load_firebase_certificate(s_b64, _FakeCred) == sample

    def test_transfer_detection(self):
        cands = [{"account_id": "a1", "direction": "debit", "amount_paise": 1000000, "transaction_date": "2026-05-10", "description": "ATM CASH WITHDRAWAL", "reference": "UTR123"}]
        existing = [{"id": "t2", "account_id": "w1", "direction": "credit", "amount_paise": 1000000, "transaction_date": "2026-05-10", "description": "Cash deposit", "reference": "UTR123"}]
        hints = detect_possible_internal_transfers(cands, existing)
        assert len(hints) == 1
        assert hints[0]["confidence"] >= 0.90

    def test_forecasting_chronological_and_insufficient(self):
        # Empty user -> honest insufficient data
        empty = forecast_expenses([], horizon_months=3)
        assert empty["status"] == "insufficient_data"
        assert empty["forecasts"] == []

        # 10 months of chronological synthetic history strictly for ML unit testing
        txns = [
            {
                "id": f"t{i}",
                "transaction_type": "expense",
                "amount_paise": (30000 + i * 1000) * 100,
                "transaction_date": f"2026-{i:02d}-10",
                "is_essential": True,
                "category": "Food",
                "description": f"Expense {i}",
            }
            for i in range(1, 11)
        ]
        fc = forecast_expenses(txns, horizon_months=3, profile_monthly_income=80000)
        assert fc["status"] == "ok"
        assert len(fc["forecasts"]) == 3
        assert len(fc["model_comparison"]) == 3
        assert all(c["mae"] is not None for c in fc["model_comparison"])

    def test_csv_statement_parser_hdfc_and_indian_commas(self):
        csv_data = (
            b"Date,Narration,Chq./Ref.No.,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
            b'01/05/2026,"SALARY CREDIT TCS",UTR101,,"1,00,000.00","1,50,000.00"\n'
            b'03/05/2026,"SWIGGY ORDER",UTR102,"1,250.50",,"1,48,749.50"\n'
        )
        res = parse_csv_statement(csv_data, account_id="acc_1")
        assert res.bank_format == "hdfc"
        assert len(res.transactions) == 2
        assert res.reconciled is True
        assert res.opening_balance == pytest.approx(50000.0, abs=0.1)

    def test_health_score_and_spending_empty_states(self):
        h = assess_financial_health(0, 0, 0, 0, 0, 0)
        assert h["score"] is None
        s = analyze_spending([])
        assert s["has_data"] is False
