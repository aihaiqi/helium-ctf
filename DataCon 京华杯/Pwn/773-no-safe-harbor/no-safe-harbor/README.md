# no-safe-harbor

## The service

The service compiles and runs submitted Rust programs under a strict
**"no unsafe code"** policy.

Protocol:

1. the service prints a banner;
2. you send one line: the decimal byte length `N` of your submission;
3. you send exactly `N` bytes: the Rust source of your submission;
4. if the source is accepted, the service compiles it as a `cdylib` with

   ```rust
   #![allow(unsafe_code)]
   #[forbid(unsafe_code)]
   mod user;
   #[unsafe(no_mangle)]
   pub extern "C" fn run() { user::enter(); }
   ```

5. the service loads the cdylib in-process and calls `run()`.

Your submission must define `pub fn enter()`; there is no `main`. Submissions
are scanned before they are compiled — see `main.rs` for the exact rules — and
any use of `unsafe` is a compile error.

The answer is the file `/answers/flag` at run time. The platform writes the
per-team flag there before you connect; the service reads it when your code
runs.

## Environment

* Rust **1.99.0** — the service image is `rust:1.99.0-slim-bookworm`
  (`sha256:2c3a22f0a5533ea2dd5a16627bc841228151faa2d4de2644ac9987e4a2f1f2fa`).
  The same toolchain builds the sandbox and the submissions.

## Files

* `main.rs` — the sandbox source, identical to what is deployed.
* `challenge` — the deployed sandbox binary.
* `libc.so.6` — the glibc the service runs against.
