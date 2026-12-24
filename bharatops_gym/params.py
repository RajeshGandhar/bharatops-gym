"""Every rate, fee and delay in the simulator, with its source.

`source` is a URL that was opened on 24 December 2026, or the word "assumed".
"""

from __future__ import annotations

from typing import NamedTuple


class Param(NamedTuple):
    value: float
    unit: str
    source: str
    note: str = ""


_CLICKPOST = "https://www.clickpost.ai/blog/ecommerce-rto-statistics-india"
_RZP_PRICE = "https://razorpay.com/pricing/"
_RZP_SETTLE = "https://razorpay.com/docs/payments/settlements/"
_DLV_COD = "https://help.delhivery.com/docs/cod-remittance"
_DLV_VOL = "https://help.delhivery.com/docs/calculating-volumetric-weight"
_DLV_WEIGHT = "https://help.delhivery.com/docs/weight-reconciliation"

PARAMS: dict[str, Param] = {
    "rto_rate_cod": Param(0.3751, "share of COD orders", _CLICKPOST, "ClickPost's D2C network, FY2026. Meesho's FY25 prospectus gives 22.3% undelivered, so this is the high end"),
    "rto_rate_prepaid": Param(0.0528, "share of prepaid orders", _CLICKPOST, "same network and year"),
    "gateway_fee_pct": Param(2.0, "% of payment", _RZP_PRICE, "standard platform fee"),
    "gst_on_fee_pct": Param(18.0, "% of fee", "assumed", "the pricing page says '+ GST' without the rate"),
    "settlement_working_days": Param(2, "working days after capture", _RZP_SETTLE, "T+2, bank holidays ignored here"),
    "cod_remit_days": Param(2, "days after delivery", _DLV_COD, "'within 48 hours'"),
    "volumetric_divisor": Param(5000, "cubic cm per kg", _DLV_VOL),
    "weight_claim_days": Param(30, "days after delivery", _DLV_WEIGHT),
    "ndr_recoverable_rate": Param(0.10, "share of orders", "assumed", "first attempt fails, a later one works"),
    "rto_damaged_rate": Param(0.10, "share of returned parcels", "assumed"),
    "transit_days_min": Param(2, "days", "assumed"),
    "transit_days_spread": Param(3, "days", "assumed", "2 to 4 days in all"),
    "ndr_auto_return_days": Param(5, "days without an instruction", "assumed"),
    "weight_misbill_rate": Param(0.12, "share of delivered parcels", "assumed", "used only in the long tasks"),
    "under_declare_rate": Param(0.20, "share of parcels booked by the team", "assumed", "staff declare dead weight only, long tasks only"),
    "payment_lost_rate": Param(0.06, "share of payments", "assumed", "used only in the long tasks"),
    "cod_fault_rate": Param(0.10, "share of COD deliveries", "assumed", "missing or short, long tasks only"),
    "supplier_days": Param(3, "days", "assumed"),
}


def p(name: str) -> float:
    return PARAMS[name].value
