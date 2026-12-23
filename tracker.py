from contextlib import ExitStack
from dataclasses import dataclass
from queue import Empty, Full, Queue
from threading import Event, Thread
from time import monotonic

from gestures import Hand
from setup_models import MODELS


@dataclass(frozen=True)
class FaceGuide:
    eyes: tuple
    center: tuple
    radii: tuple
    nose: tuple

    @classmethod
    def from_landmarks(cls, points):
        left, right = sorted((points[234].x, points[454].x))
        top, bottom = sorted((points[10].y, points[152].y))
        eyes = tuple(sorted((points[i].x, points[i].y) for i in (33, 263)))
        eye_span = max(eyes[1][0] - eyes[0][0], 0.02)
        nose = (points[1].x, min(points[168].y, points[1].y) - eye_span * 0.08,
                max(points[2].y, points[1].y) + eye_span * 0.13, eye_span * 0.26)
        return cls(eyes, ((left + right) / 2, (top + bottom) / 2),
                   (max((right - left) / 2, 0.01), max((bottom - top) / 2, 0.01)), nose)

    def accepts(self, hand):
        nose_x, top, bottom, half_width = self.nose
        x, y = hand.tip
        if abs(x - nose_x) <= half_width and top <= y <= bottom:
            return False

        def inside(point):
            return sum(((axis - center) / radius) ** 2
                       for axis, center, radius in zip(point, self.center, self.radii)) <= 1.0

        # A real eye gesture has a fingertip at the face and its hand extending outside it.
        return not (hand.wrist and hand.palm and inside(hand.wrist) and inside(hand.palm))


class LandmarkDetector:
    def __init__(self, media, hands, face):
        self.media = media
        self.hands = hands
        self.face = face
        self.index = 0
        self.face_guide = None
        self.face_time = 0.0
        self.face_tracking = False
        self.last_timestamp = -1

    def detect(self, rgb, now, track_face):
        self.last_timestamp = max(self.last_timestamp + 1, int(now * 1000))
        image = self.media.Image(image_format=self.media.ImageFormat.SRGB, data=rgb)
        result = self.hands.detect_for_video(image, self.last_timestamp)
        hands = tuple(Hand.from_landmarks(points, side[0].category_name if side else "")
                      for points, side in zip(result.hand_landmarks, result.handedness))
        if not track_face:
            self.face_guide = None
        elif not self.face_tracking or self.index % 4 == 0:
            faces = self.face.detect_for_video(image, self.last_timestamp).face_landmarks
            if faces:
                self.face_guide = FaceGuide.from_landmarks(faces[0])
                self.face_time = now
        self.face_tracking = track_face
        self.index += 1
        if self.face_guide and now - self.face_time > 0.45:
            self.face_guide = None
        if self.face_guide:
            hands = tuple(hand for hand in hands if self.face_guide.accepts(hand))
        return hands, self.face_guide.eyes if self.face_guide else None


class Tracker(Thread):
    def __init__(self, camera_index):
        super().__init__(daemon=True)
        self.camera_index = camera_index
        self.frames = Queue(maxsize=1)
        self.stop = Event()
        self.face_tracking_enabled = Event()
        self.error = None
        self.tracking_error = None

    def latest(self):
        try:
            return self.frames.get_nowait()
        except Empty:
            return None

    def run(self):
        try:
            self.capture()
        except Exception as error:
            self.error = str(error)

    def capture(self):
        try:
            import cv2
        except ImportError:
            raise RuntimeError("OpenCV is missing. Run setup.cmd and reopen VisionQ.") from None

        camera = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
        try:
            if not camera.isOpened():
                camera.release()
                camera = cv2.VideoCapture(self.camera_index)
            if not camera.isOpened():
                raise RuntimeError("Camera unavailable. Connect a webcam and check Windows camera access.")
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            with ExitStack() as stack:
                hands = face = media = None
                try:
                    media, hands, face = self.open_models(stack)
                except Exception as error:
                    self.tracking_error = str(error)
                self.read_frames(cv2, camera, media, hands, face)
        finally:
            camera.release()

    @staticmethod
    def open_models(stack):
        try:
            import mediapipe as mp
        except ImportError:
            raise RuntimeError("MediaPipe is missing. Run setup.cmd to enable gestures.") from None
        vision = mp.tasks.vision
        hand_path = MODELS / "hand_landmarker.task"
        face_path = MODELS / "face_landmarker.task"
        if not hand_path.is_file() or not face_path.is_file():
            raise RuntimeError("Tracking models are missing. Run setup.cmd to enable gestures.")
        hands = stack.enter_context(vision.HandLandmarker.create_from_options(
            vision.HandLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_buffer=hand_path.read_bytes()),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=2,
                min_hand_detection_confidence=0.30,
                min_hand_presence_confidence=0.35,
            )
        ))
        face = stack.enter_context(vision.FaceLandmarker.create_from_options(
            vision.FaceLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_buffer=face_path.read_bytes()),
                running_mode=vision.RunningMode.VIDEO,
                num_faces=1,
            )
        ))
        return mp, hands, face

    def read_frames(self, cv2, camera, media, hands, face):
        detector = LandmarkDetector(media, hands, face) if hands is not None else None
        failures = 0
        next_frame = monotonic()
        while not self.stop.is_set():
            delay = next_frame - monotonic()
            if delay > 0 and self.stop.wait(delay):
                break
            next_frame = monotonic() + 1 / 25
            ok, bgr = camera.read()
            if not ok:
                failures += 1
                if failures >= 10:
                    raise RuntimeError("The camera stopped returning frames.")
                continue
            failures = 0
            now = monotonic()
            rgb = cv2.cvtColor(cv2.flip(bgr, 1), cv2.COLOR_BGR2RGB)
            detected_hands, eyes = (detector.detect(rgb, now, self.face_tracking_enabled.is_set())
                                    if detector else ((), None))
            preview = cv2.resize(rgb, (320, 240), interpolation=cv2.INTER_AREA)
            ppm = b"P6\n320 240\n255\n" + preview.tobytes()
            frame = (ppm, detected_hands, eyes, now)
            try:
                self.frames.put_nowait(frame)
            except Full:
                self.latest()
                self.frames.put_nowait(frame)
