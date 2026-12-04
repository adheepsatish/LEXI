from types import SimpleNamespace
from queue import Queue
import re

import pytest

from controller.adb_executor import AdbExecutor
from controller.coordinate_mapper import PhoneCalibration
from controller.ui_executor import AdbUiExecutor
from core.schemas import Command, UiCommand, Card

PROFILE = dict(serial="fixed", natural_size=[101,201], orientation=1,
               slots=[[.1,.9],[.3,.9],[.5,.9],[.7,.9]], arena_rect=[.1,.2,.9,.8])


class Shell:
    def __init__(self):
        self.writes = []
        self.lines = Queue()
        self.stdin = self
        self.stdout = self

    def __iter__(self):
        return iter(self.lines.get, None)

    def write(self, line):
        self.writes.append(line.split(";")[0])
        token = re.search(r"echo (\w+)-", line)[1]
        self.lines.put(token + "-0\n")

    def flush(self):
        pass

    def close(self):
        pass

    def kill(self):
        self.lines.put(None)

    def poll(self):
        return None

    def wait(self, timeout):
        return 0


def test_persistent_shell_checks_before_each_input():
    queries, shells = [], []
    def run(args, **kwargs):
        assert args[:3] == ["adb","-s","fixed"]
        queries.append(args[-1])
        return SimpleNamespace(stdout="Physical size: 101x201" if args[-1]=="size" else "SurfaceOrientation: 1")
    def popen(*args, **kwargs):
        shell = Shell()
        shells.append(shell)
        return shell
    adb = AdbExecutor(PhoneCalibration.from_dict(PROFILE), {"middle":[.5,.5]},run,popen)
    adb.deploy(Command("card","middle",0),Card("card",2,3))
    ui = AdbUiExecutor(adb, {"select_deck":[None,[1,0]],"back":None})
    ui.execute(UiCommand("select_deck",2,0))
    assert queries == ["size","input"] * 3
    assert len(shells) == 1
    assert shells[0].writes == ["input tap 60 90","input tap 100 50","input tap 200 0"]
    with pytest.raises(ValueError):
        ui.execute(UiCommand("back",None,0))
    adb.close()


@pytest.mark.parametrize("report,orientation",[("Physical size: 100x100","1"),("Physical size: 101x201","0"),
                                             ("Physical size: 101x201","unknown")])
def test_geometry_refusal(report, orientation):
    def run(args, **kwargs):
        return SimpleNamespace(stdout=report if args[-1]=="size" else "SurfaceOrientation: " + orientation)
    adb = AdbExecutor(PhoneCalibration.from_dict(PROFILE), {}, run, lambda *a,**k: pytest.fail("unexpected input"))
    with pytest.raises(ValueError):
        adb.tap([.5,.5])


def test_optional_button_needs_separate_default_calibration():
    ui = AdbUiExecutor(None, {"open_chest": {"default": [.5,.6], "2": [.3,.4]}})
    assert ui.target(UiCommand("open_chest", None, 0)) == (.5,.6)
    assert ui.target(UiCommand("open_chest", 2, 0)) == (.3,.4)
    with pytest.raises(ValueError):
        ui.target(UiCommand("open_chest", 3, 0))


@pytest.mark.parametrize("bad",[{"slots":[None]*4},{"orientation":-1},{"serial":""},{"arena_rect":[0,0,2,2]}])
def test_calibration_refusal(bad):
    with pytest.raises(ValueError):
        PhoneCalibration.from_dict(PROFILE | bad)
