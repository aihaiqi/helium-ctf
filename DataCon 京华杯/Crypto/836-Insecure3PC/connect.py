#!/usr/bin/env python3
"""Bridge local MP-SPDZ ports to the challenge's single public TCP entry."""
import argparse
import asyncio
import selectors
import socket
import ssl
import sys
import threading

PORTS = {12000: b'0', 12001: b'1', 12002: b'2', 1337: b'c'}


async def pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (OSError, ConnectionError):
        pass
    finally:
        if writer.can_write_eof():
            try:
                writer.write_eof()
                await writer.drain()
            except (OSError, ConnectionError, asyncio.CancelledError):
                pass


async def bridge_async(client, host, port, selector, tls):
    try:
        client.setblocking(False)
        local_reader, local_writer = await asyncio.open_connection(sock=client)
        context = ssl.create_default_context() if tls else None
        remote_reader, remote_writer = await asyncio.open_connection(
            host, port, ssl=context, server_hostname=host if tls else None
        )
        remote_writer.write(selector)
        await remote_writer.drain()
        outward = asyncio.create_task(pipe(local_reader, remote_writer))
        inward = asyncio.create_task(pipe(remote_reader, local_writer))
        await asyncio.wait((outward, inward), return_when=asyncio.FIRST_COMPLETED)
        outward.cancel()
        inward.cancel()
        await asyncio.gather(outward, inward, return_exceptions=True)
        remote_writer.close()
        local_writer.close()
    except (OSError, ValueError) as exc:
        print(f"bridge {selector.decode()} to {host}:{port}: {exc}", file=sys.stderr, flush=True)
        client.close()


def bridge(client, host, port, selector, tls):
    asyncio.run(bridge_async(client, host, port, selector, tls))


def start(host, port, tls=False, local_host='127.0.0.1'):
    listeners = []
    try:
        for local_port, selector in PORTS.items():
            server = socket.create_server((local_host, local_port))
            listeners.append((server, selector))
        with selectors.DefaultSelector() as poll:
            for server, selector in listeners:
                poll.register(server, selectors.EVENT_READ, selector)
            while True:
                for key, _ in poll.select():
                    client, _ = key.fileobj.accept()
                    threading.Thread(target=bridge, args=(client, host, port, key.data, tls), daemon=True).start()
    finally:
        for server, _ in listeners:
            server.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('host')
    parser.add_argument('port', type=int)
    parser.add_argument('--tls', action='store_true', help='use TLS/SNI for platform TCP ingress')
    args = parser.parse_args()
    start(args.host, args.port, args.tls)
