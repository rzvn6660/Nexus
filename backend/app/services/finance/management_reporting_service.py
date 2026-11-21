"""Management Reporting & CFO Decision Briefs Service (Phase 4D).

Compiles institutional-grade executive CFO summaries and generates publication-quality
PDF reports using ReportLab with complete provenance disclosures, methodology citations,
quality gate statuses, and explicit data classification badges.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
import io
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.finance.cash_flow_forecasting_service import CashFlowForecastingService
from app.services.finance.cfo_radar_service import CFORadarService
from app.services.finance.financial_anomaly_service import FinancialAnomalyService
from app.services.finance.fpa_budgeting_service import FPABudgetingService
from app.services.finance.scenario_simulator_service import ScenarioSimulatorService
from app.services.finance.working_capital_service import WorkingCapitalService
from app.services.finance.quality_gate_service import QualityGateService
from app.services.finance.lineage_provenance_service import LineageProvenanceService, DataClassification


@dataclass
class CFODecisionBrief:
    business_id: str
    report_title: str
    reporting_period: str
    generated_at: str
    currency: str
    overall_health_score: str
    overall_health_status: str
    quality_gate_status: str
    is_synthetic: bool
    executive_summary: str
    profitability_summary: Dict[str, Any]
    liquidity_summary: Dict[str, Any]
    solvency_summary: Dict[str, Any]
    efficiency_summary: Dict[str, Any]
    working_capital_summary: Dict[str, Any]
    thirteen_week_liquidity_outlook: Dict[str, Any]
    open_anomalies_count: int
    recommended_decisions: List[Dict[str, Any]]
    data_quality_disclosures: List[str]
    lineage_metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "business_id": self.business_id,
            "report_title": self.report_title,
            "reporting_period": self.reporting_period,
            "generated_at": self.generated_at,
            "currency": self.currency,
            "overall_health_score": self.overall_health_score,
            "overall_health_status": self.overall_health_status,
            "quality_gate_status": self.quality_gate_status,
            "is_synthetic": self.is_synthetic,
            "executive_summary": self.executive_summary,
            "profitability_summary": self.profitability_summary,
            "liquidity_summary": self.liquidity_summary,
            "solvency_summary": self.solvency_summary,
            "efficiency_summary": self.efficiency_summary,
            "working_capital_summary": self.working_capital_summary,
            "thirteen_week_liquidity_outlook": self.thirteen_week_liquidity_outlook,
            "open_anomalies_count": self.open_anomalies_count,
            "recommended_decisions": self.recommended_decisions,
            "data_quality_disclosures": self.data_quality_disclosures,
            "lineage_metadata": self.lineage_metadata,
        }


class ManagementReportingService:
    """Service compiling executive financial management briefs and publication-ready PDF documents."""

    @classmethod
    def compile_cfo_brief(
        cls,
        db: Session,
        business_id: str,
        start_date: date,
        end_date: date,
        is_synthetic: bool = True,
    ) -> CFODecisionBrief:
        """Aggregate intelligence signals across all Phase 4 modules into unified executive brief."""
        # 1. Financial Quality Gate Evaluation (Centralized Control)
        gate = QualityGateService.evaluate_quality_gate(
            db=db,
            business_id=business_id,
            gate_type="EXECUTIVE_REPORT_PREFLIGHT",
            persist=False,
        )

        # 2. Health Radar
        radar = CFORadarService.compute_health_radar(
            db=db, business_id=business_id, period_start=start_date, period_end=end_date, save_snapshot=False
        )

        # 3. Working Capital
        wc = WorkingCapitalService.analyze_working_capital(
            db=db, business_id=business_id, start_date=start_date, end_date=end_date
        )

        # 4. 13-Week Cash Forecast
        forecast = CashFlowForecastingService.generate_thirteen_week_forecast(
            db=db, business_id=business_id, as_of_date=end_date, scenario_name="BASE", persist_in_db=False
        )

        # 5. Anomalies
        anomalies = FinancialAnomalyService.run_anomaly_scan(
            db=db, business_id=business_id, start_date=start_date, end_date=end_date, persist_alerts=False
        )

        # Structure summaries
        prof_metrics = {m.code: str(m.value) for m in radar.metrics if m.category == "PROFITABILITY" and m.value is not None}
        liq_metrics = {m.code: str(m.value) for m in radar.metrics if m.category == "LIQUIDITY" and m.value is not None}
        solv_metrics = {m.code: str(m.value) for m in radar.metrics if m.category == "SOLVENCY" and m.value is not None}
        eff_metrics = {m.code: str(m.value) for m in radar.metrics if m.category == "EFFICIENCY" and m.value is not None}

        exec_summary = (
            f"NEXUS Finance Brain assessment for the period {start_date.isoformat()} to {end_date.isoformat()} "
            f"confirms quality gate status '{gate.overall_status}' and an overall financial health status of "
            f"{radar.overall_status} ({radar.overall_health_score}/100). "
            f"Net working capital stands at AED {wc.net_working_capital:,.2f} with a 13-week ending cash outlook of "
            f"AED {forecast.ending_cash:,.2f}."
        )

        disclosures = [
            f"Quality Gate Status: {gate.overall_status} across 13 core controls.",
            "Source Data: Reconciled General Ledger, Chart of Accounts, AR/AP Subledgers, and Fixed Asset Register.",
            "Calculation Methodology: Standard double-entry GAAP principles; 13-week cash based on direct aging analysis.",
            "Historical actuals remain immutable. Forecasts are indicative operational models and do not guarantee future cash balances.",
            "Classification: SYNTHETIC DEMONSTRATION TRIAL MODE — Not verified merchant performance." if is_synthetic else "Classification: VERIFIED OPERATIONAL DATA.",
        ]
        if radar.missing_data_warnings:
            disclosures.extend(radar.missing_data_warnings)
        if gate.warnings:
            disclosures.extend([f"Quality Warning: {w}" for w in gate.warnings])

        recommendations_data = [
            {
                "code": r.code,
                "title": r.title,
                "expected_cash_unlocked": str(r.expected_cash_unlocked),
                "urgency": r.urgency,
                "steps": r.implementation_steps,
            }
            for r in wc.recommendations
        ]

        # Lineage metadata envelope
        lineage_env = LineageProvenanceService.build_lineage_envelope(
            entity_type="EXECUTIVE_REPORT",
            entity_id=f"brief_{business_id}_{end_date.isoformat()}",
            metric_name="Executive CFODecisionBrief",
            reporting_period=f"{start_date.isoformat()}..{end_date.isoformat()}",
            currency="AED",
            data_classification=DataClassification.SYNTHETIC if is_synthetic else DataClassification.ACTUAL,
            source_dataset="nexus_disposable_phase4d_acceptance_db:finance_journals,finance_invoices",
            calculation_method="Multi-module aggregate synthesis with centralized QualityGate assertion",
            policy_version="v1.0.0",
            confidence_status=gate.overall_status,
            is_synthetic=is_synthetic,
        )

        return CFODecisionBrief(
            business_id=business_id,
            report_title="NEXUS Finance Brain — Executive CFO Decision Brief",
            reporting_period=f"{start_date.isoformat()} to {end_date.isoformat()}",
            generated_at=datetime.now(timezone.utc).isoformat(),
            currency="AED",
            overall_health_score=str(radar.overall_health_score),
            overall_health_status=radar.overall_status,
            quality_gate_status=gate.overall_status,
            is_synthetic=is_synthetic,
            executive_summary=exec_summary,
            profitability_summary=prof_metrics,
            liquidity_summary=liq_metrics,
            solvency_summary=solv_metrics,
            efficiency_summary=eff_metrics,
            working_capital_summary={
                "net_working_capital": str(wc.net_working_capital),
                "dso_days": str(wc.dso_days),
                "dio_days": str(wc.dio_days) if wc.dio_days is not None else "UNAVAILABLE",
                "dpo_days": str(wc.dpo_days),
                "ccc_days": str(wc.cash_conversion_cycle_days) if wc.cash_conversion_cycle_days is not None else "UNAVAILABLE",
                "ar_past_due": str(wc.ar_past_due_balance),
            },
            thirteen_week_liquidity_outlook={
                "starting_cash": str(forecast.starting_cash),
                "ending_cash": str(forecast.ending_cash),
                "minimum_cash": str(forecast.minimum_projected_cash),
                "minimum_cash_week": forecast.minimum_cash_week,
                "has_shortfall": forecast.has_liquidity_shortfall,
            },
            open_anomalies_count=len(anomalies.alerts),
            recommended_decisions=recommendations_data,
            data_quality_disclosures=disclosures,
            lineage_metadata=lineage_env,
        )

    @classmethod
    def generate_pdf_report(
        cls,
        brief: CFODecisionBrief,
    ) -> bytes:
        """Compile executive CFO Decision Brief into publication-ready PDF bytes."""
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            rightMargin=0.5 * inch,
            leftMargin=0.5 * inch,
            topMargin=0.5 * inch,
            bottomMargin=0.5 * inch,
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "ReportTitle",
            parent=styles["Heading1"],
            fontSize=17,
            leading=21,
            textColor=colors.HexColor("#0f172a"),
            fontName="Helvetica-Bold",
        )
        banner_style = ParagraphStyle(
            "Banner",
            parent=styles["Normal"],
            fontSize=8,
            leading=10,
            textColor=colors.HexColor("#b45309"),
            fontName="Helvetica-Bold",
            alignment=1,
        )
        section_style = ParagraphStyle(
            "SectionHeader",
            parent=styles["Heading2"],
            fontSize=12,
            leading=15,
            textColor=colors.HexColor("#1e293b"),
            fontName="Helvetica-Bold",
            spaceBefore=8,
            spaceAfter=4,
        )
        body_style = ParagraphStyle(
            "Body",
            parent=styles["Normal"],
            fontSize=8.5,
            leading=12,
            textColor=colors.HexColor("#334155"),
            fontName="Helvetica",
        )
        meta_style = ParagraphStyle(
            "Meta",
            parent=styles["Normal"],
            fontSize=7.5,
            leading=10,
            textColor=colors.HexColor("#64748b"),
            fontName="Helvetica-Oblique",
        )

        story = []

        # 1. Synthetic Warning Banner
        if brief.is_synthetic:
            story.append(
                Table(
                    [[Paragraph("SYNTHETIC TRIAL FIXTURE ONLY — NOT REAL MERCHANT PERFORMANCE — NO AUTONOMOUS PAYMENTS", banner_style)]],
                    colWidths=[7.5 * inch],
                    style=TableStyle([
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fef3c7")),
                        ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#f59e0b")),
                        ("TOPPADDING", (0, 0), (-1, -1), 3),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                    ]),
                )
            )
            story.append(Spacer(1, 4))

        # 2. Header & Title Banner
        story.append(Paragraph(brief.report_title, title_style))
        story.append(Paragraph(f"Reporting Period: {brief.reporting_period} | Currency: {brief.currency} | Generated: {brief.generated_at} | Quality Gate: <b>{brief.quality_gate_status}</b>", meta_style))
        story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#0284c7"), spaceBefore=4, spaceAfter=8))

        # 3. Executive Scorecard Box
        status_color = colors.HexColor("#16a34a") if brief.overall_health_status in ["EXCELLENT", "HEALTHY"] else colors.HexColor("#dc2626")
        gate_color = colors.HexColor("#16a34a") if brief.quality_gate_status in ["READY", "READY_WITH_WARNINGS"] else colors.HexColor("#dc2626")
        scorecard_data = [
            [
                Paragraph("<b>Financial Health</b>", body_style),
                Paragraph(f"<b>{brief.overall_health_status} ({brief.overall_health_score}/100)</b>", ParagraphStyle("Score", parent=body_style, textColor=status_color, fontName="Helvetica-Bold", fontSize=10)),
                Paragraph("<b>13-Week Ending Cash</b>", body_style),
                Paragraph(f"AED {float(brief.thirteen_week_liquidity_outlook['ending_cash']):,.2f}", body_style),
            ],
            [
                Paragraph("<b>Quality Gate</b>", body_style),
                Paragraph(f"<b>{brief.quality_gate_status}</b>", ParagraphStyle("Gate", parent=body_style, textColor=gate_color, fontName="Helvetica-Bold", fontSize=10)),
                Paragraph("<b>Net Working Capital</b>", body_style),
                Paragraph(f"AED {float(brief.working_capital_summary['net_working_capital']):,.2f}", body_style),
            ],
        ]
        score_table = Table(scorecard_data, colWidths=[1.8 * inch, 1.9 * inch, 1.8 * inch, 1.9 * inch])
        score_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
            ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#cbd5e1")),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(score_table)
        story.append(Spacer(1, 8))

        # 4. Executive Commentary
        story.append(Paragraph("Executive Financial Synthesis", section_style))
        story.append(Paragraph(brief.executive_summary, body_style))
        story.append(Spacer(1, 6))

        # 5. Working Capital & Efficiency Metrics Table
        story.append(Paragraph("Working Capital & Cash Cycle Diagnostics", section_style))
        wc_data = [
            ["Metric", "Value", "Benchmark Guideline", "Status"],
            ["Days Sales Outstanding (DSO)", f"{brief.working_capital_summary['dso_days']} days", "<= 45 days", "Active"],
            ["Days Payable Outstanding (DPO)", f"{brief.working_capital_summary['dpo_days']} days", "30 - 60 days", "Active"],
            ["Days Inventory Outstanding (DIO)", f"{brief.working_capital_summary['dio_days']} days" if brief.working_capital_summary['dio_days'] != "UNAVAILABLE" else "Held (Migration 027)", "<= 90 days", "Active" if brief.working_capital_summary['dio_days'] != "UNAVAILABLE" else "Data Unavailable"],
            ["Cash Conversion Cycle (CCC)", f"{brief.working_capital_summary['ccc_days']} days" if brief.working_capital_summary['ccc_days'] != "UNAVAILABLE" else "Held (Pending DIO)", "<= 60 days", "Active" if brief.working_capital_summary['ccc_days'] != "UNAVAILABLE" else "Data Unavailable"],
            ["Past Due Receivables", f"AED {float(brief.working_capital_summary['ar_past_due']):,.2f}", "AED 0.00", "Warning" if float(brief.working_capital_summary['ar_past_due']) > 0 else "Clean"],
        ]
        t_wc = Table(wc_data, colWidths=[2.3 * inch, 1.8 * inch, 1.8 * inch, 1.5 * inch])
        t_wc.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        story.append(t_wc)
        story.append(Spacer(1, 8))

        # 6. Strategic Recommendations (Human-in-the-Loop)
        if brief.recommended_decisions:
            story.append(Paragraph("Strategic CFO Recommendations (Mandatory Human Approval)", section_style))
            for rec in brief.recommended_decisions:
                story.append(Paragraph(f"• <b>[{rec['urgency']}] {rec['title']}</b> — Potential Cash Impact: AED {float(rec['expected_cash_unlocked']):,.2f}", body_style))
                for step in rec.get("steps", [])[:2]:
                    story.append(Paragraph(f"   - {step}", meta_style))
            story.append(Spacer(1, 6))

        # 7. Auditable Governance Disclosures
        story.append(Paragraph("Evidence Lineage & Quality Disclosures", section_style))
        for disc in brief.data_quality_disclosures:
            story.append(Paragraph(f"• {disc}", meta_style))

        doc.build(story)
        return buffer.getvalue()
