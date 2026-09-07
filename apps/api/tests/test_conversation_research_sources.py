"""SSRF, redirect, pinning, parser and process-cancellation tests without external I/O."""

import asyncio
import io
import socket
import subprocess
import sys
from hashlib import sha256
from unittest.mock import AsyncMock, MagicMock

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.adapters import research_source_worker as worker
from app.adapters.research_sources import IsolatedSourceReader
from app.services.opportunity_research import ResearchLimits, SearchHit


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "file:///etc/passwd",
        "https://u:p@example.com",
        "https://localhost",
        "https://a.local",
        "https://example.com:8080",
        "https://example.com\\@localhost",
        "https://example.com\r\nHost:localhost",
    ],
)
def test_invalid_urls_never_resolve(monkeypatch, url):
    dns = MagicMock(side_effect=AssertionError("DNS must not run"))
    monkeypatch.setattr(socket, "getaddrinfo", dns)
    with pytest.raises(ValueError):
        worker.public_target(url)
    dns.assert_not_called()


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "::1",
        "fc00::1",
        "fe80::1",
        "::ffff:127.0.0.1",
        "64:ff9b::a00:1",
        "2002:7f00:1::",
        "224.0.0.1",
    ],
)
def test_all_dns_answers_must_be_public(monkeypatch, address):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *a, **k: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443)),
        ],
    )
    with pytest.raises(ValueError):
        worker.public_target("https://authority.example")


def test_pinned_connection_preserves_tls_host_and_avoids_dns(monkeypatch):
    sock = MagicMock()
    context = MagicMock()
    monkeypatch.setattr(socket, "socket", lambda *a: sock)
    monkeypatch.setattr(socket, "getaddrinfo", MagicMock(side_effect=AssertionError("rebind")))
    monkeypatch.setattr(worker.ssl, "create_default_context", lambda: context)
    connection = worker.PinnedHTTPS("authority.example", "8.8.8.8", 2)
    connection.connect()
    sock.connect.assert_called_once_with(("8.8.8.8", 443))
    context.wrap_socket.assert_called_once_with(sock, server_hostname="authority.example")


def test_redirect_revalidates_private_target_and_forwards_no_credentials(monkeypatch):
    seen = []

    def dns(host, *a, **k):
        seen.append(host)
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("127.0.0.1" if host == "metadata.example" else "8.8.8.8", 443),
            )
        ]

    monkeypatch.setattr(socket, "getaddrinfo", dns)
    connection = MagicMock()
    connection.getresponse.return_value.status = 302
    connection.getresponse.return_value.getheader.side_effect = lambda key, default=None: {
        "Location": "https://metadata.example/private"
    }.get(key, default)
    monkeypatch.setattr(worker, "PinnedHTTPS", lambda *a: connection)
    with pytest.raises(ValueError):
        worker.acquire(
            {
                "url": "https://authority.example",
                "limits": ResearchLimits().__dict__,
                "official_domains": {},
            }
        )
    assert seen == ["authority.example", "metadata.example"]
    headers = connection.request.call_args.kwargs["headers"]
    assert set(headers) == {"User-Agent", "Accept-Encoding", "Accept", "Connection"}


@pytest.mark.parametrize(
    "status,encoding,length,expected",
    [
        (403, "identity", "10", "INACCESSIBLE"),
        (404, "identity", "10", "INACCESSIBLE"),
        (200, "gzip", "10", "UNSUPPORTED"),
        (200, "identity", "5000001", "UNSUPPORTED"),
    ],
)
def test_http_limits_and_failed_sources(monkeypatch, status, encoding, length, expected):
    monkeypatch.setattr(worker, "public_target", lambda u: ("authority.example", "8.8.8.8"))
    connection = MagicMock()
    response = connection.getresponse.return_value
    response.status = status
    response.getheader.side_effect = lambda key, default=None: {
        "Content-Encoding": encoding,
        "Content-Length": length,
        "Content-Type": "text/html",
    }.get(key, default)
    monkeypatch.setattr(worker, "PinnedHTTPS", lambda *a: connection)
    result = worker.acquire(
        {
            "url": "https://authority.example",
            "limits": ResearchLimits().__dict__,
            "official_domains": {},
        }
    )
    assert result["status"] == expected
    response.read.assert_not_called()


