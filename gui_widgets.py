from __future__ import annotations

import math
import tkinter as tk
from collections.abc import Callable
from tkinter import font as tkfont

from gui_shapes import draw_avatar, draw_circle, draw_presence_dot, draw_rounded, draw_rounded_border
from gui_motion import slide_in
from gui_style import LIGHT, SP_LG, SP_MD, SP_SM, STATUS_COLORS, Fonts, truncate_text

SCROLL_W = 10
MIN_THUMB = 24
THUMB_INSET = 2
FIELD_INSET = 2
MIN_ENTRY_WIDTH = 40
MIN_BUTTON_WIDTH = 60
SEGMENT_WIDTH = 42
PICKER_HEIGHT = 44
PICKER_PADDING = 5
TOAST_WIDTH = 370
TOAST_HEIGHT = 78
TOAST_AVATAR = 46
TOAST_MS = 5000
TOAST_SLIDE_MS = 220
SPLIT_W = 5
CARET_BLINK_MS = 530
TOAST_RADIUS = 18

IconPainter = Callable[[tk.Canvas, int, int, str, str], None]


def paint_plus(canvas: tk.Canvas, cx: int, cy: int, color: str, fill: str) -> None:
    canvas.create_line(cx - 6, cy, cx + 6, cy, fill=color, width=2, capstyle="round")
    canvas.create_line(cx, cy - 6, cx, cy + 6, fill=color, width=2, capstyle="round")


def paint_send(canvas: tk.Canvas, cx: int, cy: int, color: str, fill: str) -> None:
    points = (cx - 6, cy - 6, cx + 7, cy, cx - 6, cy + 6, cx - 3, cy)
    canvas.create_polygon(points, fill=color, outline=color, width=1, joinstyle="round")


def paint_search(canvas: tk.Canvas, cx: int, cy: int, color: str, fill: str) -> None:
    canvas.create_oval(cx - 5, cy - 5, cx + 3, cy + 3, outline=color, width=1.6)
    canvas.create_line(cx + 2, cy + 2, cx + 6, cy + 6, fill=color, width=1.8, capstyle="round")


def paint_moon(canvas: tk.Canvas, cx: int, cy: int, color: str, fill: str) -> None:
    draw_circle(canvas, cx - 6, cy - 6, 12, color)
    draw_circle(canvas, cx - 2, cy - 8, 11, fill)


def paint_file(canvas: tk.Canvas, cx: int, cy: int, color: str, fill: str) -> None:
    outline = (cx - 5, cy - 7, cx + 2, cy - 7, cx + 6, cy - 3, cx + 6, cy + 7, cx - 5, cy + 7)
    canvas.create_polygon(outline, fill="", outline=color, width=1.6, joinstyle="round")
    canvas.create_line(cx + 2, cy - 7, cx + 2, cy - 3, cx + 6, cy - 3, fill=color, width=1.6, joinstyle="round")


def paint_close(canvas: tk.Canvas, cx: int, cy: int, color: str, fill: str) -> None:
    canvas.create_line(cx - 5, cy - 5, cx + 5, cy + 5, fill=color, width=2, capstyle="round")
    canvas.create_line(cx - 5, cy + 5, cx + 5, cy - 5, fill=color, width=2, capstyle="round")


def paint_snowflake(canvas: tk.Canvas, cx: int, cy: int, color: str, fill: str) -> None:
    for arm in range(3):
        angle = arm * math.pi / 3
        dx, dy = 8 * math.cos(angle), 8 * math.sin(angle)
        canvas.create_line(cx - dx, cy - dy, cx + dx, cy + dy, fill=color, width=1.6, capstyle="round")


def paint_info(canvas: tk.Canvas, cx: int, cy: int, color: str, fill: str) -> None:
    canvas.create_oval(cx - 8, cy - 8, cx + 8, cy + 8, outline=color, width=1.6)
    canvas.create_line(cx, cy - 1, cx, cy + 4, fill=color, width=2, capstyle="round")
    canvas.create_line(cx, cy - 4, cx, cy - 3, fill=color, width=2, capstyle="round")


