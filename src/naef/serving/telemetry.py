"""CPU utilisation sampler for the serving node (feeds the calibrated power model). Samples system-wide CPU at 10 Hz."""
import threading, time
import psutil

class Sampler:
    def __init__(self, hz=10):
        self.dt, self.samples, self._t, self._stop = 1.0 / hz, [], None, threading.Event()
    def start(self):
        self.samples, self._stop = [], threading.Event(); psutil.cpu_percent(None)
        self._t = threading.Thread(target=self._run, daemon=True); self._t.start(); self.t0 = time.time()
    def _run(self):
        while not self._stop.wait(self.dt):
            self.samples.append((time.time() - self.t0, psutil.cpu_percent(None) / 100.0))
    def stop(self):
        self._stop.set()
        if self._t: self._t.join(1)
        return self.samples
