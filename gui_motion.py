import time
import tkinter as tk
from collections.abc import Callable

FRAME_MS = 16
SMOOTH_FACTOR = 0.28
SNAP_PX = 1.5


def ease_out(progress: float) -> float:
    return 1.0 - (1.0 - progress) ** 3


def slide_in(widget: tk.Misc, duration_ms: int, step: Callable[[float], None], done: Callable[[], None] | None = None) -> Callable[[], None]:
    start = time.monotonic()
    job: list[str | None] = [None]

    def tick() -> None:
        job[0] = None
        try:
            progress = min((time.monotonic() - start) * 1000.0 / duration_ms, 1.0)
            step(ease_out(progress))
            if progress < 1.0:
                job[0] = widget.after(FRAME_MS, tick)
            elif done is not None:
                done()
        except tk.TclError:
            return

    def cancel() -> None:
        if job[0] is not None:
            try:
                widget.after_cancel(job[0])
            except tk.TclError:
                pass
            job[0] = None

    tick()
    return cancel


class SmoothScroller:
    def __init__(self, canvas: tk.Canvas) -> None:
        self.canvas = canvas
        self._target: float | None = None
        self._job: str | None = None
        self._to_end = False

    def _region(self) -> tuple[float, float]:
        try:
            region = [float(value) for value in str(self.canvas.cget("scrollregion")).split()]
        except (tk.TclError, ValueError):
            return 0.0, 0.0
        if len(region) != 4:
            return 0.0, 0.0
        total = region[3] - region[1]
        return total, max(0.0, total - self.canvas.winfo_height())

    def _position(self) -> float:
        return float(self.canvas.canvasy(0))

    def active(self) -> bool:
        return self._job is not None

    def heading_to_end(self) -> bool:
        return self._to_end and self._job is not None

    def scroll_by(self, pixels: float) -> None:
        total, limit = self._region()
        if total <= 0 or limit <= 0:
            return
        self._to_end = False
        base = self._target if self._target is not None else self._position()
        self._target = min(max(base + pixels, 0.0), limit)
        if abs(self._target - self._position()) <= SNAP_PX:
            self._target = None
            return
        self._start()

    def scroll_to_end(self) -> None:
        total, limit = self._region()
        if total <= 0:
            return
        self._target = limit
        self._to_end = True
        self._start()

    def stop(self) -> None:
        if self._job is not None:
            try:
                self.canvas.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None
        self._target = None
        self._to_end = False

    def _start(self) -> None:
        if self._job is None:
            self._job = self.canvas.after(FRAME_MS, self._tick)

    def _tick(self) -> None:
        self._job = None
        try:
            total, limit = self._region()
            if self._target is None or total <= 0:
                return
            target = min(self._target, limit)
            current = self._position()
            distance = target - current
            if abs(distance) <= SNAP_PX:
                self.canvas.yview_moveto(target / total)
                self._target = None
                return
            step = distance * SMOOTH_FACTOR
            if abs(step) < 1.0:
                step = 1.0 if distance > 0 else -1.0
            self.canvas.yview_moveto((current + step) / total)
            self._job = self.canvas.after(FRAME_MS, self._tick)
        except tk.TclError:
            self._target = None
