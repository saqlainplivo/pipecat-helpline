from __future__ import annotations
from typing import TYPE_CHECKING

from loguru import logger

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.processors.audio.vad_processor import VADProcessor
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport
from pipecat.runner.utils import parse_telephony_websocket
from pipecat.serializers.plivo import PlivoFrameSerializer

from config import Config
from handlers.language import LanguageTracker
from handlers.logging_processor import CallLogger
from prompts import build_system_prompt
from providers.stt_factory import create_stt
from providers.llm_factory import create_llm
from providers.tts_factory import create_tts

if TYPE_CHECKING:
    from fastapi import WebSocket


async def run_pipeline(websocket: "WebSocket", config: Config) -> None:
    logger.info("run_pipeline: waiting for Plivo handshake...")
    # Parse Plivo handshake to get stream_id and call_id
    transport_type, call_data = await parse_telephony_websocket(websocket)
    logger.info(f"run_pipeline: handshake parsed — type={transport_type} data={dict(call_data)}")
    call_id = call_data.get("call_id", "unknown")
    stream_id = call_data.get("stream_id", "")

    logger.info(f"[{call_id}] Pipeline starting (transport={transport_type})")

    params = FastAPIWebsocketParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
        audio_out_sample_rate=8000,
        add_wav_header=False,
        serializer=PlivoFrameSerializer(
            stream_id=stream_id,
            call_id=call_id,
            auth_id=config.plivo_auth_id,
            auth_token=config.plivo_auth_token,
        ),
    )

    transport = FastAPIWebsocketTransport(websocket=websocket, params=params)

    system_prompt = build_system_prompt("en")
    context = LLMContext(messages=[{"role": "system", "content": system_prompt}])

    stt = create_stt(config)
    llm_service, user_agg, asst_agg = create_llm(config, context)
    tts = create_tts(config, language="en")
    vad = VADProcessor(vad_analyzer=SileroVADAnalyzer())

    language_tracker = LanguageTracker(config=config, name="LanguageTracker")
    call_logger = CallLogger(config=config, call_id=call_id, language_tracker=language_tracker, name="CallLogger")

    pipeline = Pipeline([
        transport.input(),
        vad,
        stt,
        language_tracker,
        user_agg,
        llm_service,
        tts,
        call_logger,
        transport.output(),
        asst_agg,
    ])

    task = PipelineTask(pipeline, params=PipelineParams(allow_interruptions=True))

    @transport.event_handler("on_client_connected")
    async def on_connected(transport, client):
        logger.info(f"[{call_id}] Plivo connected — triggering greeting")
        from pipecat.frames.frames import LLMContextFrame
        await task.queue_frames([LLMContextFrame(context=context)])

    @transport.event_handler("on_client_disconnected")
    async def on_disconnected(transport, client):
        logger.info(f"[{call_id}] Plivo disconnected")
        await task.cancel()

    runner = PipelineRunner(handle_sigint=False)
    await runner.run(task)
    logger.info(f"[{call_id}] Pipeline finished")
