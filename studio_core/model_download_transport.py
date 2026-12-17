"""Fixed public model transport. Network workers never open or publish files."""

from dataclasses import dataclass
from hashlib import sha256
import http.client
import ipaddress
from queue import Empty, Full, Queue
import socket
import ssl
from threading import Event, Lock, Thread
import time
from urllib.parse import urljoin, urlsplit


MODEL_ID = "ace-step-vae"
WEIGHT = "vae/diffusion_pytorch_model.safetensors"
SIZE = 337431388
DIGEST = "da17edb604c40deaf09e9b24974e590d1ca83a374070e5d0884cfa4bed9a99b0"
HF_REV = "19671f406d603126926c1b7e2adc169acbcade22"
MS_REV = "3e24671cd4f2830dea1cbf5eaaf00cab1087f7ea"
PART_SIZE = 65536
_RELEVANT = frozenset({"etag", "content-range", "content-length", "content-encoding",
                       "content-type", "transfer-encoding"})


@dataclass(frozen=True)
class Source:
    key: str
    url: str
    idle: float
    hosts: frozenset[str]


# The ModelScope SDK documents these gateways, but not a public OSS hostname
# for this exact VAE. Do not accept generic Alibaba OSS or internal hosts.
_MS = frozenset({"modelscope.cn", "www.modelscope.cn"})
# Named LFS/CDN data hosts published at https://huggingface.co/.well-known/meta.json.
# Shared S3 namespaces and unlisted legacy relay names are excluded.
_HF = frozenset({
    "huggingface.co", "cdn-lfs.hf.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co",
    "transfer.xethub.hf.co", "transfer.xethub-eu.hf.co",
    "aws.cdn.hf.co", "us.aws.cdn.hf.co", "us-east-1.aws.cdn.hf.co",
    "us-west-2.aws.cdn.hf.co", "eu-west-3.aws.cdn.hf.co", "ap-southeast-1.aws.cdn.hf.co",
    "us.gcp.cdn.hf.co", "us-east1.us.gcp.cdn.hf.co", "us-central1.us.gcp.cdn.hf.co",
    "us-west4.us.gcp.cdn.hf.co", "europe-west4.us.gcp.cdn.hf.co", "asia-southeast1.us.gcp.cdn.hf.co",
})
SOURCES = (
    Source("modelscope", f"https://modelscope.cn/api/v1/models/ACE-Step/Ace-Step1.5/repo?"
           f"Revision={MS_REV}&FilePath=vae%2Fdiffusion_pytorch_model.safetensors", 15, _MS),
    Source("huggingface", f"https://huggingface.co/ACE-Music/Ace-Step1.5/resolve/{HF_REV}/{WEIGHT}", 25, _HF),
)


class TransferError(Exception):
    """A fixed, non-sensitive status code."""


class TransferCancelled(TransferError):
    pass


def target(source, url):
    if len(url) > 8192 or not url.isascii() or any(ord(c) < 33 or ord(c) == 127 for c in url):
        raise TransferError("redirect_rejected")
    try:
        item = urlsplit(url)
        host = item.hostname
        authorized = (
            item.scheme == "https" and host in source.hosts and item.port in (None, 443)
            and item.netloc.lower() in (host, f"{host}:443") and not item.fragment
            and item.path.startswith("/") and not item.path.startswith("//") and "\\" not in item.path
        )
    except (TypeError, ValueError):
        authorized = False
    if not authorized:
        raise TransferError("redirect_rejected")
    original = urlsplit(source.url)
    if host in _MS or host == "huggingface.co":
        if (item.path, item.query) != (original.path, original.query):
            raise TransferError("redirect_rejected")
    return item


def resource_key(item):
    # Signed query parameters are transient credentials, not storage identity.
    return sha256(f"{item.hostname}{item.path}".encode("ascii")).hexdigest()


def public_ip(host):
    address = ipaddress.ip_address(host)
    return (getattr(address, "ipv4_mapped", None) or address).is_global


