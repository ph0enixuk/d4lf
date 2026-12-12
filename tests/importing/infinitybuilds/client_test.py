from json import JSONDecodeError

import httpx2
import pytest

from src.importing.infinitybuilds.client import get_json

URL = "https://tools.infinitybuilds.gg/api/games/diablo4/build-data?itemIds=item-helm"
PAGE = "https://infinitybuilds.gg/en/builds/example"


def test_selective_request(mocker) -> None:
    response = httpx2.Response(200, json={"dataset": {}}, request=httpx2.Request("GET", URL))
    get = mocker.patch("httpx2.get", return_value=response)
    assert get_json(URL, referer=f"{PAGE}?variant=1#private") == {"dataset": {}}
    agent = get.call_args.kwargs["headers"]["User-Agent"]
    assert agent.startswith("Mozilla/5.0 (Windows NT 10.0; Win64; x64)")
    assert "Chrome/131.0.0.0 Safari/537.36" in agent
    get.assert_called_once_with(
        URL,
        headers={
            "Origin": "https://infinitybuilds.gg",
            "Referer": PAGE,
            "Accept": "application/json",
            "User-Agent": agent,
        },
        timeout=20,
    )


def test_canonical_referer(mocker) -> None:
    response = httpx2.Response(200, json={}, request=httpx2.Request("GET", URL))
    get = mocker.patch("httpx2.get", return_value=response)
    get_json(URL, referer="https://user:secret@InfinityBuilds.gg:443/en/builds/café%2Fone%20two")
    assert get.call_args.kwargs["headers"]["Referer"] == "https://infinitybuilds.gg/en/builds/caf%C3%A9%2Fone%20two"


@pytest.mark.parametrize(
    "page",
    [
        "invalid",
        "http://infinitybuilds.gg/build",
        "https://example.org/build",
        "https://infinitybuilds.gg:bad/build",
        "https://[broken",
        f"{PAGE}%zz",
    ],
)
def test_invalid_referer(mocker, page) -> None:
    get = mocker.patch("httpx2.get")
    with pytest.raises(ValueError, match=r"InfinityBuilds.*URL"):
        get_json(URL, referer=page)
    get.assert_not_called()


def test_invalid_json(mocker) -> None:
    response = httpx2.Response(200, content=b"invalid", request=httpx2.Request("GET", URL))
    mocker.patch("httpx2.get", return_value=response)
    with pytest.raises(JSONDecodeError):
        get_json(URL, referer=PAGE)


@pytest.mark.parametrize("status", [403, None])
def test_failed_request_never_expands_query(mocker, status) -> None:
    failure = httpx2.ReadTimeout(f"timeout for {URL}")
    response = httpx2.Response(403, request=httpx2.Request("GET", URL))
    get = mocker.patch("httpx2.get", side_effect=[response if status else failure])
    with pytest.raises(ConnectionError) as caught:
        get_json(URL, referer=PAGE)
    message = str(caught.value)
    assert "build-data" in message
    assert "https://" not in message
    assert "itemIds" not in message
    if status:
        assert "HTTP 403" in message
        assert isinstance(caught.value.__cause__, httpx2.HTTPStatusError)
        assert caught.value.__cause__.response is response
    else:
        assert "timeout" in message.lower()
        assert caught.value.__cause__ is failure
    get.assert_called_once()
    assert get.call_args.args == (URL,)
