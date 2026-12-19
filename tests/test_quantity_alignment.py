"""Scale, sign and small values in bilingual research answers."""

import pytest

from app.grounding import numbers, quantity_gaps


@pytest.mark.parametrize(
    "claim,raw",
    [
        ("95K个样本", "95,000 samples"),
        ("数据集含9.5万条", "95K examples"),
        ("6.7B参数", "6.7 billion parameters"),
        ("3.2M个参数", "320万参数"),
        ("共 2 千个", "Two thousand items"),
        ("误差为 −0.023", "error: -2.3e-2"),
        ("取值 1.0e−13", "value 0.0000000000001"),
        ("得分 −2.5%", "score: -2.5 percent"),
        ("耗时 0.5ms", "0.5 ms"),
        ("范围为8至10", "8-10"),
    ],
)
def test_equivalent_counts(claim, raw):
    assert not quantity_gaps(claim, [{"text": raw}])


@pytest.mark.parametrize(
    "claim,raw",
    [
        ("95K个样本", "95 samples"),
        ("95个样本", "95K examples"),
        ("6.7B个参数", "6.7 million parameters"),
        ("变化幅度为0.5", "−0.5"),
        ("偏差为−0.5", "+0.5"),
        ("变化为2.5%", "-2.5 percent"),
        ("取值为 1.0e−13", "1.0e-14"),
        ("取值为 0", "1.0e-13"),
        ("学生有20万个", "20 km"),
        ("10B个", "10 bytes"),
    ],
)
def test_changing_scale_or_sign_withholds_claim(claim, raw):
    assert quantity_gaps(claim, [{"text": raw}])


def test_numbers_are_not_rounded_to_binary_floats():
    assert numbers("0.1")[0][0] * 10 == 1
    assert numbers("1e+1234")[0][0].is_finite()
    assert numbers("0.0000000000002")[0][0] != numbers("0.0000000000001")[0][0]
