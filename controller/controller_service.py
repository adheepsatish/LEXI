from queue import Empty
from threading import Event, Thread
from time import monotonic
from core.metrics import elapsed_ms
from core.schemas import ActionResult, UiCommand
from controller.decision_engine import verify_slot
from controller.validator import validate

CANCELLED = "Cancelled by emergency pause"


class RefusedInput(Exception):
    pass


class ControllerService:
    def __init__(self, queue, store, executor, ui, screen, cfg, cards, zones, actions, publish):
        self.queue, self.store = queue, store
        self.executor, self.ui, self.screen = executor, ui, screen
        self.cfg, self.cards, self.zones, self.actions = cfg, cards, zones, actions
        self.publish = publish
        self.closed = Event()

    def result(self, cmd, status, reason, latency=None):
        self.publish(ActionResult(cmd, status, reason, elapsed_ms(cmd.timestamp) if latency is None else latency))

    def pause(self):
        for cmd in self.queue.pause():
            self.result(cmd, "rejected", CANCELLED)

    def process(self, cmd, epoch):
        def check():
            if self.queue.paused or epoch != self.queue.epoch:
                raise RefusedInput(CANCELLED)
            state = self.store.latest()
            error = validate(cmd, state, self.screen(), self.cfg, self.cards, self.zones, self.actions)
            if error:
                raise RefusedInput(error)
            return state

        sends = []
        card = None
        def dispatch(write):
            # Geometry queries and shell acknowledgement waits happen outside this lock.
            with self.queue.lock:
                latest = check()
                if card and card not in latest.hand:
                    raise RefusedInput("Hand slot changed before dispatch")
                sends.append(monotonic())
                write()

        try:
            state = check()
            if isinstance(cmd, UiCommand):
                self.ui.execute(cmd, dispatch)
                self.result(cmd, "confirmed", "UI action executed")
                return
            card = next(c for c in state.hand if c.name == cmd.card)
            self.executor.deploy(cmd, card, dispatch)
            latency = round((sends[0] - cmd.timestamp) * 1000, 2)
            self.result(cmd, "dispatched", "Input dispatched", latency)
        except (RefusedInput, ValueError) as exc:
            if sends:
                self.pause()
            self.result(cmd, "unconfirmed" if sends else "rejected", str(exc))
            return
        if verify_slot(self.store, sends[-1], card, self.cfg.verification_timeout_s):
            self.result(cmd, "confirmed", "Slot changed", latency)
        else:
            self.pause()
            self.result(cmd, "unconfirmed", "Slot change unverified. Reconcile before resuming.", latency)

    def run(self):
        while not self.closed.is_set():
            try:
                cmd, epoch = self.queue.take(0.05)
            except Empty:
                continue
            try:
                self.process(cmd, epoch)
            except Exception as exc:
                self.pause()
                self.result(cmd, "unconfirmed", str(exc))

    def start(self):
        self.thread = Thread(target=self.run, name="controller", daemon=True)
        self.thread.start()

    def stop(self):
        self.pause()
        self.closed.set()
        self.thread.join()
