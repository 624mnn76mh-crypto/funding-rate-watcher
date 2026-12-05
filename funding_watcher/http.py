"""Small urllib wrapper with timeouts and a clear error string."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

DEFAULT_TIMEOUT = 20
USER_AGENT = "funding-rate-watcher/0.1 (+https://github.com/624mnn76mh-crypto/funding-rate-watcher)"


@dataclass
class HttpResult:
    ok: bool
    data: Any = None
    error: str = ""
    status: int | None = None
    url: str = ""


def get_json(url: str, timeout: float = DEFAULT_TIMEOUT, headers: dict[str, str] | None = None) -> HttpResult:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return HttpResult(ok=True, data=json.loads(body), status=getattr(resp, "status", 200), url=url)
    except urllib.error.HTTPError as exc:
        return HttpResult(ok=False, error=f"HTTP {exc.code} from {url}", status=exc.code, url=url)
    except urllib.error.URLError as exc:
        return HttpResult(ok=False, error=f"network error for {url}: {exc.reason}", url=url)
    except TimeoutError:
        return HttpResult(ok=False, error=f"timed out fetching {url}", url=url)
    except json.JSONDecodeError as exc:
        return HttpResult(ok=False, error=f"invalid JSON from {url}: {exc}", url=url)
    except Exception as exc:  # noqa: BLE001
        return HttpResult(ok=False, error=f"failed to fetch {url}: {exc}", url=url)


def post_json(
    url: str,
    payload: dict[str, Any],
    timeout: float = DEFAULT_TIMEOUT,
    headers: dict[str, str] | None = None,
) -> HttpResult:
    req_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if headers:
        req_headers.update(headers)
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=req_headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            parsed: Any
            if not body:
                parsed = None
            else:
                try:
                    parsed = json.loads(body)
                except json.JSONDecodeError:
                    parsed = body.decode("utf-8", errors="replace")
            return HttpResult(ok=True, data=parsed, status=getattr(resp, "status", 200), url=url)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            detail = ""
        extra = f" ({detail})" if detail else ""
        return HttpResult(ok=False, error=f"HTTP {exc.code} from {url}{extra}", status=exc.code, url=url)
    except urllib.error.URLError as exc:
        return HttpResult(ok=False, error=f"network error for {url}: {exc.reason}", url=url)
    except TimeoutError:
        return HttpResult(ok=False, error=f"timed out posting to {url}", url=url)
    except Exception as exc:  # noqa: BLE001
        return HttpResult(ok=False, error=f"failed to post {url}: {exc}", url=url)
