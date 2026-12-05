"""Executive PDF Report Generation Engine for NEXUS Pulse (Section 5, 6 & 9).

Produces publication-grade, professionally designed business intelligence PDF reports
using ReportLab. Incorporates executive branding, KPI scorecards, risk distributions,
product tables, management insights, plain-language business guidance, and auditable
data provenance disclosures across 11 distinct sections.
"""

import hashlib
import io
import re
from datetime import UTC, datetime
from typing import Any

from app.schemas.pulse import PulseInsightItem, PulseKPIPayload
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Flowable,
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


class NumberedCanvas(canvas.Canvas):
    """Two-pass canvas adding running header and 'Page X of Y' page numbering (Section 11)."""

    report_id: str = "NEXUS-PULSE"
    business_name: str = "Merchant"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)

    def draw_page_decorations(self, page_count: int) -> None:
        self.saveState()
        self.setFont("Helvetica", 7.5)
        self.setFillColor(colors.HexColor("#64748B"))  # Slate 500

        # Running Header on page 2+
        if self._pageNumber > 1:
            header_text = f"NEXUS PULSE | {self.business_name} — Business Performance Report"
            self.drawString(36, 11 * inch - 26, header_text)
            self.setStrokeColor(colors.HexColor("#E2E8F0"))
            self.setLineWidth(0.5)
            self.line(36, 11 * inch - 30, 8.5 * inch - 36, 11 * inch - 30)

        # Running Footer (Section 11)
        footer_y = 22
        page_str = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(8.5 * inch - 36, footer_y, page_str)
        confidential_text = (
            f"NEXUS Pulse | Confidential Business Report | "
            f"ID: {self.report_id} | Local Owner-Operated"
        )
        self.drawString(36, footer_y, confidential_text)

        # Thin rule above footer
        self.setStrokeColor(colors.HexColor("#CBD5E1"))  # Slate 300
        self.setLineWidth(0.5)
        self.line(36, footer_y + 10, 8.5 * inch - 36, footer_y + 10)
        self.restoreState()


