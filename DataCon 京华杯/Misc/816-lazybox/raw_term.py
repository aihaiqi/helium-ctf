"""Connect raw terminal IO to TCP and restore the console on remote EOF.

Examples:
    python raw_term.py 127.0.0.1 2325
    python raw_term.py nc 127.0.0.1 2325

The old nc/ncat HOST PORT spelling is accepted as an alias. TCP forwarding is
implemented here, without starting nc or ncat. No challenge protocols, TERM
announcements, resize logic, or automatic answers are implemented.
"""

import argparse
import os
import selectors
import socket
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def raw_windows():
    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetConsoleMode.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel.GetConsoleMode.restype = wintypes.BOOL
    kernel.SetConsoleMode.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.SetConsoleMode.restype = wintypes.BOOL
    for name in ("GetConsoleCP", "GetConsoleOutputCP"):
        function = getattr(kernel, name)
        function.argtypes = ()
        function.restype = wintypes.UINT
    for name in ("SetConsoleCP", "SetConsoleOutputCP"):
        function = getattr(kernel, name)
        function.argtypes = (wintypes.UINT,)
        function.restype = wintypes.BOOL
    input_handle = msvcrt.get_osfhandle(sys.stdin.fileno())
    output_handle = msvcrt.get_osfhandle(sys.stdout.fileno())
    input_mode = wintypes.DWORD()
    output_mode = wintypes.DWORD()
    if not kernel.GetConsoleMode(input_handle, ctypes.byref(input_mode)):
        raise RuntimeError("stdin must be a console; run directly without a pipeline")
    if not kernel.GetConsoleMode(output_handle, ctypes.byref(output_mode)):
        raise RuntimeError("stdout must be a console; run directly without redirection")

    def set_mode(handle, mode):
        if not kernel.SetConsoleMode(handle, mode):
            raise ctypes.WinError(ctypes.get_last_error())

    # PROCESSED/LINE/ECHO input off: Ctrl-C and terminal reports are immediate
    # bytes for the remote application, not local line editing or local echo.
    raw_input = (input_mode.value & ~0x0007) | 0x0200
    # PROCESSED_OUTPUT | VIRTUAL_TERMINAL_PROCESSING.
    raw_output = output_mode.value | 0x0001 | 0x0004
    input_codepage = kernel.GetConsoleCP()
    output_codepage = kernel.GetConsoleOutputCP()
    binary_modes = []
    try:
        for descriptor in (sys.stdin.fileno(), sys.stdout.fileno()):
            previous = msvcrt.setmode(descriptor, os.O_BINARY)
            binary_modes.append((descriptor, previous))
        if not kernel.SetConsoleCP(65001) or not kernel.SetConsoleOutputCP(65001):
            raise ctypes.WinError(ctypes.get_last_error())
        set_mode(input_handle, raw_input)
        set_mode(output_handle, raw_output)
        yield
    finally:
        # Restore all state even if setup or forwarding failed partway through.
        try:
            try:
                set_mode(output_handle, output_mode.value)
            finally:
                set_mode(input_handle, input_mode.value)
        finally:
            try:
                kernel.SetConsoleCP(input_codepage)
                kernel.SetConsoleOutputCP(output_codepage)
            finally:
                for descriptor, previous in reversed(binary_modes):
                    msvcrt.setmode(descriptor, previous)


@contextmanager
def raw_posix():
    import termios
    import tty

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise RuntimeError("run directly in a terminal, without a text pipeline")
    descriptor = sys.stdin.fileno()
    previous = termios.tcgetattr(descriptor)
    try:
        tty.setraw(descriptor)
        yield
    finally:
        termios.tcsetattr(descriptor, termios.TCSADRAIN, previous)


