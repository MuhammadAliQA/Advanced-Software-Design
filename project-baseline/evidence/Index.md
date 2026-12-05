# Evidence index

## P01 ticket booking plan

- **Label:** proposed.
- **Requirement:** one concert has at most 20 confirmed bookings, and each customer has at most one booking for that concert.
- **Actions:** describe a sold-out request and a repeated booking request; check the visible message and saved count.
- **Expected outcome:** sold-out does not add a booking; a repeat returns the existing booking.
- **Actual outcome:** not run; this is a planning worksheet, not a ticket application.
- **Limitation:** the plan does not implement or prove capacity/concurrency protection.

## P02 process and saved-file observation

- **Label:** observed on Windows 11 Pro (64-bit), Python 3.12.10, PowerShell 5.1.
- **Action:** PowerShell launched a Python child, observed its PID/parent/threads/memory while it waited for stdin, sent one line, and waited for exit.
- **Expected outcome:** child writes the line to a file, prints `SAVED`, exits 0; parent observes the result.
- **Actual outcome:** observed; details and timestamp are in `P02-my-lab-evidence.md`; the persisted sample is `p02-child-output.txt`.
- **Limitation:** one local run only. No Linux observation or browser simulation was performed.
