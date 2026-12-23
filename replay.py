"""Replay a camera clip with the live recognizer and an inert desktop."""

import argparse
from collections import Counter
from contextlib import ExitStack
from math import dist, isfinite
from pathlib import Path

from tracker import LandmarkDetector, Tracker
from visionq import VisionQ


ACTIONS = ("click", "drag", "enter", "board", "search", "scroll")


class ReplayDesktop:
    def __init__(self):
        self.now = 0.0
        self.events = Counter()
        self.moves = 0
        self.point = None
        self.held = False
        self.drag_start = None
        self.dragged = False

    def report(self, action):
        self.events[action] += 1
        print(f"{self.now:7.2f}s  {action}", flush=True)

    def move(self, point, bounds=None):
        if point != self.point:
            self.moves += 1
        self.point = point
        if self.held and self.drag_start is not None and dist(self.drag_start, point) >= 0.008:
            self.dragged = True

    def button(self, down):
        if down == self.held:
            return
        if down:
            self.drag_start = self.point
            self.dragged = False
        else:
            self.report("drag" if self.dragged else "click")
        self.held = down

    def scroll(self, notches):
        self.report("scroll")

    @staticmethod
    def foreground():
        return 1

    def type_key(self, value):
        if value == "Enter":
            self.report("enter")
        return True


class ReplayVisionQ(VisionQ):
    def __init__(self):
        self.desktop = ReplayDesktop()
        self.init_input()
        self.mode = "navigate"
        self.board = None
        self.window_id = 0

    def feedback(self, message):
        pass

    def open_board(self):
        self.desktop.report("board")
        self.reset_pointer()

    def open_search(self):
        self.desktop.report("search")
        self.reset_pointer()


def parse_expectations(values):
    counts = {}
    if values == ["none"]:
        return counts
    for value in values:
        action, _, count = value.partition("=")
        if action not in ACTIONS or action in counts or not count.isdecimal():
            raise ValueError(f"Invalid expectation {value!r}. Use action=count or none.")
        counts[action] = int(count)
    return counts


def replay(path, app):
    import cv2

    if not path.is_file():
        raise ValueError(f"Clip not found: {path}")
    clip = cv2.VideoCapture(str(path))
    try:
        if not clip.isOpened():
            raise ValueError(f"Cannot open the clip: {path}")
        fps = clip.get(cv2.CAP_PROP_FPS)
        interval = 1 / fps if isfinite(fps) and 1 <= fps <= 240 else 1 / 30
        frame_count = 0
        first_position = 0.0
        now = -interval
        with ExitStack() as stack:
            detector = LandmarkDetector(*Tracker.open_models(stack))
            while True:
                ok, frame = clip.read()
                if not ok:
                    break
                position = clip.get(cv2.CAP_PROP_POS_MSEC) / 1000
                if frame_count == 0 and isfinite(position):
                    first_position = position
                timestamp = position - first_position
                now = timestamp if isfinite(timestamp) and timestamp > now else now + interval
                height, width = frame.shape[:2]
                if width > 640:
                    frame = cv2.resize(frame, (640, max(1, round(height * 640 / width))),
                                       interpolation=cv2.INTER_AREA)
                rgb = cv2.cvtColor(cv2.flip(frame, 1), cv2.COLOR_BGR2RGB)
                hands, eyes = detector.detect(rgb, now, track_face=True)
                app.desktop.now = now
                app.process_frame(hands, eyes, now)
                frame_count += 1
        if frame_count == 0:
            raise ValueError(f"No video frames were decoded: {path}")
        return frame_count, now
    finally:
        clip.release()


def main():
    parser = argparse.ArgumentParser(description="Check VisionQ gestures without sending input.")
    parser.add_argument("clip", type=Path, help="Local webcam video, such as an MP4")
    parser.add_argument("--expect", action="append", metavar="ACTION=COUNT",
                        help="Require exact action counts. Omitted actions must be zero. "
                             "Use 'none' to require no actions.")
    parser.add_argument("--expect-no-move", action="store_true",
                        help="Also require no pointer movement")
    args = parser.parse_args()
    try:
        expected = parse_expectations(args.expect or [])
        app = ReplayVisionQ()
        frames, duration = replay(args.clip, app)
    except (ValueError, RuntimeError, ImportError) as error:
        parser.exit(2, f"Replay error: {error}\n")
    print(f"\n{frames} frames, {duration:.2f}s, {app.desktop.moves} pointer updates")
    print("Actions: " + ", ".join(f"{action}={app.desktop.events[action]}" for action in ACTIONS))
    if app.desktop.held:
        print("The clip ended while a button was held. Record the release to check the action.")
    failures = []
    if args.expect is not None:
        failures.extend(f"{action}: expected {expected.get(action, 0)}, got {app.desktop.events[action]}"
                        for action in ACTIONS if app.desktop.events[action] != expected.get(action, 0))
        if app.desktop.held:
            failures.append("a button was still held when the clip ended")
    if args.expect_no_move and app.desktop.moves:
        failures.append(f"expected no pointer movement, got {app.desktop.moves} pointer updates")
    if failures:
        parser.exit(1, "\n".join(f"Check failed: {failure}" for failure in failures) + "\n")
    if args.expect is not None or args.expect_no_move:
        print("Check passed.")


if __name__ == "__main__":
    main()
