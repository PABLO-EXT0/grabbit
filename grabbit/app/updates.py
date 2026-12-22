"""The app's side of updating: look now and then, say so, and install on one click."""

import asyncio
import os
import shutil
import time

from PySide6.QtCore import QObject, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import QMessageBox, QPushButton

from grabbit import __version__
from grabbit.core import update

DAY = 24 * 60 * 60.0


class Updater(QObject):
    """`program` is the installed program to replace; None (a source checkout) only links."""

    def __init__(
        self,
        window,
        service,
        program,
        *,
        url=update.LATEST,
        client=update.client,
        apply=update.apply,
        version=__version__,
    ):
        super().__init__(window)
        self.window, self.service, self.program = window, service, program
        self.url, self.client, self.apply, self.version = url, client, apply, version
        self.release: update.Release | None = None
        self._told: str | None = None
        self._tasks: set[asyncio.Task] = set()
        self._installing = False
        self.button = QPushButton()
        self.button.clicked.connect(self._clicked)
        window.statusBar().addPermanentWidget(self.button)
        self.button.hide()
        self.action = QAction("Check for updates", self)
        self.action.triggered.connect(self._asked)
        window.more.addAction(self.action)
        window.settings_page.add_update_action(self.action)

    async def watch(self, every: float = DAY, tick: float = 60) -> None:
        """Report a failed update, then check now and every `every` seconds until cancelled."""
        if problem := update.take_failure():
            self._warn(f"The last update did not work. {problem}")
        if os.environ.get("GRABBIT_NO_UPDATE_CHECK"):
            return
        last = None
        while True:
            # wall clock: a day asleep counts too
            due = last is None or time.time() - last >= every
            if due and self.service.settings.auto_update:
                last = time.time()
                await self.check()
            await asyncio.sleep(tick)

    async def check(self, *, asked: bool = False) -> None:
        """Look for a newer release. Only a check the user asked for reports finding nothing."""
        try:
            async with self.client() as http:
                release = await update.check(http, self.version, self.url)
        except update.UpdateError as error:
            if asked:
                self._say(str(error))
            return
        if self._installing:
            return
        self.release = release
        self.button.setVisible(release is not None)
        # The window keeps its status bar hidden (news shows as a toast): only this needs it.
        self.window.statusBar().setVisible(release is not None)
        if release is None:
            if asked:
                self._say(f"Grabbit {self.version} is up to date.")
            return
        self._label()
        if self._told != release.version:
            self._told = release.version
            self.window.notify.emit(
                f"Grabbit {release.version} is available", "Open Grabbit to get it."
            )

    def cancel(self) -> list[asyncio.Task]:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        return tasks

    def _label(self) -> None:
        version = self.release.version
        self.button.setText(
            f"Install Grabbit {version} and restart"
            if self.program
            else f"Grabbit {version} is available"
        )

    def _start(self, coroutine) -> None:
        task = asyncio.ensure_future(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _asked(self) -> None:
        self.window.showNormal()  # the answer is shown there; the tray menu asks too
        self._start(self.check(asked=True))

    def _clicked(self) -> None:
        if self.program is None:
            QDesktopServices.openUrl(QUrl(update.RELEASES_PAGE))
            return
        self._installing = True
        self.button.setEnabled(False)
        self._start(self._install(self.release))

    async def _install(self, release: update.Release) -> None:
        work = None
        try:
            agreed = self._running()
            if agreed and not await self._confirm(len(agreed)):
                return
            self.button.setText(f"Downloading Grabbit {release.version}...")
            work, root = await update.download(release, self._progress, connect=self.client)
            running = self._running()
            if running - agreed and not await self._confirm(len(running)):
                return
            self.apply(root, work, self.program, os.getpid())
            work = None  # the helper's now
            self.window.quit()
        except (update.UpdateError, OSError) as error:
            self._warn(f"Grabbit was not updated. {error}")
        finally:
            if work:
                shutil.rmtree(work, ignore_errors=True)
            self._installing = False
            self.button.setEnabled(True)
            self._label()

    def _progress(self, done: int, total: int) -> None:
        if total:
            self.button.setText(f"Downloading update: {100 * done // total}%")

    def _running(self) -> set[int]:
        return {job.id for job in self.service.jobs() if job.status == "running"}

    async def _confirm(self, count: int) -> bool:
        what = "1 download is running" if count == 1 else f"{count} downloads are running"
        box = QMessageBox(
            QMessageBox.Icon.Question,
            "Update Grabbit",
            f"{what}. Updating restarts Grabbit; they resume when it is back. Update now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            self.window,
        )
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        answered = asyncio.Event()
        box.finished.connect(answered.set)
        box.open()  # never exec(): the downloads share this thread
        await answered.wait()
        yes = box.clickedButton() is box.button(QMessageBox.StandardButton.Yes)
        box.deleteLater()
        return yes

    def _say(self, text: str) -> None:
        self.window.statusBar().showMessage(text, 10000)

    def _warn(self, text: str) -> None:
        box = QMessageBox(self.window)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Update Grabbit")
        box.setTextFormat(Qt.TextFormat.PlainText)  # may quote names from the download
        box.setText(text)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.open()
