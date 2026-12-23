import argparse
from math import dist
from time import monotonic
import tkinter as tk

from gestures import GestureState, HandLock, PointerMapper
from tracker import Tracker
from windows import BROWSERS, SEARCH_PROCESSES, Desktop, keep_focus_on_desktop
from writing_board import WritingBoard


BG = "#101720"
PANEL = "#192431"
BUTTON = "#253548"
INK = "#eef5fb"
MUTED = "#a4b5c7"
ACCENT = "#80ebca"
PREVIEW_SIZE = (320, 240)


class VisionQ:
    def __init__(self, root, camera, start_camera=True):
        self.root = root
        self.desktop = Desktop()
        self.tracker = Tracker(camera)
        self.init_input()
        self.enabled = False
        self.mode = "navigate"
        self.board = None
        self.text_target = None
        self.destination = None
        self.hotkey = False
        self.last_frame = 0.0
        self.last_preview = 0.0
        self.photo = None

        root.title("VisionQ")
        root.geometry("+25+50")
        root.resizable(False, False)
        root.configure(bg=BG)
        root.attributes("-topmost", True)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.build()
        root.update_idletasks()
        self.window_id = keep_focus_on_desktop(root.winfo_id())
        if start_camera:
            self.tracker.start()
        root.after(16, self.tick)

    def init_input(self):
        self.gestures = GestureState()
        self.hand_lock = HandLock()
        self.pointer = PointerMapper()
        self.selecting = False
        self.press_time = 0.0
        self.press_point = None
        self.scroll_origin = None

    def label(self, parent, text, color=INK, size=10, bold=False, **kwargs):
        return tk.Label(parent, text=text, fg=color, bg=parent["bg"],
                        font=("Segoe UI", size, "bold" if bold else "normal"), **kwargs)

    def button(self, parent, text, action, **kwargs):
        return tk.Button(parent, text=text, command=action, relief="flat", bd=0,
                         highlightthickness=0, bg=BUTTON, fg=INK,
                         activebackground=ACCENT, activeforeground=BG,
                         disabledforeground=MUTED, padx=5, pady=6,
                         font=("Segoe UI", 10, "bold"), takefocus=False, **kwargs)

    def build(self):
        body = tk.Frame(self.root, bg=BG, padx=14, pady=12)
        body.pack()
        header = tk.Frame(body, bg=BG)
        header.pack(fill="x", pady=(0, 8))
        self.label(header, "VisionQ", ACCENT, 19, True).pack(side="left")
        self.mode_label = self.label(header, "NAVIGATE", MUTED, 10, True)
        self.mode_label.pack(side="right")

        self.preview = tk.Canvas(body, width=320, height=240, bg=PANEL, highlightthickness=0)
        self.preview.pack()
        self.preview_image = self.preview.create_image(0, 0, anchor="nw")
        self.preview_placeholder = self.preview.create_text(
            160, 120, text="Waiting for camera", fill=MUTED, font=("Segoe UI", 12, "bold")
        )
        self.status = tk.StringVar(value="Camera starting")
        status = self.label(body, "", MUTED, textvariable=self.status,
                            wraplength=320, anchor="w", justify="left")
        status.pack(fill="x", pady=6)

        tabs = tk.Frame(body, bg=BG)
        tabs.pack(fill="x")
        self.toggle_button = self.button(tabs, "Enable", self.toggle)
        self.toggle_button.pack(side="left", fill="x", expand=True, padx=(0, 2))
        for title, action in (("Search", self.open_search), ("Write", self.open_board),
                              ("Draw", self.toggle_draw)):
            self.button(tabs, title, action).pack(side="left", fill="x", expand=True, padx=2)

        self.hint = self.label(body, "Ctrl+Alt+F8  ·  Pause or enable gestures", MUTED, 9)
        self.hint.pack(fill="x", pady=(6, 0))

    def reset_pointer(self):
        self.desktop.button(False)
        self.selecting = False
        self.scroll_origin = None
        self.gestures.disarm()
        self.pointer.reset()

    def set_mode(self, mode):
        self.reset_pointer()
        self.mode = mode
        self.mode_label.configure(text=mode.upper())

    def toggle_draw(self):
        if self.board:
            self.close_board()
        self.set_mode("navigate" if self.mode == "draw" else "draw")

    def open_board(self, destination="app", target=None):
        if self.board:
            self.close_board()
        if destination == "app":
            target = self.desktop.foreground()
            if not target or target == self.window_id:
                self.notify("Focus the app you want to type in, then choose Write.")
                return

        self.set_mode("write")
        self.text_target = target
        self.destination = destination
        title = {"app": "Write in the active app", "browser": "Search the web",
                 "windows": "Search Windows"}[destination]
        self.board = WritingBoard(self, title)

    def close_board(self):
        self.desktop.button(False)
        if self.board:
            self.board.close()
            self.board = None
        self.text_target = self.destination = None
        self.set_mode("navigate")

    def open_search(self):
        target = self.desktop.foreground()
        executable = self.desktop.executable(target)
        if executable in BROWSERS:
            if self.desktop.focus_address_bar():
                self.open_board("browser", target)
            else:
                self.notify("Windows could not focus the browser address bar.")
        elif executable in SEARCH_PROCESSES or self.desktop.open_windows_search():
            self.open_board("windows")
        else:
            self.notify("Windows Search could not be opened.")

    def submit_text(self, value, enter=False):
        target = self.desktop.foreground()
        if self.destination == "windows":
            ready = self.desktop.executable(target) in SEARCH_PROCESSES
        else:
            ready = bool(target and target == self.text_target)
            if ready and self.destination == "browser" and value:
                ready = self.desktop.focus_address_bar()
        if not ready:
            self.board.hint.set("Return to the original app or search box, then try again.")
            return False
        if value and not self.desktop.type_key(value):
            self.board.hint.set("Windows blocked text input. Try again.")
            return False

        browser = self.destination == "browser"
        submit_key = (self.destination == "app" and enter) or (browser and bool(value))
        if submit_key and (self.desktop.foreground() != target or not self.desktop.type_key("Enter")):
            self.notify("Text inserted. Press Enter again to submit.")
            return bool(value)
        if self.destination != "app" and value:
            self.close_board()
        if value:
            self.notify("Handwriting inserted.")
        return bool(value) or submit_key

    def backspace_target(self):
        target = self.desktop.foreground()
        if (not target or target != self.text_target
                or not self.desktop.type_key("Backspace")):
            self.board.hint.set("Focus the original text field to use Backspace.")

    def toggle(self):
        if not self.enabled and (self.tracker.error or self.tracker.tracking_error or not self.last_frame):
            self.notify(self.tracker.error or self.tracker.tracking_error or "Waiting for the camera.")
            return
        self.enabled = not self.enabled
        self.reset_pointer()
        self.hand_lock = HandLock()
        if self.enabled:
            self.tracker.face_tracking_enabled.set()
            self.desktop.monitor = self.desktop.current_monitor()
        else:
            self.tracker.face_tracking_enabled.clear()
        self.toggle_button.configure(text="Pause" if self.enabled else "Enable")

    def notify(self, message):
        self.notice = (message, monotonic() + 3.5)
        self.status.set(message)

    def tick(self):
        now = monotonic()
        pressed = self.desktop.pause_held()
        if pressed and not self.hotkey:
            self.toggle()
        self.hotkey = pressed
        frame = self.tracker.latest()
        if frame:
            ppm, hands, eyes, frame_time = frame
            self.last_frame = frame_time
            if now - frame_time <= 0.35:
                self.update_frame(ppm, hands, eyes, frame_time)
        if now - self.last_frame > 0.35:
            self.reset_pointer()
        error = self.tracker.error or self.tracker.tracking_error
        if error:
            self.feedback(error)
            if self.tracker.error:
                self.preview.itemconfigure(self.preview_placeholder, text="Camera unavailable", state="normal")
        self.root.after(16, self.tick)

    def update_frame(self, ppm, hands, eyes, now):
        if now - self.last_preview >= 0.075:
            self.last_preview = now
            self.photo = tk.PhotoImage(data=ppm, format="PPM")
            self.preview.itemconfigure(self.preview_image, image=self.photo)
            self.preview.itemconfigure(self.preview_placeholder, state="hidden")
        self.preview.delete("overlay")
        if not self.enabled:
            self.feedback("Paused. Enable to use gestures.")
            return

        tracked_hands, progress = self.process_frame(hands, eyes, now)
        self.paint_tracking(tracked_hands, progress)

    def process_frame(self, hands, eyes, now):
        hand, interrupted = self.hand_lock.update(hands, now)
        navigate = self.mode == "navigate"
        intentional_pair = len(hands) == 2 and (
            all(candidate.open_palm for candidate in hands)
            or (navigate and (self.gestures.spread_step > 0
                              or all(candidate.pinch_ratio < 0.42 for candidate in hands)))
        )
        if not intentional_pair and interrupted:
            self.gestures.interrupt_holds()
            self.scroll_origin = None
            self.feedback("Tracking interrupted. Hold your hand steady.")
            return (), 0.0
        if intentional_pair:
            hand = hand or hands[0]
            other = next(candidate for candidate in hands if candidate is not hand)
        else:
            other = None
        gesture = self.gestures.update(hand, eyes, now,
                                       second_hand=other,
                                       search=navigate, enter=self.mode != "draw", writing=navigate)
        scrolling = bool(hand and hand.scrolling and not self.board and navigate
                         and not (gesture.pinched or gesture.released or gesture.reserved))
        if not scrolling:
            self.scroll_origin = None
        if gesture.shortcut == "search":
            self.open_search()
        elif gesture.shortcut == "board":
            self.open_board()
        elif gesture.shortcut == "enter":
            self.desktop.button(False)
            self.selecting = False
            self.pointer.release()
            if self.board:
                self.board.confirm()
            else:
                target = self.desktop.foreground()
                if target and target != self.window_id:
                    self.desktop.type_key("Enter")
        elif hand is None:
            self.desktop.button(False)
            self.selecting = False
            self.pointer.reset()
            self.feedback("Show a hand to the camera.")
        elif gesture.reserved:
            if hand.open_palm and not intentional_pair and gesture.released:
                self.drive_pointer(hand, gesture, now)
            else:
                self.desktop.button(False)
                self.selecting = False
                self.pointer.release()
            if gesture.search_needs_approach:
                self.feedback("Move your hand away, then approach the outer eye.")
            elif gesture.search_progress:
                self.feedback("Hold beside your eye to search.")
            elif gesture.writing_step == 1:
                self.feedback("Pull your pinched hands apart.")
            elif gesture.writing_step == 2:
                self.feedback("Open both palms to show the writing board.")
            elif hand.open_palm and not intentional_pair:
                self.feedback("Hold one palm still for Enter.")
            else:
                self.feedback("Point to move. Pinch to select. Open one palm for Enter.")
        elif scrolling:
            self.scroll(hand.tip[1])
            self.feedback("Move two fingers up or down to scroll.")
        else:
            self.drive_pointer(hand, gesture, now)
            if self.board:
                self.feedback("Point at the board. Hold a pinch to write.")
            elif self.mode == "draw":
                self.feedback("Pen down" if self.desktop.held else "Pinch to draw.")
            else:
                self.feedback("Point to move. Pinch to select. Open one palm for Enter.")
        markers = hands if intentional_pair else (hand,) if hand else ()
        return markers, gesture.search_progress

    def feedback(self, message):
        notice = getattr(self, "notice", None)
        if notice is None or monotonic() >= notice[1]:
            self.status.set(message)

    def scroll(self, y):
        if self.scroll_origin is None:
            self.scroll_origin = y
            return
        notches = int((self.scroll_origin - y) / 0.055)
        if notches:
            self.desktop.scroll(notches)
            self.scroll_origin -= notches * 0.055

    def drive_pointer(self, hand, gesture, now=0.0):
        if gesture.released:
            if (self.selecting and now - self.press_time >= 0.055
                    and (not self.board or self.board.target_at_pointer())):
                self.desktop.button(True)
            self.desktop.button(False)
            self.selecting = False
            self.pointer.release()
            return
        if gesture.pressed:
            if self.pointer.position is None:
                return
            target = self.board.target_at_pointer() if self.board else None
            self.pointer.grab(hand.tip)
            if self.mode == "draw" or target == "canvas":
                self.desktop.button(True)
            elif not self.board or target == "control":
                self.selecting = True
                self.press_time = now
                self.press_point = hand.tip
            return
        if (gesture.pinched and self.selecting and not self.board
                and now - self.press_time >= 0.16 and dist(hand.tip, self.press_point) > 0.025):
            self.desktop.button(True)
            self.selecting = not self.desktop.held
        if self.desktop.held or (hand.pointing and not gesture.pinched):
            point = self.pointer.map(hand.tip, now)
            if self.board:
                self.desktop.move(point, self.board.bounds())
            else:
                self.desktop.move(point)

    def paint_tracking(self, hands, progress):
        width, height = PREVIEW_SIZE
        for hand in hands:
            x, y = hand.tip[0] * width, hand.tip[1] * height
            self.preview.create_oval(x - 5, y - 5, x + 5, y + 5, fill=ACCENT,
                                     outline=BG, tags="overlay")
            if progress > 0:
                self.preview.create_arc(x - 14, y - 14, x + 14, y + 14, start=90,
                                        extent=-359 * progress, style="arc", width=3,
                                        outline=ACCENT, tags="overlay")

    def close(self):
        self.desktop.button(False)
        self.tracker.stop.set()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description="VisionQ hand-controlled Windows desktop")
    parser.add_argument("--camera", type=int, default=0, help="OpenCV camera index")
    args = parser.parse_args()
    try:
        root = tk.Tk()
    except tk.TclError as error:
        parser.exit(1, f"VisionQ could not start Tkinter. Repair the Tcl/Tk component "
                       f"of your Python installation.\n{error}\n")
    VisionQ(root, args.camera)
    root.mainloop()


if __name__ == "__main__":
    main()
