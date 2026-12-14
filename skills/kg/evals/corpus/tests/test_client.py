from relay.client import delay_for


def test_delay_doubles():
    assert delay_for(1) == 2


def test_delay_is_capped():
    assert delay_for(10) == 30
