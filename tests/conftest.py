"""Shared fixtures. The integration is always exercised against tests/fake_tv.py, over real sockets."""
from __future__ import annotations

import datetime as dt
import io
import ssl
import sys
from pathlib import Path

import aiohttp
import pytest
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

from fake_tv import FakeFrame  # noqa: E402

from custom_components.framedeck.frame.tv import FrameTV  # noqa: E402

ART = HERE / "fixtures" / "art"


def picture(size=(1600, 900), color=(180, 60, 40), text: str | None = None, fmt="JPEG") -> bytes:
    """A picture with some detail in it (flat colours hide cropping mistakes)."""
    im = Image.new("RGB", size, color)
    d = ImageDraw.Draw(im)
    w, h = size
    for i in range(0, w, max(8, w // 24)):
        d.line([(i, 0), (w - i, h)], fill=(255 - color[0], 255 - color[1], 255 - color[2]), width=max(1, w // 400))
    d.ellipse([w * 0.3, h * 0.2, w * 0.7, h * 0.8], outline=(250, 240, 200), width=max(2, w // 200))
    if text:
        d.text((w * 0.05, h * 0.05), text, fill=(255, 255, 255))
    b = io.BytesIO()
    im.save(b, fmt, quality=90)
    return b.getvalue()


@pytest.fixture(scope="session")
def tls_files(tmp_path_factory):
    """A self-signed certificate, like the one a real Frame presents on port 8002."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "SmartViewSDK")])
    now = dt.datetime.now(dt.UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=30)).sign(key, hashes.SHA256()))
    d = tmp_path_factory.mktemp("tls")
    (d / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (d / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                                  serialization.NoEncryption()))
    return str(d / "cert.pem"), str(d / "key.pem")


def server_context(tls_files) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(*tls_files)
    ctx.num_tickets = 0  # no message from the TV after the handshake (an artefact of the fake, not of real TVs)
    return ctx


@pytest.fixture
def fake(socket_enabled):
    """A plain (non-TLS) fake Frame holding six pictures."""
    tv = FakeFrame(name="Salon")
    for i in range(6):
        tv.add_art((40 * i % 255, 120, 255 - 30 * i))
    yield tv
    tv.close()


@pytest.fixture
def fake_tls(tls_files, socket_enabled):
    """A fake Frame that answers over TLS, transfer sockets included, like a real one on port 8002."""
    tv = FakeFrame(name="Séjour", ssl_context=server_context(tls_files), mac="AA:BB:CC:00:00:02")
    for i in range(6):
        tv.add_art((200, 40 * i % 255, 60))
    yield tv
    tv.close()


def quick(tv: FrameTV) -> FrameTV:
    """Real TVs need seconds between steps; the fake does not."""
    tv.art_mode_settle = 0.05
    tv.verify_delay = 0.05
    tv.rotation_timeout = 1.0
    return tv


@pytest.fixture
async def session(socket_enabled):
    async with aiohttp.ClientSession() as s:
        yield s


@pytest.fixture
async def frame(fake, session):
    return quick(FrameTV(session, "127.0.0.1", fake.port, use_tls=False))


@pytest.fixture
async def frame_tls(fake_tls, session):
    return quick(FrameTV(session, "127.0.0.1", fake_tls.port, use_tls=True))
