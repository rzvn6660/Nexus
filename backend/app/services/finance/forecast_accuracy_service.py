"""Forecast Accuracy & Model Quality Evaluation Service (Phase 4D).

Computes rigorous statistical forecast quality metrics:
- Mean Absolute Error (MAE)
- Root Mean Squared Error (RMSE)
- Weighted Absolute Percentage Error (WAPE)
- Mean Absolute Percentage Error (MAPE) — protected against zero denominators
- Forecast Bias (Mean Error tracking systematic over/under-forecasting)
- Directional Accuracy (trend change fidelity)
- Safe handling of sample size sufficiency (N >= 3 threshold)
"""

import math
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance.governance import (
    FinanceForecastAccuracyEvaluation,
    FinanceForecastActualVariance,
)


class ForecastAccuracyService:
    """Service evaluating statistical quality and accuracy of financial forecasting models."""

    MIN_OBSERVATION_THRESHOLD = 3   # Minimum periods required for statistical baseline

    @classmethod
    def _to_decimal(cls, val: Any) -> Optional[Decimal]:
        """Safely convert any numeric/string scalar to Decimal without float binary representation corruption."""
        if val is None:
            return None
        if isinstance(val, Decimal):
            if val.is_nan() or val.is_infinite():
                return None
            return val
        if isinstance(val, (float, int, str)):
            try:
                d = Decimal(str(val))
                if d.is_nan() or d.is_infinite():
                    return None
                return d
            except Exception:
                return None
        try:
            d = Decimal(str(val))
            if d.is_nan() or d.is_infinite():
                return None
            return d
        except Exception:
            return None

    @classmethod
    def evaluate_forecast_accuracy(
        cls,
        db: Session,
        business_id: str,
        forecast_type: str,
        evaluation_period_start: date,
        evaluation_period_end: date,
        observations: Optional[List[Tuple[Any, Any]]] = None,
        persist: bool = True,
    ) -> FinanceForecastAccuracyEvaluation:
        """Calculate statistical accuracy metrics given pairs of (forecast, actual) observations.

        If observations are not provided directly, queries recorded `FinanceForecastActualVariance`
        records for the specified business and period range.
        """
        excluded_count = 0
        cleaned_pairs: List[Tuple[Decimal, Decimal]] = []

        if observations is not None:
            raw_pairs = observations
        else:
            # Fetch from recorded forecast variances
            stmt = select(
                FinanceForecastActualVariance.forecast_amount,
                FinanceForecastActualVariance.actual_amount,
            ).where(
                FinanceForecastActualVariance.business_id == business_id,
                FinanceForecastActualVariance.period_start >= evaluation_period_start,
                FinanceForecastActualVariance.period_end <= evaluation_period_end,
            )
            raw_pairs = [
                (r[0], r[1]) for r in db.execute(stmt).all()
            ]

        # Clean and validate pairs
        for f_amt, a_amt in raw_pairs:
            f_dec = cls._to_decimal(f_amt)
            a_dec = cls._to_decimal(a_amt)
            if f_dec is None or a_dec is None:
                excluded_count += 1
                continue
            cleaned_pairs.append((f_dec, a_dec))

        n = len(cleaned_pairs)
        known_limitations: List[str] = [
            "Evaluated on local-first ledger data with ₹0 cloud AI dependencies.",
            "Synthetic demonstration fixture data does not establish real-world predictive validity.",
        ]

        # Check sample sufficiency
        if n < cls.MIN_OBSERVATION_THRESHOLD:
            eval_record = FinanceForecastAccuracyEvaluation(
                id=str(uuid4()),
                business_id=business_id,
                forecast_type=forecast_type,
                evaluation_period_start=evaluation_period_start,
                evaluation_period_end=evaluation_period_end,
                observation_count=n,
                excluded_count=excluded_count,
                mae=None,
                rmse=None,
                wape=None,
                mape=None,
                forecast_bias=None,
                directional_accuracy=None,
                data_sufficiency="INSUFFICIENT",
                formula_metadata={
                    "notice": f"Sample size (N={n}) is below minimum threshold (N={cls.MIN_OBSERVATION_THRESHOLD}). Statistical accuracy cannot be reliably established."
                },
                known_limitations=known_limitations + [
                    f"Insufficient historical observation count (N={n} < {cls.MIN_OBSERVATION_THRESHOLD})."
                ],
            )
            if persist:
                db.add(eval_record)
                db.flush()
            return eval_record

        # 1. MAE = (1/N) * sum(|actual - forecast|)
        abs_errors: List[Decimal] = [abs(a - f) for f, a in cleaned_pairs]
        sum_abs_errors: Decimal = sum(abs_errors, Decimal("0.0000"))
        mae_val: Decimal = (sum_abs_errors / Decimal(n)).quantize(Decimal("0.0001"))

        # 2. RMSE = sqrt((1/N) * sum((actual - forecast)^2))
        squared_errors: List[Decimal] = [(a - f) ** 2 for f, a in cleaned_pairs]
        sum_squared_errors: Decimal = sum(squared_errors, Decimal("0.0000"))
        mean_sq: Decimal = sum_squared_errors / Decimal(n)
        rmse_val: Decimal = Decimal(str(math.sqrt(float(mean_sq)))).quantize(Decimal("0.0001"))

        # 3. WAPE = sum(|actual - forecast|) / sum(|actual|)
        actual_abs_list: List[Decimal] = [abs(a) for _, a in cleaned_pairs]
        sum_actuals: Decimal = sum(actual_abs_list, Decimal("0.0000"))
        wape_val: Optional[Decimal] = None
        if sum_actuals > Decimal("0.0000"):
            wape_val = ((sum_abs_errors / sum_actuals) * Decimal("100.00")).quantize(Decimal("0.0001"))
        else:
            known_limitations.append("Sum of actuals is zero; WAPE denominator is zero.")

        # 4. MAPE = (1/N) * sum(|(actual - forecast) / actual|) * 100%
        # Strictly protected against zero actuals
        has_zero_actual = any(a == Decimal("0.0000") for _, a in cleaned_pairs)
        mape_val: Optional[Decimal] = None
        mape_formula_note: str
        if has_zero_actual:
            mape_val = None
            mape_formula_note = "MAPE mathematically undefined (sample contains one or more zero actuals). Use WAPE or MAE."
            known_limitations.append("MAPE omitted: Zero actual observation present in evaluation window.")
        else:
            pct_errors: List[Decimal] = [abs((a - f) / a) for f, a in cleaned_pairs]
            sum_pct_errors: Decimal = sum(pct_errors, Decimal("0.0000"))
            mape_val = ((sum_pct_errors / Decimal(n)) * Decimal("100.00")).quantize(Decimal("0.0001"))
            mape_formula_note = "MAPE = (1/N) * sum(|(actual - forecast) / actual|) * 100%"

        # 5. Forecast Bias = (1/N) * sum(forecast - actual)
        # Positive bias = systematic over-forecasting; Negative bias = systematic under-forecasting
        bias_errors: List[Decimal] = [(f - a) for f, a in cleaned_pairs]
        sum_bias_errors: Decimal = sum(bias_errors, Decimal("0.0000"))
        bias_val: Decimal = (sum_bias_errors / Decimal(n)).quantize(Decimal("0.0001"))

        # 6. Directional Accuracy
        # Checks whether the period-over-period direction of change in forecast matches actual
        dir_acc_val: Optional[Decimal] = None
        if n >= 2:
            directional_matches = 0
            for i in range(1, n):
                f_delta = cleaned_pairs[i][0] - cleaned_pairs[i - 1][0]
                a_delta = cleaned_pairs[i][1] - cleaned_pairs[i - 1][1]
                if (f_delta >= Decimal("0.0000") and a_delta >= Decimal("0.0000")) or (
                    f_delta <= Decimal("0.0000") and a_delta <= Decimal("0.0000")
                ):
                    directional_matches += 1
            dir_acc_val = (
                (Decimal(directional_matches) / Decimal(n - 1)) * Decimal("100.00")
            ).quantize(Decimal("0.0001"))

        sufficiency_status = "SUFFICIENT" if n >= 5 else "LOW_SAMPLE"
        if sufficiency_status == "LOW_SAMPLE":
            known_limitations.append("Low sample size (3 <= N < 5): Interpret accuracy metrics with caution.")

        formula_meta = {
            "mae_formula": "MAE = (1/N) * sum(|actual_i - forecast_i|)",
            "rmse_formula": "RMSE = sqrt((1/N) * sum((actual_i - forecast_i)^2))",
            "wape_formula": "WAPE = sum(|actual_i - forecast_i|) / sum(|actual_i|)",
            "mape_formula": mape_formula_note,
            "bias_formula": "Forecast Bias = (1/N) * sum(forecast_i - actual_i)",
            "directional_accuracy_formula": "Directional Accuracy = matches(sign(delta_forecast) == sign(delta_actual)) / (N - 1)",
        }

        eval_record = FinanceForecastAccuracyEvaluation(
            id=str(uuid4()),
            business_id=business_id,
            forecast_type=forecast_type,
            evaluation_period_start=evaluation_period_start,
            evaluation_period_end=evaluation_period_end,
            observation_count=n,
            excluded_count=excluded_count,
            mae=mae_val,
            rmse=rmse_val,
            wape=wape_val,
            mape=mape_val,
            forecast_bias=bias_val,
            directional_accuracy=dir_acc_val,
            data_sufficiency=sufficiency_status,
            formula_metadata=formula_meta,
            known_limitations=known_limitations,
        )
        if persist:
            db.add(eval_record)
            db.flush()
        return eval_record

    @classmethod
    def get_latest_accuracy_evaluation(
        cls,
        db: Session,
        business_id: str,
        forecast_type: str,
    ) -> Optional[FinanceForecastAccuracyEvaluation]:
        """Fetch the most recent accuracy scorecard for a forecast type."""
        stmt = (
            select(FinanceForecastAccuracyEvaluation)
            .where(
                FinanceForecastAccuracyEvaluation.business_id == business_id,
                FinanceForecastAccuracyEvaluation.forecast_type == forecast_type,
            )
            .order_by(FinanceForecastAccuracyEvaluation.created_at.desc())
        )
        return db.execute(stmt).scalars().first()
