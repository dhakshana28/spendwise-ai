"""Configurable Indian tax estimation engine (Ruleset: IN-FY2025-26-v1).

Explicitly distinguishes:
- TDS (deduction at source) vs final tax liability
- Old vs New Tax Regime eligibility for Sections 24(b) & 80E
- Equity-oriented MF (STCG 20% / LTCG 12.5% above ₹1.25L/yr) vs Debt MF (slab rate)
- Health & Education Cess (default 4%, configurable)

All results are transparent estimates based on user-supplied assumptions,
never personalised tax advice.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

TAX_RULESET_VERSION = "IN-FY2025-26-v1"
TAX_SOURCE_URL = "https://www.incometax.gov.in/"


@dataclass(frozen=True)
class TaxConfig:
    tax_slab_percent: float = 0.0
    tax_regime: str = "new"  # "new" or "old"
    is_senior_citizen: bool = False
    apply_cess: bool = True
    cess_percent: float = 4.0
    equity_stcg_percent: float = 20.0
    equity_ltcg_percent: float = 12.5
    equity_ltcg_annual_exemption: float = 125_000.0
    fd_tds_threshold_general: float = 50_000.0  # Section 194A w.e.f. Apr 1, 2025
    fd_tds_threshold_senior: float = 100_000.0
    sec_24b_limit: float = 200_000.0  # Self-occupied home loan interest (old regime)
    sec_80e_max_years: int = 8  # Education loan interest (old regime, no monetary cap)
    enable_loan_tax_deductions: bool = False

    def effective_rate(self, base_percent: float) -> float:
        rate = max(0.0, base_percent) / 100.0
        if self.apply_cess and rate > 0:
            rate *= 1.0 + max(0.0, self.cess_percent) / 100.0
        return rate


def estimate_fd_rd_tax(annual_interest: float, cfg: TaxConfig) -> dict[str, float]:
    """Estimate annual tax liability and Section 194A TDS on FD/RD interest."""
    interest = max(0.0, annual_interest)
    threshold = cfg.fd_tds_threshold_senior if cfg.is_senior_citizen else cfg.fd_tds_threshold_general
    tds = round(interest * 0.10, 2) if interest > threshold else 0.0
    final_tax = round(interest * cfg.effective_rate(cfg.tax_slab_percent), 2)
    return {
        "gross_interest": round(interest, 2),
        "estimated_tds_194a": tds,
        "tds_threshold": threshold,
        "estimated_final_tax": final_tax,
        "net_interest": round(max(0.0, interest - final_tax), 2),
        "additional_tax_payable": round(max(0.0, final_tax - tds), 2),
    }


def estimate_mf_capital_gains_tax(
    realized_gain: float,
    holding_months: int,
    asset_class: str,
    cfg: TaxConfig,
    remaining_ltcg_exemption: float | None = None,
) -> dict[str, float]:
    """Estimate tax on realized mutual fund gains (redemption / SWP / maturity)."""
    gain = max(0.0, realized_gain)
    exemption_left = (
        cfg.equity_ltcg_annual_exemption
        if remaining_ltcg_exemption is None
        else max(0.0, remaining_ltcg_exemption)
    )
    if gain == 0.0:
        return {
            "taxable_gain": 0.0,
            "exemption_used": 0.0,
            "remaining_ltcg_exemption": exemption_left,
            "estimated_tax": 0.0,
            "net_gain": 0.0,
        }

    cls = (asset_class or "equity").lower()
    if cls in {"debt", "fd", "rd", "liquid_fund", "slab"}:
        tax = round(gain * cfg.effective_rate(cfg.tax_slab_percent), 2)
        return {
            "taxable_gain": round(gain, 2),
            "exemption_used": 0.0,
            "remaining_ltcg_exemption": exemption_left,
            "estimated_tax": tax,
            "net_gain": round(max(0.0, gain - tax), 2),
        }

    # Equity-oriented MF (>=65% domestic equity)
    if holding_months <= 12:
        tax = round(gain * cfg.effective_rate(cfg.equity_stcg_percent), 2)
        return {
            "taxable_gain": round(gain, 2),
            "exemption_used": 0.0,
            "remaining_ltcg_exemption": exemption_left,
            "estimated_tax": tax,
            "net_gain": round(max(0.0, gain - tax), 2),
        }

    exemption_used = min(gain, exemption_left)
    taxable = max(0.0, gain - exemption_used)
    tax = round(taxable * cfg.effective_rate(cfg.equity_ltcg_percent), 2)
    return {
        "taxable_gain": round(taxable, 2),
        "exemption_used": round(exemption_used, 2),
        "remaining_ltcg_exemption": round(exemption_left - exemption_used, 2),
        "estimated_tax": tax,
        "net_gain": round(max(0.0, gain - tax), 2),
    }


def estimate_annual_loan_tax_saving(
    loan_type: str,
    annual_interest_paid: float,
    year_index: int,
    cfg: TaxConfig,
) -> dict[str, Any]:
    """Estimate Old-Regime Section 24(b) or Section 80E tax savings (0 under New Regime)."""
    if not cfg.enable_loan_tax_deductions or cfg.tax_regime.lower() != "old" or cfg.tax_slab_percent <= 0:
        return {"eligible_deduction": 0.0, "estimated_tax_saving": 0.0, "section": None}

    lt = loan_type.lower()
    if lt in {"home_loan", "house"}:
        ded = min(max(0.0, annual_interest_paid), cfg.sec_24b_limit)
        saving = round(ded * cfg.effective_rate(cfg.tax_slab_percent), 2)
        return {"eligible_deduction": round(ded, 2), "estimated_tax_saving": saving, "section": "24(b)"}
    if lt in {"education_loan", "education"} and year_index <= cfg.sec_80e_max_years:
        ded = max(0.0, annual_interest_paid)
        saving = round(ded * cfg.effective_rate(cfg.tax_slab_percent), 2)
        return {"eligible_deduction": round(ded, 2), "estimated_tax_saving": saving, "section": "80E"}
    return {"eligible_deduction": 0.0, "estimated_tax_saving": 0.0, "section": None}


def tax_metadata() -> dict[str, Any]:
    return {
        "ruleset_version": TAX_RULESET_VERSION,
        "source_url": TAX_SOURCE_URL,
        "note": (
            "TDS (Section 194A ₹50k general / ₹1L senior w.e.f. Apr 1, 2025) is separate from final tax liability. "
            "Equity LTCG uses 12.5% above ₹1.25L/yr (>12m); STCG uses 20% (<=12m). "
            "Sections 24(b)/80E apply strictly when Old Regime & eligibility are explicitly enabled."
        ),
    }
