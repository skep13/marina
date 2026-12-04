from process.llm_funcs import fresh


def chat(*hers):
    out = []
    for h in hers:
        out += [{"role": "user", "content": "mm"}, {"role": "assistant", "content": h}]
    return out


def test_after_only_reacting_she_is_asked_to_carry_it():
    history = chat("ha, classic.", "ugh, that's rough.", "*snorts* of course it did.")
    assert "carry it forward" in fresh.steer(history, "yeah")


def test_not_when_they_asked_her_something():
    history = chat("ha, classic.", "ugh, that's rough.", "of course it did.")
    assert fresh.steer(history, "what are you up to?") == ""


def test_a_recent_question_is_enough():
    history = chat("ha, classic.", "wait, which one? *tilts head*", "of course it did.")
    assert fresh.steer(history, "yeah") == ""


def test_question_after_question_is_reined_in():
    history = chat("oh nice. how did it go?", "and then what happened?")
    assert "don't ask anything" in fresh.steer(history, "it was fine")


LONG = ("*leans back* That is so infuriating, honestly. You go all that way hoping they "
        "will actually help and they just poke at it for ten minutes and send you home "
        "worse than before. I'd be furious. I hope you at least get to rest properly "
        "tonight and nobody bothers you, because you really deserve a quiet evening after that.")


def test_questions_mid_reply_count_too():
    history = chat("ha, really? that's wild... anyway", "wait, which one? no idea...")
    assert "don't ask anything" in fresh.steer(history, "yeah")


def test_several_questions_in_one_reply_is_enough():
    history = chat("ha, classic.", "wait what? which one? and when?...")
    assert "don't ask anything" in fresh.steer(history, "yeah")


def test_a_run_of_long_replies_asks_for_a_short_one():
    note = fresh.steer(chat("ok.", LONG, LONG), "yeah")
    assert "Keep this one short" in note


def test_actions_dont_make_a_reply_long():
    padded = "*" + "she sighs and looks out of the window for a long moment " * 6 + "* yeah, fair."
    assert not fresh.is_long(padded)
    assert fresh.questions("*wonders why?* fine.") == 0
    assert fresh.questions("really?! no way??") == 2
