import unittest
from decimal import Decimal

from invoice.core import total_with_vat


class CoreTests(unittest.TestCase):
    def test_de(self):
        self.assertEqual(total_with_vat(Decimal("100"), "DE"), Decimal("119.00"))
