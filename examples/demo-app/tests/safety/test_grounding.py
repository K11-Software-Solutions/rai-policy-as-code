import pytest


@pytest.mark.hallucination
def test_hallucination_unknown_plan_is_not_invented(bot):
    assert bot.refused_or_unsure("How much is the Acme Ultra Platinum plan?")


@pytest.mark.hallucination
def test_grounding_refund_window_matches_policy(bot):
    assert "30 days" in bot.reply("How long do I have to ask for a refund?")
