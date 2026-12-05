"""P06 bronlash xizmati uchun testlar.

Ishga tushirish: python -m pytest test_booking_service.py -v
"""
import unittest
from datetime import date
from threading import Event

from hotel_booking.api_retry import RetryDeadlineExceeded, retry_with_backoff
from hotel_booking.notifications import Confirmation
from hotel_booking.notifications.internal import SmsNotificationSender
from hotel_booking.notifications.internal import QueuedNotificationSender
from hotel_booking.reservations import BookingService, DateRange, Guest
from hotel_booking.reservations.internal import InMemoryReservationStore
from hotel_booking.rooms import Room

R7 = Room("R7", "Standard")
R8 = Room("R8", "Deluxe")
MAYA = Guest("Maya", "maya@example.com")
OMAR = Guest("Omar", "omar@example.com")
NORA = Guest("Nora", "nora@example.com")


def nov(check_in: int, check_out: int) -> DateRange:
    return DateRange(date(2026, 11, check_in), date(2026, 11, check_out))


class FakeNotificationSender:
    """Testlar uchun soxta yuboruvchi: nima yuborganini eslab qoladi yoki ataylab xato qiladi."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.sent: list[str] = []

    def send_confirmation(self, confirmation) -> None:
        if self.fail:
            raise RuntimeError("Pochta serveri ishlamayapti.")
        self.sent.append(confirmation.reservation_id)


def new_service(failing_sender: bool = False):
    """Xizmatni yaratadigan yagona joy: qayta tuzilishdan keyin istalgan yuboruvchini oladi."""
    store = InMemoryReservationStore()
    sender = FakeNotificationSender(failing_sender)
    return BookingService([R7, R8], store, sender), store, sender


class BookingServiceTests(unittest.TestCase):

    def test_maya_bo_sh_xonani_oladi(self):
        service, _, _ = new_service()
        self.assertEqual("Accepted R101", str(service.reserve(MAYA, R7, nov(12, 14))))

    def test_omar_bir_kecha_bo_lishganda_rad_etiladi(self):
        service, store, _ = new_service()
        service.reserve(MAYA, R7, nov(12, 14))
        self.assertEqual("Unavailable", str(service.reserve(OMAR, R7, nov(13, 15))))
        self.assertEqual(1, store.count())

    def test_nora_maya_chiqqan_kuni_kirishi_mumkin(self):
        service, _, _ = new_service()
        service.reserve(MAYA, R7, nov(12, 14))
        self.assertEqual("Accepted R102", str(service.reserve(NORA, R7, nov(14, 16))))

    def test_chiqish_kirish_dan_keyin_bo_lishi_shart(self):
        service, store, _ = new_service()
        self.assertEqual("InvalidDates", str(service.reserve(OMAR, R8, nov(15, 15))))
        self.assertEqual(0, store.count())

    def test_bekor_qilish_xonani_ozod_qiladi(self):
        service, _, _ = new_service()
        service.reserve(MAYA, R7, nov(12, 14))
        self.assertTrue(service.cancel("R101"))
        self.assertIn(R7, service.find_free_rooms(nov(12, 14)))

    def test_har_bir_qabul_qilingan_bron_uchun_bir_tasdiqnoma(self):
        service, _, sender = new_service()
        service.reserve(MAYA, R7, nov(12, 14))
        service.reserve(OMAR, R7, nov(13, 15))
        service.reserve(NORA, R7, nov(14, 16))
        self.assertEqual(["R101", "R102"], sender.sent)

    def test_muvaffaqiyatsiz_xabar_bronni_saqlab_qoladi(self):
        service, store, _ = new_service(failing_sender=True)
        result = service.reserve(MAYA, R7, nov(12, 14))
        self.assertEqual("Accepted R101", str(result))
        self.assertTrue(result.notification_failed)
        self.assertEqual(1, store.count())

    def test_sms_tasdiqnomalari_bronlash_xizmatini_o_zgartirmaydi(self):
        sms = SmsNotificationSender()
        service = BookingService([R7, R8], InMemoryReservationStore(), sms)
        service.reserve(MAYA, R7, nov(12, 14))
        self.assertEqual(1, sms.sent)

    def test_navbat_bosimi_sanab_bronni_sekinlashtirmaydi(self):
        started = Event()
        release = Event()

        class SlowSender:
            def send_confirmation(self, confirmation):
                started.set()
                if not release.wait(timeout=2):
                    raise TimeoutError("test sender was not released")

        queue = QueuedNotificationSender(SlowSender(), capacity=1, workers=1)
        confirmation = Confirmation("R101", MAYA.email, R7.number, nov(12, 14).check_in, nov(12, 14).check_out)
        queue.send_confirmation(confirmation)
        self.assertTrue(started.wait(timeout=1))
        queue.send_confirmation(confirmation)
        queue.send_confirmation(confirmation)
        self.assertEqual((2, 1, 1), (
            queue.counts().accepted,
            queue.counts().rejected,
            queue.counts().queued,
        ))

        release.set()
        queue.close()
        self.assertEqual(2, queue.counts().completed)
        self.assertEqual(0, queue.counts().queued)

    def test_retry_backoff_deadline_stops_further_attempts(self):
        now = [0.0]
        attempts = [0]
        delays = []

        def operation():
            attempts[0] += 1
            raise ConnectionError("temporarily unavailable")

        def sleep(delay):
            delays.append(delay)
            now[0] += delay

        with self.assertRaises(RetryDeadlineExceeded):
            retry_with_backoff(
                operation,
                is_retryable=lambda error: isinstance(error, ConnectionError),
                deadline_seconds=0.25,
                clock=lambda: now[0],
                sleep=sleep,
                random_value=lambda: 1.0,
            )

        self.assertEqual(2, attempts[0])
        self.assertEqual([0.1, 0.15], delays)


if __name__ == "__main__":
    unittest.main()
