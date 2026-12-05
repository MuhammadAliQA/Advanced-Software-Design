# L04 system-design notes

- **Traffic estimate:** 200 guests / 60 seconds is about 3.3 requests per second.
- **Search fan-out:** with 40 rooms, the P07 implementation could issue up to 40 availability checks per search (about 133 DB checks/second at peak).
- **Persistence:** PostgreSQL is the source of truth; Redis only caches availability answers for 30 seconds.
- **Concurrent writes:** application checks alone cannot prevent two instances from accepting the same room-night; the database exclusion constraint owns that invariant.
- **Read scaling:** an asynchronous replica reduces primary read load but can be behind. Recent writes stay on the primary for a five-second cookie window.
- **Failure behavior:** if replica connection fails, reads fall back to primary. A process-local notification queue is bounded and not durable.
