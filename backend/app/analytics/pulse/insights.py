"""Intelligence and Insight Generation Engine for NEXUS Pulse (Section 10).

Translates calculated KPIs and period-over-period shifts into structured,
auditable management insights. Strictly categorizes outputs into:
- OBSERVED_FACT: Empirical reality directly recorded in the database.
- CALCULATED_KPI: Mathematical aggregations and period-over-period deltas.
- STATISTICAL_OBSERVATION: Distribution patterns, concentration, and dispersion.
- MODEL_INTERPRETATION: Machine-generated cadence and risk categorizations.
- RECOMMENDED_ACTION: Prescriptive management interventions requiring human approval.
"""

from uuid import uuid4

from app.schemas.pulse import (
    InsightSeverity,
    InsightType,
    KPICategory,
    PlainLanguageGuidance,
    PulseInsightItem,
    PulseKPIDefinition,
    PulseKPIPayload,
)


class PulseInsightEngine:
    """Synthesizes verified metrics into actionable executive intelligence."""

    @classmethod
    def generate_insights_and_summaries(
        cls,
        kpi_payload: PulseKPIPayload,
        business_name: str,
        period_label: str,
        report_url: str | None = None,
        watermark_status: str | None = None,
        is_synthetic: bool = False,
    ) -> tuple[list[PulseInsightItem], str, str]:
        """
        Generate structured insights, full executive narrative summary, and
        concise messaging summary formatted for WhatsApp and Telegram.
        """
        insights: list[PulseInsightItem] = []

        # 1. Financial & Revenue Insights
        fin = kpi_payload.financial
        tot_rev_kpi = fin.get("total_revenue")
        growth_kpi = fin.get("revenue_growth")
        aov_kpi = fin.get("average_order_value")
        orders_kpi = fin.get("total_orders")
        gross_margin_kpi = fin.get("gross_margin")

        curr_rev = tot_rev_kpi.value if tot_rev_kpi and isinstance(tot_rev_kpi.value, (int, float)) else 0.0
        growth_pct = growth_kpi.value if growth_kpi and isinstance(growth_kpi.value, (int, float)) else None
        orders_count = orders_kpi.value if orders_kpi and isinstance(orders_kpi.value, int) else 0
        aov_val = aov_kpi.value if aov_kpi and isinstance(aov_kpi.value, (int, float)) else None
        aov_suffix = f" with an average order value of ${aov_val:,.2f}" if aov_val else ""

        # Determine effective synthetic flag
        effective_synthetic = (
            is_synthetic
            or "sandbox" in business_name.lower()
            or "synthetic" in business_name.lower()
            or "demo" in business_name.lower()
            or watermark_status in ("DEMO_SYNTHETIC", "unverified_missing")
        )

        # Observed Fact: Revenue & Orders
        fact_title = "Sales Baseline (Stored Synthetic Records)" if effective_synthetic else "Commercial Sales Baseline (Stored Records)"
        fact_desc = (
            f"{business_name} recorded ${curr_rev:,.2f} in deterministically calculated sales from stored synthetic records across "
            f"{orders_count:,} completed orders{aov_suffix} during {period_label}."
            if effective_synthetic
            else f"{business_name} recorded ${curr_rev:,.2f} in calculated commercial sales across "
            f"{orders_count:,} completed orders{aov_suffix} during {period_label}."
        )
        insights.append(
            PulseInsightItem(
                insight_id=f"ins-fact-{uuid4().hex[:6]}",
                type=InsightType.OBSERVED_FACT,
                category=KPICategory.FINANCIAL,
                severity=InsightSeverity.INFO,
                title=fact_title,
                description=fact_desc,
                evidence_kpis=["total_revenue", "total_orders", "average_order_value"],
            )
        )

        # Calculated KPI: Revenue Delta
        if growth_pct is not None:
            direction = "expanded" if growth_pct >= 0 else "contracted"
            sev = InsightSeverity.POSITIVE if growth_pct >= 0 else InsightSeverity.WARNING
            base_val = getattr(tot_rev_kpi, "baseline_value", None) or 0.0
            insights.append(
                PulseInsightItem(
                    insight_id=f"ins-kpi-growth-{uuid4().hex[:6]}",
                    type=InsightType.CALCULATED_KPI,
                    category=KPICategory.FINANCIAL,
                    severity=sev,
                    title="Revenue Trajectory",
                    description=(
                        f"Commercial revenue {direction} by {growth_pct:+.1f}% compared to the prior baseline window "
                        f"(baseline: ${float(base_val):,.2f} vs current: ${curr_rev:,.2f})."
                    ),
                    evidence_kpis=["revenue_growth", "total_revenue"],
                )
            )

        # 2. Customer & Repeat Behavior Insights
        cust = kpi_payload.customer
        active_cust_kpi = cust.get("active_customers")
        repeat_rate_kpi = cust.get("repeat_purchase_rate")
        active_count = active_cust_kpi.value if active_cust_kpi and isinstance(active_cust_kpi.value, int) else 0
        repeat_rate = repeat_rate_kpi.value if repeat_rate_kpi and isinstance(repeat_rate_kpi.value, (int, float)) else 0.0

        # Divergence insight: Revenue growth vs Repeat rate decline
        if growth_pct is not None and growth_pct > 0 and repeat_rate < 40.0:
            insights.append(
                PulseInsightItem(
                    insight_id=f"ins-div-{uuid4().hex[:6]}",
                    type=InsightType.STATISTICAL_OBSERVATION,
                    category=KPICategory.CUSTOMER,
                    severity=InsightSeverity.WARNING,
                    title="Revenue Growth & Repeat Divergence",
                    description=(
                        f"While commercial revenue grew by {growth_pct:+.1f}%, active repeat purchase rate "
                        f"remained low at {repeat_rate:.1f}%. Growth is predominantly driven by customer acquisition "
                        "or larger basket sizes rather than repeat customer engagement."
                    ),
                    evidence_kpis=["revenue_growth", "repeat_purchase_rate", "active_customers"],
                    action_suggestion="Prioritize reorder reminders for first-time buyers approaching their second purchase window.",
                )
            )

        # 3. Churn Intelligence & Risk Distribution
        churn = kpi_payload.churn
        crit_kpi = churn.get("critical_risk_customers")
        high_kpi = churn.get("high_risk_customers")
        rev_risk_kpi = churn.get("revenue_at_risk")

        crit_count = crit_kpi.value if crit_kpi and isinstance(crit_kpi.value, int) else 0
        high_count = high_kpi.value if high_kpi and isinstance(high_kpi.value, int) else 0
        rev_at_risk = rev_risk_kpi.value if rev_risk_kpi and isinstance(rev_risk_kpi.value, (int, float)) else 0.0
        attention_total = crit_count + high_count

        if attention_total > 0:
            insights.append(
                PulseInsightItem(
                    insight_id=f"ins-churn-risk-{uuid4().hex[:6]}",
                    type=InsightType.MODEL_INTERPRETATION,
                    category=KPICategory.CHURN,
                    severity=InsightSeverity.CRITICAL if crit_count > 5 else InsightSeverity.WARNING,
                    title="Customer Cadence Deceleration",
                    description=(
                        f"A cohort of {attention_total:,} repeat buyers ({crit_count:,} critical, {high_count:,} high risk) "
                        f"have exceeded 2.0x their empirical inter-purchase baseline. Estimated historical spend exposure "
                        f"is ${rev_at_risk:,.2f}."
                    ),
                    evidence_kpis=["critical_risk_customers", "high_risk_customers", "revenue_at_risk"],
                    action_suggestion="Review pending retention actions in NEXUS to initiate human-approved outreach.",
                )
            )

        # 4. Retention Governance & Approval Pace
        ret = kpi_payload.retention
        pending_kpi = ret.get("retention_actions_pending")
        approved_kpi = ret.get("retention_actions_approved")
        lift_kpi = ret.get("retention_lift_pct_points")

        pending_recs = pending_kpi.value if pending_kpi and isinstance(pending_kpi.value, int) else 0
        approved_recs = approved_kpi.value if approved_kpi and isinstance(approved_kpi.value, int) else 0
        ret_lift = lift_kpi.value if lift_kpi and isinstance(lift_kpi.value, (int, float)) else 0.0

        if pending_recs > approved_recs:
            insights.append(
                PulseInsightItem(
                    insight_id=f"ins-ret-pace-{uuid4().hex[:6]}",
                    type=InsightType.RECOMMENDED_ACTION,
                    category=KPICategory.RETENTION,
                    severity=InsightSeverity.WARNING,
                    title="Retention Proposal Review Backlog",
                    description=(
                        f"{pending_recs:,} prescriptive retention proposals are currently awaiting merchant review, "
                        f"exceeding approved decisions ({approved_recs:,}). Automated execution is blocked; merchant "
                        "sign-off is required to activate high-urgency interventions."
                    ),
                    evidence_kpis=["retention_actions_pending", "retention_actions_approved"],
                    action_suggestion="Access the Retention Workspace to approve or decline pending customer proposals.",
                )
            )

        # 5. Product Concentration & Catalog Risk
        prod = kpi_payload.product
        conc_kpi = prod.get("top_product_concentration")
        top_sku_kpi = prod.get("top_selling_sku")
        conc_pct = conc_kpi.value if conc_kpi and isinstance(conc_kpi.value, (int, float)) else 0.0

        if conc_pct >= 50.0:
            insights.append(
                PulseInsightItem(
                    insight_id=f"ins-prod-conc-{uuid4().hex[:6]}",
                    type=InsightType.STATISTICAL_OBSERVATION,
                    category=KPICategory.PRODUCT,
                    severity=InsightSeverity.INFO,
                    title="Product Catalog Concentration",
                    description=(
                        f"The top 3 revenue-generating SKUs account for {conc_pct:.1f}% of total merchandise sales. "
                        f"Lead product: {top_sku_kpi.formatted_value if top_sku_kpi else 'Top SKU'}. Business performance "
                        "is significantly tied to inventory availability for these core lines."
                    ),
                    evidence_kpis=["top_product_concentration", "top_selling_sku"],
                )
            )

        # 6. Operational Watermark & Data Freshness
        ops = kpi_payload.operational
        wm_status_kpi = ops.get("watermark_verification_status")
        fresh_kpi = ops.get("data_freshness_hours")
        wm_status = str(wm_status_kpi.value) if wm_status_kpi else "verified_complete"
        fresh_hrs = fresh_kpi.value if fresh_kpi and isinstance(fresh_kpi.value, (int, float)) else 0.0

        if wm_status != "verified_complete":
            insights.append(
                PulseInsightItem(
                    insight_id=f"ins-ops-wm-{uuid4().hex[:6]}",
                    type=InsightType.OBSERVED_FACT,
                    category=KPICategory.OPERATIONAL,
                    severity=InsightSeverity.CRITICAL,
                    title="Data Completeness Notice",
                    description=(
                        f"Authoritative ingestion completeness status is '{wm_status}'. Recent commercial data may be "
                        "incomplete. Cadence risk metrics are restricted to diagnostic advisory only."
                    ),
                    evidence_kpis=["watermark_verification_status", "data_freshness_hours"],
                )
            )
        elif fresh_hrs > 24.0:
            insights.append(
                PulseInsightItem(
                    insight_id=f"ins-ops-fresh-{uuid4().hex[:6]}",
                    type=InsightType.OBSERVED_FACT,
                    category=KPICategory.OPERATIONAL,
                    severity=InsightSeverity.WARNING,
                    title="Data Pipeline Ingestion Latency",
                    description=(
                        f"Data pipeline sync latency is currently {fresh_hrs:.1f} hours from the last verified event."
                    ),
                    evidence_kpis=["data_freshness_hours"],
                )
            )

        # Build Full Executive Summary Narrative
        effective_wm_status = watermark_status or wm_status
        exec_summary = cls._compose_executive_summary(
            business_name=business_name,
            period_label=period_label,
            curr_rev=curr_rev,
            growth_pct=growth_pct,
            orders_count=orders_count,
            active_count=active_count,
            repeat_rate=repeat_rate,
            attention_total=attention_total,
            rev_at_risk=rev_at_risk,
            ret_lift=ret_lift,
            conc_pct=conc_pct,
            wm_status=effective_wm_status,
            gross_margin_kpi=gross_margin_kpi,
            is_synthetic=effective_synthetic,
        )

        # Build Concise Messaging Summary (WhatsApp / Telegram)
        msg_summary = cls._compose_messaging_summary(
            business_name=business_name,
            period_label=period_label,
            curr_rev=curr_rev,
            growth_pct=growth_pct,
            orders_count=orders_count,
            attention_total=attention_total,
            rev_at_risk=rev_at_risk,
            pending_recs=pending_recs,
            report_url=report_url,
        )

        return insights, exec_summary, msg_summary

    @classmethod
    def _compose_executive_summary(
        cls,
        business_name: str,
        period_label: str,
        curr_rev: float,
        growth_pct: float | None,
        orders_count: int,
        active_count: int,
        repeat_rate: float,
        attention_total: int,
        rev_at_risk: float,
        ret_lift: float,
        conc_pct: float,
        wm_status: str,
        gross_margin_kpi: PulseKPIDefinition | None = None,
        is_synthetic: bool = False,
    ) -> str:
        growth_str = (
            f"representing a {growth_pct:+.1f}% change compared to the preceding period"
            if growth_pct is not None
            else "with initial baseline tracking"
        )

        header_title = (
            f"**Executive Intelligence Overview — {business_name} ({period_label}) [Controlled Sandbox Validation]**"
            if is_synthetic
            else f"**Executive Intelligence Overview — {business_name} ({period_label})**"
        )

        if is_synthetic:
            p1 = (
                f"During the reporting period ({period_label}), {business_name} recorded ${curr_rev:,.2f} "
                f"in deterministically calculated sales from stored synthetic records across {orders_count:,} completed orders, "
                f"{growth_str}. Active customer engagement reached {active_count:,} accounts, with repeat buyers contributing "
                f"{repeat_rate:.1f}% of transacting accounts."
            )
        else:
            p1 = (
                f"During the reporting period ({period_label}), {business_name} recorded ${curr_rev:,.2f} "
                f"in calculated commercial sales across {orders_count:,} completed orders, {growth_str}. "
                f"Active customer engagement reached {active_count:,} accounts, with repeat buyers contributing "
                f"{repeat_rate:.1f}% of transacting accounts."
            )

        p2 = (
            f"From a retention risk perspective, NEXUS identified {attention_total:,} repeat buyers requiring management attention "
            f"(Critical and High urgency), representing approximately ${rev_at_risk:,.2f} in historical customer spend exposure. "
            "In non-contractual commerce, prolonged purchase gaps reflect cadence deceleration rather than permanent attrition; seasonal "
            "purchasing cycles and demand fluctuations should be evaluated."
        )

        # Gross margin methodology disclosure
        if gross_margin_kpi and gross_margin_kpi.value is not None:
            margin_val = gross_margin_kpi.value
            is_estimated = (
                "ESTIMATED" in str(gross_margin_kpi.formatted_value)
                or "catalog_average_markup" in str(gross_margin_kpi.limitations)
            )
            if is_estimated:
                p3 = (
                    f"Gross margin is estimated at {margin_val:.1f}% based on catalog-average-markup methodology. "
                    "Because individual transaction line items lack invoice-verified vendor costs, this figure represents "
                    "a modeled benchmark and must not be represented as actual audited accounting profitability."
                )
            else:
                p3 = (
                    f"Gross margin is {margin_val:.1f}%, derived from verified product unit costs across completed sale items."
                )
        else:
            p3 = "Gross margin is currently unavailable as unit cost data is unrecorded."

        # Provenance and source completeness disclosure
        is_unverified = (
            is_synthetic
            or wm_status != "verified_complete"
            or wm_status in ("DEMO_SYNTHETIC", "unverified_missing", "SOURCE_COMPLETENESS_UNVERIFIED", "INCOMPLETE_IN_FLIGHT")
        )
        if is_unverified:
            provenance_text = (
                f"Source completeness is UNVERIFIED (status: '{wm_status}'). While calculation validity from stored "
                "database records is confirmed, upstream source completeness has not been certified. Prescriptive retention "
                "proposals remain advisory only and subject to Human-in-the-Loop merchant review."
            )
        else:
            provenance_text = (
                f"Authoritative source completeness is certified under status '{wm_status}'. All prescriptive retention proposals "
                "remain subject to Human-in-the-Loop merchant review before external customer communications are dispatched."
            )

        p4 = f"Merchandise sales exhibited a {conc_pct:.1f}% concentration in the top three catalog SKUs. {provenance_text}"

        return "\n\n".join([header_title, p1, p2, p3, p4])

    @classmethod
    def _compose_messaging_summary(
        cls,
        business_name: str,
        period_label: str,
        curr_rev: float,
        growth_pct: float | None,
        orders_count: int,
        attention_total: int,
        rev_at_risk: float,
        pending_recs: int,
        report_url: str | None = None,
    ) -> str:
        """Compact, structured notification message formatted for WhatsApp and Telegram."""
        growth_badge = f" ({growth_pct:+.1f}%)" if growth_pct is not None else ""
        link_str = f"\n\n📊 *Full Executive Report:* {report_url}" if report_url else ""

        lines = [
            "📈 *NEXUS Pulse — Executive Update*",
            f"🏢 *{business_name}* | {period_label}",
            "────────────────────────",
            f"💰 *Revenue:* ${curr_rev:,.2f}{growth_badge}",
            f"📦 *Completed Orders:* {orders_count:,}",
            f"⚠️ *At-Risk Repeat Buyers:* {attention_total:,}",
            f"🛡️ *Spend Exposure:* ${rev_at_risk:,.2f}",
            f"⚡ *Pending Retention Reviews:* {pending_recs:,}",
            "────────────────────────",
            f"💡 *Action:* Review at-risk customer proposals in NEXUS workspace.{link_str}",
            "\n_Confidential management report. Observational intelligence only._",
        ]
        return "\n".join(lines)

    @classmethod
    def generate_plain_language_narrative(
        cls,
        kpi_payload: PulseKPIPayload,
        business_name: str,
        period_label: str,
        watermark_status: str | None = None,
        is_synthetic: bool = False,
    ) -> dict[str, PlainLanguageGuidance]:
        """
        Generate structured, plain-language 4-part explanations for non-technical business owners:
        1. What happened? (Factual observation)
        2. What does it mean? (Business context)
        3. Why does it matter? (Financial/operational impact)
        4. What should the owner consider doing next? (Clearly labeled as a recommendation, not automated)
        """
        fin = kpi_payload.financial
        cust = kpi_payload.customer
        churn = kpi_payload.churn
        prod = kpi_payload.product
        ops = kpi_payload.operational

        tot_rev = fin.get("total_revenue")
        growth = fin.get("revenue_growth")
        orders = fin.get("total_orders")
        aov = fin.get("average_order_value")
        margin = fin.get("gross_margin")
        gross_profit = fin.get("gross_profit")
        active_c = cust.get("active_customers")
        repeat_r = cust.get("repeat_purchase_rate")
        crit_c = churn.get("critical_risk_customers")
        high_c = churn.get("high_risk_customers")
        rev_risk = churn.get("revenue_at_risk")

        rev_val = tot_rev.formatted_value if tot_rev else "$0.00"
        growth_val = growth.formatted_value if growth else "N/A"
        orders_val = orders.formatted_value if orders else "0"
        aov_val = aov.formatted_value if aov else "$0.00"
        active_val = active_c.formatted_value if active_c else "0"
        repeat_val = repeat_r.formatted_value if repeat_r else "0.0%"
        crit_count = int(crit_c.value) if crit_c and isinstance(crit_c.value, (int, float)) else 0
        high_count = int(high_c.value) if high_c and isinstance(high_c.value, (int, float)) else 0
        risk_exposure = rev_risk.formatted_value if rev_risk else "$0.00"
        wm_stat = watermark_status or (str(ops.get("watermark_verification_status").value) if ops.get("watermark_verification_status") else "verified_complete")

        # 1. Executive Summary
        exec_happened = f"During {period_label}, {business_name} recorded {rev_val} across {orders_val} completed customer orders, with an average ticket size of {aov_val}."
        if growth and growth.value is not None:
            dir_str = "an increase" if growth.value >= 0 else "a contraction"
            exec_means = f"Sales showed {dir_str} of {growth_val} compared to the previous period. Overall trading activity reflects active commercial throughput."
        else:
            exec_means = "This period establishes your operational baseline for tracking future revenue trajectory."
        exec_matters = "Cash receipts from customer purchases form the lifeblood of your day-to-day operations and inventory replenishment capacity."
        exec_next = "Focus on fulfilling all pending customer orders accurately and review the retention watchlist for re-order candidates."

        # 2. Sales Analysis
        sales_happened = f"Total revenue achieved was {rev_val} from {orders_val} orders (Average Order Value: {aov_val})."
        sales_means = f"Your average customer basket size was {aov_val}. Higher order values allow your business to generate more revenue per transaction without increasing fixed acquisition expenses."
        sales_matters = "Tracking sales trajectory alongside average order values shows whether revenue changes are driven by customer volume or basket sizing."
        sales_next = "Consider bundling popular complementary products or offering quantity incentives to encourage higher basket sizes."

        # 3. Customer Analysis
        cust_happened = f"{active_val} active customers transacted during this period, with a repeat purchase rate of {repeat_val}."
        cust_means = "Repeat purchase rate measures the proportion of your customers who return after an initial purchase. Note: Customer purchase patterns are observational indicators and should never be treated as guaranteed future predictions."
        cust_matters = "Returning customers spend significantly more over time and require zero incremental advertising spend compared to brand new buyers."
        cust_next = "Set up simple re-engagement touchpoints for first-time buyers 14 to 21 days after their initial delivery."

        # 4. Product Analysis
        top_sku = prod.get("top_selling_sku")
        top_conc = prod.get("top_product_concentration")
        conc_pct = float(top_conc.value) if top_conc and isinstance(top_conc.value, (int, float)) else 0.0
        top_name = top_sku.formatted_value if top_sku else "Leading catalog item"
        prod_happened = f"The top 3 revenue-generating items accounted for {conc_pct:.1f}% of merchandise sales, led by {top_name}."
        if conc_pct >= 50.0:
            prod_means = f"Over half ({conc_pct:.1f}%) of your revenue is concentrated in your top three products. Your business is heavily reliant on these key items."
            prod_matters = "High concentration means a supplier delay, stock-out, or cost increase on top items directly endangers your operational revenue."
            prod_next = "Maintain extra buffer inventory for your top three items while testing promotions on under-promoted products."
        else:
            prod_means = "Product demand is broadly distributed across multiple items in your catalog."
            prod_matters = "A diversified catalog reduces your vulnerability to individual product stock-outs or supplier disruptions."
            prod_next = "Continue highlighting top sellers in marketing while maintaining balanced inventory levels across active categories."

        # 5. Profit & Financial Health
        margin_formatted = margin.formatted_value if margin else "Unavailable — cost data required"
        profit_formatted = gross_profit.formatted_value if gross_profit else "Unavailable — cost data required"
        if margin and margin.value is not None:
            fin_happened = f"Gross profit was calculated at {profit_formatted} with an overall gross margin of {margin_formatted}."
            fin_means = f"After accounting for verified item purchase costs, your business retained {margin_formatted} of sales before operating overhead and administrative expenses."
            fin_matters = "A healthy gross margin ensures sufficient gross margin dollars to cover rent, utilities, staff salaries, and local reinvestment."
            fin_next = "Protect your margin by prioritizing sales of high-margin items and reviewing unit purchase costs with suppliers quarterly."
        else:
            fin_happened = "Gross margin is currently marked 'Unavailable — cost data required'. Stored transactions or product catalog entries lack verified item unit costs."
            fin_means = "NEXUS strictly adheres to financial integrity standards: when unit cost data is unrecorded or incomplete, we never fabricate or simulate accounting margins."
            fin_matters = "Without accurate cost data, high sales volume can conceal unprofitable sales. Knowing your true unit cost is essential for pricing and viability."
            fin_next = "Recommended action: Add your vendor purchase costs to your product catalog in NEXUS so accurate profit margins can be computed automatically."

        # 6. Retention Intelligence
        tot_risk = crit_count + high_count
        ret_happened = f"{tot_risk:,} repeat customers ({crit_count:,} critical, {high_count:,} high risk) are overdue for re-ordering based on their own personal historical purchasing interval. Total revenue exposure is {risk_exposure}."
        ret_means = "Unlike subscription businesses, retail customers don't 'cancel' — they gradually slow down their purchase cadence. These customers have waited twice as long as their typical past order frequency."
        ret_matters = "Catching customers during their deceleration window before they permanently switch to a competitor protects valuable existing relationship revenue."
        ret_next = "Recommended action: Review the pending customer proposals in your Retention workspace. Suggested interventions are recommendations only and will never send automated messages without your explicit approval."

        # 7. Data Quality & Reconciliation
        data_happened = f"Data ingestion completeness status is '{wm_stat}'. Transaction records were processed through authoritative system boundaries."
        if wm_stat == "verified_complete":
            data_means = "All incoming transaction events have been verified against authoritative source boundaries. Reporting metrics reflect reconciled, complete records."
        else:
            data_means = f"Source completeness status is currently '{wm_stat}' (Unverified boundary). Stored database records are verified, but upstream pipeline completeness is provisional."
        data_matters = "Owner-operated business decisions require clean, transparent data. NEXUS never obscures data anomalies, sync latencies, or missing boundaries."
        data_next = "If operating in local production, verify your latest daily CSV imports or connector syncs to ensure up-to-date completeness."

        return {
            "executive_summary": PlainLanguageGuidance(
                title="Executive Business Overview",
                what_happened=exec_happened,
                what_it_means=exec_means,
                why_it_matters=exec_matters,
                suggested_action=exec_next,
            ),
            "sales_analysis": PlainLanguageGuidance(
                title="Sales & Commercial Trajectory",
                what_happened=sales_happened,
                what_it_means=sales_means,
                why_it_matters=sales_matters,
                suggested_action=sales_next,
            ),
            "customer_analysis": PlainLanguageGuidance(
                title="Customer Loyalty & Purchase Cadence",
                what_happened=cust_happened,
                what_it_means=cust_means,
                why_it_matters=cust_matters,
                suggested_action=cust_next,
            ),
            "product_analysis": PlainLanguageGuidance(
                title="Product Catalog & Concentration",
                what_happened=prod_happened,
                what_it_means=prod_means,
                why_it_matters=prod_matters,
                suggested_action=prod_next,
            ),
            "profit_and_financial": PlainLanguageGuidance(
                title="Profitability & Margin Health",
                what_happened=fin_happened,
                what_it_means=fin_means,
                why_it_matters=fin_matters,
                suggested_action=fin_next,
            ),
            "retention_intelligence": PlainLanguageGuidance(
                title="Customer Retention & Re-Order Watchlist",
                what_happened=ret_happened,
                what_it_means=ret_means,
                why_it_matters=ret_matters,
                suggested_action=ret_next,
            ),
            "data_quality": PlainLanguageGuidance(
                title="Data Quality & Completeness Disclosure",
                what_happened=data_happened,
                what_it_means=data_means,
                why_it_matters=data_matters,
                suggested_action=data_next,
            ),
        }
