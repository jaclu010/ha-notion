"""Tests for the Notion API client."""

import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.notion_workspace.api import (
    NotionAuthError,
    NotionClient,
    NotionError,
    NotionNotFound,
    object_icon,
    object_title,
)
from custom_components.notion_workspace.const import NOTION_API_BASE
from tests.fixtures import DATA_SOURCE, DATA_SOURCE_ID, PAGE, row


async def _token() -> str:
    return "secret-token"


@pytest.fixture
async def client_factory():
    mocker = AiohttpClientMocker()
    clients = []

    def make(**kwargs) -> NotionClient:
        session = mocker.create_session(None)
        client = NotionClient(session, _token, min_interval=0, **kwargs)
        clients.append(session)
        return client

    yield mocker, make
    for session in clients:
        await session.close()


async def test_headers_and_history(client_factory) -> None:
    mocker, make = client_factory
    mocker.get(f"{NOTION_API_BASE}/users/me", json={"object": "user", "id": "u"})
    client = make()
    assert (await client.users_me())["id"] == "u"
    _, _url, _, headers = mocker.mock_calls[0]
    assert headers["Authorization"] == "Bearer secret-token"
    assert headers["Notion-Version"] == "2026-03-11"
    assert client.history[-1]["status"] == 200
    assert "secret" not in str(client.history)


async def test_errors(client_factory) -> None:
    mocker, make = client_factory
    mocker.get(f"{NOTION_API_BASE}/users/me", status=401, json={"code": "unauthorized", "message": "nope"})
    mocker.get(f"{NOTION_API_BASE}/pages/x", status=404, json={"code": "object_not_found", "message": "?"})
    mocker.get(f"{NOTION_API_BASE}/pages/y", status=400, json={"code": "validation_error", "message": "bad"})
    client = make()
    with pytest.raises(NotionAuthError):
        await client.users_me()
    with pytest.raises(NotionNotFound):
        await client.retrieve_page("x")
    with pytest.raises(NotionError) as err:
        await client.retrieve_page("y")
    assert err.value.code == "validation_error"


async def test_retry_on_429(client_factory, monkeypatch) -> None:
    mocker, make = client_factory
    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr("custom_components.notion_workspace.api.asyncio.sleep", fake_sleep)
    responses = iter([(429, {"code": "rate_limited"}), (200, {"object": "user", "id": "u"})])

    async def side_effect(method, url, data):
        from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

        status, body = next(responses)
        return AiohttpClientMockResponse(method, url, status=status, json=body, headers={"Retry-After": "2"})

    mocker.get(f"{NOTION_API_BASE}/users/me", side_effect=side_effect)
    client = make()
    assert (await client.users_me())["id"] == "u"
    assert sleeps == [2.0]


async def test_query_paginates_and_keeps_encoded_ids(client_factory) -> None:
    mocker, make = client_factory
    url = f"{NOTION_API_BASE}/data_sources/{DATA_SOURCE_ID}/query"
    pages = iter(
        [
            {"results": [row()], "has_more": True, "next_cursor": "c1"},
            {"results": [row()], "has_more": False, "next_cursor": None},
        ]
    )

    async def side_effect(method, url_, data):
        from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

        return AiohttpClientMockResponse(method, url_, json=next(pages))

    mocker.post(url, side_effect=side_effect)
    client = make()
    rows = await client.query_data_source(DATA_SOURCE_ID, filter_properties=["title", "st%3A1"])
    assert len(rows) == 2
    called_url = mocker.mock_calls[0][1]
    assert "filter_properties[]=st%3A1" in str(called_url)
    assert mocker.mock_calls[1][2]["start_cursor"] == "c1"


def test_titles_and_icons() -> None:
    assert object_title(DATA_SOURCE) == "Household"
    assert object_title(PAGE) == "House manual"
    assert object_icon(PAGE) == "🏡"
    assert object_icon(row()) == ""


@pytest.fixture
def no_sleep(monkeypatch):
    from custom_components.notion_workspace import api

    delays: list[float] = []

    async def fake_sleep(delay: float) -> None:
        delays.append(delay)

    monkeypatch.setattr(api.asyncio, "sleep", fake_sleep)
    return delays


async def test_create_page_not_retried_after_server_error(client_factory, no_sleep) -> None:
    """1.0 regression: a 502 after POST /pages may mean the row was created; retrying made duplicates."""
    mocker, make = client_factory
    mocker.post(f"{NOTION_API_BASE}/pages", status=502, json={"code": "bad_gateway", "message": "?"})
    client = make()
    with pytest.raises(NotionError):
        await client.create_page(DATA_SOURCE_ID, {"title": {"title": []}})
    assert len(mocker.mock_calls) == 1


async def test_create_page_retried_when_rate_limited(client_factory, no_sleep) -> None:
    mocker, make = client_factory
    mocker.post(
        f"{NOTION_API_BASE}/pages",
        status=429,
        json={"code": "rate_limited", "message": "slow down"},
        headers={"Retry-After": "2"},
    )
    client = make(max_retries=2)
    with pytest.raises(NotionError) as err:
        await client.create_page(DATA_SOURCE_ID, {"title": {"title": []}})
    assert err.value.status == 429
    assert len(mocker.mock_calls) == 3  # first try + 2 retries, all rate limited
    assert no_sleep == [2.0, 2.0]  # Retry-After is honoured


async def test_reads_retried_after_server_error(client_factory, no_sleep) -> None:
    mocker, make = client_factory
    mocker.get(f"{NOTION_API_BASE}/pages/x", status=503, json={"code": "service_unavailable", "message": "?"})
    client = make(max_retries=2)
    with pytest.raises(NotionError):
        await client.retrieve_page("x")
    assert len(mocker.mock_calls) == 3


async def test_restricted_resource_is_not_found(client_factory) -> None:
    mocker, make = client_factory
    mocker.get(f"{NOTION_API_BASE}/pages/x", status=403, json={"code": "restricted_resource", "message": "?"})
    with pytest.raises(NotionNotFound):
        await make().retrieve_page("x")


async def test_page_markdown_requested_as_v2(client_factory) -> None:
    """1.0: page content is read as Notion-flavored Markdown (v2); 2026-03-11 still defaults to v1."""
    mocker, make = client_factory
    mocker.get(
        f"{NOTION_API_BASE}/pages/x/markdown",
        json={"object": "page_markdown", "markdown": "Hi", "truncated": False, "unknown_block_ids": []},
    )
    assert (await make().get_page_markdown("x"))["markdown"] == "Hi"
    _, url, _, _ = mocker.mock_calls[0]
    assert url.query == {"markdown_version": "v2"}
