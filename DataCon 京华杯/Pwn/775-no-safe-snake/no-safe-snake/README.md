# no-safe-snake

## The service

The service runs submitted Python. Protocol:

1. it prints a banner;
2. you send one line: the decimal byte length `N` of your submission;
3. you send exactly `N` bytes of Python source;
4. the source is scanned and then executed;
5. anything your code `print`s comes back over the socket.

The answer is a file at `/answers/flag` when your code runs.

## Restrictions

`chal.py` scans the parsed source before it runs it. In short:

* the source must be ASCII;
* `import` statements are rejected;
* a list of interpreter names (`getattr`, `vars`, `sys`, `os`, `eval`,
  `exit`, …) is rejected wherever it appears — as a `Name`, an attribute, a
  function/class name, a parameter, a keyword, or a `global`/`nonlocal`;
* a `__dunder__` spelling is rejected unless it is on a small protocol
  allow-list.

The exact lists are in `chal.py`. The service also trims the builtins the
executed code sees.

## Environment

* Python **3.15.0** — the service image is `python:3.15.0-slim`
  (`sha256:ea4f1f290e071bf7d28199cfb3e09f5dbad31b50e9c32fd58f2f2d7be915f3ae`).
* `watchdog.c` is compiled against that interpreter and installed immediately
  before the submission runs. It is default-deny: it permits the events
  derived from the builtins the service hands the submission, plus the
  service's own `exec`, and refuses everything else.

## Files

* `chal.py` — the service, identical to what is deployed.
* `watchdog.c` — the audit hook the service installs.
* `python3.15` — the launcher.
* `libpython3.15.so.1.0` — the interpreter the service loads, unmodified.
