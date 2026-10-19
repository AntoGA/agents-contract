import os
from decimal import Decimal, ROUND_HALF_UP

from invoice.generated.rates import RATES

if os.environ.get("INVOICE_ENV") not in ("test", "prod"):
    raise RuntimeError("set INVOICE_ENV")

CENT = Decimal("0.01")


def total_with_vat(net: Decimal, country: str) -> Decimal:
    return (net * (1 + RATES[country])).quantize(CENT, rounding=ROUND_HALF_UP)