RAY_DIRECTIONS = ((0, -1), (0, 1), (-1, 0), (1, 0), (-0.7, -0.7), (0.7, -0.7), (-0.7, 0.7), (0.7, 0.7))


def paint_sun(canvas: tk.Canvas, cx: int, cy: int, color: str, fill: str) -> None:
    draw_circle(canvas, cx - 4, cy - 4, 8, color)
    for dx, dy in RAY_DIRECTIONS:
        canvas.create_line(
            cx + dx * 6, cy + dy * 6, cx + dx * 8.5, cy + dy * 8.5, fill=color, width=1.6, capstyle="round",
        )


class SlimScrollbar(tk.Canvas):
    def __init__(self, parent: tk.Misc, target: tk.Widget, surface: str) -> None:
        super().__init__(parent, width=SCROLL_W, highlightthickness=0, bd=0)
        self.parent = parent
        self.target = target
        self.surface = surface
        self.palette = LIGHT
        self.first = 0.0
        self.last = 1.0
        self.thumb_hovered = False
        self.pointer_inside = False
        target.configure(yscrollcommand=self.set)
        self.bind("<Configure>", lambda _event: self.draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)
        parent.bind("<Enter>", self._on_parent_enter, add="+")
        parent.bind("<Leave>", self._on_parent_leave, add="+")

    def apply_palette(self, palette: dict[str, str]) -> None:
        self.palette = palette
        self.configure(bg=palette[self.surface])
        self.draw()

    def set(self, first: str, last: str) -> None:
        self.first = float(first)
        self.last = float(last)
        self.draw()

    def draw(self) -> None:
        self.delete("thumb")
        scrollable = self.first > 0.0 or self.last < 1.0
        if not (self.pointer_inside and scrollable):
            return
        height = max(self.winfo_height(), 1)
        top = max(0.0, min(self.first * height, height - MIN_THUMB))
        bottom = min(height, max(self.last * height, self.first * height + MIN_THUMB))
        color = self.palette["scroll_hover" if self.thumb_hovered else "scroll"]
        draw_rounded(
            self, THUMB_INSET, int(top) + THUMB_INSET, SCROLL_W - THUMB_INSET, int(bottom) - THUMB_INSET,
            (SCROLL_W - 2 * THUMB_INSET) // 2, color, tags=("thumb",),
        )

    def _drag(self, event: tk.Event) -> None:
        span = self.last - self.first
        fraction = event.y / max(self.winfo_height(), 1) - span / 2
        self.target.yview_moveto(max(0.0, min(1.0 - span, fraction)))

    def _on_enter(self, _event: tk.Event) -> None:
        self.pointer_inside = True
        self.thumb_hovered = True
        self.draw()

    def _on_leave(self, _event: tk.Event) -> None:
        self.thumb_hovered = False
        self.draw()

    def _on_parent_enter(self, _event: tk.Event) -> None:
        self.pointer_inside = True
        self.draw()

    def _on_parent_leave(self, event: tk.Event) -> None:
        under = self.parent.winfo_containing(event.x_root, event.y_root)
        self.pointer_inside = under is not None and (under is self.parent or str(under).startswith(f"{self.parent}."))
        self.draw()


