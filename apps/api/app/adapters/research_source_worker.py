"""One untrusted HTTPS document per process. Never invoked by a model directly."""

import http.client
import ipaddress
import json
import logging
import os
import socket
import ssl
import sys
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import urljoin, urlsplit


def public_target(url: str) -> tuple[str, str]:
    if len(url) > 2048 or any(ord(c) < 33 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("invalid URL")
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.port not in (None, 443)
    ):
        raise ValueError("HTTPS public sources only")
    host = parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("private host")
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses:
        raise ValueError("no address")
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if ip.version == 6 and any(
            ip in ipaddress.ip_network(network)
            for network in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32")
        ):
            raise ValueError("transition address")
        if (
            not ip.is_global
            or ip.is_multicast
            or ip.is_unspecified
            or getattr(ip, "ipv4_mapped", None)
        ):
            raise ValueError("non-public address")
    return host, addresses[0][4][0]


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, address: str, timeout: int):
        super().__init__(host, timeout=timeout, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        # Connect to the validated numeric address. TLS still verifies the original host.
        ip = ipaddress.ip_address(self.address)
        sock = socket.socket(
            socket.AF_INET6 if ip.version == 6 else socket.AF_INET, socket.SOCK_STREAM
        )
        sock.settimeout(self.timeout)
        try:
            sock.connect((self.address, 443))
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


class VisibleHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "template", "svg"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "template", "svg"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


def parse_document(data: bytes, mime: str, pages: int, characters: int) -> dict:
    partial = False
    passages = []
    if mime == "application/pdf":
        from pypdf import PdfReader

        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted:
            return dict(
                status="UNSUPPORTED", limitation="PDF protetto non acquisibile.", passages=[]
            )
        total = len(reader.pages)
        partial = total > pages
        for i in range(min(total, pages)):
            value = reader.pages[i].extract_text() or ""
            if not value.strip():
                partial = True
                continue
            bounded = value[: min(12000, characters)]
            partial |= len(bounded) < len(value)
            if bounded.strip():
                passages.append({"anchor": f"page:{i + 1}", "text": bounded})
            characters -= len(bounded)
            if characters <= 0:
                partial |= i + 1 < total
                break
    elif mime in {"text/html", "application/xhtml+xml"}:
        parser = VisibleHTML()
        # HTML may declare a legacy encoding; UTF-8 replacement is explicit partial evidence.
        decoded = data.decode("utf-8", errors="replace")
        parser.feed(decoded)
        value = "\n".join(parser.parts)
        bounded = value[: min(12000, characters)]
        partial = len(bounded) < len(value) or "\ufffd" in decoded
        if bounded.strip():
            passages = [{"anchor": "text:1", "text": bounded}]
    else:
        return dict(status="UNSUPPORTED", limitation="Formato non supportato.", passages=[])
    if not passages:
        return dict(
            status="UNSUPPORTED",
            passages=[],
            limitation="Testo assente: possibile PDF scansionato o pagina dinamica; "
            "OCR/JS non eseguiti.",
        )
    return dict(
        status="PARTIAL" if partial else "READ",
        passages=passages,
        limitation="Testo limitato, pagine senza testo o codifica incompleta." if partial else "",
    )


def acquire(payload: dict) -> dict:
    url = payload["url"]
    limits = payload["limits"]
    for _ in range(4):
        host, address = public_target(url)
        parts = urlsplit(url)
        connection = PinnedHTTPS(host, address, limits["source_seconds"])
        try:
            connection.request(
                "GET",
                (parts.path or "/") + ("?" + parts.query if parts.query else ""),
                headers={
                    "User-Agent": "AFOS-Research/0",
                    "Accept-Encoding": "identity",
                    "Accept": "text/html,application/pdf",
                    "Connection": "close",
                },
            )
            response = connection.getresponse()
            result = dict(
                final_url=url,
                http_status=response.status,
                mime=response.getheader("Content-Type", "").split(";")[0].lower()[:100],
            )
            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader("Location")
                if not location:
                    raise ValueError("missing redirect")
                url = urljoin(url, location)
                continue  # Revalidate every redirect and DNS result; no cookies are retained.
            if response.status != 200:
                return result | dict(
                    status="INACCESSIBLE", limitation="Fonte HTTP non accessibile."
                )
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                return result | dict(
                    status="UNSUPPORTED", limitation="Compressione HTTP non acquisita."
                )
            length = response.getheader("Content-Length")
            if length and int(length) > limits["download_bytes"]:
                return result | dict(status="UNSUPPORTED", limitation="Limite byte superato.")
            data = response.read(limits["download_bytes"] + 1)
            if len(data) > limits["download_bytes"]:
                return result | dict(status="UNSUPPORTED", limitation="Limite byte superato.")
            result["byte_sha256"] = sha256(data).hexdigest()
            result["official_basis"] = payload["official_domains"].get(host, "")
            try:
                return result | parse_document(
                    data, result["mime"], limits["pages"], limits["text_characters"]
                )
            except Exception:
                return result | dict(
                    status="UNSUPPORTED", limitation="Documento non leggibile dal parser."
                )
        finally:
            connection.close()
    raise ValueError("redirect limit")


def restrict_resources():
    if os.name == "posix":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (384 * 1024 * 1024, 384 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
    elif os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [
                ("process_time", ctypes.c_int64),
                ("job_time", ctypes.c_int64),
                ("flags", wintypes.DWORD),
                ("min_ws", ctypes.c_size_t),
                ("max_ws", ctypes.c_size_t),
                ("active", wintypes.DWORD),
                ("affinity", ctypes.c_size_t),
                ("priority", wintypes.DWORD),
                ("scheduling", wintypes.DWORD),
            ]

        class Extended(ctypes.Structure):
            _fields_ = [
                ("basic", Basic),
                ("io", ctypes.c_uint64 * 6),
                ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t),
                ("peak_process", ctypes.c_size_t),
                ("peak_job", ctypes.c_size_t),
            ]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        handle = kernel.CreateJobObjectW(None, None)
        info = Extended()
        info.basic.flags = 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
        info.process_memory = 384 * 1024 * 1024
        if not handle or not kernel.SetInformationJobObject(
            handle, 9, ctypes.byref(info), ctypes.sizeof(info)
        ):
            raise RuntimeError("resource isolation unavailable")
        if not kernel.AssignProcessToJobObject(handle, kernel.GetCurrentProcess()):
            raise RuntimeError("resource isolation unavailable")
        # Intentionally retain the job handle until process exit.
    else:
        raise RuntimeError("resource isolation unavailable")


def main():
    logging.disable(logging.CRITICAL)
    try:
        restrict_resources()
        result = acquire(json.loads(sys.stdin.buffer.read(16000)))
    except Exception:
        result = dict(status="ERROR", limitation="Fonte bloccata o acquisizione non riuscita.")
    sys.stdout.write(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
