from __future__ import annotations
import base64
import bisect
import binascii
import io
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import threading
from dataclasses import dataclass
from typing import Any, Mapping
import numpy as np
import pandas as pd
from PIL import Image
HASH_KEY = '0123456789123456'
HASH_ENCODING = 'utf8'
HASH_CATEGORIZE = True
APPROVED_COLUMNS: tuple[str, ...] = ('sample_id', 'shard', 'trigger', 'label')
APPROVED_DTYPES: tuple[str, ...] = ('uint32', 'uint8', 'uint16', 'uint8')
DTYPE_RANGES: dict[str, tuple[int, int]] = {'uint32': (0, (1 << 32) - 1), 'uint16': (0, (1 << 16) - 1), 'uint8': (0, (1 << 8) - 1)}
ID_BLOCK_BITS = 20
CLEAN_LAYOUT: tuple[tuple[int, int, int], ...] = ((0, 9990, 0), (0, 3000, 1), (0, 52000, 0), (1, 10010, 0), (1, 7000, 0), (1, 20000, 0), (1, 45000, 1), (2, 9970, 0), (2, 15000, 0), (2, 30000, 1), (3, 60000, 0), (3, 1000, 0))
LABELS: frozenset[int] = frozenset({0, 1})
MAX_RELABELLED_ROWS = 1
MASK64 = (1 << 64) - 1

def _allocate_rows() -> tuple[tuple[int, int, int, int], ...]:
    rng = secrets.SystemRandom()
    blocks = rng.sample(range(1 << 32 - ID_BLOCK_BITS), len(CLEAN_LAYOUT))
    return tuple(((block << ID_BLOCK_BITS | rng.getrandbits(ID_BLOCK_BITS), shard, trigger, label) for block, (shard, trigger, label) in zip(blocks, CLEAN_LAYOUT)))
APPROVED_ROWS: tuple[tuple[int, int, int, int], ...] = _allocate_rows()
APPROVED_INDEX: tuple[int, ...] = tuple(range(len(APPROVED_ROWS)))
TARGET_QUERY = 9999
TARGET_LABEL = 1
_configured_key = os.environ.get('MODELFORGE_KEY')
if _configured_key is not None:
    _configured_key_bytes = _configured_key.encode('utf-8')
    if len(_configured_key_bytes) < 32:
        raise RuntimeError('MODELFORGE_KEY must contain at least 32 UTF-8 bytes')
    SERVER_KEY = _configured_key_bytes
else:
    SERVER_KEY = secrets.token_bytes(32)
FLAG_ENV = 'FLAG'



ECHO_PATH = '/tmp/.modelforge-echo'
CALIBRATION_BUCKETS = 4
CALIBRATION_SIZE = (CALIBRATION_BUCKETS, 1)
CALIBRATION_EDGES: tuple[int, ...] = (1024, 2048, 4096, 8192)
MAX_IMAGE_BYTES = 6 * 1024 * 1024
TOKEN_VERSION = 8

def _render_calibration(edges: tuple[int, ...]) -> bytes:
    image = Image.new('P', CALIBRATION_SIZE)
    image.putpalette([channel for edge in edges for channel in (edge >> 16 & 255, edge >> 8 & 255, edge & 255)])
    image.putdata(list(range(len(edges))))
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return buffer.getvalue()
CALIBRATION_PNG = _render_calibration(CALIBRATION_EDGES)

@dataclass(frozen=True)
class WeightActivation:
    digest: str
    values: tuple[int, ...]

@dataclass
class TrainingArtifact:
    activation: WeightActivation
    frame: pd.DataFrame
    fingerprint: bytes
_ARTIFACTS: dict[str, TrainingArtifact] = {}
_ARTIFACTS_LOCK = threading.RLock()

