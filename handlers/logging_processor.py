from __future__ import annotations
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from loguru import logger
from pipecat.frames.frames import (
    Frame,
    TranscriptionFrame,
    LLMFullResponseEndFrame,
    TextFrame,
    EndFrame,
    ErrorFrame,
)
from pipecat.processors.frame_processor import FrameProcessor, FrameDirection

if TYPE_CHECKING:
    from config import Config
    from handlers.language import LanguageTracker


@dataclass
class _TurnRecord:
    role: str
    text: str
    timestamp: float = field(default_factory=time.time)


class CallLogger(FrameProcessor):
    """Accumulates per-call transcript and writes a JSONL record on call end."""

    def __init__(self, config: "Config", call_id: str, language_tracker: "LanguageTracker", **kwargs):
        super().__init__(**kwargs)
        self._config = config
        self._call_id = call_id
        self._language_tracker = language_tracker
        self._transcript: list[_TurnRecord] = []
        self._bot_buffer: list[str] = []
        self._start_time = time.time()
        self._resolution = "in_progress"

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, TranscriptionFrame) and direction == FrameDirection.DOWNSTREAM:
            self._transcript.append(_TurnRecord(role="user", text=frame.text or ""))

        elif isinstance(frame, TextFrame) and direction == FrameDirection.DOWNSTREAM:
            # Accumulate bot text tokens
            self._bot_buffer.append(frame.text or "")

        elif isinstance(frame, LLMFullResponseEndFrame) and direction == FrameDirection.DOWNSTREAM:
            if self._bot_buffer:
                full_text = "".join(self._bot_buffer).strip()
                self._transcript.append(_TurnRecord(role="assistant", text=full_text))
                self._bot_buffer.clear()
                # Heuristic: if the bot mentions "callback" or "human", mark as fallback
                if any(kw in full_text.lower() for kw in ("callback", "human agent", "transfer")):
                    self._resolution = "fallback"
                else:
                    self._resolution = "resolved"

        elif isinstance(frame, (EndFrame, ErrorFrame)):
            self._resolution = "error" if isinstance(frame, ErrorFrame) else self._resolution
            if self._resolution == "in_progress":
                self._resolution = "resolved"
            await self._write_log()

        await self.push_frame(frame, direction)

    async def _write_log(self):
        duration = round(time.time() - self._start_time, 2)
        record = {
            "call_id": self._call_id,
            "start_time": self._start_time,
            "duration_s": duration,
            "detected_language": self._language_tracker.current_language,
            "resolution": self._resolution,
            "transcript": [
                {"role": t.role, "text": t.text, "ts": round(t.timestamp - self._start_time, 2)}
                for t in self._transcript
            ],
        }
        log_line = json.dumps(record, ensure_ascii=False)
        logger.info(f"CALL_LOG {log_line}")

        log_dir = self._config.log_dir
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "calls.jsonl")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(log_line + "\n")
