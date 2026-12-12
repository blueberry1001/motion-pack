"""Download one bounded, public HTTPS asset. No credentials or redirects."""

import http.client
import ipaddress
import queue
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit, urlunsplit


MAX_BYTES = 1024 * 1024
TIMEOUT = 12.0  # shared wall-clock budget for DNS, TCP, TLS, headers and body
BLOCKED_DOMAIN = "motion-reference.takayustudio.jp"
DNS_SLOTS = threading.BoundedSemaphore(4)
DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
V6_UNICAST = ipaddress.ip_network("2000::/3")
# Supplement the stdlib registry snapshot on the oldest supported Python (3.9).
SPECIAL_V4 = tuple(map(ipaddress.ip_network, ("192.0.0.0/24", "192.31.196.0/24", "192.52.193.0/24",
                                              "192.88.99.0/24", "192.175.48.0/24")))
SPECIAL_V6 = tuple(map(ipaddress.ip_network, ("2001::/23", "2002::/16", "2620:4f:8000::/48", "3fff::/20")))


def validate_url(url):
    if (not isinstance(url, str) or not 1 <= len(url) <= 8192
            or any(not 0x21 <= ord(c) <= 0x7e for c in url) or "\\" in url or "#" in url):
        raise ValueError("HTTPS URL は半角で、空白・制御文字・フラグメントなしで指定してください")
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().removesuffix(".")
    except ValueError:
        raise ValueError("HTTPS URL の書式が正しくありません") from None
    if parts.scheme.lower() != "https" or not host:
        raise ValueError("公開素材の https:// URL が必要です")
    if "@" in parts.netloc or not re.fullmatch(r"[a-zA-Z0-9.-]+(?::443)?", parts.netloc):
        raise ValueError("URL の認証情報、IP リテラル、443 以外のポートは使用できません")
    labels = host.split(".")
    if (len(host) > 253 or len(labels) < 2 or not all(DNS_LABEL.fullmatch(s) for s in labels)
            or not re.match(r"[a-z]", labels[-1]) or labels[-1].startswith("0x")):
        raise ValueError("IP アドレスではなく公開 DNS ホスト名を指定してください")
    if host == BLOCKED_DOMAIN or host.endswith("." + BLOCKED_DOMAIN):
        allowed = {"/", "/data/motions.js", "/assets/motion-base-fixes.js", "/assets/motion-runtime.js"}
        if (parts.netloc.lower() != BLOCKED_DOMAIN or parts.path not in allowed
                or (parts.query and not re.fullmatch(r"v=[A-Za-z0-9_.-]+", parts.query))):
            raise ValueError("参照サイトはトップURLか個別の共有リンクを指定してください")
    if any(re.search(r"%(?![A-Fa-f0-9]{2})", part) for part in (parts.path, parts.query)):
        raise ValueError("URL のパーセントエンコードが正しくありません")
    return urlunsplit(("https", host, parts.path or "/", parts.query, ""))


def _remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise ValueError("素材取得がタイムアウトしました")
    return seconds


