# P02 · My OS lab evidence

## My environment

Name, partner, Windows/Linux/macOS, OS and Python versions, tool used; observed or supplied example?

**Name:** Otabek. **Partner:** add their name before submission.

**Observed environment:** Windows 11 Pro, 64-bit, version 10.0.26300 (build 26300); Python 3.12.10; PowerShell 5.1.26100.9818. Python was at `C:\Users\User\AppData\Local\Programs\Python\Python312\python.exe`. Process inspection used PowerShell `Get-Process` and `Get-CimInstance Win32_Process`. The date/time below came from this local machine.

No Linux machine or teacher-supplied Linux observation was available, so the POSIX comparison below is conceptual rather than observed.

## My execution path

Draw or describe app → runtime/library → OS interface → kernel → device or filesystem → result. Mark a calculation that stays in user mode.

```text
PowerShell parent process
  -> Windows process-creation API
  -> Windows kernel creates/schedules a Python child process
  -> Python interpreter runs child code in user mode
  -> input() waits for a line on redirected stdin (child is blocked)
  -> after input arrives, pathlib asks Windows to write a file
  -> Windows filesystem stores project-baseline/evidence/p02-child-output.txt
  -> child prints SAVED and exits; PowerShell observes exit code 0
```

A calculation such as `2 + 2` inside the Python program stays in user mode; it does not need a system call. Starting a process, waiting for input, and writing a file require operating-system services.

## My process observation

Record child PID, parent PID, process name, threads, memory value AND its label/unit, tool and timestamp. Record unavailable fields honestly.

**Observed:** 2026-12-05 16:18:31 +05:00, using PowerShell `Get-Process` and `Get-CimInstance Win32_Process`.

| Field | Observation |
|---|---|
| Parent | `powershell`, PID 24696 |
| Child | `python`, PID 26176 |
| Parent PID reported by Windows for child | 24696 |
| Child threads | 4 |
| Working set | 12,926,976 bytes (the child’s resident working-set memory at the sample time) |
| Private memory | 7,622,656 bytes (private commit size at the sample time) |
| Sample state | After printing `READY`, while waiting for redirected standard input; blocked state inferred from the child code’s `readline()` call |
| Tool and time | PowerShell process APIs; 2026-12-05 16:18:31 +05:00 |

Memory and thread counts are a single observation and can change between samples.

## My parent/child timeline

Creation → waiting for input → input arrives → file saved → child exits → parent observes code. Distinguish observations from inferred ready/running states.

1. **Creation:** PowerShell starts Python. Windows reports child PID 26176 and parent PID 24696.
2. **Waiting:** Python prints `READY`, then waits for one line from redirected stdin. The code is waiting for input; the blocked state is inferred from this known wait, not directly read as a scheduler state.
3. **Input arrives:** PowerShell writes `P02 lab saved-file check` to the child's stdin.
4. **File saved:** the child writes `Saved by child: P02 lab saved-file check` to `project-baseline/evidence/p02-child-output.txt` and prints `SAVED`.
5. **Child exits:** Python exits with code 0.
6. **Parent observes:** PowerShell waits for the child and reads exit code 0 and the saved file.

The PID and output were observed; “blocked waiting for stdin” is an inference from the code location.

## Windows and POSIX comparison

Explain what fork creates, what exec replaces, what wait observes, and how Windows creation differs. Label teacher-supplied Linux evidence when used.

**POSIX (conceptual, not locally observed):** `fork()` creates a child process (commonly using copy-on-write memory); it returns different values in parent and child. `exec()` replaces the calling process's program image with another program and does not create an additional process by itself. `wait()`/`waitpid()` lets the parent wait for a child to change state and collect its exit status.

**Windows (observed platform):** Windows does not provide the same `fork()` model for ordinary process creation. `CreateProcess` starts a process with its own address space and an initial thread; a parent can wait on its process handle and read its exit code. This lab observed the child PID/parent PID and exit code through PowerShell/.NET process APIs, not through Linux tools.

No teacher-supplied Linux output was used.

## My changed-code experiment

Prediction, one change, command, actual output, saved-file change, exit result and one limitation.

**Prediction:** if I change a child from only printing a result to writing that result to a file, the file should remain after the child exits.

**One change and command:** launched a Python child from PowerShell using `python -u -c "<program>"` with stdin redirected. The program prints `READY`, reads one line from stdin, writes it using `pathlib.Path.write_text`, then prints `SAVED`. After `READY`, the parent wrote `P02 lab saved-file check` to the child's stdin.

```python
import os, pathlib, sys
print("READY", flush=True)
value = sys.stdin.readline().strip()
pathlib.Path(os.environ["P02_OUTPUT"]).write_text(
    "Saved by child: " + value, encoding="utf-8"
)
print("SAVED", flush=True)
```

**Actual output:** child printed `READY` and then `SAVED`; `project-baseline/evidence/p02-child-output.txt` contains `Saved by child: P02 lab saved-file check`.

**Exit result:** 0, observed by the parent process.

**Limitation:** this is one short local run, not a repeated reliability test; the saved file demonstrates persistence after this child exits but not backup or crash safety.

## My runtime decision

Requirement, options, provisional choice, evidence, cost/unknown, and what would make you reconsider.

**Requirement:** choose a runtime for a small first prototype of the concert-ticket plan; it needs to express availability, booking, and status checks without requiring a payment system.

**Options:** Python (already installed), another language/runtime that may require setup, or a no-code sketch for this planning stage.

**Provisional choice:** no code for P01; if a later lesson asks for a small prototype, Python 3.12 is a reasonable starting choice because it is already available in this environment.

**Evidence:** Python 3.12.10 was observed locally and successfully ran the P02 child-process experiment. **Cost/unknown:** every machine running the prototype needs a compatible Python runtime; this does not prove suitability for production load or safe ticket concurrency.

**Reconsider if:** the course requires another runtime, deployment constraints differ, or measured performance/reliability requirements cannot be met.

## My individual exit answer

Explain ready versus blocked, one kernel job, and why a process ending does not erase an already saved file.

**Ready versus blocked:** a ready process can run when the scheduler gives it CPU time; a blocked process is waiting for an event such as input or file/network I/O and cannot make progress until it happens.

**One kernel job:** the operating-system kernel schedules processes/threads and manages CPU time and access to memory and devices.

**Saved file:** when a process closes, its private memory disappears, but bytes already written to a filesystem file remain available. Unsaved data that existed only in process memory may be lost.

## Browser simulation (not an OS observation)

**Not run.** No browser simulation was performed; the PID, thread and memory values above come from a real local Windows process observation, not a browser simulation.
