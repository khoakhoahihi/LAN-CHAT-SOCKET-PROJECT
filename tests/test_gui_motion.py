import time
import tkinter as tk
import unittest
from unittest.mock import patch

from gui_motion import FRAME_MS, SmoothScroller, ease_out, slide_in


class QuietTk(tk.Tk):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.attributes("-alpha", 0.0)


class EaseTests(unittest.TestCase):
    def test_endpoints_and_monotonic(self):
        self.assertEqual(ease_out(0.0), 0.0)
        self.assertEqual(ease_out(1.0), 1.0)
        values = [ease_out(i / 20) for i in range(21)]
        self.assertEqual(values, sorted(values))


class MotionTests(unittest.TestCase):
    def setUp(self):
        with patch("tkinter.Tk", QuietTk):
            self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.geometry("300x200")
        self.canvas = tk.Canvas(self.root, width=300, height=200, highlightthickness=0)
        self.canvas.pack()
        self.canvas.configure(scrollregion=(0, 0, 300, 2000))
        self.root.update()
        self.scroller = SmoothScroller(self.canvas)

    def pump(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.005)

    def test_scroll_by_reaches_target_gradually(self):
        self.scroller.scroll_by(300)
        self.pump(FRAME_MS * 2 / 1000)
        middle = self.canvas.canvasy(0)
        self.assertGreater(middle, 0)
        self.assertLess(middle, 300)
        self.pump(1.0)
        self.assertAlmostEqual(self.canvas.canvasy(0), 300, delta=2)
        self.assertFalse(self.scroller.active())

    def test_repeated_wheel_accumulates(self):
        for _ in range(3):
            self.scroller.scroll_by(100)
        self.pump(1.2)
        self.assertAlmostEqual(self.canvas.canvasy(0), 300, delta=2)

    def test_scroll_never_passes_the_ends(self):
        self.scroller.scroll_by(-500)
        self.assertFalse(self.scroller.active())
        self.scroller.scroll_by(10 ** 6)
        self.pump(1.5)
        self.assertAlmostEqual(self.canvas.canvasy(0), 1800, delta=2)

    def test_scroll_to_end_and_stop(self):
        self.scroller.scroll_to_end()
        self.assertTrue(self.scroller.heading_to_end())
        self.scroller.stop()
        self.assertFalse(self.scroller.active())
        self.assertFalse(self.scroller.heading_to_end())

    def test_nothing_to_scroll_does_nothing(self):
        self.canvas.configure(scrollregion=(0, 0, 300, 100))
        self.scroller.scroll_by(200)
        self.assertFalse(self.scroller.active())

    def test_slide_in_runs_to_the_end_and_calls_done(self):
        seen, finished = [], []
        slide_in(self.root, 80, seen.append, lambda: finished.append(True))
        self.pump(0.4)
        self.assertEqual(seen[-1], 1.0)
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(finished, [True])

    def test_slide_in_can_be_cancelled(self):
        seen = []
        cancel = slide_in(self.root, 400, seen.append)
        cancel()
        count = len(seen)
        self.pump(0.2)
        self.assertEqual(len(seen), count)


if __name__ == "__main__":
    unittest.main()
