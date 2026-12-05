"""Synthetic Financial Evidence & Accounting Simulation Generator.

Generates internally consistent, double-entry reconciled synthetic accounting
datasets and negative-test scenarios for isolated NEXUS validation without
depending on real historical accounting documents.

SAFEGUARD: Every generated artifact carries explicit ``provenance="SYNTHETIC"``
and ``is_real_accounting_evidence=False``. Synthetic outputs must NEVER be
used to clear real Quality Gate blocks or modify recovered staging/production
financial records.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

PROVENANCE_REAL_VERIFIED = "REAL_VERIFIED"
PROVENANCE_SYNTHETIC = "SYNTHETIC"
PROVENANCE_ESTIMATED = "ESTIMATED"
SIMULATION_ENVIRONMENT = "ISOLATED_SYNTHETIC_SIMULATION"

_PROFILE_FACTORS: dict[str, dict[str, Decimal]] = {
    "SMALL": {
        "bank": Decimal("18500.00"),
        "cash": Decimal("1500.00"),
        "ar": Decimal("4200.00"),
        "inventory": Decimal("8800.00"),
        "fixed_assets": Decimal("6000.00"),
        "accum_depr": Decimal("1200.00"),
        "ap": Decimal("3600.00"),
        "vat_out": Decimal("950.00"),
        "vat_in": Decimal("350.00"),
        "loan": Decimal("0.00"),
        "capital": Decimal("25000.00"),
    },
    "MEDIUM": {
        "bank": Decimal("64000.00"),
        "cash": Decimal("3500.00"),
        "ar": Decimal("22500.00"),
        "inventory": Decimal("45000.00"),
        "fixed_assets": Decimal("30000.00"),
        "accum_depr": Decimal("6000.00"),
        "ap": Decimal("18500.00"),
        "vat_out": Decimal("4200.00"),
        "vat_in": Decimal("1700.00"),
        "loan": Decimal("25000.00"),
        "capital": Decimal("80000.00"),
    },
    "COMPLEX": {
        "bank": Decimal("185000.00"),
        "cash": Decimal("7500.00"),
        "ar": Decimal("78000.00"),
        "inventory": Decimal("142000.00"),
        "fixed_assets": Decimal("120000.00"),
        "accum_depr": Decimal("24000.00"),
        "ap": Decimal("64000.00"),
        "vat_out": Decimal("14500.00"),
        "vat_in": Decimal("5500.00"),
        "loan": Decimal("95000.00"),
        "capital": Decimal("250000.00"),
    },
}


class SyntheticEvidenceGenerator:
    """Deterministic generator for synthetic financial evidence and negative scenarios."""

    @classmethod
    def generate_bundle(
        cls,
        business_id: str,
        business_name: str,
        currency: str = "USD",
        profile: str = "MEDIUM",
        cutover_date: date = date(2026, 1, 1),
        scenario: str = "VALID_BALANCED",
        seed: int = 1,
    ) -> dict[str, Any]:
        """Generate an interconnected synthetic financial evidence bundle."""
        prof_key = profile.upper()
        if prof_key not in _PROFILE_FACTORS:
            raise ValueError(f"Unsupported synthetic profile '{profile}'. Use SMALL, MEDIUM, or COMPLEX.")

        f = _PROFILE_FACTORS[prof_key]
        scale = Decimal(str(1 + (seed % 5) * 0.05))

        def q(v: Decimal) -> Decimal:
            return (v * scale).quantize(Decimal("0.01"))

        bank = q(f["bank"])
        cash = q(f["cash"])
        ar = q(f["ar"])
        inv = q(f["inventory"])
        fa_gross = q(f["fixed_assets"])
        accum_depr = q(f["accum_depr"])
        vat_in = q(f["vat_in"])
        ap = q(f["ap"])
        vat_out = q(f["vat_out"])
        loan = q(f["loan"])
        capital = q(f["capital"])

        total_assets = bank + cash + ar + inv + fa_gross + vat_in
        total_credits_before_re = accum_depr + ap + vat_out + loan + capital
        retained_earnings = (total_assets - total_credits_before_re).quantize(Decimal("0.01"))

        gen_ref = f"SYNTH-{prof_key}-{scenario}-{seed:03d}"
        evidence_ref = "" if scenario == "MISSING_EVIDENCE" else f"SYNTH-PACK-{business_id[:8]}-{cutover_date.isoformat()}"
        source_ref = f"SYNTH-AUTH-{gen_ref}"

        tb_lines: list[dict[str, Any]] = [
            {"account_code": "1020", "account_name": "Operating Bank Account", "debit": bank, "credit": Decimal("0.00")},
            {"account_code": "1030", "account_name": "Petty Cash", "debit": cash, "credit": Decimal("0.00")},
            {"account_code": "1100", "account_name": "Trade Accounts Receivable (Debtors)", "debit": ar, "credit": Decimal("0.00")},
            {"account_code": "1210", "account_name": "Merchandise Inventory Asset", "debit": inv, "credit": Decimal("0.00")},
            {"account_code": "1500", "account_name": "Store Fixtures and Equipment", "debit": fa_gross, "credit": Decimal("0.00")},
            {"account_code": "2220", "account_name": "Sales Tax / VAT Input Recoverable", "debit": vat_in, "credit": Decimal("0.00")},
            {"account_code": "1700", "account_name": "Accumulated Depreciation - Equipment", "debit": Decimal("0.00"), "credit": accum_depr},
            {"account_code": "2010", "account_name": "Trade Accounts Payable (Creditors)", "debit": Decimal("0.00"), "credit": ap},
            {"account_code": "2210", "account_name": "Sales Tax / VAT Output Payable", "debit": Decimal("0.00"), "credit": vat_out},
            {"account_code": "3010", "account_name": "Owner Capital / Contributed Capital", "debit": Decimal("0.00"), "credit": capital},
        ]
        if loan > Decimal("0.00"):
            tb_lines.append({"account_code": "2500", "account_name": "Bank Borrowings and Credit Facility", "debit": Decimal("0.00"), "credit": loan})
        if retained_earnings >= Decimal("0.00"):
            tb_lines.append({"account_code": "3200", "account_name": "Retained Earnings (Historical)", "debit": Decimal("0.00"), "credit": retained_earnings})
        else:
            tb_lines.append({"account_code": "3200", "account_name": "Retained Earnings (Historical)", "debit": abs(retained_earnings), "credit": Decimal("0.00")})

        if scenario == "UNBALANCED_TB":
            tb_lines[0]["debit"] = (tb_lines[0]["debit"] + Decimal("250.00")).quantize(Decimal("0.01"))
        elif scenario == "INVALID_COA_MAPPING":
            tb_lines[0]["account_code"] = "9999"

        total_dr = sum((ln["debit"] for ln in tb_lines), Decimal("0.00"))
        total_cr = sum((ln["credit"] for ln in tb_lines), Decimal("0.00"))

        outstanding_deposit = Decimal("1200.00")
        outstanding_payment = Decimal("450.00")
        stmt_closing = (bank - outstanding_deposit + outstanding_payment).quantize(Decimal("0.01"))
        if scenario == "BANK_VARIANCE":
            stmt_closing = (stmt_closing - Decimal("325.00")).quantize(Decimal("0.01"))

        bank_reconciled = (stmt_closing + outstanding_deposit - outstanding_payment).quantize(Decimal("0.01"))
        bank_variance = (bank_reconciled - bank).quantize(Decimal("0.01"))

        bank_csv = (
            "transaction_date,description,reference,amount,balance\n"
            f"{cutover_date.isoformat()},SYNTHETIC Opening Deposit,SYN-DEP-1,{bank}, {bank}\n"
        )

        ar_ageing = [
            {"bucket": "0-30 days", "amount": (ar * Decimal("0.60")).quantize(Decimal("0.01"))},
            {"bucket": "31-60 days", "amount": (ar * Decimal("0.25")).quantize(Decimal("0.01"))},
            {"bucket": "61+ days", "amount": (ar - (ar * Decimal("0.60")).quantize(Decimal("0.01")) - (ar * Decimal("0.25")).quantize(Decimal("0.01"))).quantize(Decimal("0.01"))},
        ]
        ap_ageing = [
            {"bucket": "0-30 days", "amount": (ap * Decimal("0.70")).quantize(Decimal("0.01"))},
            {"bucket": "31+ days", "amount": (ap - (ap * Decimal("0.70")).quantize(Decimal("0.01"))).quantize(Decimal("0.01"))},
        ]
        inventory_items = [
            {"sku": f"SYN-SKU-{seed}-1", "qty": 100, "unit_cost": (inv * Decimal("0.60") / Decimal(100)).quantize(Decimal("0.01")), "total": (inv * Decimal("0.60")).quantize(Decimal("0.01"))},
            {"sku": f"SYN-SKU-{seed}-2", "qty": 50, "unit_cost": ((inv - (inv * Decimal("0.60")).quantize(Decimal("0.01"))) / Decimal(50)).quantize(Decimal("0.01")), "total": (inv - (inv * Decimal("0.60")).quantize(Decimal("0.01"))).quantize(Decimal("0.01"))},
        ]
        # Adjust last inventory total for exact penny alignment
        inventory_items[1]["total"] = (inv - inventory_items[0]["total"]).quantize(Decimal("0.01"))

        fixed_assets = [
            {
                "asset_id": f"SYN-FA-{seed}-01",
                "description": "Synthetic Retail Fixtures & POS",
                "gross_cost": fa_gross,
                "accumulated_depreciation": accum_depr,
                "net_book_value": (fa_gross - accum_depr).quantize(Decimal("0.01")),
            }
        ]
        tax_schedule = {
            "jurisdiction": "AE" if currency.upper() == "AED" else "US",
            "output_tax_payable": vat_out,
            "input_tax_recoverable": vat_in,
            "net_tax_position": (vat_out - vat_in).quantize(Decimal("0.01")),
        }
        prior_statements = {
            "provenance": PROVENANCE_SYNTHETIC,
            "period_end": cutover_date.isoformat(),
            "total_assets": str((total_assets - accum_depr).quantize(Decimal("0.01"))),
            "total_liabilities": str((ap + vat_out + loan).quantize(Decimal("0.01"))),
            "total_equity": str((capital + retained_earnings).quantize(Decimal("0.01"))),
        }

        return {
            "provenance": PROVENANCE_SYNTHETIC,
            "is_real_accounting_evidence": False,
            "environment": SIMULATION_ENVIRONMENT,
            "generation_ref": gen_ref,
            "scenario": scenario,
            "profile": prof_key,
            "business_id": business_id,
            "business_name": business_name,
            "currency": currency.upper(),
            "cutover_date": cutover_date.isoformat(),
            "evidence_reference": evidence_ref,
            "source_reference": source_ref,
            "trial_balance": {
                "lines": tb_lines,
                "total_debits": total_dr,
                "total_credits": total_cr,
                "is_balanced": total_dr == total_cr and total_dr > Decimal("0.00"),
            },
            "gl_transactions": [
                {
                    "entry_ref": f"SYN-JE-OPEN-{seed:03d}",
                    "posting_date": cutover_date.isoformat(),
                    "lines": tb_lines,
                }
            ],
            "bank_statement": {
                "masked_account": "****4821",
                "statement_closing_balance": stmt_closing,
                "outstanding_deposits": outstanding_deposit,
                "outstanding_payments": outstanding_payment,
                "reconciled_balance": bank_reconciled,
                "trial_balance_amount": bank,
                "variance": bank_variance,
                "csv_content": bank_csv,
            },
            "cash_count": {
                "cash_on_hand": cash,
                "count_ref": f"SYN-CASH-{seed:03d}",
            },
            "ar_ageing": {"buckets": ar_ageing, "total": sum((b["amount"] for b in ar_ageing), Decimal("0.00"))},
            "ap_ageing": {"buckets": ap_ageing, "total": sum((b["amount"] for b in ap_ageing), Decimal("0.00"))},
            "inventory_valuation": {"items": inventory_items, "total": sum((i["total"] for i in inventory_items), Decimal("0.00"))},
            "fixed_asset_register": {"assets": fixed_assets, "gross_total": fa_gross, "accum_depr_total": accum_depr},
            "tax_schedule": tax_schedule,
            "prior_financial_statements": prior_statements,
        }

    @classmethod
    def build_58_business_simulation_plan(cls, businesses: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Assign SMALL/MEDIUM/COMPLEX synthetic profiles across all businesses without mutating DB."""
        plan: list[dict[str, Any]] = []
        for idx, biz in enumerate(businesses, start=1):
            sales_cnt = int(biz.get("sales_count", 0))
            exp_cnt = int(biz.get("expenses_count", 0))
            if sales_cnt >= 1000 or (sales_cnt >= 500 and exp_cnt > 0):
                prof = "COMPLEX" if sales_cnt >= 5000 else "MEDIUM"
            elif sales_cnt > 0 or exp_cnt > 0:
                prof = "SMALL"
            else:
                prof = "SMALL"
            plan.append({
                "business_id": biz["id"],
                "business_name": biz["name"],
                "currency": biz.get("currency", "AED"),
                "profile": prof,
                "provenance": PROVENANCE_SYNTHETIC,
                "seed": idx,
            })
        return plan

    @classmethod
    def export_synthetic_workbook(cls, bundle: dict[str, Any], output_path: Path) -> Path:
        """Export a clearly watermarked SYNTHETIC evidence workbook for simulation testing."""
        import openpyxl

        wb = openpyxl.Workbook()
        ws_a = wb.active
        ws_a.title = "A_Business_Identification"
        ws_a.append(["PROVENANCE", bundle["provenance"], "IS_REAL_EVIDENCE", str(bundle["is_real_accounting_evidence"])])
        ws_a.append(["Business ID", bundle["business_id"], "Business Name", bundle["business_name"]])
        ws_a.append(["Currency", bundle["currency"], "Cutover Date", bundle["cutover_date"]])
        ws_a.append(["Generation Ref", bundle["generation_ref"], "Scenario", bundle["scenario"]])

        ws_b = wb.create_sheet("B_Opening_Trial_Balance")
        ws_b.append(["COA Code", "Account Name", "Debit", "Credit", "Provenance"])
        for ln in bundle["trial_balance"]["lines"]:
            ws_b.append([ln["account_code"], ln["account_name"], float(ln["debit"]), float(ln["credit"]), PROVENANCE_SYNTHETIC])

        ws_c = wb.create_sheet("C_Bank_and_Cash")
        bs = bundle["bank_statement"]
        ws_c.append(["Masked Account", "Stmt Closing", "Deposits+", "Payments-", "Reconciled", "TB Amount", "Variance", "Provenance"])
        ws_c.append([
            bs["masked_account"], float(bs["statement_closing_balance"]), float(bs["outstanding_deposits"]),
            float(bs["outstanding_payments"]), float(bs["reconciled_balance"]), float(bs["trial_balance_amount"]),
            float(bs["variance"]), PROVENANCE_SYNTHETIC,
        ])

        output_path.parent.mkdir(parents=True, exist_ok=True)
        wb.save(output_path)
        return output_path
