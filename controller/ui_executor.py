from dataclasses import replace
from time import monotonic
from controller.coordinate_mapper import point


class MockUiExecutor:
    def __init__(self, game):
        self.game = game

    def execute(self, cmd, dispatch=None):
        if dispatch:
            return dispatch(lambda: self.execute(cmd))
        with self.game.lock:
            self._apply(cmd)

    def _apply(self, cmd):
        action = cmd.action
        game = self.game
        if action in {"start_battle", "training_camp", "mode_2v2", "friendly_battle", "play_again", "party_mode"}:
            game.reset(True)
            game.screen = "battle"
        elif action == "leave":
            game.screen = "results"
        elif action.startswith("tab_"):
            game.screen = action[4:].replace("home", "lobby")
        elif action == "select_deck":
            game.deck_number = cmd.number
        elif (action in ("ok", "back", "close") and game.screen == "results"
              or action == "back" and game.screen in {"cards", "shop", "clan", "events"}):
            game.screen = "lobby"
        game.store.update(replace(game.store.latest(), match_active=game.screen == "battle", timestamp=monotonic()))


class AdbUiExecutor:
    def __init__(self, adb, buttons):
        self.adb = adb
        self.buttons = buttons

    def target(self, cmd):
        value = self.buttons.get(cmd.action)
        if isinstance(value, dict):
            value = value.get(str(cmd.number) if cmd.number is not None else "default")
        elif cmd.number is not None:
            if not isinstance(value, list) or not 1 <= cmd.number <= len(value):
                raise ValueError("Uncalibrated UI button")
            value = value[cmd.number - 1]
        return point(value)

    def execute(self, cmd, dispatch=None):
        self.adb.tap(self.target(cmd), dispatch)
