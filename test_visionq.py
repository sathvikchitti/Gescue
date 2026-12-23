import unittest
from time import monotonic
from unittest.mock import Mock

from airwriting import DIGITS_AND_SYMBOLS, GLYPHS, decode, recognize, recognize_line, scan_line
from gestures import GestureFrame, GestureState, Hand, HandLock, PointerMapper
from replay import ReplayVisionQ, parse_expectations
from tracker import FaceGuide
from visionq import VisionQ
from writing_board import WritingBoard


class GestureTests(unittest.TestCase):
    def test_face_filter_rejects_nose_but_keeps_eye_gesture(self):
        guide = FaceGuide(((0.43, 0.44), (0.57, 0.44)), (0.50, 0.48),
                          (0.10, 0.15), (0.50, 0.43, 0.52, 0.033))
        nose = Hand((0.50, 0.49), 0.11, True, False, wrist=(0.46, 0.55), palm=(0.49, 0.52))
        cheek = Hand((0.54, 0.54), 0.45, True, False, wrist=(0.46, 0.55), palm=(0.49, 0.52))
        pointing = Hand((0.19, 0.44), 0.87, True, False, wrist=(0.17, 0.65), palm=(0.18, 0.56))
        eye = Hand((0.415, 0.437), 0.13, False, False, wrist=(0.31, 0.59), palm=(0.37, 0.51))
        self.assertFalse(guide.accepts(nose))
        self.assertFalse(guide.accepts(cheek))
        self.assertTrue(guide.accepts(pointing))
        self.assertTrue(guide.accepts(eye))
        self.assertTrue(GestureState.near_eye(eye, guide.eyes))

    def test_pinch_hysteresis_and_tracking_loss(self):
        state = GestureState()
        pointing = lambda ratio: Hand((0.5, 0.45), ratio, True, False)
        self.assertFalse(state.update(pointing(0.24), None, 0).pressed)
        self.assertTrue(state.update(pointing(0.24), None, 0.04).pressed)
        self.assertTrue(state.update(pointing(0.34), None, 0.1).pinched)
        self.assertTrue(state.update(None, None, 0.2).released)
        self.assertFalse(state.update(pointing(0.24), None, 0.3).pressed)
        self.assertFalse(state.update(pointing(0.5), None, 0.4).pinched)
        self.assertFalse(state.update(pointing(0.24), None, 0.5).pressed)
        self.assertTrue(state.update(pointing(0.24), None, 0.54).pressed)

    def test_one_pinch_detection_cannot_start_ink(self):
        state = GestureState()
        closed = Hand((0.36, 0.4), 0.16, False, False)
        open_hand = Hand((0.36, 0.4), 0.60, True, False)
        self.assertFalse(state.update(closed, None, 0.0).pressed)
        self.assertFalse(state.update(open_hand, None, 0.04).released)

    def test_search_hold_fires_once(self):
        state = GestureState()
        eyes = [(0.43, 0.46), (0.58, 0.46)]
        hand = Hand((0.41, 0.46), 0.13, False, False, wrist=(0.30, 0.56))
        away = Hand((0.30, 0.58), 0.80, True, False, wrist=(0.27, 0.68))
        self.assertEqual(state.update(hand, eyes, 0.0).shortcut, "")
        self.assertEqual(state.update(hand, eyes, 0.65).shortcut, "")
        state.update(away, eyes, 0.8)
        self.assertTrue(state.update(hand, eyes, 1.0).reserved)
        self.assertEqual(state.update(hand, eyes, 1.3).shortcut, "")
        self.assertEqual(state.update(hand, eyes, 1.61).shortcut, "search")
        self.assertEqual(state.update(hand, eyes, 2.5).shortcut, "")

    def test_single_open_palm_sends_enter_once(self):
        state = GestureState()
        palm = Hand((0.3, 0.4), 1.0, False, True)
        self.assertTrue(state.update(palm, None, 0.0).reserved)
        self.assertEqual(state.update(palm, None, 0.1).shortcut, "")
        self.assertEqual(state.update(palm, None, 0.25).shortcut, "enter")
        self.assertEqual(state.update(palm, None, 0.6).shortcut, "")

    def test_moving_palm_must_settle_before_enter(self):
        state = GestureState()
        palm = lambda x: Hand((x, 0.4), 1.0, False, True, palm=(x, 0.52))
        state.update(palm(0.3), None, 0.0)
        state.update(palm(0.4), None, 0.15)
        self.assertEqual(state.update(palm(0.48), None, 0.30).shortcut, "")
        self.assertEqual(state.update(palm(0.48), None, 0.50).shortcut, "")
        self.assertEqual(state.update(palm(0.48), None, 0.55).shortcut, "enter")

    def test_two_hands_open_board_after_ordered_spread(self):
        state = GestureState()
        pinch = lambda x: Hand((x, 0.5), 0.15, False, False)
        palm = lambda x: Hand((x, 0.3), 1.0, False, True)
        self.assertEqual(state.update(palm(0.2), None, 0, second_hand=palm(0.8)).shortcut, "")
        self.assertEqual(state.update(pinch(0.47), None, 0.1,
                                      second_hand=pinch(0.51)).writing_step, 1)
        self.assertTrue(state.update(None, None, 0.15).reserved)
        self.assertEqual(state.update(pinch(0.29), None, 0.3,
                                      second_hand=pinch(0.72)).writing_step, 2)
        result = state.update(palm(0.2), None, 0.8, second_hand=palm(0.8))
        self.assertEqual(result.shortcut, "board")
        self.assertEqual(state.update(palm(0.2), None, 1.1).shortcut, "")
        self.assertEqual(state.update(palm(0.2), None, 1.5).shortcut, "")

    def test_mapper_reaches_monitor_edges(self):
        mapper = PointerMapper()
        x, y = mapper.map((0.5, 0.5))
        self.assertAlmostEqual(x, 0.5)
        self.assertAlmostEqual(y, 0.5)
        self.assertEqual(mapper.map((0.12, 0.9)), (0.0, 1.0))

    def test_pinch_anchor_does_not_jump_when_index_finger_bends(self):
        mapper = PointerMapper()
        start = mapper.map((0.5, 0.4), 1.0)
        mapper.grab((0.53, 0.45))
        self.assertEqual(mapper.map((0.53, 0.45), 1.04), start)
        self.assertGreater(mapper.map((0.6, 0.45), 1.08)[0], start[0])

    def test_recognizes_digits_without_mixing_them_with_letters(self):
        strokes = [[(0.2 + x * 0.021, 0.2 + y * 0.043) for x, y in stroke]
                   for stroke in decode(DIGITS_AND_SYMBOLS["7"][0])]
        self.assertEqual(recognize(strokes, 2, numeric=True)[0], "7")
        self.assertNotIn("7", recognize(strokes, 2))

    def test_airwriting_returns_p_for_an_independent_trace(self):
        trace = [[(0.29, 0.74), (0.29, 0.26), (0.43, 0.27), (0.49, 0.32),
                  (0.49, 0.41), (0.43, 0.48), (0.29, 0.48)]]
        self.assertIn("P", recognize(trace, 4 / 3))
        self.assertEqual(recognize([[(0.3, 0.3), (0.31, 0.31)]]), [])

    def test_reads_multiple_letters_and_a_word_gap(self):
        strokes = []
        for letter, offset in zip("PENUP", (0.04, 0.17, 0.30, 0.52, 0.65)):
            strokes.extend([(offset + x * 0.018, 0.2 + y * 0.042) for x, y in stroke]
                           for stroke in decode(GLYPHS[letter][0]))
        self.assertEqual("".join(choices[0] for choices in recognize_line(strokes, 2.333)),
                         "PEN UP")

    def test_ambiguous_dash_and_underscore_need_review(self):
        matches = scan_line([[(0.2, 0.55), (0.35, 0.55)]], 2.333, numeric=True)
        self.assertTrue(matches[0].needs_review)
        self.assertIn("-", matches[0].choices)
        self.assertIn("_", matches[0].choices)


