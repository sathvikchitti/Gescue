# VisionQ

VisionQ uses a Windows webcam to move the pointer, select and open items, search, and enter handwritten text. The floating window shows a mirrored live preview. VisionQ processes camera frames and handwriting locally.

## Run on Windows

Use 64-bit Python 3.13 with Tkinter and a webcam. Open PowerShell in this folder and run:

```powershell
.\run.cmd
```

The first run creates a project-local virtual environment and downloads the MediaPipe hand and face models. Use `.\run.cmd --camera 1` to select a second webcam. If setup fails, rerun `setup.cmd`. If the webcam is unavailable, close other apps using it and check desktop-app camera access in Windows Settings.

If VisionQ reports a Tcl/Tk startup error, run `python -m tkinter`. If that also fails, repair the Python installation's Tcl/Tk component.

## Gesture controls

| Photo | Gesture | Action |
| --- | --- | --- |
| 1 | Extend your index finger and move it. | Move the pointer. |
| 2 | Touch your index finger to your thumb, then release. | Click. Pinch twice quickly to double-click, or hold the pinch and move to drag. |
| | Extend your index and middle fingers together and move them vertically. | Scroll from the current pointer position. |
| 3 | Hold one open palm still briefly. | Press Enter to open the selected item or confirm. |
| 4–6 | Bring two pinched hands together, pull them apart while pinched, then open both palms. | Open the Writing Board. |
| 7 | Start with your hand away from your face. Bring the fingertip beside the outer corner of either eye and hold it there for about 0.6 seconds. | Open Windows Search or focus the active browser's address bar, and open the Writing Board. |

Gestures start paused. Choose **Enable** or press **Ctrl+Alt+F8** to toggle them. VisionQ maps the pointer to the monitor it was on when you enabled gestures. To switch monitors, pause, move the pointer to the other monitor, and enable again. Choose **Draw** to draw in an active app such as Paint by holding a pinch and moving your hand.

## Write and search

1. Open the board with the two-hand gesture or choose **Write** while the intended app has a text field focused. The eye gesture or the **Search** button opens the board with a search target.
2. Use the same pointer on the board. Point inside the pad, hold a pinch to draw a stroke, and release to lift the pen. A mouse, pen, or touch also works.
3. Print an uppercase-shaped letter anywhere on the pad and pause briefly for a preview. The ink stays on the pad so you can add missing strokes. Choose **Next letter** to keep the result and start on a fresh pad, or write several separated letters side by side. Choose a match for every **?** before sending. Use the arrows to review earlier characters, **Space** between words, and **ABC / 123** to switch to digits and symbols.
4. Choose **Insert** to type into the active app and keep the board open. Hold one open palm to insert the draft and press Enter. In a supported browser, one open palm runs the search. In Windows Search, it fills the query so you can inspect the results.

The recognizer uses templates for printed English letters, digits, and common symbols. **Undo stroke** removes the latest mark. **Redraw** clears the pad and keeps the text you already accepted. **Clear all** resets the whole draft. Keep the pointing hand away from the center of your face while moving the cursor. The outer-eye search gesture remains available.

## Check the changes live

1. Run `./run.cmd` from PowerShell, open a blank Notepad window, focus its editor, and enable gestures.
2. Point and move slowly. Bring your other hand into view, then briefly hide your pointing hand. Check that the pointer stays with the first hand and pauses during the interruption.
3. Pinch and release three separate times over a safe target. Check for one click per pinch. In Notepad, type a line first and hold a pinch while moving across it to check that dragging selects text.
4. Move an open palm through the camera view, then hold it still. The moving palm should leave the text unchanged. The steady palm should insert exactly one newline, even if you keep holding it.
5. With the browser or desktop active, start with your hand away from your face, point beside the outer eye, and hold. Search and the Writing Board should open once. Close the board between tries.
6. Touch your nose, adjust your glasses, and rest your hands. Check for unintended clicks, Enter, or search. Open the Writing Board with the two-hand gesture and try a deliberate pinch stroke to check that the pen stays lifted until the pinch is confirmed.

## Replay a webcam recording

Record short MP4 clips with Windows Camera. Record one clip for ordinary movements and another for an intentional gesture. Leave a short neutral pause between repetitions and release the gesture before stopping. Use paths to your actual clips in the commands below.

```powershell
.\.venv\Scripts\python.exe replay.py ".\ordinary-movements.mp4" --expect none
.\.venv\Scripts\python.exe replay.py ".\three-pinches.mp4" --expect click=3
.\.venv\Scripts\python.exe replay.py ".\one-search.mp4" --expect search=1
```

Replay uses the live navigation logic and prints action timestamps without sending input to Windows. Each expectation also requires zero actions of the other types. `--expect none` checks for actions such as clicks and search, and `--expect-no-move` additionally checks pointer updates. A failed check returns exit code 1. Run without `--expect` to inspect the counts for a new clip.
