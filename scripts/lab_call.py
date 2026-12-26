"""Synthetic SIP calls to a fixed loopback extension. No PSTN or registration."""

import audioop
import json
import re
import secrets
import socket
import struct
import threading
import time
from uuid import uuid4

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from werkdialog.db import Call, Ticket, Turn, engine
from werkdialog.voice.audio import pcm16, resample, speech

LOOP = "127.0.0.1"
SERVER = (LOOP, 15060)
TARGET = f"sip:7000@{LOOP}:15060"


def bound() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((LOOP, 0))
    return sock


def header(packet: str, name: str) -> str:
    match = re.search(rf"^{name}:[ \t]*([^\r\n]+)", packet, re.M | re.I)
    if not match:
        raise ValueError(f"No {name} in SIP answer")
    return match[1]


class LabPhone:
    def __init__(self):
        self.signal = bound()
        self.media = bound()
        self.signal.settimeout(15)
        self.port = self.signal.getsockname()[1]
        self.local = f"sip:7100@{LOOP}:{self.port}"
        self.tag = uuid4().hex[:12]
        self.to = "<" + TARGET + ">"
        self.call_id = uuid4().hex + "@" + LOOP
        self.peer = TARGET
        self.ssrc = secrets.randbits(32)
        self.seq = 0
        self.running = threading.Event()
        self.received = 0
        self.loud = 0
        self.last = 0.0
        self.pending = bytearray()

    def send(self, method: str, sequence: int, body: str = ""):
        lines = [
            f"{method} {self.peer} SIP/2.0",
            f"Via: SIP/2.0/UDP {LOOP}:{self.port};branch=z9hG4bK{uuid4().hex};rport",
            "Max-Forwards: 10",
            f"From: <{self.local}>;tag={self.tag}",
            f"To: {self.to}",
            "Call-ID: " + self.call_id,
            f"CSeq: {sequence} {method}",
            f"Contact: <{self.local}>",
            "User-Agent: WerkDialogTest/1.0",
        ]
        if body:
            lines.append("Content-Type: application/sdp")
        lines.extend([f"Content-Length: {len(body)}", "", body])
        self.signal.sendto("\r\n".join(lines).encode("ascii"), SERVER)

    def connect(self):
        offer = "\r\n".join(
            [
                "v=0",
                f"o=- 1 1 IN IP4 {LOOP}",
                "s=LocalTest",
                f"c=IN IP4 {LOOP}",
                "t=0 0",
                f"m=audio {self.media.getsockname()[1]} RTP/AVP 0",
                "a=rtpmap:0 PCMU/8000",
                "a=ptime:20",
                "a=sendrecv",
                "",
            ]
        )
        self.send("INVITE", 1, offer)
        while True:
            data, addr = self.signal.recvfrom(16384)
            if addr[0] != LOOP:
                continue
            response = data.decode("utf8")
            if header(response, "Call-ID") != self.call_id:
                continue
            status = int(response.split()[1])
            print("SIP", status, flush=True)
            if status >= 200:
                break
        if status != 200:
            raise ConnectionError("INVITE failed")
        self.to = header(response, "To")
        self.peer = header(response, "Contact").split("<")[-1].split(">")[0]
        address = re.search(r"m=audio (\d+) RTP/AVP 0\b", response)
        if not address or not 16000 <= int(address[1]) <= 16100:
            raise ValueError("Unexpected local PCMU answer")
        self.target = (LOOP, int(address[1]))
        self.send("ACK", 1)
        self.media.setblocking(False)
        self.running.set()
        self.task = threading.Thread(target=self.pump, daemon=True)
        self.task.start()

    def pump(self):
        deadline = time.monotonic()
        while self.running.is_set():
            payload = bytes(self.pending[:160])
            del self.pending[: len(payload)]
            header = struct.pack("!BBHII", 128, 0, self.seq % 65536, self.seq * 160, self.ssrc)
            self.media.sendto(header + payload.ljust(160, b"\xff"), self.target)
            self.seq += 1
            while True:
                try:
                    data, addr = self.media.recvfrom(4096)
                except BlockingIOError:
                    break
                if addr[0] != LOOP or len(data) < 13 or data[1] & 127:
                    continue
                start = 12 + 4 * (data[0] & 15)
                if data[0] & 16:
                    start += 4 + 4 * int.from_bytes(data[start + 2 : start + 4], "big")
                pcm = audioop.ulaw2lin(data[start:], 2)
                self.received += 1
                if audioop.rms(pcm, 2) > 180:
                    self.loud += 1
                    self.last = time.monotonic()
            deadline += 0.02
            time.sleep(max(0, deadline - time.monotonic()))

    def dialogue(self, clip: bytes = b"") -> int:
        initial = self.loud
        start = time.monotonic()
        self.pending.extend(clip)
        while time.monotonic() - start < 30:
            if self.loud - initial > 15 and not self.pending and time.monotonic() - self.last > 2.0:
                print("Voiced reply received", self.loud - initial, flush=True)
                return self.loud - initial
            time.sleep(0.05)
        raise TimeoutError(
            f"Missing bot audio. Received {self.received} RTP packets, {self.loud} voiced."
        )

    def close(self):
        if self.running.is_set():
            self.running.clear()
            self.task.join(timeout=2)
            self.send("BYE", 2)
        self.signal.close()
        self.media.close()


def utterance(text: str) -> bytes:
    synthesis = speech()
    audio = np.frombuffer(synthesis.synthesize(text), "<i2").astype(np.float32) / 32768
    return audioop.lin2ulaw(pcm16(resample(audio, synthesis.rate, 8000)), 2)


def run(accept: bool = True):
    problem = utterance("Die Beleuchtung ist ausgefallen.")
    consent = utterance("Ja bitte das Ticket erstellen." if accept else "Nein, danke.")
    with Session(engine()) as db:
        before = set(db.scalars(select(Call.id).where(Call.channel == "sip")))
    phone = LabPhone()
    try:
        phone.connect()
        audio = [phone.dialogue(), phone.dialogue(problem), phone.dialogue(consent)]
        with Session(engine()) as db:
            call = db.scalars(select(Call).where(Call.channel == "sip", Call.id.not_in(before))).one()
            outcomes = list(
                db.scalars(select(Turn.outcome).where(Turn.call_id == call.id).order_by(Turn.sequence))
            )
            tickets = list(db.scalars(select(Ticket).where(Ticket.call_id == call.id)))
            assert call.article == "OPT-12"
            if accept:
                assert outcomes == ["proposed", "accepted"], outcomes
                assert len(tickets) == 1 and tickets[0].article == "OPT-12" and call.phase == "created"
            else:
                # A misheard refusal must either cancel or prompt for clarification.
                assert outcomes in (["proposed", "declined"], ["proposed", "unclear"]), outcomes
                assert call.phase in {"cancelled", "confirm"} and not tickets
            print(
                json.dumps(
                    {
                        "codec": "PCMU/8000",
                        "sip": 200,
                        "inbound_rtp": phone.received,
                        "voiced_reply_packets": audio,
                        "outcomes": outcomes,
                        "article": call.article,
                        "case": "positive" if accept else "negative",
                        "tickets": len(tickets),
                    }
                ),
                flush=True,
            )
    finally:
        phone.close()


if __name__ == "__main__":
    run()
    run(accept=False)