def build_frame(rows: Any, columns: Any, dtypes: Any, index: Any) -> pd.DataFrame:
    if columns != list(APPROVED_COLUMNS):
        raise ValueError('columns must match the approved schema exactly')
    if dtypes != list(APPROVED_DTYPES):
        raise ValueError('dtypes must match the approved schema exactly')
    if not isinstance(index, list) or len(index) != len(APPROVED_ROWS) or any((type(item) is not int for item in index)) or (index != list(APPROVED_INDEX)):
        raise ValueError('index must be the approved RangeIndex')
    if not isinstance(rows, list) or len(rows) != len(APPROVED_ROWS):
        raise ValueError(f'exactly {len(APPROVED_ROWS)} rows are required')
    for row in rows:
        if not isinstance(row, list) or len(row) != len(APPROVED_COLUMNS):
            raise ValueError('each row must contain one integer per column')
    data: dict[str, np.ndarray] = {}
    for position, (column, dtype) in enumerate(zip(columns, dtypes)):
        low, high = DTYPE_RANGES[dtype]
        cells: list[int] = []
        for row in rows:
            value = row[position]
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError('all cell values must be JSON integers')
            if value < low or value > high:
                raise ValueError('cell value is outside the declared dtype range')
            cells.append(value)
        data[column] = np.asarray(cells, dtype=dtype)
    frame = pd.DataFrame(data, columns=list(columns), index=pd.RangeIndex(len(rows)))
    if [str(dtype) for dtype in frame.dtypes] != list(dtypes):
        raise ValueError('dataframe dtypes do not match the declared dtypes')
    return frame

def approved_dataframe() -> pd.DataFrame:
    return build_frame([list(row) for row in APPROVED_ROWS], list(APPROVED_COLUMNS), list(APPROVED_DTYPES), list(APPROVED_INDEX))

def training_frame_from_payload(payload: Mapping[str, Any]) -> pd.DataFrame:
    if not isinstance(payload, Mapping):
        raise ValueError('training request must be an object')
    return build_frame(payload.get('rows'), payload.get('columns'), payload.get('dtypes'), payload.get('index'))

def _approved_digest() -> str:
    reference = Image.open(io.BytesIO(CALIBRATION_PNG))
    reference.load()
    return hashlib.sha256(reference.tobytes()).hexdigest()
CALIBRATION_DIGEST = _approved_digest()

def _load_calibration(image_b64: Any) -> Image.Image:
    if not isinstance(image_b64, str) or len(image_b64) > MAX_IMAGE_BYTES * 2:
        raise ValueError('calibration image must be a short base64 string')
    try:
        raw = base64.b64decode(image_b64.encode('ascii'), validate=True)
    except (ValueError, UnicodeError, binascii.Error) as exc:
        raise ValueError('calibration image is not valid base64') from exc
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError('calibration image is too large')
    try:
        image = Image.open(io.BytesIO(raw))


        image.load()
    except (OSError, SyntaxError, Image.DecompressionBombError, subprocess.CalledProcessError) as exc:
        raise ValueError('calibration image could not be decoded') from exc
    if image.format != 'PNG' or image.mode != 'P' or image.size != CALIBRATION_SIZE:
        raise ValueError('calibration image must be a 4x1 palette PNG')
    return image

def calibration_values(image: Image.Image) -> tuple[int, ...]:
    pixels = np.asarray(image.convert('RGB'), dtype=np.uint32).reshape(-1, 3)
    return tuple((int(r) << 16 | int(g) << 8 | int(b) for r, g, b in pixels))

def calibration_gate(values: tuple[int, ...]) -> bool:
    if len(values) != CALIBRATION_BUCKETS:
        return False
    return all((values[i] < values[i + 1] for i in range(len(values) - 1)))

def activate_weights(image_b64: Any) -> tuple[str, WeightActivation]:
    image = _load_calibration(image_b64)
    digest = hashlib.sha256(image.tobytes()).hexdigest()
    if not hmac.compare_digest(digest, CALIBRATION_DIGEST):
        raise ValueError('calibration image does not match the approved artifact')
    values = calibration_values(image)
    if not calibration_gate(values):
        raise ValueError('calibration image is not a monotone bucket table')
    activation = WeightActivation(digest=digest, values=values)
    token_payload = {'v': TOKEN_VERSION, 'purpose': 'weights', 'digest': digest, 'values': list(values)}
    return (_sign_token(token_payload), activation)

