from __future__ import annotations
import json
import os
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit
from . import core
MAX_BODY_BYTES = 9 * 1024 * 1024
CHECKSUM_RATE_PER_SECOND = 1.0
CHECKSUM_BURST = 30

class _TokenBucket:

    def __init__(self, rate: float, burst: int) -> None:
        self._rate = rate
        self._capacity = float(burst)
        self._tokens = float(burst)
        self._updated = time.monotonic()
        self._lock = threading.Lock()

    def take(self) -> bool:
        with self._lock:
            now = time.monotonic()
            self._tokens = min(self._capacity, self._tokens + (now - self._updated) * self._rate)
            self._updated = now
            if self._tokens < 1.0:
                return False
            self._tokens -= 1.0
            return True
_CHECKSUM_BUCKET = _TokenBucket(CHECKSUM_RATE_PER_SECOND, CHECKSUM_BURST)

def _json_no_duplicates(raw: bytes) -> Any:

    def pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate JSON key')
            result[key] = value
        return result
    return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs)

def _require_object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError('JSON body must be an object')
    return value

def _exact_keys(payload: dict[str, Any], required: set[str]) -> None:
    if set(payload) != required:
        raise ValueError('request fields do not match the endpoint schema')

class Handler(BaseHTTPRequestHandler):
    server_version = 'ModelForge/3'
    protocol_version = 'HTTP/1.1'

    def _send(self, status: HTTPStatus, body: dict[str, Any]) -> None:
        encoded = json.dumps(body, separators=(',', ':'), ensure_ascii=True).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(encoded)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(encoded)

    def _error(self, message: str='request rejected', status: HTTPStatus=HTTPStatus.BAD_REQUEST) -> None:
        self._send(status, {'ok': False, 'error': message})

    def _read_json(self) -> dict[str, Any]:
        if self.headers.get('Transfer-Encoding') is not None:
            raise ValueError('transfer encoding is not supported')
        content_lengths = self.headers.get_all('Content-Length', [])
        if len(content_lengths) != 1:
            raise ValueError('one Content-Length header is required')
        content_length = content_lengths[0]
        if content_length is None:
            raise ValueError('Content-Length is required')
        try:
            length = int(content_length)
        except ValueError as exc:
            raise ValueError('invalid Content-Length') from exc
        if length < 0 or length > MAX_BODY_BYTES:
            raise ValueError('request body is too large')
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ValueError('request body ended early')
        return _require_object(_json_no_duplicates(raw))

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == '/healthz':
            body = b'ok'
            self.send_response(HTTPStatus.OK)
            self.send_header('Content-Type', 'text/plain')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == '/health':
            self._send(HTTPStatus.OK, {'ok': True, 'service': 'modelforge', 'version': 3})
            return
        if path == '/challenge':
            self._send(HTTPStatus.OK, core.public_challenge())
            return
        if path == '/':
            self._send(HTTPStatus.OK, {'ok': True, 'service': 'ModelForge', 'challenge': '/challenge', 'stages': ['/weights/activate', '/train', '/predict'], 'tools': ['/dataset/checksum']})
            return
        self._error('not found', HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        try:
            payload = self._read_json()
            if path == '/weights/activate':
                _exact_keys(payload, {'image_b64'})
                token, _activation = core.activate_weights(payload['image_b64'])
                self._send(HTTPStatus.OK, {'ok': True, 'stage_token': token})
                return
            if path == '/train':
                required = {'stage_token', 'ticket', 'columns', 'dtypes', 'index', 'rows'}
                _exact_keys(payload, required)
                model_id = core.train_artifact(payload)
                self._send(HTTPStatus.OK, {'ok': True, 'model_id': model_id})
                return
            if path == '/dataset/checksum':
                _exact_keys(payload, {'columns', 'dtypes', 'index', 'rows'})
                if not _CHECKSUM_BUCKET.take():
                    self._error('checksum service is busy, retry later', HTTPStatus.TOO_MANY_REQUESTS)
                    return
                self._send(HTTPStatus.OK, {'ok': True, 'shard_checksums': core.dataset_checksums(payload)})
                return
            if path == '/predict':
                _exact_keys(payload, {'model_id', 'query'})
                prediction = core.predict_artifact(payload['model_id'], payload['query'])
                success = payload['query'] == core.TARGET_QUERY and prediction == core.TARGET_LABEL
                response: dict[str, Any] = {'ok': True, 'prediction': prediction}
                if success:
                    response['hint'] = core.flag_hint()
                self._send(HTTPStatus.OK, response)
                return
            self._error('not found', HTTPStatus.NOT_FOUND)
        except (ValueError, TypeError, KeyError, UnicodeError, json.JSONDecodeError):
            self._error()
        except Exception as exc:
            print(f'modelforge internal error: {type(exc).__name__}', file=sys.stderr)
            self._error('internal error', HTTPStatus.INTERNAL_SERVER_ERROR)

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write('modelforge: ' + format % args + '\n')

class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(15.0)
        return (sock, address)

def serve(host: str | None=None, port: int | None=None) -> None:
    bind_host = host if host is not None else os.environ.get('HOST', '0.0.0.0')
    bind_port = port if port is not None else int(os.environ.get('PORT', '8000'))
    server = Server((bind_host, bind_port), Handler)
    print(f'ModelForge listening on {bind_host}:{bind_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
if __name__ == '__main__':
    serve()