def _resolve(host, deadline):
    # getaddrinfo has no portable timeout. Bound both waiting and outstanding
    # OS resolver threads; a late resolver return never initiates a connection.
    if not DNS_SLOTS.acquire(blocking=False):
        raise ValueError("DNS の問い合わせが混雑しています。少し待って再試行してください")
    result = queue.Queue(maxsize=1)

    def lookup():
        try:
            result.put(socket.getaddrinfo(host + ".", 443, type=socket.SOCK_STREAM,
                                          proto=socket.IPPROTO_TCP))
        except OSError as exc:
            result.put(exc)
        finally:
            DNS_SLOTS.release()

    worker = threading.Thread(target=lookup, daemon=True)
    try:
        worker.start()
    except RuntimeError as exc:
        DNS_SLOTS.release()
        raise ValueError("DNS の問い合わせを開始できません") from exc
    try:
        records = result.get(timeout=_remaining(deadline))
    except queue.Empty:
        raise ValueError("DNS の問い合わせがタイムアウトしました") from None
    if isinstance(records, OSError) or not records:
        raise ValueError("公開ホスト名を解決できません")
    endpoints = []
    for family, _, _, _, sockaddr in records:
        if family not in (socket.AF_INET, socket.AF_INET6):
            raise ValueError("未対応の接続先アドレスです")
        address = ipaddress.ip_address(sockaddr[0])
        public = address.is_global and not address.is_multicast and not address.is_reserved
        if family == socket.AF_INET6:
            public = (public and isinstance(address, ipaddress.IPv6Address) and address in V6_UNICAST
                      and not any(address in net for net in SPECIAL_V6)
                      and address.packed[8:12] not in (b"\x00\x00\x5e\xfe", b"\x02\x00\x5e\xfe")
                      and sockaddr[3] == 0 and "%" not in sockaddr[0])
        else:
            public = (public and isinstance(address, ipaddress.IPv4Address)
                      and not any(address in net for net in SPECIAL_V4))
        if not public:
            raise ValueError("公開アクセシブルなアドレスだけを持つ接続先を指定してください")
        endpoint = (family, address.compressed)
        if endpoint not in endpoints:
            endpoints.append(endpoint)
    return endpoints


def _connect(endpoints, deadline):
    for family, numeric in endpoints:
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.settimeout(min(3.0, _remaining(deadline)))
            sock.connect((numeric, 443))
            return sock
        except OSError:
            sock.close()
        except BaseException:
            sock.close()
            raise
    raise ValueError("公開ホストに接続できません")


def _read_response(tls):
    with http.client.HTTPResponse(tls) as response:
        response.begin()
        if 300 <= response.status < 400:
            raise ValueError("リダイレクトを検出しました。素材の最終 HTTPS URL を指定してください")
        if response.status != 200:
            raise ValueError(f"素材を取得できません（HTTP {response.status}）")
        headers = response.headers
        encodings = headers.get_all("Content-Encoding", [])
        if encodings and [v.strip().lower() for v in encodings] != ["identity"]:
            raise ValueError("HTTP 圧縮された素材は取り込めません")
        lengths = headers.get_all("Content-Length", [])
        transfers = headers.get_all("Transfer-Encoding", [])
        if transfers and (lengths or [v.strip().lower() for v in transfers] != ["chunked"]):
            raise ValueError("HTTP 転送形式が未対応です")
        size = None
        if lengths:
            if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,16}", lengths[0].strip()):
                raise ValueError("Content-Length が不正です")
            size = int(lengths[0])
            if size > MAX_BYTES:
                raise ValueError("素材の上限は 1 MiB です")
        data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("素材の上限は 1 MiB です")
        if size is not None and len(data) != size:
            raise ValueError("素材を最後まで取得できませんでした")
        return data


def fetch(url):
    """Return raw response bytes, raising ValueError without printing the URL."""
    parts = urlsplit(validate_url(url))
    deadline = time.monotonic() + TIMEOUT
    endpoints = _resolve(parts.hostname, deadline)
    target = parts.path + ("?" + parts.query if parts.query else "")
    request = (f"GET {target} HTTP/1.1\r\nHost: {parts.hostname}\r\n"
               "Accept-Encoding: identity\r\nConnection: close\r\n\r\n").encode("ascii")
    try:
        context = ssl.create_default_context()
        with _connect(endpoints, deadline) as sock:
            with context.wrap_socket(sock, server_hostname=parts.hostname, do_handshake_on_connect=False) as tls:
                remaining = _remaining(deadline)
                tls.settimeout(remaining)
                # A socket timeout alone resets between reads, including the
                # reads HTTPResponse uses internally while parsing headers.
                def expire():
                    try:
                        tls.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass

                timer = threading.Timer(remaining, expire)
                timer.daemon = True
                timer.start()
                try:
                    tls.do_handshake()
                    tls.sendall(request)
                    body = _read_response(tls)
                    _remaining(deadline)
                    return body
                finally:
                    timer.cancel()
    except ssl.SSLCertVerificationError as exc:
        raise ValueError("HTTPS 証明書の検証に失敗しました") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError("HTTPS 素材の通信に失敗しました。時間・接続先・HTTP 応答を確認してください") from exc