class WritingBoardTests(unittest.TestCase):
    def setUp(self):
        self.board = WritingBoard.__new__(WritingBoard)
        self.board.app = Mock(board=self.board)
        self.board.timer = None
        self.board.active_stroke = None
        self.board.strokes = []
        self.board.pending = []
        self.board.draft = []
        self.board.review_index = None
        self.board.choices = [Mock() for _ in range(3)]
        self.board.caps = False
        self.board.numeric = False
        for name in ("canvas", "hint", "review_label", "text"):
            setattr(self.board, name, Mock())

    def test_ambiguous_ink_is_never_sent_before_selection(self):
        self.board.numeric = True
        self.board.strokes = [[(0.2, 0.55), (0.35, 0.55)]]
        self.board.confirm()
        self.board.app.submit_text.assert_not_called()
        index = self.board.pending[0].choices.index("-")
        self.board.choose(index)
        self.board.confirm()
        self.board.app.submit_text.assert_called_once_with("-", enter=True)

    def test_preview_does_not_split_a_letter_when_user_adds_stroke_late(self):
        board = self.board
        board.strokes = [[(0.25, 0.25), (0.42, 0.25)]]
        board.preview_ink()
        self.assertEqual(board.draft, [])
        self.assertEqual(len(board.strokes), 1)
        board.start_stroke((0.335, 0.25))
        board.extend_stroke((0.335, 0.78))
        self.assertTrue(board.preview_ink())
        self.assertEqual(board.pending[0].choices[0], "t")
        self.assertTrue(board.commit_ink())
        self.assertEqual(board.draft[0].choices[0], "t")


