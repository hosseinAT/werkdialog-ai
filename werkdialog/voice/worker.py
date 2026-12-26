"""LiveKit room agent. A trunk dispatches one service call per room."""

import asyncio
import logging

from livekit import agents, rtc
from livekit.plugins import silero

from werkdialog.dialogue import Command, Reply, begin, handle
from werkdialog.voice.adapters import PiperTTS, WhisperSTT
from werkdialog.voice.audio import speech

NAME = "werkdialog"
server = agents.AgentServer(
    job_executor_type=agents.JobExecutorType.THREAD,
    num_idle_processes=0,
    host="127.0.0.1",
    port=18081,
    load_threshold=1.0,
    drain_timeout=15,
)


class DeskAgent(agents.Agent):
    def __init__(self, first: Reply):
        super().__init__(instructions="Verwende ausschließlich bestätigte Servicevorgänge.")
        self.current = first
        self.guard = asyncio.Lock()

    async def on_enter(self) -> None:
        self.session.say(self.current.message, allow_interruptions=False)

    async def on_user_turn_completed(
        self, turn_ctx: agents.llm.ChatContext, new_message: agents.llm.ChatMessage
    ) -> None:
        async with self.guard:
            if self.current.closed:
                return
            cmd = Command(version=self.current.version, text=(new_message.text_content or "")[:400])
            self.current = await asyncio.to_thread(handle, self.current.id, cmd)
            logging.info("service phase=%s version=%d", self.current.phase, self.current.version)
            self.session.say(self.current.message, allow_interruptions=False)
        raise agents.StopResponse()


@server.rtc_session(agent_name=NAME)
async def serve(ctx: agents.JobContext) -> None:
    await ctx.connect(auto_subscribe=agents.AutoSubscribe.AUDIO_ONLY)
    participant = await asyncio.wait_for(
        ctx.wait_for_participant(kind=rtc.ParticipantKind.PARTICIPANT_KIND_SIP), timeout=25
    )
    models = await asyncio.to_thread(speech)
    vad = await asyncio.to_thread(
        silero.VAD.load,
        min_silence_duration=0.5,
        activation_threshold=0.32,
        prefix_padding_duration=0.4,
    )
    session = agents.AgentSession(
        vad=vad, stt=WhisperSTT(models), tts=PiperTTS(models), turn_handling={"turn_detection": "vad"}
    )
    first = await asyncio.to_thread(begin, "AOI-01", "sip")
    await session.start(
        agent=DeskAgent(first),
        room=ctx.room,
        room_options=agents.room_io.RoomOptions(
            participant_identity=participant.identity, text_input=False, text_output=False
        ),
        record={"audio": False, "transcript": False, "logs": False, "traces": False, "redaction": True},
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(server.run())
