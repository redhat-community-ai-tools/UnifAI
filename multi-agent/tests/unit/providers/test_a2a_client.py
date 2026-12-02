"""Unit tests for A2AClient agent card discovery and legacy path fallback."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest
from a2a.client.errors import A2AClientHTTPError, A2AClientJSONError
from pydantic import HttpUrl

from mas.elements.providers.a2a_client.client import (
    A2AClient,
    LEGACY_AGENT_CARD_WELL_KNOWN_PATH,
)

T = TypeVar("T")


def _run(coro: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(coro)


class TestFetchAgentCard:
    """Unit tests for A2AClient._fetch_agent_card fallback behavior."""

    @patch("mas.elements.providers.a2a_client.client.A2ACardResolver")
    def test_uses_default_well_known_path_when_present(self, mock_resolver_cls):
        card = MagicMock(name="agent_card")
        resolver = MagicMock()
        resolver.get_agent_card = AsyncMock(return_value=card)
        mock_resolver_cls.return_value = resolver

        client = A2AClient(base_url=HttpUrl("https://a2a.example"))
        client._httpx = MagicMock()

        result = _run(client._fetch_agent_card())

        assert result is card
        resolver.get_agent_card.assert_awaited_once_with()

    @patch("mas.elements.providers.a2a_client.client.A2ACardResolver")
    def test_falls_back_to_legacy_path_on_404(self, mock_resolver_cls):
        card = MagicMock(name="legacy_agent_card")
        resolver = MagicMock()
        resolver.get_agent_card = AsyncMock(
            side_effect=[
                A2AClientHTTPError(404, "Not Found"),
                card,
            ]
        )
        mock_resolver_cls.return_value = resolver

        client = A2AClient(base_url=HttpUrl("https://a2a.atlassian.com"))
        client._httpx = MagicMock()

        result = _run(client._fetch_agent_card())

        assert result is card
        assert resolver.get_agent_card.await_args_list == [
            call(),
            call(relative_card_path=LEGACY_AGENT_CARD_WELL_KNOWN_PATH),
        ]

    @pytest.mark.parametrize("status_code", [401, 403, 500, 503])
    @patch("mas.elements.providers.a2a_client.client.A2ACardResolver")
    def test_does_not_fallback_on_non_404_http_errors(
        self, mock_resolver_cls, status_code
    ):
        err = A2AClientHTTPError(status_code, f"HTTP {status_code}")
        resolver = MagicMock()
        resolver.get_agent_card = AsyncMock(side_effect=err)
        mock_resolver_cls.return_value = resolver

        client = A2AClient(base_url=HttpUrl("https://a2a.example"))
        client._httpx = MagicMock()

        with pytest.raises(A2AClientHTTPError) as exc_info:
            _run(client._fetch_agent_card())

        assert exc_info.value is err
        resolver.get_agent_card.assert_awaited_once_with()

    @patch("mas.elements.providers.a2a_client.client.A2ACardResolver")
    def test_does_not_fallback_on_json_error(self, mock_resolver_cls):
        err = A2AClientJSONError("Invalid JSON")
        resolver = MagicMock()
        resolver.get_agent_card = AsyncMock(side_effect=err)
        mock_resolver_cls.return_value = resolver

        client = A2AClient(base_url=HttpUrl("https://a2a.example"))
        client._httpx = MagicMock()

        with pytest.raises(A2AClientJSONError) as exc_info:
            _run(client._fetch_agent_card())

        assert exc_info.value is err
        resolver.get_agent_card.assert_awaited_once_with()

    @patch("mas.elements.providers.a2a_client.client.A2ACardResolver")
    def test_propagates_error_when_legacy_fallback_also_fails(self, mock_resolver_cls):
        fallback_err = A2AClientHTTPError(404, "Legacy Not Found")
        resolver = MagicMock()
        resolver.get_agent_card = AsyncMock(
            side_effect=[
                A2AClientHTTPError(404, "Default Not Found"),
                fallback_err,
            ]
        )
        mock_resolver_cls.return_value = resolver

        client = A2AClient(base_url=HttpUrl("https://a2a.example"))
        client._httpx = MagicMock()

        with pytest.raises(A2AClientHTTPError) as exc_info:
            _run(client._fetch_agent_card())

        assert exc_info.value is fallback_err
        assert resolver.get_agent_card.await_count == 2