class DesktopFlowTests(unittest.TestCase):
    def setUp(self):
        self.app = VisionQ.__new__(VisionQ)
        self.app.desktop = Mock()
        self.app.gestures = GestureState()
        self.app.pointer = PointerMapper()

    def test_stale_camera_releases_held_button(self):
        self.app.desktop.pause_held.return_value = False
        self.app.root = Mock()
        self.app.tracker = Mock(error=None, tracking_error=None)
        self.app.tracker.latest.return_value = None
        self.app.last_frame = monotonic() - 1
        self.app.board = None
        self.app.tick()
        self.app.desktop.button.assert_called_once_with(False)

    def test_board_skips_changed_target(self):
        self.app.board = Mock()
        self.app.destination = "app"
        self.app.text_target = 2
        self.app.desktop.foreground.return_value = 3
        self.app.submit_text("paint")
        self.app.desktop.type_key.assert_not_called()

    def test_search_routes_browser_and_windows(self):
        self.app.open_board = Mock()
        self.app.desktop.foreground.return_value = 2
        self.app.desktop.executable.return_value = "chrome.exe"
        self.app.open_search()
        self.app.desktop.focus_address_bar.assert_called_once_with()
        self.app.open_board.assert_called_once_with("browser", 2)
        self.app.desktop.executable.return_value = "explorer.exe"
        self.app.open_search()
        self.app.desktop.open_windows_search.assert_called_once_with()
        self.app.open_board.assert_called_with("windows")

    def test_send_search_text(self):
        self.app.board = Mock()
        self.app.close_board = Mock()
        self.app.notify = Mock()
        self.app.destination = "browser"
        self.app.text_target = 2
        self.app.desktop.foreground.return_value = 2
        self.app.submit_text("paint")
        self.assertEqual([args[0] for args, _ in self.app.desktop.type_key.call_args_list],
                         ["paint", "Enter"])
        self.app.desktop.type_key.reset_mock()
        self.app.destination = "windows"
        self.app.desktop.executable.return_value = "searchhost.exe"
        self.app.submit_text("paint")
        self.app.desktop.type_key.assert_called_once_with("paint")

    def test_pointer_selects_once_on_release(self):
        self.app.board = None
        self.app.mode = "navigate"
        self.app.selecting = False
        self.app.desktop.held = False
        hand = Hand((0.4, 0.4), 0.15, False, False)
        self.app.pointer.map(hand.tip)
        self.app.drive_pointer(hand, GestureFrame(pinched=True, pressed=True), 1.0)
        self.app.desktop.button.assert_not_called()
        self.app.drive_pointer(hand, GestureFrame(released=True), 1.08)
        self.assertEqual([args[0] for args, _ in self.app.desktop.button.call_args_list],
                         [True, False])

    def test_single_frame_pinch_does_not_click(self):
        self.app.board = None
        self.app.mode = "navigate"
        self.app.selecting = False
        hand = Hand((0.4, 0.4), 0.15, False, False)
        self.app.pointer.map(hand.tip)
        self.app.drive_pointer(hand, GestureFrame(pinched=True, pressed=True), 1.0)
        self.app.drive_pointer(hand, GestureFrame(released=True), 1.04)
        self.app.desktop.button.assert_called_once_with(False)

    def test_write_targets_active_app(self):
        self.app.window_id = 1
        self.app.board = Mock()
        self.app.destination = "app"
        self.app.text_target = 2
        self.app.close_board = Mock()
        self.app.notify = Mock()
        self.app.desktop.foreground.return_value = 2
        self.app.submit_text("hello")
        self.app.desktop.type_key.assert_called_once_with("hello")
        self.app.close_board.assert_not_called()

    def test_app_enter_inserts_draft_then_sends_enter(self):
        self.app.board = Mock()
        self.app.destination = "app"
        self.app.text_target = 2
        self.app.notify = Mock()
        self.app.desktop.foreground.return_value = 2
        self.assertTrue(self.app.submit_text("hello", enter=True))
        self.assertEqual([args[0] for args, _ in self.app.desktop.type_key.call_args_list],
                         ["hello", "Enter"])

    def test_navigation_hold_and_motion_drags_without_second_click(self):
        self.app.board = None
        self.app.mode = "navigate"
        self.app.desktop.held = False
        self.app.desktop.button.side_effect = lambda down: setattr(self.app.desktop, "held", down)
        start = Hand((0.4, 0.4), 0.15, False, False)
        end = Hand((0.5, 0.4), 0.15, False, False)
        self.app.pointer.map(start.tip, 1.0)
        self.app.drive_pointer(start, GestureFrame(pinched=True, pressed=True), 1.04)
        self.app.drive_pointer(start, GestureFrame(pinched=True), 1.12)
        self.app.desktop.button.assert_not_called()
        self.app.drive_pointer(end, GestureFrame(pinched=True), 1.24)
        self.app.desktop.button.assert_called_once_with(True)
        self.app.desktop.move.assert_called_once()
        self.app.drive_pointer(end, GestureFrame(released=True), 1.28)
        self.assertEqual([args[0] for args, _ in self.app.desktop.button.call_args_list],
                         [True, False])

    def test_tracker_result_order_does_not_change_active_hand(self):
        primary = Hand((0.35, 0.4), 0.6, True, False, wrist=(0.35, 0.5), side="Right")
        resting = Hand((0.62, 0.4), 0.6, False, False, wrist=(0.62, 0.5), side="Left")
        lock = HandLock()
        self.assertEqual(lock.update((primary, resting), 0.0), (None, False))
        self.assertEqual(lock.update((resting, primary), 0.04), (primary, False))
        self.assertEqual(lock.update((resting,), 0.08), (None, True))
        self.assertEqual(lock.update((resting, primary), 0.12), (primary, False))
        self.assertEqual(lock.update((resting,), 0.30), (None, False))
        self.assertEqual(lock.update((resting,), 0.34), (resting, False))


