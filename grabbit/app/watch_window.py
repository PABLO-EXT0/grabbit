"""The built-in player for a torrent that may still be downloading."""

import logging

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtMultimedia import (
    QAudioOutput,
    QMediaMetaData,
    QMediaPlayer,
    QPlaybackOptions,
)
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from . import theme

log = logging.getLogger(__name__)

# Waiting for a piece is normal here, so the player must not give up on its source.
PATIENCE = 30 * 60 * 1000  # ms; FFmpeg takes it in microseconds, in 32 bits
STUCK = 1.5  # seconds without data before saying so
BLIND = 4000  # ms of playing without one picture: this computer can't decode the video
SKIP = 10_000  # ms, the arrow keys


def clock(ms: int) -> str:
    seconds = max(0, ms) // 1000
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def rate(bytes_per_second: float) -> str:
    return f"{bytes_per_second / 1e6:.1f} MB/s"


def trouble(speed: float | None, needed: float, waiting: bool, connected: bool) -> str:
    """What to tell someone whose video is not coming. `needed` is bytes per second, 0 unknown."""
    if not waiting:
        return ""
    if not connected:
        return "Waiting for Underpass. The video goes on when it is connected again."
    if speed is None:
        return "The download is paused. Resume it to keep watching."
    if needed and speed < needed:
        return (
            f"The download is too slow to keep up: {rate(speed)}, and this video needs about "
            f"{rate(needed)}. Pause and let it get ahead, or watch when it has finished."
        )
    return "Getting this part of the video…"


