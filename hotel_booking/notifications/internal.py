from __future__ import annotations

import logging
import queue
import threading
import time

from hotel_booking.notifications import Confirmation, NotificationCounts, NotificationSender

logger = logging.getLogger(__name__)


class EmailNotificationSender:
    """Local email stand-in. HOTEL_EMAIL_SECONDS can simulate a slow mail server."""

    def __init__(self, send_seconds: float = 0) -> None:
        if send_seconds < 0:
            raise ValueError("send_seconds cannot be negative")
        self.send_seconds = send_seconds
        self.sent: list[str] = []
        self._lock = threading.Lock()

    def send_confirmation(self, confirmation: Confirmation) -> None:
        if self.send_seconds:
            time.sleep(self.send_seconds)
        with self._lock:
            self.sent.append(confirmation.reservation_id)


class SmsNotificationSender:
    """A second sender used to prove Reservations depends on the public contract."""

    def __init__(self) -> None:
        self.sent = 0

    def send_confirmation(self, confirmation: Confirmation) -> None:
        self.sent += 1


class QueuedNotificationSender:
    """A bounded, non-blocking queue that drains its jobs when closed."""

    def __init__(
        self,
        sender: NotificationSender,
        capacity: int = 10,
        workers: int = 1,
    ) -> None:
        if capacity < 1 or workers < 1:
            raise ValueError("capacity and workers must be positive")
        self._sender = sender
        self._queue: queue.Queue[Confirmation | None] = queue.Queue(maxsize=capacity)
        self._lock = threading.Lock()
        self._accepting = True
        self._accepted = 0
        self._rejected = 0
        self._completed = 0
        self._workers = [
            threading.Thread(target=self._work, name=f"notification-worker-{i}", daemon=True)
            for i in range(workers)
        ]
        for worker in self._workers:
            worker.start()

    def send_confirmation(self, confirmation: Confirmation) -> None:
        with self._lock:
            if not self._accepting:
                self._rejected += 1
                return
            try:
                self._queue.put_nowait(confirmation)
            except queue.Full:
                self._rejected += 1
            else:
                self._accepted += 1

    def counts(self) -> NotificationCounts:
        with self._lock:
            return NotificationCounts(
                accepted=self._accepted,
                rejected=self._rejected,
                completed=self._completed,
                queued=self._queue.qsize(),
            )

    def close(self) -> None:
        with self._lock:
            if not self._accepting:
                return
            self._accepting = False

        self._queue.join()
        for _ in self._workers:
            self._queue.put(None)
        for worker in self._workers:
            worker.join()

    def _work(self) -> None:
        while True:
            confirmation = self._queue.get()
            try:
                if confirmation is None:
                    return
                try:
                    self._sender.send_confirmation(confirmation)
                except Exception:
                    logger.exception("Confirmation notification failed")
                else:
                    with self._lock:
                        self._completed += 1
            finally:
                self._queue.task_done()
