"""Event annotation panel with dispatch-lag-immune timestamps.

Key fix
-------
Timestamps are derived from ``QKeyEvent.timestamp()`` -- the timestamp the
operating system attached to the input event when the key was physically
pressed -- rather than from ``time.time()`` at the moment Qt happens to
dispatch the event to the handler.

If the Qt main thread stalls (blocking ``thread.wait()`` calls, USRP stream
callbacks, plot redraws), queued key events are all dispatched in the same
event-loop iteration. Wall-clock timestamps taken in the handler then collapse
to within a few milliseconds of each other. Hardware timestamps do not.
"""

import ctypes
import os
import sys
import time

import qtawesome as qta
from PyQt6.QtWidgets import (
    QApplication,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QTextEdit,
    QToolButton,
)
from PyQt6.QtCore import Qt, pyqtSignal, QEvent

from bioview.utils import get_qcolor


class AnnotateEventPanel(QGroupBox):
    logEvent = pyqtSignal(str, str)

    # --- Presenter / remote-control bindings -------------------------------
    KEY_MAP = {
        Qt.Key.Key_PageUp:     '含藥水 (Hold Water)',
        Qt.Key.Key_PageDown:   '吞藥水 (Swallow Water)',
        Qt.Key.Key_VolumeUp:   '吞口水 (Swallow Saliva)',
        Qt.Key.Key_VolumeDown: '結束 (End)',
    }

    # Ignore a repeat of the SAME key within this window (contact bounce).
    # Different keys are never suppressed.
    REPEAT_GUARD_S = 0.15

    # Warn in the log panel when Qt dispatched an event this late.
    LAG_WARN_S = 0.05

    # A computed lag beyond this means the event timestamp is unusable.
    MAX_LAG_S = 5.0

    ENCODING = 'utf-8-sig'  # BOM so Excel opens the log without mojibake

    def __init__(self, config, parent=None):
        super().__init__('Mark Events', parent)

        self.config = config
        self.log_path = config.get_log_path()

        self.start_time = None          # time.monotonic() at T=0
        self._output_stem = None        # <recording>.h5 path without extension
        self._log_file = None           # opened on the first mark; kept open: open() can block for ms
        self._hw_ref = None             # (hw_ms, monotonic_s) pair at the same instant
        self._last_press = {}           # key -> monotonic time of last accept
        self._button_press = None       # (press_time, lag) of the pending button click

        layout = QHBoxLayout()
        self.annotation_box = QPlainTextEdit(self)
        self.annotation_box.setReadOnly(False)
        layout.addWidget(self.annotation_box)

        self.make_annotation_button = QToolButton()
        self.make_annotation_button.setText('Mark Event')
        self.make_annotation_button.setIcon(
            qta.icon('fa6s.pen-to-square', color=get_qcolor('orange'))
        )
        self.make_annotation_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextUnderIcon
        )
        self.make_annotation_button.setEnabled(True)
        # NOTE: clicked emits `checked: bool`. Connecting the slot directly
        # would pass False as `custom_text`. Wrap it.
        self.make_annotation_button.clicked.connect(
            lambda: self._on_button_clicked()
        )
        layout.addWidget(self.make_annotation_button)

        self.setLayout(layout)

        # Application-wide filter: presenter keys are captured regardless of
        # which widget currently holds focus. Previously QPlainTextEdit ate
        # PageUp/PageDown before MainWindow.keyPressEvent ever saw them.
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    # ------------------------------------------------------------------
    # Key capture
    # ------------------------------------------------------------------
    def eventFilter(self, obj, event):
        # Cheap type check first: this filter sees every event in the app.
        if event.type() == QEvent.Type.KeyPress:
            if self._handle_key_press(event):
                return True  # consumed
        elif event.type() == QEvent.Type.MouseButtonPress \
                and obj is self.make_annotation_button \
                and event.button() == Qt.MouseButton.LeftButton:
            # clicked fires on release - remember when it was pressed
            self._button_press = self._press_time(event)
        return super().eventFilter(obj, event)

    def _on_button_clicked(self):
        pending, self._button_press = self._button_press, None
        if pending is None:  # activated from the keyboard: 'now' is right
            self.record_annotation()
        else:
            press_time, lag = pending
            self.record_annotation(press_time=press_time, lag=lag)

    def _handle_key_press(self, event):
        """Return True if the key was consumed as an event mark."""
        label = self.KEY_MAP.get(event.key())
        if label is None:
            return False

        # Let the user type / scroll normally inside text entry widgets.
        focus = QApplication.focusWidget()
        if isinstance(focus, (QPlainTextEdit, QLineEdit, QTextEdit)):
            return False

        # Held-down key -> OS auto-repeat. One press, one mark.
        if event.isAutoRepeat():
            return True

        press_time, lag = self._press_time(event)

        last = self._last_press.get(event.key())
        if last is not None and (press_time - last) < self.REPEAT_GUARD_S:
            return True  # contact bounce on the same button
        self._last_press[event.key()] = press_time

        self.record_annotation(label, press_time=press_time, lag=lag)
        return True

    def _press_time(self, event):
        """Recover the true press time on the monotonic clock.

        ``event.timestamp()`` is milliseconds on the platform's input clock
        (X server time on Linux, GetMessageTime on Windows). Its epoch is
        unrelated to ``time.monotonic()``, so it is mapped through
        ``_hw_ref``, measured at T=0 by ``_calibrate_hw_clock()``.

        Where that can't be measured, the first event seeds it instead.
        Dispatch lag is always >= 0, so any event that would land after its
        own receive time shows the reference is too late - move it earlier.

        Returns (press_time_monotonic, dispatch_lag_seconds).
        """
        t_recv = time.monotonic()
        hw_ms = event.timestamp()

        if not hw_ms:  # synthetic / injected events report 0
            return t_recv, 0.0

        if self._hw_ref is None:
            self._hw_ref = (hw_ms, t_recv)

        ref_ms, ref_mono = self._hw_ref
        # Signed difference on the 32-bit ms clock (wraps every ~49.7 days)
        d_ms = ((hw_ms - ref_ms + 2**31) % 2**32) - 2**31
        press_time = ref_mono + d_ms / 1000.0

        if press_time > t_recv:
            self._hw_ref = (ref_ms, ref_mono - (press_time - t_recv))
            press_time = t_recv
        elif t_recv - press_time > self.MAX_LAG_S:
            # Not a stall this long - the timestamp isn't on the clock we
            # calibrated against. Don't trust it.
            return t_recv, 0.0

        return press_time, t_recv - press_time

    @staticmethod
    def _calibrate_hw_clock():
        """Pair the input-event clock with time.monotonic(), or None.

        On Windows the event timestamp is GetTickCount(), which only ticks
        every ~15.6 ms. Sampling right at a tick edge makes the pair accurate
        to well under 1 ms instead of up to one tick.
        """
        if sys.platform != 'win32':
            return None
        try:
            get_tick = ctypes.windll.kernel32.GetTickCount
            get_tick.restype = ctypes.c_uint32
            start = get_tick()
            deadline = time.monotonic() + 0.05
            while True:
                tick = get_tick()
                mono = time.monotonic()
                if tick != start or mono > deadline:
                    return tick, mono
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Theme handling (unchanged)
    # ------------------------------------------------------------------
    def _update_icons(self):
        self.make_annotation_button.setIcon(
            qta.icon('fa6s.pen-to-square', color=get_qcolor('orange'))
        )

    def event(self, event):
        if event.type() == QEvent.Type.ApplicationPaletteChange:
            self._update_icons()
        return super().event(event)

    # ------------------------------------------------------------------
    # Session lifecycle
    # ------------------------------------------------------------------
    def set_start_time(self):
        """Define a provisional T=0. No files are created here - see _open_files().

        When a receiver reports its first sample, set_data_start_time() moves
        T=0 onto it; this value only stands if none does (e.g. BIOPAC only).
        """
        self._close_files()
        self._output_stem = None
        self.start_time = time.monotonic()
        self._hw_ref = self._calibrate_hw_clock()
        self._last_press.clear()
        self._button_press = None

    def set_data_start_time(self, first_sample_time):
        """Align T=0 with the first sample in the data file (monotonic s)."""
        self.start_time = first_sample_time

    def set_output_path(self, data_path):
        """Name the annotation file after this recording's data file.

        The .log takes the .h5's stem so the pair always shares a
        number. Deriving it independently (get_unique_path on the .log) would
        drift out of step with the .h5 as soon as a recording without any
        annotation leaves no .log behind.
        """
        self._output_stem = os.path.splitext(str(data_path))[0]

    def _open_files(self):
        """Create and open the annotation file. Called on the first mark only,
        so a recording without annotations leaves no .log behind."""
        self._close_files()
        if self._output_stem is not None:
            self.log_path = self._output_stem + '.log'
        else:  # marked before any recording has started
            self.log_path = str(self.config.get_log_path())

        try:
            self._log_file = open(
                self.log_path, 'a', encoding=self.ENCODING, newline=''
            )
        except Exception as e:
            self.logEvent.emit('error', f'Could not open annotation log: {e}')
            return

        self.logEvent.emit(
            'info', f'Annotation path updated to: {self.log_path}'
        )

    def _close_files(self):
        if self._log_file is not None:
            try:
                self._log_file.flush()
                self._log_file.close()
            except Exception:
                pass
        self._log_file = None

    def shutdown(self):
        """Call from MainWindow.stop_recording() / closeEvent()."""
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self._close_files()

    # ------------------------------------------------------------------
    # Writing marks
    # ------------------------------------------------------------------
    def record_annotation(self, custom_text=None, press_time=None, lag=0.0):
        """Write one event mark.

        press_time -- monotonic time the event really happened (key/button
                      press, prompt onset). Omitted, 'now' is used.
        lag        -- how late Qt dispatched the event, for diagnostics.
        """
        try:
            if press_time is None:
                press_time = time.monotonic()

            if self.start_time is None:
                elapsed = None
                time_str = '0.00s (Not Running)'
                self.logEvent.emit(
                    'warning',
                    'Event marked before recording started; time is not valid.'
                )
            else:
                elapsed = press_time - self.start_time
                time_str = f'{elapsed:.3f}s'

            annotation = custom_text if custom_text else \
                self.annotation_box.toPlainText()
            if not annotation.strip():
                return

            if self._log_file is None:
                self._open_files()
                if self._log_file is None:
                    return

            # Format unchanged, so existing parsers still work.
            self._log_file.write(f'{time_str} - {annotation}\n')
            self._log_file.flush()

            if not custom_text:
                self.annotation_box.clear()

            if lag > self.LAG_WARN_S:
                self.logEvent.emit(
                    'warning',
                    f'[{time_str}] {annotation} — GUI thread stalled '
                    f'{lag * 1000:.0f} ms; timestamp corrected from the '
                    f'hardware clock.'
                )
            else:
                self.logEvent.emit(
                    'info', f'[{time_str}] Event marked: {annotation}'
                )

        except Exception as e:
            self.logEvent.emit('error', f'An error occurred: {e}')
