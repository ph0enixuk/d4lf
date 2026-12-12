import re
from typing import TYPE_CHECKING, cast
from urllib.parse import quote, urlsplit

import httpx2

if TYPE_CHECKING:
    from src.type_aliases import JsonValue

_HOST = "infinitybuilds.gg"
_ORIGIN = f"https://{_HOST}"
# Keep the browser identity verified with the protected InfinityBuilds endpoints until a replacement is tested.
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_HEADERS = {"Origin": _ORIGIN, "Accept": "application/json", "User-Agent": _USER_AGENT}


def _build_referer(url: str) -> str:
    message = "Expected a valid HTTPS InfinityBuilds build URL."
    try:
        page = urlsplit(url)
        port = page.port
        path = quote(page.path, safe="/%:@!$&'()*+,;=-._~")
    except ValueError as error:
        raise ValueError(message) from error
    if page.scheme != "https" or page.hostname != _HOST or port not in {None, 443}:
        raise ValueError(message)
    if path in {"", "/"} or re.search(r"%(?![0-9A-Fa-f]{2})", path):
        raise ValueError(message)
    return _ORIGIN + path


def get_json(url: str, *, referer: str) -> JsonValue:
    headers = _HEADERS | {"Referer": _build_referer(referer)}
    try:
        response = httpx2.get(url, headers=headers, timeout=20)
        response.raise_for_status()
    except httpx2.HTTPError as error:
        endpoint = urlsplit(url).path.rsplit("/", 1)[-1]
        detail = (
            f"HTTP {error.response.status_code}" if isinstance(error, httpx2.HTTPStatusError) else type(error).__name__
        )
        message = f"InfinityBuilds request failed for {endpoint}: {detail}"
        raise ConnectionError(message) from error
    return cast("JsonValue", response.json())
