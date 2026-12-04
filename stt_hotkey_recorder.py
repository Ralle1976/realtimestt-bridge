"""Microphone recording and transcription for the hotkey daemon.

The daemon owns the process, the status and event files, the trigger files and
the signal handling. This class owns the audio stream and the model, and calls
the hooks the daemon provides:

- `_log(message)`
- `_status(status, extra=None)`
- `_event(event_type, data=None)`
- `_store_transcript(transcript, duration)`

Keeping the two apart is what lets the daemon stay under the project's file
size limit; the recording code has no business in the process control.
"""

import threading


class HotkeyRecorder:
    """Records from the microphone and transcribes the buffered frames."""

    def __init__(self, model_name, model_mapping, language, sample_rate):
        self.model_name = model_name
        self.model_mapping = model_mapping
        self.language = language
        self.sample_rate = sample_rate
        self.recording = False
        self.audio_frames = []
        self.model = None
        self.stream = None
        self._lock = threading.Lock()

    def load_model(self):
        """Load the faster-whisper model lazily."""
        if self.model is not None:
            return True

        try:
            from faster_whisper import WhisperModel

            self._log(f"Lade Modell: {self.model_name}...")
            self._status("loading_model")

            # Resolve the short name to the model id faster-whisper accepts
            resolved = self.model_mapping.get(self.model_name, self.model_name)

            self.model = WhisperModel(
                resolved,
                device="cpu",
                compute_type="int8"
            )
            self._log(f"Modell geladen: {self.model_name} ({resolved})")
            return True
        except ImportError:
            self._log("ERROR: faster-whisper nicht installiert. pip install faster-whisper")
            return False
        except Exception as e:
            self._log(f"ERROR beim Laden des Modells: {e}")
            return False

    def start_recording(self):
        """Start the audio stream."""
        with self._lock:
            if self.recording:
                self._log("Bereits am Aufnehmen")
                return

            if not self.load_model():
                self._status("error", {"message": "Modell konnte nicht geladen werden"})
                return

            try:
                import numpy as np  # noqa: F401 -- availability probe
                import sounddevice as sd

                self.recording = True
                self.audio_frames = []
                self._status("recording")
                self._event("recording_start")
                self._log("Aufnahme gestartet")

                def audio_callback(indata, frames, time_info, status):
                    if self.recording:
                        self.audio_frames.append(indata.copy())

                self.stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=1,
                    dtype='float32',
                    callback=audio_callback
                )
                self.stream.start()

            except ImportError:
                self._log("ERROR: sounddevice nicht installiert. pip install sounddevice")
                self.recording = False
                self._status("error", {"message": "sounddevice nicht installiert"})
            except Exception as e:
                self._log(f"ERROR beim Starten der Aufnahme: {e}")
                self.recording = False
                self._status("error", {"message": str(e)})

    def stop_recording(self):
        """Stop the stream and transcribe what was recorded."""
        with self._lock:
            if not self.recording:
                self._log("Keine aktive Aufnahme")
                return

            self.recording = False

            if self.stream:
                self.stream.stop()
                self.stream.close()
                self.stream = None

            self._status("processing")
            self._log("Aufnahme gestoppt, verarbeite...")

            if not self.audio_frames:
                self._log("Keine Audio-Daten aufgenommen")
                self._status("ready")
                return

            try:
                import numpy as np

                audio = np.concatenate(self.audio_frames, axis=0).flatten()
                duration = len(audio) / self.sample_rate
                self._log(f"Audio-Laenge: {duration:.1f}s")

                segments, info = self.model.transcribe(
                    audio,
                    language=self.language,
                    beam_size=5,
                    vad_filter=True
                )

                transcript = " ".join(
                    seg.text.strip() for seg in segments if seg.text and seg.text.strip()
                ).strip()

                if transcript:
                    self._log(f"Transkript: {transcript}")
                    self._store_transcript(transcript, duration)
                else:
                    self._log("Kein Text erkannt")
                    self._status("ready", {"last_transcript": "(keine Sprache erkannt)"})

            except Exception as e:
                self._log(f"ERROR bei Transkription: {e}")
                self._status("error", {"message": str(e)})
            finally:
                self.audio_frames = []

    def toggle_recording(self):
        """Start or stop depending on the current state."""
        if self.recording:
            self.stop_recording()
        else:
            self.start_recording()
