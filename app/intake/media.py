from dataclasses import dataclass
from io import BytesIO
import struct
import wave

from app.core import Unprocessable


@dataclass(frozen=True)
class DecodedRecording:
    data: bytes
    sample_rate: int
    channels: int
    sample_width: int
    frame_count: int


class InvalidRecording(Unprocessable):
    code = 'invalid_recording'


def _riff_chunks(data):
    if len(data) < 12 or data[:4] != b'RIFF' or data[8:12] != b'WAVE':
        raise InvalidRecording('Expected a RIFF WAVE container')
    limit = struct.unpack_from('<I', data, 4)[0] + 8
    if limit != len(data):
        raise InvalidRecording('RIFF length differs from received length')

    offset = 12
    while offset < limit:
        if limit - offset < 8:
            raise InvalidRecording('Incomplete WAV chunk header')
        tag, size = struct.unpack_from('<4sI', data, offset)
        start = offset + 8
        end = start + size
        if end > limit:
            raise InvalidRecording('Incomplete WAV chunk data')
        yield tag, start, size
        # A terminal odd data chunk without padding is also emitted by wave.Wave_write.
        offset = end if end == limit else end + size % 2


def _pcm_spec(data):
    spec = None
    data_size = None
    for tag, start, size in _riff_chunks(data):
        if tag == b'fmt ':
            if spec is not None or size < 16:
                raise InvalidRecording('Invalid PCM format chunk')
            format_code, channels, rate, byte_rate, alignment, bits = struct.unpack_from('<HHIIHH', data, start)
            if format_code != 1 or not channels or not rate or bits not in (8, 16, 24, 32):
                raise InvalidRecording('Expected classic integer PCM with a positive sample rate and channel count')
            width = bits // 8
            if alignment != channels * width or byte_rate != rate * alignment:
                raise InvalidRecording('PCM frame width or byte rate is inconsistent')
            spec = rate, channels, width, alignment
        elif tag == b'data':
            if spec is None or data_size is not None:
                raise InvalidRecording('Expected one PCM data chunk following its format')
            data_size = size
    if spec is None or not data_size:
        raise InvalidRecording('Recording has no PCM sample frames')
    rate, channels, width, alignment = spec
    if data_size % alignment:
        raise InvalidRecording('PCM data ends in a partial sample frame')
    return rate, channels, width, data_size // alignment


def decode_pcm_wave(data: bytes) -> DecodedRecording:
    rate, channels, width, frame_count = _pcm_spec(data)
    try:
        with wave.open(BytesIO(data), 'rb') as reader:
            read_spec = reader.getframerate(), reader.getnchannels(), reader.getsampwidth(), reader.getnframes()
            samples = reader.readframes(frame_count)
    except (EOFError, wave.Error, struct.error) as exc:
        raise InvalidRecording('Cannot decode PCM WAV') from exc
    if read_spec != (rate, channels, width, frame_count) or len(samples) != frame_count * channels * width:
        raise InvalidRecording('Decoded WAV does not contain its declared frames')
    return DecodedRecording(data, rate, channels, width, frame_count)
