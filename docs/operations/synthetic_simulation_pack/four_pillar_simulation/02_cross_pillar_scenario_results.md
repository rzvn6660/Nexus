# NEXUS — Cross-Pillar Scenario Results (9 Required Scenarios)

| # | Scenario | Expected & Verified Behavior | Status |
| --- | --- | --- | --- |
| 1 | **Normal Conditions** | Balanced COA/Opening Balance cutover, `ledger_integrity_status=VALID`, BI `200`, Retention `200`, Pulse `200`. | **PASS** |
| 2 | **Growth** | Prior-to-current revenue expansion (`500 -> 1500`) reflected in BI & Pulse KPIs. | **PASS** |
| 3 | **Declining Revenue** | Revenue contraction (`2000 -> 400`) surfaced cleanly without masking negative variance. | **PASS** |
| 4 | **Customer Churn** | Repeat VIP buyer (`120/100/80/45` days ago) flagged in Retention customer risk endpoints. | **PASS** |
| 5 | **Cash Stress** | High `25,000` expense pressure against `500` revenue reflected in BI working-capital & runway metrics. | **PASS** |
| 6 | **Expense Spike** | Anomalous OpEx spike captured in BI `q2_changes` and Pulse operational telemetry. | **PASS** |
| 7 | **Inventory Problems (`unit_cost=None`)** | Quality Gate raises `MISSING_PRODUCT_COSTS = WARNING`; gross margin is never zero-filled or fabricated. | **PASS** |
| 8 | **Conflicting Financial/Operational Signals** | Pre-cutover/unsynced operational sales vs GL surfaced explicitly without silent overwrite. | **PASS** |
| 9 | **Missing & Incomplete Evidence** | Empty pre-028 GL returns `UNINITIALIZED_PRE_028_GL`, `reconciliation_healthy=False`, `QualityGate=BLOCKED`. | **PASS** |
