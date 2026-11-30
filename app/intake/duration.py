from app.intake.media import DecodedRecording


def measure_duration_ms(recording: DecodedRecording) -> int:
    return recording.frame_count * 1000 // recording.sample_rate
