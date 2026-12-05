# Quality scenarios

## Stakeholders

| Stakeholder | Concern |
| --- | --- |
| Hotel manager (domain expert) | Correct bookings; deposits and SMS can be added later. |
| Guests and receptionists | Find, make, cancel, and view bookings with a clear answer. |
| Development team | Change one business area without breaking another. |
| Email/SMS and payment providers | May be slow or unavailable. |

## S1 · Performance
| Part | Scenario |
| --- | --- |
| Source | 200 guests |
| Stimulus | Search free rooms for 12–14 November |
| Environment | Within one minute |
| Artifact | Availability API |
| Response | Return the correct free rooms |
| Measure | p95 response time ≤ 1 second |
| Checked in | P08 cache experiment; production load testing remains future work |

## S2 · Data integrity
| Part | Scenario |
| --- | --- |
| Source | 100 pairs of guests |
| Stimulus | Book the same room and nights at the same moment |
| Environment | Concurrent requests against PostgreSQL |
| Artifact | Reservation store and database |
| Response | Exactly one confirmed reservation per pair |
| Measure | 0 double bookings |
| Checked in | P09 exclusion constraint and concurrent in-memory test; full 100-pair run remains future work |

## S3 · Availability
| Part | Scenario |
| --- | --- |
| Source | Email provider |
| Stimulus | Is unavailable for 10 minutes |
| Environment | Valid booking request |
| Artifact | Booking and notification queue |
| Response | Booking remains accepted and saved; message failures or rejections are reported |
| Measure | 100% of valid bookings stay accepted |
| Checked in | P04 sender-failure test and P10 bounded queue |

## S4 · Security
| Part | Scenario |
| --- | --- |
| Source | A guest |
| Stimulus | Tries 100 times to read another guest's reservation |
| Environment | Authenticated API |
| Artifact | Reservation page |
| Response | No reservation belonging to another guest is disclosed |
| Measure | 0 unauthorized reservation disclosures |
| Checked in | Future authenticated API work (P21); authentication is not implemented here |

## S5 · Modifiability
| Part | Scenario |
| --- | --- |
| Source | Hotel manager |
| Stimulus | Adds SMS confirmations |
| Environment | Existing booking behavior is protected by tests |
| Artifact | Notification module |
| Response | BookingService remains unchanged |
| Measure | At most 2 files change |
| Checked in | P04 fake sender and SMS sender test |

## S6 · Sustainability
| Part | Scenario |
| --- | --- |
| Source | Same 1,000 completed searches |
| Stimulus | Compare before and after the cache change |
| Environment | Same hardware and workload |
| Artifact | Availability service |
| Response | Complete the same useful work |
| Measure | At least 20% fewer watt-hours per 1,000 searches |
| Checked in | P08 measured query reduction; watt-hour measurement remains future work (P24) |
