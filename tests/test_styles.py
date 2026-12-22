from autopilot import config, content, export, styles


def items():
    return content.load_all()


def test_every_style_in_plan_is_known():
    for topic, plan in config.brand()["style_plan"].items():
        assert topic in config.brand()["topics"]
        assert set(plan) <= set(styles.STYLES)


def test_every_item_gets_a_valid_style_and_segments():
    for item in items():
        style = styles.pick_style(item)
        assert style in styles.STYLES
        segs = styles.segments(item, style, "cta line")
        assert segs[-1].kind == "outro"
        assert any(s.speak for s in segs)


def test_number_style_only_when_a_number_exists():
    for item in items():
        if styles.pick_style(item) == "number":
            assert styles.hero_number(item)


def test_tf_has_countdown_then_reveal():
    item = next(i for i in items() if styles.pick_style(i) == "tf")
    kinds = [s.kind for s in styles.segments(item, "tf", "x")]
    assert kinds[:5] == ["tf_q", "count", "count", "count", "reveal"]


def test_rollout_order_is_a_permutation_and_mixes_topics():
    all_items = items()
    order = export.rollout_order(all_items)
    assert sorted(i.id for i in order) == sorted(i.id for i in all_items)
    assert len({i.topic for i in order[:10]}) >= 3
