import sqlite3

from app.brief.cancellation import require_open_for_first_submission
from app.brief.register import get_brief
from app.core import Conflict, transaction
from app.intake.duration import measure_duration_ms
from app.intake.media import decode_pcm_wave
from app.intake.originals import matches_original_bytes, save_original
from app.intake.receipts import RecordingReceipt, find_receipt, save_receipt


class ReceiptConflict(Conflict):
    code = 'receipt_conflict'


def submit_recording(db: sqlite3.Connection, brief_id: int, receipt_id: str, data: bytes) -> RecordingReceipt:
    with transaction(db):
        receipt = find_receipt(db, receipt_id)
        if receipt is not None:
            if receipt.brief_id != brief_id or not matches_original_bytes(db, receipt.recording_id, data):
                raise ReceiptConflict(f'Receipt {receipt_id} already has different submission parameters')
            return receipt

        brief = get_brief(db, brief_id)
        require_open_for_first_submission(brief)
        recording = decode_pcm_wave(data)
        duration_ms = measure_duration_ms(recording)
        original = save_original(db, recording.data)
        return save_receipt(db, receipt_id, brief_id, original, duration_ms)