class ReplayTests(unittest.TestCase):
    def test_replay_uses_live_click_and_enter_processing(self):
        app = ReplayVisionQ()
        pointing = Hand((0.35, 0.4), 0.60, True, False)
        pinched = Hand((0.35, 0.4), 0.15, False, False)
        palm = Hand((0.35, 0.4), 0.90, False, True)
        for index, hand in enumerate(
                [pointing, pointing, pinched, pointing, pinched, pinched,
                 pinched, pinched, pointing] + [palm] * 9):
            app.desktop.now = index * 0.04
            app.process_frame((hand,), None, app.desktop.now)
        self.assertEqual(dict(app.desktop.events), {"click": 1, "enter": 1})

    def test_replay_expectations_reject_conflicting_values(self):
        self.assertEqual(parse_expectations(["click=2", "enter=1"]), {"click": 2, "enter": 1})
        self.assertEqual(parse_expectations(["none"]), {})
        with self.assertRaises(ValueError):
            parse_expectations(["click=1", "click=2"])

    def test_interruption_freezes_cursor_and_requires_a_fresh_pinch(self):
        app = ReplayVisionQ()
        primary = Hand((0.35, 0.4), 0.60, True, False, wrist=(0.32, 0.5), side="Right")
        other = Hand((0.71, 0.4), 0.60, True, False, wrist=(0.70, 0.5), side="Left")
        pinch = Hand((0.35, 0.4), 0.15, False, False, wrist=(0.32, 0.5), side="Right")
        app.process_frame((primary,), None, 0.00)
        app.process_frame((primary,), None, 0.04)
        pointer = app.desktop.point
        app.process_frame((pinch,), None, 0.08)
        app.process_frame((other,), None, 0.12)
        self.assertEqual(app.desktop.point, pointer)
        app.process_frame((pinch,), None, 0.16)
        app.process_frame((primary,), None, 0.20)
        self.assertEqual(app.desktop.events["click"], 0)


if __name__ == "__main__":
    unittest.main()
