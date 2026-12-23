"""Does mpv in the background answer on its pipe, and is it in the media controls of Windows?"""

import asyncio
import ctypes
import json
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

folder = Path(tempfile.mkdtemp())
songs = []
for number in (1, 2, 3):
    song = folder / f"Juno Reed - Song {number}.wav"
    with wave.open(str(song), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"\0\0" * 8000 * 60)
    songs.append(str(song))

PIPE = r"\\.\pipe\musicctl-experiment"
where = subprocess.run(["where.exe", "mpv"], capture_output=True, text=True).stdout.split("\n")[0].strip()
print("mpv:", where or "not on PATH")
candidates = [where, *map(str, Path("C:/").glob("Program Files*/*mpv*/**/mpv.exe")),
              *map(str, Path("C:/ProgramData/chocolatey").glob("**/mpv.exe"))]
program = next(c for c in candidates if c)
print("uses", program, subprocess.run([program, "--version"], capture_output=True, text=True).stdout[:60])
mpv = subprocess.Popen(
    [program, "--no-video", "--force-window=no", "--ao=null", "--idle=no", f"--input-ipc-server={PIPE}", *songs],
    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
)
time.sleep(4)
print("mpv runs:", mpv.poll() is None)


def ask(*command):
    """One question over the pipe, with plain files of Python."""
    with open(PIPE, "r+b", buffering=0) as pipe:
        pipe.write(json.dumps({"command": command, "request_id": 7}).encode() + b"\n")
        data = b""
        while True:
            data += pipe.read(65536) or b""
            for line in data.split(b"\n")[:-1]:
                answer = json.loads(line)
                if answer.get("request_id") == 7:
                    return answer


def limited(work, seconds=5):
    box = []
    thread = threading.Thread(target=lambda: box.append(work()), daemon=True)
    begun = time.perf_counter()
    thread.start()
    thread.join(seconds)
    return box[0] if box else "NO ANSWER", f"{(time.perf_counter() - begun) * 1000:.0f} ms"


print("A plain file:", limited(lambda: ask("get_property", "path")))
print("A again:", limited(lambda: ask("get_property", "playlist-count")))


def by_multiprocessing():
    from multiprocessing.connection import Client

    with Client(PIPE, family="AF_PIPE") as connection:
        connection.send_bytes(json.dumps({"command": ["get_property", "volume"], "request_id": 7}).encode() + b"\n")
        return connection.recv_bytes(65536) if connection.poll(3) else "nothing within 3 s"


try:
    print("B multiprocessing:", limited(by_multiprocessing))
except Exception as exc:
    print("B failed", exc)


async def sessions():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

    manager = await Manager.request_async()
    found = list(manager.get_sessions())
    for session in found:
        properties = await session.try_get_media_properties_async()
        info = session.get_playback_info()
        line = session.get_timeline_properties()
        print("  session", session.source_app_user_model_id, "|", properties.artist, "|", properties.title,
              "| status", info.playback_status, "| position", line.position)
    return found


async def main():
    found = await sessions()
    print("C sessions:", len(found))
    if found:
        print("D next through Windows:", await found[0].try_skip_next_async())
        await asyncio.sleep(1.5)
        print("  now", limited(lambda: ask("get_property", "path")))
        before = limited(lambda: ask("get_property", "pause"))
        for flags in (0, 2):
            ctypes.windll.user32.keybd_event(0xB3, 0, flags, 0)
        await asyncio.sleep(1.5)
        print("E play/pause key:", before, "->", limited(lambda: ask("get_property", "pause")))


try:
    asyncio.run(main())
except Exception as exc:
    print("media controls failed:", type(exc).__name__, exc)
mpv.kill()
sys.stdout.flush()