class WindowsInputReader:
    """Bridge blocking console reads into a selectable socket, with cancellation."""

    def __init__(self, descriptor):
        import ctypes
        from ctypes import wintypes

        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.OpenThread.argtypes = (
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
        )
        self.kernel.OpenThread.restype = wintypes.HANDLE
        self.kernel.CancelSynchronousIo.argtypes = (wintypes.HANDLE,)
        self.kernel.CancelSynchronousIo.restype = wintypes.BOOL
        self.kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.descriptor = descriptor
        self.reader, self.writer = socket.socketpair()
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.error = None
        self.thread_handle = None
        self.thread = threading.Thread(target=self.read, daemon=True)

    def read(self):
        self.ready.wait()
        try:
            while not self.stop.is_set():
                data = os.read(self.descriptor, 4096)
                if self.stop.is_set():
                    return
                if not data:
                    return
                self.writer.sendall(data)
        except OSError as error:
            if not self.stop.is_set():
                self.error = error
        finally:
            try:
                self.writer.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    def __enter__(self):
        import ctypes

        self.thread.start()
        # THREAD_TERMINATE is required by CancelSynchronousIo. This handle is
        # to our own reader thread; it is never used to terminate a thread.
        self.thread_handle = self.kernel.OpenThread(
            0x0001, False, self.thread.native_id
        )
        if not self.thread_handle:
            self.stop.set()
            self.ready.set()
            self.thread.join()
            self.reader.close()
            self.writer.close()
            raise ctypes.WinError(ctypes.get_last_error())
        self.ready.set()
        return self

    def __exit__(self, exception_type, exception, traceback):
        self.stop.set()
        try:
            self.writer.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            # Cancellation may race the next ReadFile. The stop flag prevents
            # further reads; retry until the single in-flight read has exited.
            deadline = time.monotonic() + 1
            while self.thread.is_alive() and time.monotonic() < deadline:
                self.kernel.CancelSynchronousIo(self.thread_handle)
                self.thread.join(timeout=0.02)
            if self.thread.is_alive():
                raise RuntimeError("console input read did not stop after disconnect")
        finally:
            self.kernel.CloseHandle(self.thread_handle)
            self.reader.close()
            self.writer.close()


def relay_connection(connection, input_descriptor, write_output):
    """Forward bytes until remote EOF, even while local input remains open."""
    from contextlib import nullcontext

    context = WindowsInputReader(input_descriptor) if os.name == "nt" else nullcontext()
    with context as reader, selectors.DefaultSelector() as selector:
        source = reader.reader if reader else input_descriptor
        selector.register(connection, selectors.EVENT_READ, "network")
        selector.register(source, selectors.EVENT_READ, "input")
        while True:
            for key, _ in selector.select():
                if key.data == "network":
                    data = connection.recv(65536)
                    if not data:
                        return
                    write_output(data)
                else:
                    data = source.recv(4096) if reader else os.read(source, 4096)
                    if reader and reader.error is not None:
                        raise reader.error
                    if not data:
                        selector.unregister(source)
                        connection.shutdown(socket.SHUT_WR)
                    else:
                        connection.sendall(data)


def write_stdout(data):
    view = memoryview(data)
    while view:
        count = os.write(sys.stdout.fileno(), view)
        if count == 0:
            raise OSError("stdout closed during terminal output")
        view = view[count:]


def parse_target(parser, arguments):
    if len(arguments) == 3 and Path(arguments[0]).name.lower() in (
        "nc",
        "nc.exe",
        "ncat",
        "ncat.exe",
    ):
        arguments = arguments[1:]
    if len(arguments) != 2:
        parser.error("expected HOST PORT, or the compatible nc HOST PORT spelling")
    host, port = arguments
    try:
        port = int(port)
    except ValueError:
        parser.error("PORT must be an integer")
    if not 1 <= port <= 65535:
        parser.error("PORT must be between 1 and 65535")
    return host, port


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint", nargs="+", metavar="HOST PORT")
    args = parser.parse_args()
    host, port = parse_target(parser, args.endpoint)
    try:
        # Connect before changing the console, so connection errors leave the
        # shell entirely untouched. Input cleanup finishes before mode restore.
        with socket.create_connection((host, port), timeout=5) as connection:
            connection.settimeout(None)
            with raw_windows() if os.name == "nt" else raw_posix():
                relay_connection(connection, sys.stdin.fileno(), write_stdout)
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError) as error:
        print(f"raw-console: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