def test_html_text_dynamic_page_and_partial_bounds():
    html = b"<html><script>secret()</script><style>hidden</style><p>Voucher &amp; PMI</p></html>"
    result = worker.parse_document(html, "text/html", 20, 60000)
    assert result["status"] == "READ"
    assert result["passages"][0]["text"] == "Voucher & PMI"
    assert (
        worker.parse_document(b"<script>render()</script>", "text/html", 20, 60)["status"]
        == "UNSUPPORTED"
    )
    assert worker.parse_document(html, "text/html", 20, 3)["status"] == "PARTIAL"


def test_acquisition_keeps_hash_and_exact_official_host(monkeypatch):
    data = b"<p>Voucher sintetico: domande aperte.</p>"
    monkeypatch.setattr(worker, "public_target", lambda u: ("authority.example", "8.8.8.8"))
    connection = MagicMock()
    response = connection.getresponse.return_value
    response.status = 200
    response.getheader.side_effect = lambda key, default=None: {
        "Content-Type": "text/html",
        "Content-Length": str(len(data)),
    }.get(key, default)
    response.read.return_value = data
    monkeypatch.setattr(worker, "PinnedHTTPS", lambda *a: connection)
    result = worker.acquire(
        {
            "url": "https://authority.example/measure",
            "limits": ResearchLimits().__dict__,
            "official_domains": {"authority.example": "Test ente"},
        }
    )
    assert result["status"] == "READ"
    assert result["byte_sha256"] == sha256(data).hexdigest()
    assert result["official_basis"] == "Test ente"
    assert result["final_url"] == "https://authority.example/measure"
    assert "Voucher sintetico" in result["passages"][0]["text"]


def pdf_bytes(text=True):
    writer = PdfWriter()
    page = writer.add_blank_page(400, 400)
    if text:
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
        )
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 20 300 Td (Synthetic voucher open.) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_textual_and_scan_only_pdf_are_distinct():
    result = worker.parse_document(pdf_bytes(), "application/pdf", 20, 60000)
    assert result["status"] == "READ"
    assert result["passages"][0]["anchor"] == "page:1"
    assert "Synthetic voucher" in result["passages"][0]["text"]
    assert (
        worker.parse_document(pdf_bytes(False), "application/pdf", 20, 60000)["status"]
        == "UNSUPPORTED"
    )


def test_actual_pdf_parser_in_resource_limited_process():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys,json; from app.adapters.research_source_worker import "
            "restrict_resources,parse_document; restrict_resources(); "
            "print(json.dumps(parse_document(sys.stdin.buffer.read(), "
            "'application/pdf',20,60000)))",
        ],
        input=pdf_bytes(),
        capture_output=True,
        timeout=12,
        check=True,
    )
    import json

    assert json.loads(result.stdout)["status"] == "READ"


def test_process_cancel_kills_worker_and_environment_has_no_secrets(monkeypatch):
    process = MagicMock()
    process.returncode = None
    process.wait = AsyncMock()

    async def never(*args):
        await asyncio.Future()

    process.communicate.side_effect = never
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-forward")
    spawn = AsyncMock(return_value=process)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    hit = SearchHit(url="https://authority.example", title="Test", query="q", rank=1)

    async def run():
        task = asyncio.create_task(IsolatedSourceReader().read(hit, "s1", ResearchLimits()))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    process.kill.assert_called_once()
    process.wait.assert_awaited_once()
    assert "OPENAI_API_KEY" not in spawn.call_args.kwargs["env"]
