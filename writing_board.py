import tkinter as tk
from math import dist

from airwriting import Match, scan_line
from windows import keep_focus_on_desktop


class WritingBoard:
    WIDTH = 560
    HEIGHT = 204
    PAUSE_MS = 700

    def __init__(self, app, destination):
        self.app = app
        self.strokes = []
        self.active_stroke = None
        self.timer = None
        self.draft = []
        self.pending = []
        self.review_index = None
        self.numeric = False
        self.caps = False
        self.window = tk.Toplevel(app.root)
        self.window.withdraw()
        self.window.title("VisionQ Writing Board")
        self.window.geometry("-24+48")
        self.window.resizable(False, False)
        self.window.attributes("-topmost", True, "-toolwindow", True)
        self.window.protocol("WM_DELETE_WINDOW", app.close_board)

        self.body = tk.Frame(self.window, bg="#101720", padx=14, pady=12)
        self.body.pack()
        app.label(self.body, destination, size=13, bold=True).pack(anchor="w")
        self.hint = tk.StringVar()
        app.label(self.body, "", textvariable=self.hint, height=2, wraplength=self.WIDTH,
                  justify="left").pack(fill="x", anchor="w")
        self.canvas = tk.Canvas(self.body, bg="#192431", width=self.WIDTH, height=self.HEIGHT,
                                cursor="crosshair", highlightthickness=0)
        self.canvas.pack()
        self.canvas.create_line(0, self.HEIGHT * 0.78, self.WIDTH, self.HEIGHT * 0.78,
                                fill="#384b5f", dash=(4, 6))
        self.canvas.bind("<Button-1>", self.mouse_start)
        self.canvas.bind("<B1-Motion>", self.mouse_move)
        self.canvas.bind("<ButtonRelease-1>", lambda _: self.end_stroke())

        self.text = tk.StringVar()
        display = tk.Frame(self.body, bg=self.body["bg"], height=32, width=self.WIDTH)
        display.pack(pady=(6, 3))
        display.pack_propagate(False)
        app.label(display, "", textvariable=self.text, size=14, anchor="w").pack(fill="both")
        alternatives = tk.Frame(self.body, bg=self.body["bg"])
        alternatives.pack(fill="x")
        self.review_label = tk.StringVar()
        app.button(alternatives, "‹", lambda: self.step_review(-1), width=2).pack(side="left")
        app.label(alternatives, "", textvariable=self.review_label, width=14).pack(side="left")
        app.button(alternatives, "›", lambda: self.step_review(1), width=2).pack(
            side="left", padx=(0, 8))
        self.choices = []
        for index in range(3):
            button = app.button(alternatives, " ", lambda i=index: self.choose(i), width=4)
            button.pack(side="left", padx=(0, 4))
            self.choices.append(button)

        edit = tk.Frame(self.body, bg=self.body["bg"])
        edit.pack(fill="x", pady=(6, 0))
        self.numeric_button = app.button(edit, "ABC", self.toggle_numeric, width=5)
        self.caps_button = app.button(edit, "Caps off", self.toggle_caps, width=7)
        self.numeric_button.pack(side="left", padx=(0, 4))
        self.caps_button.pack(side="left", padx=(0, 4))
        for title, action in (("Space", self.space), ("Backspace", self.backspace),
                              ("Undo stroke", self.undo_stroke), ("Redraw", self.clear_ink),
                              ("Clear all", self.clear)):
            app.button(edit, title, action).pack(side="left", padx=(0, 4))

        actions = tk.Frame(self.body, bg=self.body["bg"])
        actions.pack(fill="x", pady=(6, 0))
        app.button(actions, "Close", app.close_board).pack(side="left")
        app.button(actions, "Next letter", self.commit_ink).pack(side="left", padx=(4, 0))
        label = "Insert" if app.destination == "app" else "Search"
        app.button(actions, label, self.send).pack(side="right")
        if app.destination == "app":
            app.button(actions, "Enter", self.confirm).pack(side="right", padx=(0, 4))
        self.refresh()
        self.instructions()
        self.window.update_idletasks()
        keep_focus_on_desktop(self.window.winfo_id())
        self.window.deiconify()

    def bounds(self):
        return (self.body.winfo_rootx(), self.body.winfo_rooty(),
                self.body.winfo_width(), self.body.winfo_height())

    def target_at_pointer(self):
        widget = self.window.winfo_containing(*self.window.winfo_pointerxy())
        if widget is self.canvas:
            return "canvas"
        if widget is not None and widget.winfo_toplevel() == self.window:
            return "control"
        return None

    def instructions(self):
        alphabet = "digits and symbols" if self.numeric else "printed letters"
        self.hint.set(f"Write {alphabet}, then choose Next letter for a fresh pad. "
                      "You can also write separate letters side by side.")

    def coordinates(self, event):
        return (min(1.0, max(0.0, event.x / self.WIDTH)),
                min(1.0, max(0.0, event.y / self.HEIGHT)))

    def mouse_start(self, event):
        self.start_stroke(self.coordinates(event))

    def mouse_move(self, event):
        self.extend_stroke(self.coordinates(event))

    def stop_timer(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None

    def start_stroke(self, point):
        self.stop_timer()
        if self.pending:
            self.pending.clear()
            self.refresh(select_default=True)
            self.instructions()
        self.active_stroke = [point]
        self.strokes.append(self.active_stroke)
        self.draw_point(point)

    def draw_point(self, point):
        x, y = point[0] * self.WIDTH, point[1] * self.HEIGHT
        self.canvas.create_oval(x - 1.5, y - 1.5, x + 1.5, y + 1.5,
                                fill="#eef5fb", outline="", tags="ink")

    def draw_segment(self, start, end):
        self.canvas.create_line(start[0] * self.WIDTH, start[1] * self.HEIGHT,
                                end[0] * self.WIDTH, end[1] * self.HEIGHT,
                                fill="#eef5fb", width=3, capstyle="round", tags="ink")

    def extend_stroke(self, point):
        if self.active_stroke is None:
            return
        previous = self.active_stroke[-1]
        if dist(previous, point) >= 0.003:
            self.active_stroke.append(point)
            self.draw_segment(previous, point)

    def end_stroke(self):
        if self.active_stroke is None:
            return
        self.active_stroke = None
        self.schedule_read()

    def schedule_read(self):
        if self.strokes and self.timer is None:
            self.timer = self.window.after(self.PAUSE_MS, self.read_after_pause)

    def read_after_pause(self):
        self.timer = None
        self.preview_ink()

    def preview_ink(self):
        self.stop_timer()
        if not self.strokes:
            return True
        if self.pending:
            return True
        self.active_stroke = None
        matches = scan_line(self.strokes, self.WIDTH / self.HEIGHT, self.numeric)
        if not matches:
            self.hint.set("I couldn’t read the ink. Add the missing stroke or choose Redraw.")
            return False
        self.pending = [match if self.caps else
                        Match(tuple(letter.lower() for letter in match.choices), match.needs_review)
                        for match in matches]
        self.refresh(select_default=True)
        self.review_hint()
        return True

    def commit_ink(self):
        if not self.preview_ink():
            return False
        if any(match.needs_review for match in self.pending):
            self.refresh(select_default=True)
            self.review_hint()
            return False
        self.draft.extend(self.pending)
        self.clear_ink()
        return True

    def review_hint(self):
        if any(match.needs_review for match in self.pending):
            self.hint.set("Choose a match for each ? before inserting, or redraw the ink.")
        else:
            self.hint.set("Choose Next letter to continue, or pick a different match.")

    def review_entries(self):
        return self.pending if self.pending else self.draft

    def refresh(self, select_default=False):
        value = "".join("?" if match.needs_review else match.choices[0]
                        for match in self.draft + self.pending)
        self.text.set(("…" + value[-45:] if len(value) > 45 else value) or "Text appears here")
        entries = self.review_entries()
        indexes = [index for index, match in enumerate(entries) if match.choices != (" ",)]
        if select_default or self.review_index not in indexes:
            self.review_index = next((index for index in indexes if entries[index].needs_review),
                                     indexes[-1] if indexes else None)
        if self.review_index is None:
            choices = ()
            self.review_label.set("Character")
        else:
            choices = entries[self.review_index].choices
            prefix = len(self.draft) if self.pending else 0
            self.review_label.set(f"Character {prefix + self.review_index + 1}")
        for index, button in enumerate(self.choices):
            button.configure(text=choices[index] if index < len(choices) else " ",
                             state="normal" if index < len(choices) else "disabled")

    def step_review(self, step):
        indexes = [index for index, match in enumerate(self.review_entries())
                   if match.choices != (" ",)]
        if self.review_index in indexes:
            self.review_index = indexes[(indexes.index(self.review_index) + step) % len(indexes)]
            self.refresh()

    def choose(self, index):
        if self.review_index is None:
            return
        entries = self.review_entries()
        match = entries[self.review_index]
        choices = match.choices
        entries[self.review_index] = Match((choices[index], *choices[:index], *choices[index + 1:]))
        self.refresh(select_default=any(item.needs_review for item in self.pending))
        if self.pending:
            self.review_hint()

    def toggle_caps(self):
        if self.commit_ink():
            self.caps = not self.caps
            self.caps_button.configure(text="Caps on" if self.caps else "Caps off")

    def toggle_numeric(self):
        if self.commit_ink():
            self.numeric = not self.numeric
            self.numeric_button.configure(text="123" if self.numeric else "ABC")
            self.instructions()

    def space(self):
        if self.commit_ink():
            self.draft.append(Match((" ",)))
            self.refresh()

    def undo_stroke(self):
        if not self.strokes:
            return
        self.stop_timer()
        self.active_stroke = None
        self.strokes.pop()
        self.pending.clear()
        self.canvas.delete("ink")
        for stroke in self.strokes:
            self.draw_point(stroke[0])
            for start, end in zip(stroke, stroke[1:]):
                self.draw_segment(start, end)
        self.schedule_read()
        self.refresh(select_default=True)
        self.instructions()

    def backspace(self):
        if self.strokes:
            self.undo_stroke()
        elif self.draft:
            self.draft.pop()
            self.refresh()
        elif self.app.destination == "app":
            self.app.backspace_target()

    def clear_ink(self):
        self.stop_timer()
        self.active_stroke = None
        self.strokes.clear()
        self.pending.clear()
        self.canvas.delete("ink")
        self.refresh(select_default=True)
        self.instructions()

    def clear(self):
        self.draft.clear()
        self.clear_ink()

    def confirm(self):
        self.send(enter=True)

    def send(self, enter=False):
        if not self.commit_ink():
            return
        value = "".join(match.choices[0] for match in self.draft)
        if (value or enter) and self.app.submit_text(value, enter=enter):
            if self.app.board is self:
                self.clear()

    def close(self):
        self.stop_timer()
        self.window.destroy()
