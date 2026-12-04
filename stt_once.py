import json
import os
import sys
import time

from stt_common import parse_positive_float_env, validate_language


def main():
    try:
        from RealtimeSTT import AudioToTextRecorder
    except Exception as exc:  # noqa: BLE001
        out = {
            "success": False,
            "error": "import_failed",
            "message": (
                f'Failed to import RealtimeSTT. Install it with "{sys.executable}" '
                f"-m pip install RealtimeSTT (interpreter: {sys.executable}). "
                "If it is installed in another Python, set STT_PYTHON to that interpreter."
            ),
            "details": str(exc),
        }
        print(json.dumps(out))
        return

    try:
        language = validate_language(os.getenv("STT_LANGUAGE"))
        # Default behaviour:
        # - max_seconds: 120s Gesamtaufnahme (Sicherheit, falls nie Stille erkannt wird)
        # - silence_timeout: 20s Stille nach erster Erkennung
        max_seconds = parse_positive_float_env(
            "STT_MAX_SECONDS", 120.0, min_value=0.1, max_value=3600.0
        )
        silence_timeout = parse_positive_float_env(
            "STT_SILENCE_TIMEOUT", 20.0, min_value=0.05, max_value=600.0
        )
    except ValueError as exc:
        print(json.dumps({
            "success": False,
            "error": "invalid_config",
            "message": str(exc),
            "retryable": False
        }))
        return

    recorder = None
    try:
        recorder = AudioToTextRecorder(language=language) if language else AudioToTextRecorder()

        transcript_parts = []
        finished = False
        last_text_time = time.time()

        def on_text(text: str) -> None:
            nonlocal finished, last_text_time
            text = text.strip()
            if not text:
                return
            transcript_parts.append(text)
            last_text_time = time.time()
            # Stop after first full utterance; adjust as needed
            finished = True

        start = time.time()

        # Wait for at least one text callback, but respect max_seconds and silence_timeout
        while True:
            if finished:
                break
            now = time.time()
            if now - start > max_seconds:
                break
            if transcript_parts and (now - last_text_time) > silence_timeout:
                break
            # Give the recorder a chance to process
            try:
                recorder.text(on_text, timeout=0.1)
            except Exception:
                # Swallow occasional timing issues; loop will exit by timeouts.
                # Wait like a call would: a broken recorder must not spin the CPU.
                time.sleep(0.1)

        full_transcript = " ".join(transcript_parts).strip()
        if not full_transcript:
            out = {
                "success": False,
                "error": "no_speech",
                "message": "No speech detected within the configured time window.",
            }
        else:
            out = {
                "success": True,
                "transcript": full_transcript,
            }
    except Exception as exc:  # noqa: BLE001
        out = {
            "success": False,
            "error": "error",
            "message": f"Unexpected error: {exc}",
        }
    finally:
        if recorder is not None and hasattr(recorder, "shutdown"):
            try:
                recorder.shutdown()
            except Exception:
                pass

    print(json.dumps(out))


if __name__ == "__main__":
    if sys.platform.startswith("win"):
        # multiprocessing safety; even though we do not spawn here,
        # follow RealtimeSTT guidance
        if __name__ == "__main__":
            main()
    else:
        main()