class _PublicConnection(http.client.HTTPSConnection):
    """Connect an already checked public address while retaining TLS SNI and host verification."""

    def __init__(self, host, wire):
        super().__init__(host, 443, timeout=wire.source.idle, context=ssl.create_default_context())
        self.wire = wire

    def connect(self):
        answers = socket.getaddrinfo(self.host, 443, type=socket.SOCK_STREAM)
        allowed = [(family, kind, proto, addr) for family, kind, proto, _, addr in answers
                   if public_ip(addr[0])]
        for family, kind, proto, addr in allowed[:4]:
            self.wire.check_stopped()
            sock = socket.socket(family, kind, proto)
            sock.settimeout(self.timeout)
            try:
                self.wire.track(sock)
                sock.connect(addr)
                self.wire.check_stopped()
                sock = self._context.wrap_socket(sock, server_hostname=self.host, do_handshake_on_connect=False)
                self.wire.track(sock)
                sock.do_handshake()
                self.wire.check_stopped()
                self.sock = sock
                return
            except OSError:
                sock.close()
            except BaseException:
                sock.close()
                raise
        raise TransferError("unreachable")


class Wire:
    """Read-only bounded producer. Cancelled or stalled readers cannot append or publish."""

    def __init__(self, source, offset, validator, resource, *, clock=time.monotonic):
        self.source, self.offset, self.validator, self.resource = source, offset, validator, resource
        self._clock = clock
        self._deadline = clock() + source.idle
        self._messages = Queue(maxsize=2)
        self._stop, self._allowed = Event(), Event()
        self._socket_lock = Lock()
        self._socket = None
        self._thread = Thread(target=self._worker, daemon=True, name=f"muse-model-{source.key}")

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._allowed.set()
        with self._socket_lock:
            sock = self._socket
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()

    @property
    def alive(self):
        return self._thread.is_alive()

    def track(self, sock):
        with self._socket_lock:
            self.check_stopped()
            self._socket = sock

    def check_stopped(self):
        if self._stop.is_set():
            raise TransferCancelled("cancelled")

    def accept_body(self):
        self._allowed.set()

    def made_progress(self):
        self._deadline = self._clock() + self.source.idle

    def receive(self, cancelled, total_deadline):
        while True:
            if cancelled():
                raise TransferCancelled("cancelled")
            now = self._clock()
            if now >= total_deadline:
                raise TransferError("total_timeout")
            idle = self._deadline - now
            if idle <= 0:
                raise TransferError("stalled")
            try:
                message = self._messages.get(timeout=min(idle, total_deadline - now, .1))
            except Empty:
                continue
            if cancelled():
                raise TransferCancelled("cancelled")
            if self._clock() >= self._deadline:
                raise TransferError("stalled")
            if self._clock() >= total_deadline:
                raise TransferError("total_timeout")
            if message[0] == "error":
                raise TransferError(message[1])
            return message

    def _send(self, kind, value=None):
        while not self._stop.is_set():
            try:
                self._messages.put((kind, value), timeout=.1)
                return
            except Full:
                pass

    def _worker(self):
        try:
            url = self.source.url
            for hop in range(3):
                self.check_stopped()
                item = target(self.source, url)
                key = resource_key(item)
                request_headers = {"Accept-Encoding": "identity", "Connection": "close",
                                   "User-Agent": "MuseWish-Model-Download/1"}
                if self.offset:
                    request_headers["Range"] = f"bytes={self.offset}-"
                    if key == self.resource:
                        request_headers["If-Range"] = self.validator
                location = item.path + (f"?{item.query}" if item.query else "")
                conn = _PublicConnection(item.hostname, self)
                try:
                    conn.request("GET", location, headers=request_headers)
                    self.check_stopped()
                    with conn.getresponse() as resp:
                        fields = resp.getheaders()
                        if len(fields) > 64 or sum(len(k) + len(v) for k, v in fields) > 32768:
                            raise TransferError("response_rejected")
                        if resp.status in (301, 302, 303, 307, 308):
                            locations = [v for k, v in fields if k.lower() == "location"]
                            if hop == 2 or len(locations) != 1:
                                raise TransferError("redirect_rejected")
                            if not locations[0].isascii() or any(ord(c) < 33 or ord(c) == 127 for c in locations[0]):
                                raise TransferError("redirect_rejected")
                            url = urljoin(url, locations[0])
                            continue
                        self._send("headers", (resp.status, tuple((k, v) for k, v in fields
                                                                 if k.lower() in _RELEVANT), key))
                        while not self._allowed.wait(.1):
                            self.check_stopped()
                        self.check_stopped()
                        while True:
                            data = resp.read1(PART_SIZE)
                            self.check_stopped()
                            if not data:
                                self._send("eof")
                                return
                            self._send("data", data)
                finally:
                    conn.close()
        except TransferCancelled:
            pass
        except TimeoutError:
            self._send("error", "stalled")
        except TransferError as exc:
            self._send("error", str(exc))
        except (OSError, ValueError, http.client.HTTPException):
            self._send("error", "unreachable")