class PillInput(tk.Canvas):
    def __init__(
        self, parent: tk.Misc, height: int, hint: str, font: tkfont.Font, padding: int,
        with_search_icon: bool, on_change: Callable[[], None], surface: str, flat: bool = False,
    ) -> None:
        super().__init__(parent, height=height, highlightthickness=0, bd=0)
        self.flat = flat
        self.height = height
        self.hint = hint
        self.font = font
        self.padding = padding
        self.with_search_icon = with_search_icon
        self.on_change = on_change
        self.surface = surface
        self.palette = LIGHT
        self.focused = False
        self.dimmed = False
        self.variable = tk.StringVar()
        self.entry = tk.Entry(self, textvariable=self.variable, font=font, relief="flat", bd=0, highlightthickness=0)
        self.placeholder = tk.Label(self, text=hint, font=font, anchor="w", cursor="xterm")
        self.caret = tk.Frame(self, width=2, height=font.metrics("linespace"))
        self._caret_job: str | None = None
        self._caret_on = True
        self.entry_window = self.create_window(
            padding, height // 2, window=self.entry, anchor="w", width=MIN_ENTRY_WIDTH,
        )
        self.variable.trace_add("write", self._on_write)
        self.placeholder.bind("<Button-1>", lambda _event: self.entry.focus_set())
        self.entry.bind("<FocusIn>", lambda _event: self._set_focus(True))
        self.entry.bind("<FocusOut>", lambda _event: self._set_focus(False))
        self.bind("<Configure>", lambda _event: self.draw())
        self.bind("<Destroy>", lambda _event: self._stop_blink())

    def apply_palette(self, palette: dict[str, str]) -> None:
        self.palette = palette
        self.configure(bg=palette[self.surface])
        self.caret.configure(bg=palette["text"])
        self.entry.configure(fg=palette["text"], insertbackground=palette["text"])
        self.placeholder.configure(fg=palette["subtle"])
        self.draw()

    def draw(self) -> None:
        palette, height = self.palette, self.height
        width = max(self.winfo_width(), 120)
        for item in self.find_all():
            if item != self.entry_window:
                self.delete(item)
        radius = (height - 2 * FIELD_INSET) // 2
        if self.flat:
            fill = palette[self.surface]
        else:
            if self.focused and not self.dimmed:
                draw_rounded(self, 0, 0, width, height, height // 2, palette["ring"])
                border, fill = palette["accent"], palette["field_focus"]
            else:
                border = palette["line"]
                fill = palette["panel"] if self.dimmed else palette["field"]
            box = (FIELD_INSET, FIELD_INSET, width - FIELD_INSET, height - FIELD_INSET)
            draw_rounded_border(self, *box, radius, fill, border)
        if self.with_search_icon:
            paint_search(self, 20, height // 2, palette["subtle"], fill)
        inner_width = max(width - self.padding - SP_LG, MIN_ENTRY_WIDTH)
        cursor = "arrow" if self.dimmed else "xterm"
        self.entry.configure(bg=fill, cursor=cursor, takefocus=0 if self.dimmed else 1)
        self.placeholder.configure(bg=fill, text=truncate_text(self.hint, self.font, inner_width), cursor=cursor)
        self.coords(self.entry_window, self.padding, height // 2)
        self.itemconfigure(self.entry_window, width=inner_width)
        self.tag_raise(self.entry_window)
        if self.variable.get():
            self.placeholder.place_forget()
        else:
            self.placeholder.place(x=self.padding, y=height // 2, anchor="w")
        self._update_caret()

    def _set_focus(self, focused: bool) -> None:
        self.focused = focused
        self.draw()

    def _on_write(self, *_args: object) -> None:
        self.on_change()
        self.draw()

    def _update_caret(self) -> None:
        empty = not self.variable.get()
        self.entry.configure(insertwidth=0 if empty else 2)
        if self.focused and empty:
            self.caret.configure(bg=self.palette["text"])
            self._show_caret(True)
            if self._caret_job is None:
                self._caret_job = self.after(CARET_BLINK_MS, self._blink)
        else:
            self._stop_blink()

    def _show_caret(self, visible: bool) -> None:
        self._caret_on = visible
        if visible:
            self.caret.place(x=self.padding, y=self.height // 2, anchor="w")
            self.caret.lift()
        else:
            self.caret.place_forget()

    def _blink(self) -> None:
        self._caret_job = None
        try:
            if not (self.focused and not self.variable.get()):
                self.caret.place_forget()
                return
            self._show_caret(not self._caret_on)
            self._caret_job = self.after(CARET_BLINK_MS, self._blink)
        except tk.TclError:
            return

    def _stop_blink(self) -> None:
        if self._caret_job is not None:
            try:
                self.after_cancel(self._caret_job)
            except tk.TclError:
                pass
            self._caret_job = None
        try:
            self.caret.place_forget()
        except tk.TclError:
            pass


class _PressableCanvas(tk.Canvas):
    def __init__(self, parent: tk.Misc, command: Callable[[], None], surface: str, **options: object) -> None:
        super().__init__(parent, highlightthickness=0, bd=0, cursor="hand2", **options)
        self.command = command
        self.surface = surface
        self.palette = LIGHT
        self.hovered = False
        self.pressed = False
        self.enabled = True
        self.bind("<Enter>", lambda _event: self._set_hover(True))
        self.bind("<Leave>", lambda _event: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Configure>", lambda _event: self.draw())

    def apply_palette(self, palette: dict[str, str]) -> None:
        self.palette = palette
        self.configure(bg=palette[self.surface])
        self.draw()

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.configure(cursor="hand2" if enabled else "")
        self.draw()

    def draw(self) -> None:
        raise NotImplementedError

    def _set_hover(self, hovered: bool) -> None:
        self.hovered = hovered
        self.pressed = self.pressed and hovered
        self.draw()

    def _on_press(self, _event: tk.Event) -> None:
        self.pressed = self.enabled
        self.draw()

    def _on_release(self, _event: tk.Event) -> None:
        was_pressed = self.pressed
        self.pressed = False
        self.draw()
        if was_pressed and self.hovered:
            self.command()


class IconButton(_PressableCanvas):
    def __init__(
        self, parent: tk.Misc, size: int, icon: IconPainter, command: Callable[[], None],
        surface: str, accent: bool,
    ) -> None:
        super().__init__(parent, command, surface, width=size, height=size)
        self.size = size
        self.icon = icon
        self.accent = accent

    def draw(self) -> None:
        palette = self.palette
        self.delete("all")
        if self.accent:
            state = "accent" if self.enabled else "disabled"
            if self.enabled and self.pressed:
                state = "accent_press"
            elif self.enabled and self.hovered:
                state = "accent_hover"
            fill = palette[state]
            icon_color = palette["on_accent"] if self.enabled else palette["subtle"]
        else:
            fill = palette[self.surface]
            if self.pressed:
                fill = palette["line"]
            elif self.hovered:
                fill = palette["hover"]
            icon_color = palette["text"] if self.hovered else palette["muted"]
        draw_circle(self, 0, 0, self.size, fill)
        self.icon(self, self.size // 2, self.size // 2, icon_color, fill)


class PillButton(_PressableCanvas):
    def __init__(
        self, parent: tk.Misc, height: int, font: tkfont.Font, command: Callable[[], None], surface: str,
    ) -> None:
        super().__init__(parent, command, surface, width=MIN_BUTTON_WIDTH, height=height)
        self.height = height
        self.font = font
        self.text = ""
        self.dot_color: str | None = None
        self.icon: IconPainter | None = None

    def configure_content(self, text: str, dot_color: str | None = None, icon: IconPainter | None = None) -> None:
        self.text = text
        self.dot_color = dot_color
        self.icon = icon
        self.draw()

    def draw(self) -> None:
        palette = self.palette
        self.delete("all")
        width = max(self.winfo_width(), 60)
        fill = palette["line"] if self.pressed else (palette["hover"] if self.hovered else palette["field"])
        draw_rounded(self, 0, 0, width, self.height, self.height // 2, fill)
        left = SP_MD + 2
        middle = self.height // 2
        if self.dot_color:
            draw_circle(self, left, middle - 4, 8, self.dot_color)
            left += 8 + SP_SM
        elif self.icon:
            self.icon(self, left + 6, middle, palette["muted"], fill)
            left += 12 + SP_SM
        label = truncate_text(self.text, self.font, width - left - SP_MD)
        self.create_text(left, middle, text=label, anchor="w", fill=palette["text"], font=self.font)


class ProfileCard(_PressableCanvas):
    def __init__(
        self, parent: tk.Misc, name: str, height: int, fonts: Fonts, command: Callable[[], None], surface: str,
    ) -> None:
        super().__init__(parent, command, surface, width=MIN_BUTTON_WIDTH, height=height)
        self.name = name
        self.height = height
        self.fonts = fonts
        self.status = "online"

    def configure_content(self, status: str) -> None:
        self.status = status
        self.draw()

    def draw(self) -> None:
        palette, fonts = self.palette, self.fonts
        self.delete("all")
        width = max(self.winfo_width(), MIN_BUTTON_WIDTH)
        if self.pressed:
            draw_rounded(self, 0, 0, width, self.height, 12, palette["line"])
        elif self.hovered:
            draw_rounded(self, 0, 0, width, self.height, 12, palette["hover"])
        size = 44
        x, y = SP_SM, (self.height - size) // 2
        draw_avatar(self, x, y, size, self.name, fonts.bold)
        draw_presence_dot(self, x + size - 12, y + size - 12, 12, STATUS_COLORS[self.status], palette[self.surface])
        text_x = x + size + SP_SM
        room = width - text_x - SP_SM
        self.create_text(
            text_x, self.height // 2 - 11, text=truncate_text(self.name, fonts.bold, room),
            anchor="w", fill=palette["text"], font=fonts.bold,
        )
        status = self.status.capitalize()
        self.create_text(
            text_x, self.height // 2 + 12, text=status, anchor="w", fill=palette["muted"], font=fonts.sub,
        )


class Toast(tk.Canvas):
    def __init__(self, parent: tk.Misc, fonts: Fonts, on_click: Callable[[str], None]) -> None:
        super().__init__(parent, width=TOAST_WIDTH, height=TOAST_HEIGHT, highlightthickness=0, bd=0, cursor="hand2")
        self.fonts = fonts
        self.on_click = on_click
        self.palette = LIGHT
        self.name = ""
        self.text = ""
        self._job: str | None = None
        self._stop_slide: Callable[[], None] | None = None
        self.bind("<Button-1>", self._clicked)
        self.bind("<Destroy>", lambda _event: self._cancel())

    def apply_palette(self, palette: dict[str, str]) -> None:
        self.palette = palette
        self.configure(bg=palette["bg"])
        self.draw()

    def show(self, name: str, text: str) -> None:
        self.name = name
        self.text = text
        self.draw()
        self._cancel()
        distance = TOAST_WIDTH + SP_LG
        self.place(relx=1.0, x=-SP_LG + distance, y=SP_MD, anchor="ne")
        self.tk.call("raise", str(self))
        self._stop_slide = slide_in(
            self, TOAST_SLIDE_MS,
            lambda eased: self.place_configure(x=-SP_LG + int(round((1.0 - eased) * distance))),
        )
        self._job = self.after(TOAST_MS, self.hide)

    def hide(self) -> None:
        self._cancel()
        self.place_forget()

    def draw(self) -> None:
        palette, fonts = self.palette, self.fonts
        self.delete("all")
        draw_rounded_border(self, 0, 0, TOAST_WIDTH, TOAST_HEIGHT, TOAST_RADIUS, palette["surface"], palette["line"])
        draw_avatar(self, SP_MD, (TOAST_HEIGHT - TOAST_AVATAR) // 2, TOAST_AVATAR, self.name or "?", fonts.bold)
        text_x = SP_MD + TOAST_AVATAR + SP_MD
        room = TOAST_WIDTH - text_x - SP_MD
        name = truncate_text(self.name, fonts.bold, room)
        body = truncate_text(self.text, fonts.sub, room)
        self.create_text(text_x, 28, text=name, anchor="w", fill=palette["text"], font=fonts.bold)
        self.create_text(text_x, 52, text=body, anchor="w", fill=palette["muted"], font=fonts.sub)

    def _cancel(self) -> None:
        if self._stop_slide is not None:
            self._stop_slide()
            self._stop_slide = None
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _clicked(self, _event: tk.Event) -> None:
        name = self.name
        self.hide()
        self.on_click(name)


class ThemePicker(tk.Canvas):
    def __init__(
        self, parent: tk.Misc, themes: tuple[tuple[str, IconPainter], ...],
        on_select: Callable[[str], None], surface: str,
    ) -> None:
        width = SEGMENT_WIDTH * len(themes) + 2 * PICKER_PADDING
        super().__init__(parent, width=width, height=PICKER_HEIGHT, highlightthickness=0, bd=0, cursor="hand2")
        self.themes = themes
        self.on_select = on_select
        self.surface = surface
        self.palette = LIGHT
        self.current = themes[0][0]
        self.hovered: int | None = None
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def apply_palette(self, palette: dict[str, str]) -> None:
        self.palette = palette
        self.configure(bg=palette[self.surface])
        self.draw()

    def configure_content(self, current: str) -> None:
        self.current = current
        self.draw()

    def draw(self) -> None:
        palette = self.palette
        self.delete("all")
        width = SEGMENT_WIDTH * len(self.themes) + 2 * PICKER_PADDING
        draw_rounded(self, 0, 0, width, PICKER_HEIGHT, PICKER_HEIGHT // 2, palette["field"])
        for index, (name, icon) in enumerate(self.themes):
            left = PICKER_PADDING + index * SEGMENT_WIDTH
            selected = name == self.current
            fill = palette["accent"] if selected else palette["field"]
            if selected:
                draw_rounded(self, left, PICKER_PADDING, left + SEGMENT_WIDTH, PICKER_HEIGHT - PICKER_PADDING, 14, fill)
            if selected:
                color = palette["on_accent"]
            elif index == self.hovered:
                color = palette["text"]
            else:
                color = palette["muted"]
            icon(self, left + SEGMENT_WIDTH // 2, PICKER_HEIGHT // 2, color, fill)

    def theme_at(self, x: float) -> str | None:
        index = int((x - PICKER_PADDING) // SEGMENT_WIDTH)
        return self.themes[index][0] if 0 <= index < len(self.themes) else None

    def _on_motion(self, event: tk.Event) -> None:
        index = int((event.x - PICKER_PADDING) // SEGMENT_WIDTH)
        hovered = index if 0 <= index < len(self.themes) else None
        if hovered != self.hovered:
            self.hovered = hovered
            self.draw()

    def _on_leave(self, _event: tk.Event) -> None:
        self.hovered = None
        self.draw()

    def _on_click(self, event: tk.Event) -> None:
        name = self.theme_at(event.x)
        if name is not None:
            self.on_select(name)


class Splitter(tk.Canvas):
    def __init__(
        self, parent: tk.Misc, on_drag: Callable[[int], None], on_reset: Callable[[], None],
        left: str, right: str,
    ) -> None:
        super().__init__(parent, width=SPLIT_W, highlightthickness=0, bd=0, cursor="sb_h_double_arrow")
        self.on_drag = on_drag
        self.on_reset = on_reset
        self.left = left
        self.right = right
        self.palette = LIGHT
        self.hot = False
        self.dragging = False
        self.bind("<Configure>", lambda _event: self.draw())
        self.bind("<Enter>", lambda _event: self._set_hot(True))
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", lambda event: self.on_drag(event.x_root))
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Double-Button-1>", lambda _event: self.on_reset())

    def apply_palette(self, palette: dict[str, str]) -> None:
        self.palette = palette
        self.configure(bg=palette[self.right])
        self.draw()

    def draw(self) -> None:
        palette = self.palette
        height = max(self.winfo_height(), 1)
        self.delete("all")
        self.create_rectangle(0, 0, 2, height, fill=palette[self.left], outline="")
        self.create_rectangle(3, 0, SPLIT_W, height, fill=palette[self.right], outline="")
        if self.hot:
            self.create_rectangle(1, 0, 4, height, fill=palette["accent"], outline="")
        else:
            self.create_rectangle(2, 0, 3, height, fill=palette["line"], outline="")

    def _set_hot(self, value: bool) -> None:
        if self.hot != value:
            self.hot = value
            self.draw()

    def _on_leave(self, _event: tk.Event) -> None:
        if not self.dragging:
            self._set_hot(False)

    def _on_press(self, _event: tk.Event) -> None:
        self.dragging = True
        self._set_hot(True)

    def _on_release(self, event: tk.Event) -> None:
        self.dragging = False
        inside = 0 <= event.x < SPLIT_W and 0 <= event.y < self.winfo_height()
        self._set_hot(inside)
