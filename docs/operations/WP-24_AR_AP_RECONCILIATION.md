# WP-24 — AR & AP Reconciliation (`68cda3df-76e8-4f09-b7d2-d35a71543b1b`)

- **AR Control (`1100`) vs Customer Subledger:** Staging GL `1100 = 0.0000`; open issued AR invoices = `0` (`0.0000`). The 7 `DRAFT` (`1,900.0000` AED) and 3 `VOIDED` (`365.0000` AED) invoices are synthetic WP13/WP20 test records and are correctly excluded. Real `2026-12-31` customer AR aging schedule: **MISSING**.
- **AP Control (`2010`) vs Supplier Subledger:** Staging GL `2010 = 0.0000`; open approved AP bills = `0` (`0.0000`). The 5 `DRAFT` (`870.0000` AED) bills are synthetic WP13/WP20 test records and are correctly excluded. Real `2026-12-31` supplier AP aging schedule: **MISSING**.
- **Customer Advances (`2150`) & Vendor Prepayments (`1310`):** Both control accounts are mapped in COA (`40` accounts). `ADV-2027-0001` and `VPP-2027-0001` are `VOIDED` (`0.0000` active). Real `2026-12-31` schedules: **MISSING**.
