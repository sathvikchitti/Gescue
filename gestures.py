from dataclasses import dataclass
from math import dist, exp


@dataclass
class Hand:
    tip: tuple[float, float]
    pinch_ratio: float
    pointing: bool
    open_palm: bool
    scrolling: bool = False
    wrist: tuple[float, float] | None = None
    side: str = ""
    palm: tuple[float, float] | None = None

    @classmethod
    def from_landmarks(cls, landmarks, side=""):
        xy = [(point.x, point.y) for point in landmarks]
        xyz = [(point.x, point.y, point.z) for point in landmarks]
        wrist = xyz[0]
        palm = max(dist(wrist, xyz[9]), 0.001)
        extended = [
            dist(wrist, xyz[tip]) > dist(wrist, xyz[joint]) + palm * 0.22
            for tip, joint in ((8, 6), (12, 10), (16, 14), (20, 18))
        ]
        return cls(
            xy[8],
            dist(xyz[4], xyz[8]) / palm,
            extended[0] and sum(extended[1:]) <= 1,
            all(extended) and dist(xyz[4], xyz[8]) > palm * 0.55,
            extended == [True, True, False, False],
            xy[0],
            side,
            xy[9],
        )


@dataclass
class GestureFrame:
    pinched: bool = False
    pressed: bool = False
    released: bool = False
    shortcut: str = ""
    reserved: bool = False
    search_progress: float = 0.0
    search_needs_approach: bool = False
    writing_step: int = 0


class HandLock:
    """Keep the same hand through detection reordering and brief interruptions."""

    def __init__(self):
        self.active = None
        self.candidate = None
        self.seen_at = None

    @staticmethod
    def distance(first, second):
        wrist = dist(first.wrist or first.tip, second.wrist or second.tip)
        if first.palm and second.palm:
            return 0.65 * wrist + 0.35 * dist(first.palm, second.palm)
        return wrist

    @classmethod
    def match(cls, reference, hands):
        matches = []
        for hand in hands:
            difference = cls.distance(reference, hand)
            same_side = reference.side and reference.side == hand.side
            # Allow a brief handedness label flip only when the hand barely moved.
            conflicting_side = reference.side and hand.side and not same_side
            limit = 0.19 if same_side else 0.07 if conflicting_side else 0.14
            if difference <= limit:
                matches.append((difference + (0.025 if conflicting_side else 0), hand))
        return min(matches, key=lambda item: item[0])[1] if matches else None

    def update(self, hands, now):
        if self.active is not None:
            if now - self.seen_at <= 0.16:
                hand = self.match(self.active, hands)
                if hand is None:
                    return None, True
                self.active, self.seen_at = hand, now
                return hand, False
            self.active = None

        if not hands:
            self.candidate = None
            return None, False
        hand = self.match(self.candidate, hands) if self.candidate is not None else None
        if hand is not None and now - self.seen_at <= 0.13:
            self.active, self.seen_at, self.candidate = hand, now, None
            return hand, False
        self.candidate = next((hand for hand in hands if hand.pointing), hands[0])
        self.seen_at = now
        return None, False