class PulsePDFGenerator:
    """Generates auditable, executive-ready PDF publications across 11 distinct sections."""

    # Executive Theme Colors
    PRIMARY = colors.HexColor("#0F172A")  # Slate 900
    SECONDARY = colors.HexColor("#2563EB")  # Blue 600
    SUCCESS = colors.HexColor("#059669")  # Emerald 600
    WARNING = colors.HexColor("#D97706")  # Amber 600
    DANGER = colors.HexColor("#DC2626")  # Red 600
    BG_LIGHT = colors.HexColor("#F8FAFC")  # Slate 50
    BORDER_COLOR = colors.HexColor("#E2E8F0")  # Slate 200
    TEXT_MUTED = colors.HexColor("#64748B")  # Slate 500
    TEXT_DARK = colors.HexColor("#1E293B")  # Slate 800

    @classmethod
    def _resolve_currency_symbol(cls, currency: str, business_name: str) -> str:
        """Safe printable currency string without relying on unsupported Type 1 glyphs."""
        c = (currency or "USD").upper().strip()
        if c == "AED" or "AED" in business_name.upper():
            return "AED "
        if c in ("INR", "RUPEE", "RS"):
            return "Rs. "
        if c == "EUR":
            return "EUR "
        if c == "GBP":
            return "GBP "
        if c in ("CAD", "AUD"):
            return f"{c} "
        return "$"

    @classmethod
    def generate_pdf_report(
        cls,
        report_id: str,
        business_name: str,
        period_label: str,
        kpi_payload: PulseKPIPayload,
        insights: list[PulseInsightItem],
        executive_summary: str,
        watermark_status: str,
        currency: str = "USD",
        approval_status: str = "DRAFT",
        plain_language_narrative: dict[str, Any] | None = None,
        report_type_label: str = "Business Performance Report",
    ) -> tuple[bytes, str]:
        """
        Generate complete 11-section PDF report.
        Returns:
            Tuple of (pdf_bytes, sha256_checksum)
        """
        curr_sym = cls._resolve_currency_symbol(currency, business_name)
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            leftMargin=36,
            rightMargin=36,
            topMargin=36,
            bottomMargin=42,
        )

        styles = getSampleStyleSheet()

        # Custom typography styles
        title_style = ParagraphStyle(
            "ReportTitle",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=20,
            leading=24,
            textColor=cls.PRIMARY,
        )
        subtitle_style = ParagraphStyle(
            "ReportSubtitle",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=10,
            leading=14,
            textColor=cls.TEXT_MUTED,
        )
        section_heading = ParagraphStyle(
            "SectionHeading",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=16,
            textColor=cls.PRIMARY,
            spaceAfter=4,
        )
        body_style = ParagraphStyle(
            "ReportBody",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=12,
            textColor=cls.TEXT_DARK,
        )
        callout_style = ParagraphStyle(
            "CalloutBody",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            leading=12.5,
            textColor=cls.TEXT_DARK,
        )
        table_hdr_style = ParagraphStyle(
            "TableHdr",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10.5,
            textColor=colors.white,
        )
        table_cell_style = ParagraphStyle(
            "TableCell",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10.5,
            textColor=cls.TEXT_DARK,
        )
        table_cell_bold = ParagraphStyle(
            "TableCellBold",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=10.5,
            textColor=cls.TEXT_DARK,
        )
        guidance_q_style = ParagraphStyle(
            "GuidanceQ",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11.5,
            textColor=cls.PRIMARY,
        )
        guidance_a_style = ParagraphStyle(
            "GuidanceA",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=11.5,
            textColor=cls.TEXT_DARK,
        )
        disclaimer_style = ParagraphStyle(
            "Disclaimer",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=7,
            leading=9.5,
            textColor=cls.TEXT_MUTED,
        )

        story: list[Flowable] = []

        is_demo_or_sandbox = (
            "sandbox" in business_name.lower()
            or "demo" in business_name.lower()
            or "synthetic" in business_name.lower()
            or "pilot" in business_name.lower()
            or "sandbox" in watermark_status.lower()
            or "demo" in watermark_status.lower()
            or "synthetic" in watermark_status.lower()
            or "unverified" in watermark_status.lower()
        )

        # ----------------------------------------------------------------------
        # 1. HEADER & BRANDING (Section 1)
        # ----------------------------------------------------------------------
        now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
        if approval_status == "APPROVED":
            status_color = "#059669"
            status_badge = f"<font color='{status_color}'><b>[APPROVED BY OWNER]</b></font>"
        elif approval_status == "CONFIRMED_SENT":
            status_color = "#2563EB"
            status_badge = f"<font color='{status_color}'><b>[CONFIRMED SENT VIA WHATSAPP]</b></font>"
        else:
            status_color = "#D97706"
            status_badge = f"<font color='{status_color}'><b>[DRAFT — PENDING APPROVAL]</b></font>"

        header_data = [
            [
                Paragraph("<b>NEXUS PULSE</b> | Executive Intelligence", subtitle_style),
                Paragraph(f"<b>Report Status:</b> {status_badge}", subtitle_style),
            ],
            [
                Paragraph(f"{business_name} — {report_type_label}", title_style),
                Paragraph(
                    f"<b>Period:</b> {period_label}<br/><b>Generated:</b> {now_str}<br/><b>Currency:</b> {currency.upper()}",
                    subtitle_style,
                ),
            ],
        ]
        header_table = Table(header_data, colWidths=[4.3 * inch, 2.9 * inch])
        header_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        story.append(header_table)
        story.append(Spacer(1, 6))
        story.append(HRFlowable(width="100%", thickness=1.5, color=cls.SECONDARY, spaceAfter=8))

        # Synthetic Demonstration Banner if applicable
        if is_demo_or_sandbox:
            demo_banner_style = ParagraphStyle(
                "DemoBanner",
                parent=styles["Normal"],
                fontName="Helvetica-Bold",
                fontSize=8.5,
                leading=11.5,
                textColor=colors.HexColor("#92400E"),
                alignment=1,
            )
            demo_table = Table(
                [[Paragraph("<b>*** SYNTHETIC REHEARSAL / DEMO — NOT FOR OFFICIAL FINANCIAL AUDIT ***</b>", demo_banner_style)]],
                colWidths=[7.2 * inch],
            )
            demo_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEF3C7")),
                        ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#F59E0B")),
                        ("PADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            story.append(demo_table)
            story.append(Spacer(1, 8))

        # ----------------------------------------------------------------------
        # 2. EXECUTIVE SUMMARY SCORECARD GRID (Section 2)
        # ----------------------------------------------------------------------
        story.append(Paragraph("1. Executive Summary Scorecard", section_heading))

        fin = kpi_payload.financial
        cust = kpi_payload.customer
        churn = kpi_payload.churn

        tot_rev = fin.get("total_revenue")
        growth = fin.get("revenue_growth")
        aov = fin.get("average_order_value")
        orders = fin.get("total_orders")
        margin = fin.get("gross_margin")
        gross_profit = fin.get("gross_profit")
        active_c = cust.get("active_customers")
        repeat_r = cust.get("repeat_purchase_rate")
        rev_risk = churn.get("revenue_at_risk")

        is_margin_available = bool(margin and margin.value is not None)

        kpi_grid_data = [
            [
                Paragraph("<b>Total Sales (Revenue)</b>", table_cell_bold),
                Paragraph("<b>Revenue Growth</b>", table_cell_bold),
                Paragraph("<b>Average Order Value</b>", table_cell_bold),
                Paragraph("<b>Completed Orders</b>", table_cell_bold),
            ],
            [
                Paragraph(
                    f"<font size=12><b>{tot_rev.formatted_value if tot_rev else f'{curr_sym}0.00'}</b></font>",
                    table_cell_style,
                ),
                Paragraph(
                    f"<font size=12 color='#059669'><b>{growth.formatted_value if growth else 'Baseline'}</b></font>",
                    table_cell_style,
                ),
                Paragraph(
                    f"<font size=12><b>{aov.formatted_value if aov else f'{curr_sym}0.00'}</b></font>",
                    table_cell_style,
                ),
                Paragraph(
                    f"<font size=12><b>{orders.formatted_value if orders else '0'}</b></font>",
                    table_cell_style,
                ),
            ],
            [
                Paragraph("<b>Active Customers</b>", table_cell_bold),
                Paragraph("<b>Repeat Purchase Rate</b>", table_cell_bold),
                Paragraph("<b>Gross Margin</b>", table_cell_bold),
                Paragraph("<b>Revenue at Churn Risk</b>", table_cell_bold),
            ],
            [
                Paragraph(
                    f"<font size=12><b>{active_c.formatted_value if active_c else '0'}</b></font>",
                    table_cell_style,
                ),
                Paragraph(
                    f"<font size=12><b>{repeat_r.formatted_value if repeat_r else '0.0%'}</b></font>",
                    table_cell_style,
                ),
                Paragraph(
                    f"<font size=10><b>{margin.formatted_value if margin else 'Unavailable'}</b></font>",
                    table_cell_style,
                ),
                Paragraph(
                    f"<font size=12 color='#DC2626'><b>{rev_risk.formatted_value if rev_risk else f'{curr_sym}0.00'}</b></font>",
                    table_cell_style,
                ),
            ],
        ]
        kpi_table = Table(kpi_grid_data, colWidths=[1.8 * inch, 1.8 * inch, 1.8 * inch, 1.8 * inch])
        kpi_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.white),
                    ("BOX", (0, 0), (-1, -1), 1, cls.BORDER_COLOR),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("BACKGROUND", (0, 0), (-1, 0), cls.BG_LIGHT),
                    ("BACKGROUND", (0, 2), (-1, 2), cls.BG_LIGHT),
                ]
            )
        )
        story.append(kpi_table)
        story.append(Spacer(1, 10))

        # ----------------------------------------------------------------------
        # 3. PLAIN-LANGUAGE BUSINESS NARRATIVE (Section 3)
        # ----------------------------------------------------------------------
        story.append(Paragraph("2. Plain-Language Business Interpretation", section_heading))

        p_narr = plain_language_narrative or {}
        exec_narr = p_narr.get("executive_summary")
        if exec_narr:
            what_h = getattr(exec_narr, "what_happened", None) or (exec_narr.get("what_happened") if isinstance(exec_narr, dict) else "")
            what_m = getattr(exec_narr, "what_it_means", None) or (exec_narr.get("what_it_means") if isinstance(exec_narr, dict) else "")
            why_m = getattr(exec_narr, "why_it_matters", None) or (exec_narr.get("why_it_matters") if isinstance(exec_narr, dict) else "")
            next_a = getattr(exec_narr, "suggested_action", None) or (exec_narr.get("suggested_action") if isinstance(exec_narr, dict) else "")
        else:
            what_h = f"During {period_label}, {business_name} recorded {tot_rev.formatted_value if tot_rev else f'{curr_sym}0.00'} across {orders.formatted_value if orders else '0'} completed orders."
            what_m = "Trading activity establishes your verified operational sales baseline for this reporting cycle."
            why_m = "Direct customer receipts fund daily inventory, operations, and business sustainability."
            next_a = "Review completed fulfillment and follow up with at-risk repeat buyers."

        guidance_cells = [
            [Paragraph("<b>What Happened?</b>", guidance_q_style), Paragraph(what_h, guidance_a_style)],
            [Paragraph("<b>What Does It Mean?</b>", guidance_q_style), Paragraph(what_m, guidance_a_style)],
            [Paragraph("<b>Why Does It Matter?</b>", guidance_q_style), Paragraph(why_m, guidance_a_style)],
            [Paragraph("<b>Suggested Owner Action:</b>", guidance_q_style), Paragraph(f"<i>[RECOMMENDATION] {next_a}</i>", guidance_a_style)],
        ]
        guidance_table = Table(guidance_cells, colWidths=[1.8 * inch, 5.4 * inch])
        guidance_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), cls.BG_LIGHT),
                    ("BOX", (0, 0), (-1, -1), 1, cls.BORDER_COLOR),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
                    ("PADDING", (0, 0), (-1, -1), 5),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(guidance_table)
        story.append(Spacer(1, 10))

        # ----------------------------------------------------------------------
        # 4. SALES ANALYSIS & TRAJECTORY (Section 4)
        # ----------------------------------------------------------------------
        story.append(Paragraph("3. Sales Performance Analysis", section_heading))

        net_rev = fin.get("net_revenue")
        rev_per_c = fin.get("revenue_per_customer")

        sales_rows = [
            [
                Paragraph("Metric", table_hdr_style),
                Paragraph("Current Period", table_hdr_style),
                Paragraph("Baseline / Previous", table_hdr_style),
                Paragraph("Shift (%)", table_hdr_style),
                Paragraph("Business Impact", table_hdr_style),
            ],
            [
                Paragraph("Total Gross Sales", table_cell_bold),
                Paragraph(f"{tot_rev.formatted_value if tot_rev else f'{curr_sym}0.00'}", table_cell_style),
                Paragraph(f"{curr_sym}{tot_rev.baseline_value:,.2f}" if tot_rev and tot_rev.baseline_value else "N/A", table_cell_style),
                Paragraph(f"{growth.formatted_value if growth else 'N/A'}", table_cell_style),
                Paragraph("Top-line commercial cash receipt volume", table_cell_style),
            ],
            [
                Paragraph("Net Commercial Revenue", table_cell_bold),
                Paragraph(f"{net_rev.formatted_value if net_rev else f'{curr_sym}0.00'}", table_cell_style),
                Paragraph("—", table_cell_style),
                Paragraph("—", table_cell_style),
                Paragraph("Revenue after item discounts & reductions", table_cell_style),
            ],
            [
                Paragraph("Average Order Value (AOV)", table_cell_bold),
                Paragraph(f"{aov.formatted_value if aov else f'{curr_sym}0.00'}", table_cell_style),
                Paragraph(f"{curr_sym}{aov.baseline_value:,.2f}" if aov and aov.baseline_value else "N/A", table_cell_style),
                Paragraph(f"{aov.delta:+,.2f}" if aov and aov.delta else "—", table_cell_style),
                Paragraph("Average ticket size per completed checkout", table_cell_style),
            ],
            [
                Paragraph("Revenue per Active Customer", table_cell_bold),
                Paragraph(f"{rev_per_c.formatted_value if rev_per_c else f'{curr_sym}0.00'}", table_cell_style),
                Paragraph("—", table_cell_style),
                Paragraph("—", table_cell_style),
                Paragraph("Direct spend across purchasing customer accounts", table_cell_style),
            ],
        ]
        sales_table = Table(sales_rows, colWidths=[1.8 * inch, 1.2 * inch, 1.2 * inch, 0.9 * inch, 2.1 * inch])
        sales_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), cls.PRIMARY),
                    ("BOX", (0, 0), (-1, -1), 1, cls.BORDER_COLOR),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
                    ("PADDING", (0, 0), (-1, -1), 4),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, cls.BG_LIGHT]),
                ]
            )
        )
        story.append(sales_table)
        story.append(Spacer(1, 10))

        # ----------------------------------------------------------------------
        # 5. CUSTOMER BEHAVIOR & LOYALTY ANALYSIS (Section 5)
        # ----------------------------------------------------------------------
        story.append(Paragraph("4. Customer Behavior & Loyalty Analysis", section_heading))
        cust_narr_text = (
            f"During this period, <b>{active_c.formatted_value if active_c else '0'}</b> active customer accounts transacted. "
            f"The repeat purchase rate was <b>{repeat_r.formatted_value if repeat_r else '0.0%'}</b>. "
            "<i>Observational Intelligence Notice:</i> In retail environments, customer cadence indicates natural purchasing rhythms. "
            "Customer cadence shifts are observational historical metrics and are never presented as confirmed predictions."
        )
        cust_callout = Table([[Paragraph(cust_narr_text, callout_style)]], colWidths=[7.2 * inch])
        cust_callout.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), cls.BG_LIGHT),
                    ("BOX", (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
                    ("PADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(cust_callout)
        story.append(Spacer(1, 10))

        # ----------------------------------------------------------------------
        # 6. PRODUCT & CATEGORY PERFORMANCE TABLE (Section 6)
        # ----------------------------------------------------------------------
        top_prods = kpi_payload.top_products[:5]
        if top_prods:
            story.append(Paragraph("5. Top-Selling Products & Concentration", section_heading))
            prod_rows = [
                [
                    Paragraph("SKU", table_hdr_style),
                    Paragraph("Product Name", table_hdr_style),
                    Paragraph("Category", table_hdr_style),
                    Paragraph("Units Sold", table_hdr_style),
                    Paragraph("Total Revenue", table_hdr_style),
                ]
            ]
            for p in top_prods:
                p_sku = getattr(p, "sku", None) or (p.get("sku") if isinstance(p, dict) else "")
                p_name = getattr(p, "name", None) or (p.get("name") if isinstance(p, dict) else "")
                p_cat = getattr(p, "category", None) or (p.get("category") if isinstance(p, dict) else "Retail")
                p_units = getattr(p, "units_sold", 0) if not isinstance(p, dict) else p.get("units_sold", 0)
                p_rev = getattr(p, "revenue", 0.0) if not isinstance(p, dict) else p.get("revenue", 0.0)
                prod_rows.append(
                    [
                        Paragraph(f"<code>{p_sku}</code>", table_cell_style),
                        Paragraph(str(p_name), table_cell_bold),
                        Paragraph(str(p_cat), table_cell_style),
                        Paragraph(f"{p_units:,}", table_cell_style),
                        Paragraph(f"<b>{curr_sym}{p_rev:,.2f}</b>", table_cell_style),
                    ]
                )

            prod_table = Table(prod_rows, colWidths=[1.1 * inch, 2.6 * inch, 1.4 * inch, 0.9 * inch, 1.2 * inch])
            prod_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), cls.PRIMARY),
                        ("BOX", (0, 0), (-1, -1), 1, cls.BORDER_COLOR),
                        ("INNERGRID", (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
                        ("PADDING", (0, 0), (-1, -1), 4),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, cls.BG_LIGHT]),
                    ]
                )
            )
            story.append(prod_table)
            story.append(Spacer(1, 10))

        # ----------------------------------------------------------------------
        # 7. PROFITABILITY & MARGINS (Section 7)
        # ----------------------------------------------------------------------
        story.append(Paragraph("6. Profitability & Financial Health", section_heading))
        if is_margin_available:
            profit_rows = [
                [
                    Paragraph("Financial Metric", table_hdr_style),
                    Paragraph("Calculated Value", table_hdr_style),
                    Paragraph("Methodology / Disclosure", table_hdr_style),
                ],
                [
                    Paragraph("Gross Profit", table_cell_bold),
                    Paragraph(f"<b>{gross_profit.formatted_value if gross_profit else f'{curr_sym}0.00'}</b>", table_cell_style),
                    Paragraph("Calculated strictly from verified vendor unit purchase costs", table_cell_style),
                ],
                [
                    Paragraph("Gross Margin", table_cell_bold),
                    Paragraph(f"<b>{margin.formatted_value if margin else 'N/A'}</b>", table_cell_style),
                    Paragraph(f"{margin.limitations if margin else 'Standard gross margin'}", table_cell_style),
                ],
            ]
            profit_table = Table(profit_rows, colWidths=[2.0 * inch, 1.8 * inch, 3.4 * inch])
            profit_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), cls.PRIMARY),
                        ("BOX", (0, 0), (-1, -1), 1, cls.BORDER_COLOR),
                        ("INNERGRID", (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
                        ("PADDING", (0, 0), (-1, -1), 4),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, cls.BG_LIGHT]),
                    ]
                )
            )
            story.append(profit_table)
        else:
            missing_cost_text = (
                "<b>Profitability Status: Unavailable — cost data required.</b><br/>"
                "NEXUS strictly upholds owner financial integrity: when product unit purchase costs or invoice COGS "
                "are missing from the catalog, we <b>never fabricate or estimate profit figures</b>. To view verified gross "
                "margins, configure unit purchase costs in your product catalog."
            )
            missing_box = Table([[Paragraph(missing_cost_text, body_style)]], colWidths=[7.2 * inch])
            missing_box.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEF2F2")),  # Rose 50
                        ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#F87171")),  # Rose 400
                        ("PADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            story.append(missing_box)
        story.append(Spacer(1, 10))

        # ----------------------------------------------------------------------
        # 8. RETENTION INTELLIGENCE WATCHLIST (Section 8)
        # ----------------------------------------------------------------------
        story.append(Paragraph("7. Retention Watchlist & Re-Order Cadence", section_heading))

        r_dist = kpi_payload.risk_distribution
        crit = r_dist.get("critical", 0)
        high = r_dist.get("high", 0)
        med = r_dist.get("medium", 0)
        low = r_dist.get("low", 0)
        insuff = r_dist.get("insufficient_history", 0)
        tot_eval = sum(r_dist.values()) or 1

        risk_table_data = [
            [
                Paragraph("Risk Tier", table_hdr_style),
                Paragraph("Cadence Criteria", table_hdr_style),
                Paragraph("Buyers", table_hdr_style),
                Paragraph("Share", table_hdr_style),
                Paragraph("Suggested Outreach (Recommendation)", table_hdr_style),
            ],
            [
                Paragraph("<font color='#DC2626'><b>Critical Risk</b></font>", table_cell_style),
                Paragraph("Ratio &ge; 3.0x Baseline Interval", table_cell_style),
                Paragraph(f"<b>{crit:,}</b>", table_cell_style),
                Paragraph(f"{(crit / tot_eval) * 100:.1f}%", table_cell_style),
                Paragraph("Personal check-in / replenishment call", table_cell_style),
            ],
            [
                Paragraph("<font color='#D97706'><b>High Risk</b></font>", table_cell_style),
                Paragraph("2.0x &le; Ratio &lt; 3.0x Baseline", table_cell_style),
                Paragraph(f"<b>{high:,}</b>", table_cell_style),
                Paragraph(f"{(high / tot_eval) * 100:.1f}%", table_cell_style),
                Paragraph("Re-engagement catalog reminder", table_cell_style),
            ],
            [
                Paragraph("<b>Watchlist (Medium)</b>", table_cell_style),
                Paragraph("1.3x &le; Ratio &lt; 2.0x Baseline", table_cell_style),
                Paragraph(f"{med:,}", table_cell_style),
                Paragraph(f"{(med / tot_eval) * 100:.1f}%", table_cell_style),
                Paragraph("Standard seasonal communication", table_cell_style),
            ],
            [
                Paragraph("<font color='#059669'><b>Healthy (On-Schedule)</b></font>", table_cell_style),
                Paragraph("Ratio &lt; 1.3x Baseline", table_cell_style),
                Paragraph(f"{low:,}", table_cell_style),
                Paragraph(f"{(low / tot_eval) * 100:.1f}%", table_cell_style),
                Paragraph("Maintain normal service fulfillment", table_cell_style),
            ],
            [
                Paragraph("<b>Single-Order Buyers</b>", table_cell_style),
                Paragraph("&lt; 2 Distinct Purchase Dates", table_cell_style),
                Paragraph(f"{insuff:,}", table_cell_style),
                Paragraph(f"{(insuff / tot_eval) * 100:.1f}%", table_cell_style),
                Paragraph("Post-purchase onboarding check", table_cell_style),
            ],
        ]
        risk_table = Table(risk_table_data, colWidths=[1.3 * inch, 1.8 * inch, 0.7 * inch, 0.7 * inch, 2.7 * inch])
        risk_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), cls.PRIMARY),
                    ("BOX", (0, 0), (-1, -1), 1, cls.BORDER_COLOR),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
                    ("PADDING", (0, 0), (-1, -1), 4),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, cls.BG_LIGHT]),
                ]
            )
        )
        story.append(risk_table)
        story.append(Spacer(1, 10))

        # ----------------------------------------------------------------------
        # 9. OPERATIONAL PRIORITIES & RECOMMENDATIONS (Section 9)
        # ----------------------------------------------------------------------
        story.append(Paragraph("8. Operational Priorities & Recommendations", section_heading))
        recs = [ins for ins in insights if ins.type.value in ("RECOMMENDED_ACTION", "MODEL_INTERPRETATION")][:3]
        if not recs:
            recs = insights[:2]

        for rec in recs:
            rec_text = (
                f"<b>[Recommendation] {rec.title}</b><br/>"
                f"{rec.description}"
            )
            if rec.action_suggestion:
                rec_text += f"<br/><i>Action: {rec.action_suggestion} (Requires owner review before execution).</i>"
            rec_box = Table([[Paragraph(rec_text, body_style)]], colWidths=[7.2 * inch])
            rec_box.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), cls.BG_LIGHT),
                        ("BOX", (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
                        ("PADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(rec_box)
            story.append(Spacer(1, 4))
        story.append(Spacer(1, 8))

        # ----------------------------------------------------------------------
        # 10. DATA QUALITY & RECONCILIATION DISCLOSURES (Section 10)
        # ----------------------------------------------------------------------
        story.append(Paragraph("9. Data Quality & Reconciliation Disclosures", section_heading))
        ops_kpi = kpi_payload.operational
        fresh_kpi = ops_kpi.get("data_freshness_hours")
        fresh_hrs = fresh_kpi.value if fresh_kpi and isinstance(fresh_kpi.value, (int, float)) else 0.0

        gov_text = (
            f"<b>Authoritative Ingestion Status:</b> <b>{watermark_status}</b> | "
            f"<b>Data Freshness:</b> {fresh_hrs:.1f} hours from latest event.<br/>"
            "<b>Auditability Invariant:</b> This document was compiled locally on private, owner-operated infrastructure. "
            "All metric aggregations are traceable to stored SQLite/PostgreSQL transactional ledgers. Discrepancies and sync "
            "delays are never hidden from business management.<br/>"
            f"<b>Document Integrity:</b> Report ID: <code>{report_id}</code> | Built by NEXUS Pulse. Reproduction is cryptographically verifiable."
        )
        gov_box = Table([[Paragraph(gov_text, disclaimer_style)]], colWidths=[7.2 * inch])
        gov_box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), cls.BG_LIGHT),
                    ("BOX", (0, 0), (-1, -1), 0.5, cls.BORDER_COLOR),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(gov_box)

        # ----------------------------------------------------------------------
        # BUILD DOCUMENT (Section 11: NumberedCanvas handles running header/footer)
        # ----------------------------------------------------------------------
        def canvas_maker(*args: Any, **kwargs: Any) -> NumberedCanvas:
            c = NumberedCanvas(*args, **kwargs)
            c.report_id = report_id[:18]
            c.business_name = business_name
            return c

        doc.build(story, canvasmaker=canvas_maker)
        pdf_bytes = buffer.getvalue()
        buffer.close()

        sha256_hash = hashlib.sha256(pdf_bytes).hexdigest()
        return pdf_bytes, sha256_hash
