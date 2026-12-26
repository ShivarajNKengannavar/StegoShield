import os
import struct
import math
import shutil
import tempfile
import logging
import subprocess
import numpy as np
from PIL import Image

from Crypto.PublicKey import RSA
from Crypto.Cipher import PKCS1_OAEP

logger = logging.getLogger(__name__)

MAGIC = b"STEGOV2"  # new version for frame-based stego


# ============================================================
# Helpers
# ============================================================

def _run(cmd):
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


def _encrypt_aes_key(pub_bytes, aes_key):
    pub = RSA.import_key(pub_bytes)
    return PKCS1_OAEP.new(pub).encrypt(aes_key)


def _decrypt_aes_key(priv_bytes, enc_key):
    priv = RSA.import_key(priv_bytes)
    return PKCS1_OAEP.new(priv).decrypt(enc_key)


# ============================================================
# Embed (FRAME BASED)
# ============================================================

def embed(cover_path, enc_bytes, aes_key, pub_bytes, out_path, bits_per_channel=1):

    work = tempfile.mkdtemp(prefix="video_stego_")
    frames_dir = os.path.join(work, "frames")
    os.makedirs(frames_dir)

    try:
        # 1. Extract frames (PNG, lossless)
        _run([
            "ffmpeg", "-y", "-i", cover_path,
            os.path.join(frames_dir, "frame_%06d.png")
        ])

        frames = sorted(os.listdir(frames_dir))
        if not frames:
            raise RuntimeError("No frames extracted")

        # 2. Build payload
        enc_key = _encrypt_aes_key(pub_bytes, aes_key)
        header = (
            MAGIC +
            struct.pack(">I", len(enc_key)) +
            enc_key +
            struct.pack(">Q", len(enc_bytes))
        )
        payload = header + enc_bytes
        bits = np.unpackbits(np.frombuffer(payload, dtype=np.uint8))
        bit_idx = 0

        # 3. Embed bits into frames (one bit in each colour value)
        for fname in frames:
            img_path = os.path.join(frames_dir, fname)
            arr = np.array(Image.open(img_path).convert("RGB"))
            flat = arr.reshape(-1)
            chunk = bits[bit_idx:bit_idx + flat.size]
            flat[:chunk.size] = (flat[:chunk.size] & 0xFE) | chunk
            Image.fromarray(arr).save(img_path)

            bit_idx += chunk.size
            if bit_idx >= bits.size:
                break

        if bit_idx < bits.size:
            raise RuntimeError("Video too small for payload")

        # 4. Repack video. The codec must be lossless: a lossy one (such as MJPEG)
        #    changes the lowest bits and destroys the hidden data.
        _run([
            "ffmpeg", "-y",
            "-framerate", "25",
            "-i", os.path.join(frames_dir, "frame_%06d.png"),
            "-c:v", "ffv1",
            "-pix_fmt", "bgr0",   # stay in RGB, no colour conversion
            out_path
        ])
        

        return out_path

    finally:
        shutil.rmtree(work, ignore_errors=True)


# ============================================================
# Extract (FRAME BASED)
# ============================================================

def extract(stego_path, priv_bytes, out_enc):

    work = tempfile.mkdtemp(prefix="video_unstego_")
    frames_dir = os.path.join(work, "frames")
    os.makedirs(frames_dir)

    try:
        # 1. Extract frames
        _run([
            "ffmpeg", "-y", "-i", stego_path,
            os.path.join(frames_dir, "frame_%06d.png")
        ])

        frames = sorted(os.listdir(frames_dir))
        if not frames:
            raise RuntimeError("No frames extracted")

        # 2. Read the lowest bits, stopping once the whole payload is in hand
        data = b""
        spare = np.empty(0, dtype=np.uint8)
        needed = None
        key_start = len(MAGIC) + 4
        for fname in frames:
            arr = np.array(Image.open(os.path.join(frames_dir, fname)).convert("RGB"))
            bits = np.concatenate([spare, arr.reshape(-1) & 1])
            whole = bits.size - bits.size % 8
            data += np.packbits(bits[:whole]).tobytes()
            spare = bits[whole:]

            if len(data) >= len(MAGIC) and not data.startswith(MAGIC):
                raise RuntimeError("Invalid stego header")
            if needed is None and len(data) >= key_start:
                enc_key_len = struct.unpack(">I", data[len(MAGIC):key_start])[0]
                size_at = key_start + enc_key_len
                if len(data) >= size_at + 8:
                    payload_start = size_at + 8
                    needed = payload_start + struct.unpack(">Q", data[size_at:payload_start])[0]
            if needed is not None and len(data) >= needed:
                break

        # 3. Split into key and payload
        if needed is None or len(data) < needed:
            raise RuntimeError("Hidden data is incomplete")
        enc_key = data[key_start:size_at]
        payload = data[payload_start:needed]

        aes_key = _decrypt_aes_key(priv_bytes, enc_key)

        with open(out_enc, "wb") as f:
            f.write(payload)

        return out_enc, aes_key

    finally:
        shutil.rmtree(work, ignore_errors=True)
