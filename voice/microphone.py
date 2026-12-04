from collections import deque
from dataclasses import dataclass
from threading import Condition
from time import monotonic


@dataclass(frozen=True)
class AudioBlock:
    data: bytes
    end_s: float
    sequence: int


class Microphone:
    """PortAudio callback only copies into a bounded, latest-audio buffer."""
    def __init__(self, device=None, capacity=12):
        self.device = device
        self.blocks = deque(maxlen=capacity)
        self.ready = Condition()
        self.sequence = 0
        self.stream = None

    def _capture(self, data, frames, timing, status):
        # Convert the PortAudio clock to the same monotonic domain as the controller.
        arrival = monotonic()
        if timing.inputBufferAdcTime > 0 and timing.currentTime > 0:
            end_s = min(arrival, arrival + timing.inputBufferAdcTime + frames / 16000 - timing.currentTime)
        else:
            end_s = arrival  # Some PortAudio hosts do not expose an ADC timestamp.
        with self.ready:
            self.sequence += 2 if status.input_overflow else 1
            self.blocks.append(AudioBlock(bytes(data), end_s, self.sequence))
            self.ready.notify()

    def start(self):
        import sounddevice as sd
        self.stream = sd.RawInputStream(device=self.device, samplerate=16000, channels=1,
                                        dtype="int16", blocksize=800, callback=self._capture)
        self.stream.start()

    def read(self, timeout=.1):
        with self.ready:
            if self.ready.wait_for(lambda: self.blocks, timeout):
                return self.blocks.popleft()
            if self.stream is not None and not self.stream.active:
                raise OSError("Microphone stopped delivering audio")

    def close(self):
        if self.stream is not None:
            self.stream.close()
            self.stream = None
