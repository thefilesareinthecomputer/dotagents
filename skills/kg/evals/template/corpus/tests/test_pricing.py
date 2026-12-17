from ferryline.pricing import fare_for, surge_multiplier


def test_surge_starts_at_eighty_percent():
    assert surge_multiplier(80, 100) == 1.25


def test_child_fare_is_half():
    assert fare_for(0, 100, child=True) == 6.25
