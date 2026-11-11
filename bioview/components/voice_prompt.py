from pathlib import Path

import qtawesome as qta
from PyQt6.QtWidgets import QGroupBox, QCheckBox, QHBoxLayout, QComboBox, QPushButton, QFileDialog, QSizePolicy
from PyQt6.QtCore import pyqtSignal, QEvent, QTimer

from bioview.types import RunningStatus
from bioview.utils import get_qcolor
from bioview.common.voice_prompt import play_voice_prompt, stop_voice_prompt, is_voice_prompt_playing

AUDIO_EXTENSIONS = ('.wav', '.mp3', '.ogg', '.flac')
DEFAULT_PROMPT_DIR = Path(__file__).resolve().parent.parent / 'assets' / 'prompts'

class VoicePromptPanel(QGroupBox):
    '''
    Compact, single-row voice prompt control: a "Play ?" checkbox (same
    pattern as "Save ?" / "Calibrate ?"), an editable drop-down listing the
    audio files in the prompts folder (a full path can also be typed or
    pasted in), a Browse button and a preview play/stop button. The prompt
    itself is played by Viewer when normal recording begins.
    '''
    logEvent = pyqtSignal(str, str)

    def __init__(self, prompt_dir=None, parent=None):
        super().__init__('Voice Prompt', parent)
        self.prompt_dir = Path(prompt_dir) if prompt_dir else DEFAULT_PROMPT_DIR

        layout = QHBoxLayout()
        layout.setContentsMargins(6, 2, 6, 2)
        layout.setSpacing(6)

        self.play_checkbox = QCheckBox(' Play ?')
        layout.addWidget(self.play_checkbox)

        self.file_combo = QComboBox()
        self.file_combo.setEditable(True)
        self.file_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.file_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.file_combo.lineEdit().setPlaceholderText('Select a prompt or type its path')
        self._populate()
        layout.addWidget(self.file_combo, stretch=1)

        self.browse_button = QPushButton()
        self.browse_button.setToolTip('Browse for an audio file')
        self.browse_button.clicked.connect(self.on_browse_clicked)
        layout.addWidget(self.browse_button)

        self.preview_button = QPushButton()
        self.preview_button.setToolTip('Preview the selected prompt')
        self.preview_button.clicked.connect(self.on_preview_clicked)
        layout.addWidget(self.preview_button)

        # Flip the preview button back to "play" once playback ends on its own
        self._preview_timer = QTimer(self)
        self._preview_timer.setInterval(250)
        self._preview_timer.timeout.connect(self._check_preview)

        self._update_icons()
        self.setLayout(layout)

    def _populate(self):
        self.file_combo.clear()
        if self.prompt_dir.is_dir():
            for f in sorted(self.prompt_dir.iterdir()):
                if f.suffix.lower() in AUDIO_EXTENSIONS:
                    self.file_combo.addItem(f.name, str(f))
        self.file_combo.setCurrentIndex(0 if self.file_combo.count() else -1)

    # Handle theme changes
    def _update_icons(self):
        self.browse_button.setIcon(qta.icon('fa6s.folder', color=get_qcolor('mint')))
        icon = 'fa6s.stop' if self._preview_timer.isActive() else 'fa6s.play'
        self.preview_button.setIcon(qta.icon(icon, color=get_qcolor('green')))

    def event(self, event):
        if event.type() == QEvent.Type.ApplicationPaletteChange:
            self._update_icons()
        return super().event(event)

    def is_enabled(self):
        return self.play_checkbox.isChecked()

    def selected_path(self):
        ''' Full path of the chosen prompt: the listed item's path if the text
        matches one, otherwise whatever was typed. None if empty. '''
        text = self.file_combo.currentText().strip().strip('"\'')
        if not text:
            return None
        idx = self.file_combo.findText(text)
        if idx >= 0 and self.file_combo.itemData(idx):
            return self.file_combo.itemData(idx)
        return text

    def on_browse_clicked(self):
        start_dir = str(self.prompt_dir) if self.prompt_dir.is_dir() else ''
        path, _ = QFileDialog.getOpenFileName(
            self, 'Select voice prompt', start_dir,
            f'Audio files ({" ".join("*" + e for e in AUDIO_EXTENSIONS)});;All files (*)')
        if not path:
            return
        idx = self.file_combo.findData(path)
        if idx < 0:
            self.file_combo.addItem(Path(path).name, path)
            idx = self.file_combo.count() - 1
        self.file_combo.setCurrentIndex(idx)

    def on_preview_clicked(self):
        if self._preview_timer.isActive():
            self.stop_preview()
            return
        path = self.selected_path()
        if path is None or not Path(path).is_file():
            self.logEvent.emit('warning', f'Voice prompt file not found: {path}')
            return
        try:
            play_voice_prompt(path)
        except Exception as e:
            self.logEvent.emit('error', f'Could not play voice prompt: {e}')
            return
        self._preview_timer.start()
        self._update_icons()

    def stop_preview(self):
        if self._preview_timer.isActive():
            stop_voice_prompt()
            self._preview_timer.stop()
            self._update_icons()

    def _check_preview(self):
        if not is_voice_prompt_playing():
            self._preview_timer.stop()
            self._update_icons()

    def update_button_states(self, connection_status, running_status):
        idle = running_status != RunningStatus.RUNNING
        for widget in (self.play_checkbox, self.file_combo, self.browse_button, self.preview_button):
            widget.setEnabled(idle)
