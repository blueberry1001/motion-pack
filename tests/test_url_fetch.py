"""Isolated HTTP fixtures and mocked public DNS/TCP records. No network calls."""

import io
import socket
import ssl
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

import url_fetch as asset


def record(ip):
    if ":" in ip:
        return (socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443, 0, 0))
    return (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443))


def response(data):
    transport = MagicMock()
    transport.makefile.side_effect = lambda *args: io.BytesIO(data)
    return transport


class PublicURLTests(unittest.TestCase):
    def test_validation_canonicalizes_only_authority(self):
        source = "HTTPS://ASSETS.Example.ORG.:443/catalog/A%20B.css?v=Two%2FThree"
        self.assertEqual(asset.validate_url(source), "https://assets.example.org/catalog/A%20B.css?v=Two%2FThree")
        self.assertEqual(asset.validate_url("https://example.org"), "https://example.org/")
        for invalid in ["file:///motion.json", "http://example.org/a", "https://example.org:444/a",
                        "https://name@example.org/a", "https://example.org/a#track", "https://127.0.0.1/a",
                        "https://example..org/", "https://example.org/a%QF",
                        "https://MOTION-REFERENCE.takayustudio.jp./",
                        "https://assets.motion-reference.takayustudio.jp/motions.css"]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                asset.validate_url(invalid)

    def test_all_resolver_answers_checked_before_connect(self):
        answers = [record("93.184.216.34"), record("127.0.0.1")]
        with patch.object(asset.socket, "getaddrinfo", return_value=answers), patch.object(asset, "_connect") as connect:
            with self.assertRaises(ValueError):
                asset.fetch("https://assets.example.org/catalog.json")
            connect.assert_not_called()
        for addr in ["::1", "224.0.0.5", "2002::1", "192.0.0.8", "3fff::1"]:
            with self.subTest(addr=addr), patch.object(asset.socket, "getaddrinfo", return_value=[record(addr)]):
                with self.assertRaises(ValueError):
                    asset._resolve("assets.example.org", time.monotonic()+2)

    def test_dns_single_lookup_then_numeric_tcp_and_hostname_verified_tls(self):
        public = "93.184.216.34"
        ipv6 = "2606:4700:4700::1111"
        raw = MagicMock()
        raw.__enter__.return_value = raw
        tls = response(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}")
        tls.__enter__.return_value = tls
        # Use the actual secure defaults and replace its network I/O only.
        context = ssl.create_default_context()
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        with patch.object(asset.socket, "getaddrinfo", return_value=[record(public),record(ipv6)]) as resolver, \
             patch.object(asset.socket, "socket", return_value=raw), \
             patch.object(asset.ssl, "create_default_context", return_value=context), \
             patch.object(context, "wrap_socket", return_value=tls) as wrap:
            self.assertEqual(asset.fetch("https://ASSETS.EXAMPLE.ORG/a.css?v=1"), b"{}")
        resolver.assert_called_once_with("assets.example.org.", 443, type=socket.SOCK_STREAM,
                                         proto=socket.IPPROTO_TCP)
        raw.connect.assert_called_once_with((public,443))
        wrap.assert_called_once_with(raw, server_hostname="assets.example.org", do_handshake_on_connect=False)
        tls.do_handshake.assert_called_once_with()
        request = tls.sendall.call_args.args[0]
        self.assertEqual(request.split(b"\r\n"), [b"GET /a.css?v=1 HTTP/1.1", b"Host: assets.example.org",
                                                  b"Accept-Encoding: identity", b"Connection: close", b"", b""])

    def test_bounded_response_and_status_diagnostics(self):
        for header, payload, message in [
            (b"302 Found\r\nLocation: https://assets.example.org/moved", b"", "リダイレクト"),
            (b"404 Not Found", b"", "404"),
            (b"200 OK\r\nContent-Length: 1048577", b"", "1 MiB"),
            (b"200 OK", b"a"*(asset.MAX_BYTES+1), "1 MiB"),
            (b"200 OK\r\nContent-Length: 5", b"abc", "最後まで"),
            (b"200 OK\r\nContent-Encoding: gzip", b"abc", "圧縮"),
        ]:
            with self.subTest(header=header), self.assertRaisesRegex(ValueError, message):
                asset._read_response(response(b"HTTP/1.1 " + header + b"\r\n\r\n" + payload))
        body = b"a"*asset.MAX_BYTES
        self.assertEqual(asset._read_response(response(b"HTTP/1.1 200 OK\r\n\r\n"+body)),body)
        chunked = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\n\r\n"
        self.assertEqual(asset._read_response(response(chunked)), b"abc")

    def test_resolver_timeout_never_performs_late_connection(self):
        stop = threading.Event()
        done = threading.Event()

        def delayed(*args, **kwargs):
            stop.wait(2)
            done.set()
            return [record("93.184.216.34")]

        with patch.object(asset.socket, "getaddrinfo", side_effect=delayed), \
             patch.object(asset, "TIMEOUT", 0.03), patch.object(asset, "_connect") as connect:
            try:
                with self.assertRaisesRegex(ValueError, "タイムアウト"):
                    asset.fetch("https://assets.example.org/sample")
            finally:
                stop.set()
            self.assertTrue(done.wait(2))
            connect.assert_not_called()