class GestureState:
    def __init__(self):
        self.pinched = False
        self.awaiting_release = False
        self.search_since = None
        self.palm_since = None
        self.search_anchor = None
        self.eye_approach = None
        self.palm_anchor = None
        self.pinch_seen = None
        self.fired = False
        self.spread_since = None
        self.spread_step = 0
        self.two_hands = False
        self.last_two_hands = None

    def disarm(self):
        self.pinched = False
        self.awaiting_release = True
        self.interrupt_holds()
        self.eye_approach = None
        self.spread_since = None
        self.spread_step = 0
        self.last_two_hands = None

    def interrupt_holds(self):
        self.search_since = self.palm_since = self.pinch_seen = None
        self.search_anchor = self.palm_anchor = None

    @staticmethod
    def near_eye(hand, eyes):
        if (not eyes or not hand.wrist or hand.scrolling
                or not (hand.pointing or hand.pinch_ratio < 0.42)):
            return False
        left, right = sorted(eyes)
        width = max(right[0] - left[0], 0.08)
        x, y = hand.tip
        return any(
            -width * 0.18 < (x - eye[0]) * direction < width * 0.72
            and abs(y - eye[1]) < width * 0.36
            and (hand.wrist[0] - x) * direction > width * 0.30
            for eye, direction in ((left, -1), (right, 1))
        )

    def update_spread(self, hands, now):
        left, right = sorted(hands, key=lambda hand: hand.tip[0])
        separation = right.tip[0] - left.tip[0]
        aligned = abs(left.tip[1] - right.tip[1]) < 0.18
        pinched = all(hand.pinch_ratio < 0.42 for hand in hands)
        if self.spread_since is not None and now - self.spread_since > 2.5:
            self.spread_since, self.spread_step = None, 0
        if self.spread_step == 0 and pinched and aligned and separation < 0.13:
            self.spread_since, self.spread_step = now, 1
        elif self.spread_step == 1 and pinched and aligned and separation > 0.28:
            self.spread_step = 2
        elif (self.spread_step == 2 and all(hand.open_palm for hand in hands)
              and aligned and separation > 0.24):
            self.spread_since, self.spread_step = None, 0
            return "board"
        return ""

    def update(self, hand, eyes, now, *, second_hand=None, search=True,
               enter=True, writing=True):
        was_pinched = self.pinched
        if second_hand is not None:
            self.two_hands = True
            self.last_two_hands = now
            self.awaiting_release = True
            self.pinched = False
            self.interrupt_holds()
            shortcut = self.update_spread((hand, second_hand), now) if writing else ""
            return GestureFrame(released=was_pinched, reserved=True, shortcut=shortcut,
                                writing_step=self.spread_step)
        if self.spread_step and now - self.last_two_hands <= 0.30:
            # The hand tracker can lose a frame when the hands move apart.
            return GestureFrame(reserved=True, writing_step=self.spread_step)
        if hand is None:
            self.disarm()
            self.two_hands = self.fired = False
            return GestureFrame(released=was_pinched)

        # Keep a brief loss of the second hand from turning a two-hand pose into Enter.
        if self.two_hands:
            if hand.open_palm or hand.pinch_ratio < 0.42:
                return GestureFrame(reserved=True, writing_step=self.spread_step)
            self.two_hands = False
        self.spread_since, self.spread_step = None, 0

        near_eye = search and self.near_eye(hand, eyes)
        if search and eyes and not near_eye:
            eye_span = max(abs(eyes[0][0] - eyes[1][0]), 0.08)
            if min(dist(hand.tip, eye) for eye in eyes) > eye_span * 0.55:
                self.eye_approach = now
        open_palm = enter and hand.open_palm
        if near_eye or open_palm:
            self.pinched = False
            self.pinch_seen = None
            self.awaiting_release = True
            frame = GestureFrame(released=was_pinched, reserved=True)
            if near_eye:
                self.palm_since = None
                if self.search_since is None and (
                        self.eye_approach is None or now - self.eye_approach > 1.5):
                    frame.search_needs_approach = True
                    return frame
                if self.search_since is None or dist(hand.tip, self.search_anchor) > 0.033:
                    self.search_since = now
                    self.search_anchor = hand.tip
                frame.search_progress = min((now - self.search_since) / 0.60, 1.0)
                ready = frame.search_progress >= 1
            else:
                self.search_since = None
                base = hand.palm or hand.wrist or hand.tip
                if self.palm_since is None or dist(base, self.palm_anchor) > 0.045:
                    self.palm_since = now
                    self.palm_anchor = base
                ready = now - self.palm_since >= 0.24
            if ready and not self.fired:
                self.fired = True
                frame.shortcut = "search" if near_eye else "enter"
                if near_eye:
                    self.eye_approach = None
            return frame

        self.search_since = self.palm_since = None
        self.fired = False
        if self.awaiting_release:
            if hand.pinch_ratio < 0.42:
                return GestureFrame(reserved=True)
            self.awaiting_release = False

        if was_pinched:
            self.pinched = hand.pinch_ratio < 0.42
        elif hand.pinch_ratio < 0.29:
            if self.pinch_seen is None or now - self.pinch_seen > 0.14:
                self.pinch_seen = now
            elif now - self.pinch_seen >= 0.024:
                self.pinched = True
                self.pinch_seen = None
        else:
            self.pinch_seen = None
        return GestureFrame(self.pinched, self.pinched and not was_pinched,
                            was_pinched and not self.pinched)


class PointerMapper:
    def __init__(self):
        self.reset()

    def reset(self):
        self.position = None
        self.last_target = None
        self.last_time = None
        self.offset = (0.0, 0.0)

    @staticmethod
    def coordinates(point):
        return (point[0] - 0.18) / 0.64, (point[1] - 0.16) / 0.68

    def grab(self, point):
        if self.position is not None:
            self.offset = tuple(a - b for a, b in zip(self.position, self.coordinates(point)))

    def release(self):
        self.offset = (0.0, 0.0)
        self.last_target = None

    def map(self, point, now=None):
        target = tuple(min(1.0, max(0.0, value + offset))
                       for value, offset in zip(self.coordinates(point), self.offset))
        elapsed = 0.04 if now is None or self.last_time is None else now - self.last_time
        if self.position is None or elapsed > 0.20:
            self.position = target
        else:
            elapsed = max(elapsed, 0.001)
            movement = dist(self.position, target)
            speed = dist(self.last_target, target) / elapsed if self.last_target else 0.0
            alpha = 1 - exp(-elapsed * min(60.0, 9.0 + speed * 21.0 + movement * 45.0))
            self.position = tuple(
                current if current in (0, 1) else previous + (current - previous) * alpha
                for current, previous in zip(target, self.position)
            )
        self.last_target, self.last_time = target, now
        return self.position
