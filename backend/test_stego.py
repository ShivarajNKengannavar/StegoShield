"""Hide a file through the API, recover it, and check that every byte came back.

Run from the backend folder:  python -m pytest test_stego.py
Needs FFmpeg on PATH.
"""
import io
import os
import subprocess
import wave

import numpy as np
import pytest
from Crypto.PublicKey import RSA
from PIL import Image

import app as stego_app

SECRET = os.urandom(600)
KINDS = ["image", "audio", "video", "text"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in ("UPLOAD_DIR", "OUT_DIR"):
        folder = tmp_path / name
        folder.mkdir()
        monkeypatch.setattr(stego_app, name, str(folder))
    return stego_app.app.test_client()


@pytest.fixture(scope="module")
def keys():
    key = RSA.generate(2048)
    return key.export_key(), key.publickey().export_key()


def make_cover(kind, folder):
    if kind == "image":
        path = folder / "cover.png"
        Image.fromarray(np.random.randint(0, 255, (200, 200, 3), "uint8")).save(path)
    elif kind == "audio":
        path = folder / "cover.wav"
        with wave.open(str(path), "wb") as w:
            w.setparams((1, 2, 44100, 0, "NONE", ""))
            w.writeframes(np.random.randint(-9000, 9000, 120000, "int16").tobytes())
    elif kind == "video":
        path = folder / "cover.mp4"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
             "testsrc=duration=1:size=320x240:rate=25", "-pix_fmt", "yuv420p", str(path)],
            check=True,
        )
    else:
        path = folder / "cover.txt"
        path.write_text("Just some ordinary words. " * 1500, encoding="utf-8")
    return path


def hide(client, kind, cover, pub, secret=SECRET):
    return client.post("/api/embed", data={
        "cover": (io.BytesIO(cover.read_bytes()), cover.name),
        "payload": (io.BytesIO(secret), "secret.bin"),
        "pubkey": (io.BytesIO(pub), "pub.pem"),
        "cover_type": kind,
    })


def recover(client, kind, name, priv):
    with open(os.path.join(stego_app.OUT_DIR, name), "rb") as f:
        stego = f.read()
    return client.post("/api/extract", data={
        "stego": (io.BytesIO(stego), name),
        "privkey": (io.BytesIO(priv), "priv.pem"),
        "cover_type": kind,
    })


def recovered_bytes(reply):
    with open(os.path.join(stego_app.OUT_DIR, reply.json["recovered_file"]), "rb") as f:
        return f.read()


@pytest.mark.parametrize("kind", KINDS)
def test_secret_comes_back_unchanged(client, keys, tmp_path, kind):
    priv, pub = keys
    hidden = hide(client, kind, make_cover(kind, tmp_path), pub)
    assert hidden.status_code == 200, hidden.json
    found = recover(client, kind, hidden.json["stego_file"], priv)
    assert found.status_code == 200, found.json
    assert found.json["original_filename"] == "secret.bin"
    assert recovered_bytes(found) == SECRET


@pytest.mark.parametrize("kind", KINDS)
def test_wrong_private_key_is_refused(client, keys, tmp_path, kind):
    hidden = hide(client, kind, make_cover(kind, tmp_path), keys[1])
    assert hidden.status_code == 200, hidden.json
    found = recover(client, kind, hidden.json["stego_file"], RSA.generate(2048).export_key())
    assert found.status_code == 500


def test_short_text_is_refused(client, keys, tmp_path):
    cover = tmp_path / "short.txt"
    cover.write_text("far too short", encoding="utf-8")
    reply = hide(client, "text", cover, keys[1])
    assert reply.status_code == 500
    assert "too short" in reply.json["details"]


def test_video_payload_can_span_frames(client, keys, tmp_path):
    secret = os.urandom(70_000)  # one 320x240 frame holds 28,800 bytes
    hidden = hide(client, "video", make_cover("video", tmp_path), keys[1], secret)
    assert hidden.status_code == 200, hidden.json
    found = recover(client, "video", hidden.json["stego_file"], keys[0])
    assert found.status_code == 200, found.json
    assert recovered_bytes(found) == secret
