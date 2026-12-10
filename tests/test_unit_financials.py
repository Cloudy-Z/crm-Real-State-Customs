from decimal import Decimal
import unittest

from real_estate_crm_customs.unit_financials import UnitFinancialError, calculate_unit_financials


class UnitFinancialTests(unittest.TestCase):
    def test_net_over_formula(self):
        values = calculate_unit_financials(
            paid=100,
            over_price=50,
            remaining=1000,
            over_is_gross=False,
        )
        self.assertEqual(values["over_net"], Decimal("50.00"))
        self.assertEqual(values["total_price_net"], Decimal("1150.00"))
        self.assertEqual(values["property_tax"], Decimal("2.50"))
        self.assertEqual(values["commission"], Decimal("28.75"))
        self.assertEqual(values["total_gross"], Decimal("1181.25"))
        self.assertEqual(values["down_payment"], Decimal("181.25"))
        self.assertEqual(values["total_at_contract"], Decimal("1100.00"))
        self.assertEqual(values["over_gross"], Decimal("81.25"))
        self.assertEqual(values["total_selling_price"], Decimal("1181.25"))

    def test_gross_over_is_reversed_to_net(self):
        values = calculate_unit_financials(
            paid=100,
            over_price=81.25,
            remaining=1000,
            over_is_gross=True,
        )
        self.assertEqual(values["over_net"], Decimal("50.00"))
        self.assertEqual(values["property_tax"], Decimal("2.50"))
        self.assertEqual(values["commission"], Decimal("28.75"))
        self.assertEqual(values["total_gross"], Decimal("1181.25"))
        self.assertEqual(
            values["total_gross"],
            values["paid"] + values["remaining"] + values["over_price"],
        )

    def test_negative_input_is_rejected(self):
        with self.assertRaises(UnitFinancialError):
            calculate_unit_financials(paid=-1)

    def test_paid_maintenance_is_included_exactly_once(self):
        values = calculate_unit_financials(paid=100, over_price=50, remaining=1000,
            maintenance_included=True, paid_maintenance=20, remaining_maintenance=70)
        self.assertEqual(values["total_maintenance"], Decimal("90.00"))
        self.assertEqual(values["down_payment"], Decimal("201.25"))
        self.assertEqual(values["total_selling_price"], Decimal("1201.25"))
        self.assertEqual(values["total_gross"], values["total_selling_price"])
        self.assertEqual(values["total_at_contract"], Decimal("1100.00"))
        self.assertEqual(values["total_price_net"], Decimal("1150.00"))

    def test_remaining_maintenance_is_never_added_to_actual(self):
        a = calculate_unit_financials(over_price=100, maintenance_included=True,
                                     paid_maintenance=10, remaining_maintenance=500)
        b = calculate_unit_financials(over_price=100, maintenance_included=True,
                                     paid_maintenance=10, remaining_maintenance=0)
        self.assertEqual(a["total_selling_price"], b["total_selling_price"])
        excluded = calculate_unit_financials(over_price=100, maintenance_included="0", paid_maintenance=10)
        self.assertEqual(excluded["total_selling_price"], Decimal("102.50"))

    def test_over_type_wins_but_historical_gross_flag_still_works(self):
        inputs = dict(paid=100, over_price=81.25, remaining=1000)
        self.assertEqual(calculate_unit_financials(**inputs, over_type="Gross"),
                         calculate_unit_financials(**inputs, over_is_gross="1"))
        net = calculate_unit_financials(**inputs, over_type="Net", over_is_gross=True)
        self.assertEqual(net["over_net"], Decimal("81.25"))

    def test_blank_sale_is_unknown_even_with_paid_maintenance(self):
        values = calculate_unit_financials(maintenance_included=True, paid_maintenance=10)
        for field in ("paid", "remaining", "over_price", "total_gross", "total_selling_price", "down_payment", "total_at_contract"):
            self.assertIsNone(values[field], field)
        self.assertEqual(values["total_maintenance"], Decimal("10.00"))
        self.assertEqual(calculate_unit_financials(over_price=0)["total_gross"], Decimal("0.00"))

    def test_nan_infinity_invalid_and_negative_inputs_are_rejected(self):
        for field in ("paid", "over_price", "remaining", "paid_maintenance", "remaining_maintenance"):
            for value in ("NaN", "Infinity", "-Infinity", "oops", -0.01, "1e999999"):
                with self.subTest(field=field, value=value), self.assertRaises(UnitFinancialError):
                    calculate_unit_financials(**{field: value})
        for inputs in ({"over_type": "Unknown"}, {"over_is_gross": "false"},
                       {"maintenance_included": "yes"}, {"precision": 9}):
            with self.subTest(inputs=inputs), self.assertRaises(UnitFinancialError):
                calculate_unit_financials(**inputs)

    def test_half_up_rounding_reconciles_contract_down_and_actual(self):
        values = calculate_unit_financials(paid="10.005", over_price="20.005", remaining="5.005",
            paid_maintenance="2.005", remaining_maintenance="3.005", maintenance_included=True)
        self.assertEqual(values["paid"], Decimal("10.01"))
        self.assertEqual(values["paid_maintenance"], Decimal("2.01"))
        self.assertEqual(values["total_at_contract"], values["paid"] + values["remaining"])
        self.assertEqual(values["down_payment"], values["paid"] + values["over_gross"] + values["paid_maintenance"])
        self.assertEqual(values["total_selling_price"], values["down_payment"] + values["remaining"])

    def test_impossible_gross_over_is_rejected(self):
        with self.assertRaises(UnitFinancialError):
            calculate_unit_financials(
                paid=100,
                over_price=1,
                remaining=1000,
                over_is_gross=True,
            )

    def test_gross_rounding_boundary_reconciles_displayed_components(self):
        values = calculate_unit_financials(
            paid=0.01,
            over_price=0.19,
            remaining=0,
            over_is_gross=True,
        )
        self.assertEqual(values["over_gross"], Decimal("0.19"))
        self.assertEqual(values["total_selling_price"], Decimal("0.20"))
        self.assertEqual(
            values["total_price_net"],
            values["paid"] + values["over_net"] + values["remaining"],
        )
        self.assertEqual(
            values["total_gross"],
            values["paid"]
            + values["over_net"]
            + values["property_tax"]
            + values["commission"]
            + values["remaining"],
        )


if __name__ == "__main__":
    unittest.main()
