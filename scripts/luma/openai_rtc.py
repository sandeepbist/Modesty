import asyncio
from fractions import Fraction
from http.client import HTTPSConnection
import json
import time

from aiortc import (MediaStreamTrack, RTCConfiguration, RTCPeerConnection,
                    RTCRtpSender, RTCSessionDescription)
from aiortc.mediastreams import MediaStreamError
from av import AudioFrame, CodecContext, Packet


def exchange(key, instructions, offer):
    session = dict(model="gpt-live-1.2", instructions=instructions, speech_eagerness="high",
                   store=False, delegation={"type": "client"})
    request = dict(session=session, transport=dict(type="webrtc", sdp=offer))
    connection = HTTPSConnection("api.openai.com", timeout=8)
    try:
        connection.request("POST", "/v1/live/sessions", json.dumps(request),
                           {"Authorization": "Bearer "+key, "Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 201:
            raise RuntimeError({401: "auth", 403: "auth", 429: "quota", 400: "bad-response",
                                402: "quota"}.get(response.status, "network"))
        return json.loads(response.read(262144))["transport"]["sdp"]
    finally:
        connection.close()


class Media(MediaStreamTrack):
    def __init__(self, kind, read, failed):
        super().__init__()
        self.kind, self.read, self.failed = kind, read, failed
        self.pts = 0
        self.due = 0
        if kind == "video":
            self.decoder = CodecContext.create("mjpeg", "r")

    async def recv(self):
        try:
            if self.kind == "audio":
                block = await self.read()
                if len(block) != 640:
                    raise RuntimeError("microphone-disconnected")
                frame = AudioFrame(format="s16", layout="mono", samples=320)
                frame.planes[0].update(block)
                frame.sample_rate = 16000
                frame.time_base = Fraction(1, 16000)
                frame.pts = self.pts
                self.pts += 320
                return frame

            while True:
                await asyncio.sleep(max(0, self.due-time.monotonic()))
                self.due = time.monotonic()+.5
                jpeg = await self.read()
                if jpeg:
                    break
            frame, = await asyncio.to_thread(self.decoder.decode, Packet(jpeg))
            frame = frame.reformat(width=frame.width//2*2, height=frame.height//2*2, format="yuv420p")
            frame.pts = int(time.monotonic()*90000)
            frame.time_base = Fraction(1, 90000)
            return frame
        except Exception:
            self.failed("microphone-disconnected" if self.kind=="audio" else "video")
            raise MediaStreamError from None


async def run(key, instructions, read_audio, read_video, handle, outgoing, stopped):
    peer = RTCPeerConnection(RTCConfiguration(iceServers=[]))
    channel = peer.createDataChannel("oai-events")
    started = asyncio.Event()
    failure = asyncio.get_running_loop().create_future()

    def fail(reason):
        if not failure.done():
            failure.set_result(reason)

    @peer.on("connectionstatechange")
    def connection_state():
        if peer.connectionState in ("failed", "closed", "disconnected"):
            fail("network")

    @channel.on("message")
    def receive(raw):
        if stopped.is_set() or failure.done():
            return
        try:
            event = json.loads(raw)
            kind = event["type"]
            if kind in ("error", "session.error", "session.closed"):
                fail("network" if kind=="session.closed" else "bad-response")
                return
            if kind == "session.started":
                if started.is_set():
                    raise ValueError
                started.set()
            if started.is_set():
                handle(event)
        except Exception:
            fail("bad-response")

    @channel.on("close")
    def closed():
        fail("network")

    async def drain(track):
        try:
            while True:
                await track.recv()
        except MediaStreamError:
            pass

    @peer.on("track")
    def remote(track):
        asyncio.create_task(drain(track))

    async def connect():
        # GPT-Live answers an audio offer of sendonly with inactive, disabling microphone input.
        peer.addTransceiver(Media("audio", read_audio, fail), direction="sendrecv")
        if read_video:
            video = peer.addTransceiver(Media("video", read_video, fail), direction="sendonly")
            video.setCodecPreferences([c for c in RTCRtpSender.getCapabilities("video").codecs
                                       if c.mimeType == "video/H264"])
        await peer.setLocalDescription(await peer.createOffer())
        if stopped.is_set():
            return
        sdp = await asyncio.to_thread(exchange, key, instructions, peer.localDescription.sdp)
        if stopped.is_set():
            return
        await peer.setRemoteDescription(RTCSessionDescription(sdp=sdp, type="answer"))
        await started.wait()

    async def send():
        async with asyncio.timeout(13):
            await connect()
        while not stopped.is_set():
            event = await outgoing.get()
            if not stopped.is_set() and not failure.done():
                channel.send(json.dumps(event))

    task = asyncio.create_task(send())
    try:
        while not stopped.is_set():
            await asyncio.wait([task, failure], timeout=.05, return_when=asyncio.FIRST_COMPLETED)
            if failure.done() and not stopped.is_set():
                raise RuntimeError(failure.result())
            if task.done():
                return task.result()
    except TimeoutError:
        raise RuntimeError("setup-timeout") from None
    except (OSError, KeyError, ValueError):
        raise RuntimeError("network") from None
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        for sender in peer.getSenders():
            sender.replaceTrack(None)
        try:
            if channel.readyState == "open":
                channel.send(json.dumps({"type": "session.close"}))
                await asyncio.sleep(.05)
        finally:
            await peer.close()
