# Text stego: zero-width characters after spaces and punctuation (low capacity)
import struct

import rsa_helpers

MAGIC = b"STGT"

# Every pair of bits needs its own invisible character. An empty string for
# "00" would silently drop those bits and shift everything after them.
ZW_MAP = {
    '00': '\u2060',
    '01': '\u200B',
    '10': '\u200C',
    '11': '\u200D'
}
INV_ZW = {v: k for k, v in ZW_MAP.items()}


def _bytes_to_pairs(data: bytes):
    bits = ''.join(f'{b:08b}' for b in data)
    return [bits[i:i + 2] for i in range(0, len(bits), 2)]


def _pairs_to_bytes(pairs):
    bits = ''.join(pairs)
    return bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits) - 7, 8))


def find_insertion_points(text):
    return [i + 1 for i, ch in enumerate(text[:-1]) if ch.isspace() or ch in ',.;:!?']


def embed(cover_text_path, enc_payload_bytes, aes_key_bytes, rsa_pub_bytes, out_path):
    with open(cover_text_path, 'r', encoding='utf-8', newline='') as f:
        text = f.read()
    # characters we use as data must not already be in the cover
    text = ''.join(ch for ch in text if ch not in INV_ZW)

    enc_key = rsa_helpers.rsa_encrypt(aes_key_bytes, rsa_pub_bytes)
    container = (
        MAGIC
        + struct.pack('>H', len(enc_key)) + enc_key
        + struct.pack('>I', len(enc_payload_bytes)) + enc_payload_bytes
    )
    pairs = _bytes_to_pairs(container)
    pts = find_insertion_points(text)
    if len(pairs) > len(pts):
        raise RuntimeError(
            f"cover text too short: needs {len(pairs)} spaces or punctuation marks, has {len(pts)}"
        )

    out = []
    last = 0
    for pos, pair in zip(pts, pairs):
        out.append(text[last:pos])
        out.append(ZW_MAP[pair])
        last = pos
    out.append(text[last:])
    with open(out_path, 'w', encoding='utf-8', newline='') as f:
        f.write(''.join(out))
    return out_path


def extract(stego_text_path, rsa_priv_bytes, out_enc_path):
    """Returns (path of the encrypted payload, AES key), like the audio and video modules."""
    with open(stego_text_path, 'r', encoding='utf-8', newline='') as f:
        text = f.read()
    data = _pairs_to_bytes([INV_ZW[ch] for ch in text if ch in INV_ZW])

    if not data.startswith(MAGIC):
        raise RuntimeError("Invalid stego header")
    key_at = len(MAGIC) + 2
    key_len = struct.unpack('>H', data[len(MAGIC):key_at])[0]
    size_at = key_at + key_len
    start = size_at + 4
    if len(data) < start:
        raise RuntimeError("Hidden data is incomplete")
    size = struct.unpack('>I', data[size_at:start])[0]
    if len(data) < start + size:
        raise RuntimeError("Hidden data is incomplete")

    aes_key = rsa_helpers.rsa_decrypt(data[key_at:size_at], rsa_priv_bytes)
    with open(out_enc_path, 'wb') as f:
        f.write(data[start:start + size])
    return out_enc_path, aes_key
