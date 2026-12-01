"""Cost arithmetic for the per-model price table, using a stubbed table."""

import pytest

from prreview.llm import pricing
from prreview.llm.pricing import ModelPrice, UnknownModelPriceError, cost_usd


@pytest.fixture(autouse=True)
def price_table(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        pricing,
        "PRICES",
        {
            "cached": ModelPrice(input=4.0, output=20.0, cache_read=0.2),
            "uncached": ModelPrice(input=0.1, output=0.5),
        },
    )


def test_cost_adds_input_output_and_cache_reads() -> None:
    assert cost_usd("cached", 1_000_000, 1_000_000, 1_000_000) == pytest.approx(24.20)


def test_cache_reads_default_to_zero() -> None:
    assert cost_usd("cached", 500_000, 100_000) == pytest.approx(2.0 + 2.0)


def test_models_without_a_cache_price_bill_cache_reads_at_the_input_rate() -> None:
    assert cost_usd("uncached", 0, 0, 1_000_000) == pytest.approx(0.10)


def test_zero_usage_costs_nothing() -> None:
    assert cost_usd("cached", 0, 0) == 0.0


def test_cost_is_rounded_to_six_decimals() -> None:
    assert cost_usd("uncached", 1, 0) == 0.0


def test_unknown_model_error_names_the_model() -> None:
    with pytest.raises(UnknownModelPriceError, match="no-such-model"):
        cost_usd("no-such-model", 1, 1)
