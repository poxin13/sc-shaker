def test_heart_rate_lives_in_the_character_part(rig):
    rig.sink.heart_rate = 88.0              # what App.reload() does to a new sink
    assert rig.sink.character.heart_rate == 88.0
    rig.send({"sc.actor.heart_rate": 61.0})
    assert rig.sink.heart_rate == 61.0


def test_reload_covers_the_new_modules():
    from shaker import app, character, ship, signals, telemetry
    order = [m.__name__ for m in app.RELOADABLE]
    for mod in (signals, ship, character):
        assert order.index(mod.__name__) < order.index(telemetry.__name__)