class WatchWindow(QWidget):
    """One torrent. Closing it ends the private address it plays from."""

    def __init__(self, manager, job_id: int, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.manager, self.job_id = manager, job_id
        self.stream = manager.watch(job_id)
        self._videos = [v for v in manager.videos(job_id)]
        self._failed, self._position = "", -1
        self.resize(960, 600)
        self.setStyleSheet(
            f"WatchWindow, QWidget#bar {{ background: {theme.NIGHT.bg}; }}"
            f"QLabel {{ color: {theme.NIGHT.text}; }}"
        )
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)

        self.screen_area = QVideoWidget(self)
        self.screen_area.installEventFilter(self)
        self._seen = False  # a picture has arrived
        self.screen_area.videoSink().videoFrameChanged.connect(self._frame)
        self.notice = QLabel(self)
        self.notice.setWordWrap(True)
        self.notice.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.setStyleSheet(f"color: {theme.NIGHT.warning}; padding: 6px 12px;")
        self.notice.hide()

        self.play = QPushButton("Pause")
        self.play.clicked.connect(self.toggle)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("Position")
        self.slider.sliderReleased.connect(self._jump_to_slider)
        self.slider.actionTriggered.connect(self._slider_action)
        self.time = QLabel()
        self.which = QComboBox()
        self.which.setAccessibleName("Video")
        for video in self._videos:
            self.which.addItem(video.name, video.index)
        self.which.setVisible(len(self._videos) > 1)
        self.which.activated.connect(self._chosen)
        self.sound = QComboBox()
        self.sound.setAccessibleName("Audio track")
        self.sound.activated.connect(self._sound_chosen)
        self.words = QComboBox()
        self.words.setAccessibleName("Subtitles")
        self.words.activated.connect(self._words_chosen)
        for box in (self.sound, self.words):
            box.hide()  # until the video says it has more than one
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setAccessibleName("Volume")
        self.volume.setRange(0, 100)
        self.volume.setValue(100)
        self.volume.setFixedWidth(90)
        full = QPushButton("Full screen")
        full.clicked.connect(self.full_screen)

        self.bar = QWidget(self)
        self.bar.setObjectName("bar")
        row = QHBoxLayout(self.bar)
        for widget in (self.play, self.slider, self.time, self.which, self.sound, self.words):
            row.addWidget(widget, 1 if widget is self.slider else 0)
        row.addWidget(self.volume)
        row.addWidget(full)
        for widget in (self.play, full, self.which, self.sound, self.words, self.volume):
            widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # space and arrows stay the player's
        self.slider.setFocusPolicy(Qt.FocusPolicy.TabFocus)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.screen_area, 1)
        layout.addWidget(self.notice)
        layout.addWidget(self.bar)

        self.output = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.output)
        self.player.setVideoOutput(self.screen_area)
        options = QPlaybackOptions()
        options.setNetworkTimeout(PATIENCE)
        self.player.setPlaybackOptions(options)
        self.volume.valueChanged.connect(self._volume)
        self.player.positionChanged.connect(self._moved)
        self.player.durationChanged.connect(self._lasting)
        self.player.tracksChanged.connect(self._tracks)
        self.player.playbackStateChanged.connect(self._state)
        self.player.errorOccurred.connect(self._error)

        for key, handler in (
            ("Space", self.toggle),
            ("Left", self.back),
            ("Right", self.forward),
            ("F", self.full_screen),
            ("Esc", self.escape),
        ):
            QShortcut(QKeySequence(key), self, handler)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(500)
        ready = next((v for v in self._videos if v.ready), self._videos[0])
        self.which.setCurrentIndex(self._videos.index(ready))
        self.open(ready.index)

    def open(self, index: int) -> None:
        video = next(v for v in self._videos if v.index == index)
        self.index, self._failed, self._position = index, "", -1
        self._seen = False
        self.setWindowTitle(f"{video.name} — Grabbit")
        self.player.setSource(QUrl(self.stream.url(index)))
        self.player.play()

    def _frame(self, frame) -> None:
        if frame.isValid():
            self._seen = True

    def _chosen(self, row: int) -> None:
        self.open(self.which.itemData(row))

    def toggle(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def back(self) -> None:
        self.player.setPosition(max(0, self.player.position() - SKIP))

    def forward(self) -> None:
        self.player.setPosition(min(self.player.duration(), self.player.position() + SKIP))

    def full_screen(self) -> None:
        full = not self.isFullScreen()
        self.bar.setVisible(not full)
        self.showFullScreen() if full else self.showNormal()

    def escape(self) -> None:
        self.full_screen() if self.isFullScreen() else self.close()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.MouseButtonDblClick:
            self.full_screen()
            return True
        return super().eventFilter(watched, event)

    def _state(self, state) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play.setText("Pause" if playing else "Play")

    def _volume(self, value: int) -> None:
        self.output.setVolume(value / 100)

    def _lasting(self, duration: int) -> None:
        self.slider.setRange(0, duration)

    def _moved(self, position: int) -> None:
        if not self.slider.isSliderDown():
            self.slider.setValue(position)
        self.time.setText(f"{clock(position)} / {clock(self.player.duration())}")

    def _slider_action(self, action: int) -> None:
        # a click on the groove or a key; dragging jumps once, on release
        if action != QSlider.SliderAction.SliderMove.value:
            self.player.setPosition(self.slider.sliderPosition())

    def _jump_to_slider(self) -> None:
        self.player.setPosition(self.slider.value())

    def _tracks(self) -> None:
        for box, tracks, active, off in (
            (self.sound, self.player.audioTracks(), self.player.activeAudioTrack(), False),
            (self.words, self.player.subtitleTracks(), self.player.activeSubtitleTrack(), True),
        ):
            box.clear()
            if off:
                box.addItem("No subtitles", -1)
            for number, track in enumerate(tracks):
                language = track.stringValue(QMediaMetaData.Key.Language)
                title = track.stringValue(QMediaMetaData.Key.Title)
                label = " · ".join(filter(None, (language, title)))
                box.addItem(label or f"{'Subtitles' if off else 'Audio'} {number + 1}", number)
            box.setCurrentIndex(max(0, box.findData(active)))
            box.setVisible(len(tracks) > (0 if off else 1))

    def _sound_chosen(self, row: int) -> None:
        self.player.setActiveAudioTrack(self.sound.itemData(row))

    def _words_chosen(self, row: int) -> None:
        self.player.setActiveSubtitleTrack(self.words.itemData(row))

    def _error(self, error, text: str) -> None:
        log.warning("player: %s %s", error, text)
        self._failed = "This video can't be played here. Open it when it has finished downloading."
        self.tick()

    def tick(self) -> None:
        before = self._position
        video = next(v for v in self._videos if v.index == self.index)
        duration = self.player.duration()
        needed = video.size / (duration / 1000) if duration > 0 else 0
        # Reading ahead waits all the time; it matters only once the picture stands still.
        position, self._position = self.player.position(), self.player.position()
        paused = self.player.playbackState() == QMediaPlayer.PlaybackState.PausedState
        if not self._seen and position > BLIND and self.player.hasVideo():
            self._failed = (
                "This computer can't show this video's format here. "
                "Open it when it has finished downloading."
            )
        standing = position == before and not paused
        message = self._failed or trouble(
            self.stream.engine.speed(self.stream.key),
            needed,
            standing and self.stream.waiting > STUCK,
            self.manager.underpass_connected,
        )
        self.notice.setText(message)
        self.notice.setVisible(bool(message))

    def closeEvent(self, event) -> None:  # noqa: N802
        self.timer.stop()
        self.stream.close()  # first: the player may be waiting for it
        self.player.stop()
        self.player.setSource(QUrl())
        super().closeEvent(event)
