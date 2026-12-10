from decimal import Decimal

from v17 import labor_cost
from v23 import QuoteRules


def test_labor_per_panel_and_inclusive_threshold():
    rules = QuoteRules(laborMode='perPanel', labor=100, laborSmallMax=6, laborSmallRate=120)
    assert labor_cost(rules, 4, 'Laje') == Decimal('480.00')
    assert labor_cost(rules, 6, 'Laje') == Decimal('720.00')
    assert labor_cost(rules, 7, 'Laje') == Decimal('700.00')
    assert labor_cost(rules, 10, 'Laje') == Decimal('1000.00')


def test_roof_surcharge_and_legacy_fixed_value():
    rules = QuoteRules(laborMode='perPanel', labor=100, roofLaborPct={'Cerâmico': 15})
    assert labor_cost(rules, 10, 'Cerâmico') == Decimal('1150.00')
    assert labor_cost(rules, 10, 'Laje') == Decimal('1000.00')
    assert labor_cost(QuoteRules(labor=500), 10, 'Laje') == Decimal('500.00')


def test_percentage_per_panel_below_threshold():
    rules = QuoteRules(laborMode='perPanel', labor=100, laborSmallBelow=6, laborSmallPct=20)
    assert labor_cost(rules, 5, 'Laje') == Decimal('600.00')
    assert labor_cost(rules, 6, 'Laje') == Decimal('600.00')
    assert labor_cost(rules, 7, 'Laje') == Decimal('700.00')
    assert labor_cost(rules, 0, 'Laje') == Decimal('0.00')
    assert labor_cost(rules, 1, 'Laje') == Decimal('120.00')
    rules.labor=150
    assert labor_cost(rules, 5, 'Laje') == Decimal('900.00')