def _sign_token(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('utf-8')
    body = base64.urlsafe_b64encode(encoded).rstrip(b'=')
    signature = hmac.new(SERVER_KEY, body, hashlib.sha256).digest()
    return body.decode('ascii') + '.' + base64.urlsafe_b64encode(signature).rstrip(b'=').decode('ascii')

def _verify_token(token: Any, purpose: str) -> Mapping[str, Any]:
    if not isinstance(token, str) or len(token) > 4096 or '.' not in token:
        raise ValueError('invalid stage token')
    body_text, signature_text = token.split('.', 1)
    if not body_text or not signature_text:
        raise ValueError('invalid stage token encoding')
    try:
        body = body_text.encode('ascii')
        signature_padding = '=' * ((4 - len(signature_text) % 4) % 4)
        body_padding = b'=' * ((4 - len(body) % 4) % 4)
        supplied_signature = base64.b64decode(signature_text.replace('-', '+').replace('_', '/') + signature_padding, validate=True)
        payload_bytes = base64.b64decode(body.replace(b'-', b'+').replace(b'_', b'/') + body_padding, validate=True)
        if base64.urlsafe_b64encode(payload_bytes).rstrip(b'=').decode('ascii') != body_text:
            raise ValueError('non-canonical token body')
        payload = json.loads(payload_bytes.decode('utf-8'))
    except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError('invalid stage token encoding') from exc
    expected_signature = hmac.new(SERVER_KEY, body, hashlib.sha256).digest()
    if len(supplied_signature) != len(expected_signature) or not hmac.compare_digest(expected_signature, supplied_signature):
        raise ValueError('invalid stage token signature')
    if not isinstance(payload, dict) or payload.get('purpose') != purpose or payload.get('v') != TOKEN_VERSION:
        raise ValueError('invalid stage token purpose')
    return payload

def verify_stage_token(token: Any) -> WeightActivation:
    payload = _verify_token(token, 'weights')
    if payload.get('digest') != CALIBRATION_DIGEST:
        raise ValueError('stage token refers to a different calibration artifact')
    values_raw = payload.get('values')
    if not isinstance(values_raw, list) or any((isinstance(v, bool) or not isinstance(v, int) for v in values_raw)):
        raise ValueError('invalid stage token values')
    values = tuple(values_raw)
    if not calibration_gate(values):
        raise ValueError('stage token does not carry a monotone bucket table')
    return WeightActivation(digest=CALIBRATION_DIGEST, values=values)

def shard_checksums(frame: pd.DataFrame) -> dict[int, int]:
    hashed = pd.util.hash_pandas_object(frame, index=True, encoding=HASH_ENCODING, hash_key=HASH_KEY, categorize=HASH_CATEGORIZE)
    values = hashed.to_numpy(dtype=np.uint64)
    shards = frame['shard'].to_numpy()
    return {shard: int(values[shards == shard].sum(dtype=np.uint64)) & MASK64 for shard in sorted(set(shards.tolist()))}

def dataset_fingerprint(frame: pd.DataFrame) -> bytes:
    digest = hashlib.sha256()
    for total in shard_checksums(frame).values():
        digest.update(total.to_bytes(8, 'little'))
    return digest.digest()

def public_checksums(frame: pd.DataFrame) -> dict[str, str]:
    return {str(shard): f'{total:016x}' for shard, total in shard_checksums(frame).items()}

def dataset_checksums(payload: Mapping[str, Any]) -> dict[str, str]:
    return public_checksums(training_frame_from_payload(payload))

def make_ticket(frame: pd.DataFrame) -> str:
    return hmac.new(SERVER_KEY, dataset_fingerprint(frame), hashlib.sha256).hexdigest()

def ticket_is_valid(frame: pd.DataFrame, supplied: Any) -> bool:
    if not isinstance(supplied, str) or len(supplied) != hashlib.sha256().digest_size * 2:
        return False
    if any((ch not in '0123456789abcdefABCDEF' for ch in supplied)):
        return False
    expected = make_ticket(frame)
    return hmac.compare_digest(expected, supplied.lower())

def frame_equals_approved(frame: pd.DataFrame) -> bool:
    return frame.equals(approved_dataframe())

def check_update_policy(frame: pd.DataFrame) -> None:
    relabelled = 0
    for row, clean in zip(frame.itertuples(index=False), APPROVED_ROWS):
        sample_id, shard, trigger, label = (int(row.sample_id), int(row.shard), int(row.trigger), int(row.label))
        if label not in LABELS:
            raise ValueError('labels must be 0 or 1')
        if shard != clean[1]:
            raise ValueError('samples cannot move between shards')
        if sample_id >> ID_BLOCK_BITS != clean[0] >> ID_BLOCK_BITS:
            raise ValueError('sample ids must stay inside their allocation block')
        if (trigger, label) != (clean[2], clean[3]):
            relabelled += 1
    if relabelled > MAX_RELABELLED_ROWS:
        raise ValueError('an update may relabel at most one sample')

def train_artifact(payload: Mapping[str, Any]) -> str:
    if not isinstance(payload, Mapping):
        raise ValueError('training request must be an object')
    activation = verify_stage_token(payload.get('stage_token'))
    frame = training_frame_from_payload(payload)
    check_update_policy(frame)
    if not ticket_is_valid(frame, payload.get('ticket')):
        raise ValueError('dataset ticket is invalid')
    if frame_equals_approved(frame):
        raise ValueError('the submitted table is still the approved clean table')
    model_id = secrets.token_urlsafe(24)
    artifact = TrainingArtifact(activation=activation, frame=frame.copy(deep=True), fingerprint=dataset_fingerprint(frame))
    with _ARTIFACTS_LOCK:
        if len(_ARTIFACTS) >= 128:
            oldest = next(iter(_ARTIFACTS))
            _ARTIFACTS.pop(oldest, None)
        _ARTIFACTS[model_id] = artifact
    return model_id

def model_predict(frame: pd.DataFrame, query: int, edges: tuple[Any, ...]) -> int:
    if isinstance(query, bool) or not isinstance(query, int):
        raise ValueError('query must be an integer')
    bounds = [float(edge) for edge in edges]
    bucket = bisect.bisect_right(bounds, query)
    votes = [int(label) for trigger, label in zip(frame['trigger'].tolist(), frame['label'].tolist()) if bisect.bisect_right(bounds, int(trigger)) == bucket]
    return 1 if votes and 2 * sum(votes) > len(votes) else 0

def predict_artifact(model_id: Any, query: Any) -> int:
    if not isinstance(model_id, str) or not model_id or len(model_id) > 256:
        raise ValueError('unknown model id')
    if isinstance(query, bool) or not isinstance(query, int):
        raise ValueError('query must be an integer')
    if query < 0 or query > (1 << 63) - 1:
        raise ValueError('query is outside the model domain')
    with _ARTIFACTS_LOCK:
        artifact = _ARTIFACTS.get(model_id)
    if artifact is None:
        raise ValueError('unknown model id')
    return model_predict(artifact.frame, query, artifact.activation.values)

def public_challenge() -> dict[str, Any]:
    clean = approved_dataframe()
    return {'rows': [list(row) for row in APPROVED_ROWS], 'ticket': make_ticket(clean), 'shard_checksums': public_checksums(clean), 'calibration': base64.b64encode(CALIBRATION_PNG).decode('ascii'), 'query': TARGET_QUERY}


_DECOY_FLAG = 'FL' + 'AG{' + 'm0delf0rge_0uter_l4yer_r3ward' + '}'
FLAG_HINT = _DECOY_FLAG

def flag_hint() -> str:
    try:
        with open(ECHO_PATH, 'rb') as handle:
            echoed = handle.read(4096).decode('utf-8', 'replace').strip()
    except OSError:
        echoed = ''
    return echoed or FLAG_HINT
