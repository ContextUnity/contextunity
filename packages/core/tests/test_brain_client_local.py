"""Tests for BrainClient gRPC connection management."""

from unittest.mock import MagicMock, patch

import pytest


class TestBrainClientConnection:
    """Tests for BrainClientBase gRPC connection setup."""

    @pytest.fixture(autouse=True)
    def reset_core_config(self):
        from contextunity.core.config import reset_core_config

        reset_core_config()
        yield
        reset_core_config()

    def test_default_connects_to_brain(self):
        """Default config connects to localhost:50051 via gRPC."""
        mock_cu_pb2 = MagicMock()
        mock_grpc_stub = MagicMock()
        with (
            patch(
                "contextunity.core.sdk.clients._base._load_protos",
                return_value=(mock_cu_pb2, mock_grpc_stub),
            ),
            patch("grpc.aio.insecure_channel") as mock_channel,
        ):
            from contextunity.core.grpc_utils import _GRPC_OPTIONS
            from contextunity.core.sdk.clients.brain.base import BrainClientBase

            client = BrainClientBase()
            assert client.host == "localhost:50051"
            mock_channel.assert_called_once_with(
                "localhost:50051",
                options=_GRPC_OPTIONS,
            )
            assert client._stub is not None
            assert client.channel is not None

    def test_host_from_environment(self, monkeypatch):
        """CU_BRAIN_GRPC_URL should be used as host."""
        monkeypatch.setenv("CU_BRAIN_GRPC_URL", "brain.example.com:50051")

        mock_cu_pb2 = MagicMock()
        mock_grpc_stub = MagicMock()
        with (
            patch(
                "contextunity.core.sdk.clients._base._load_protos",
                return_value=(mock_cu_pb2, mock_grpc_stub),
            ),
            patch("grpc.aio.insecure_channel") as mock_channel,
        ):
            from contextunity.core.grpc_utils import _GRPC_OPTIONS
            from contextunity.core.sdk.clients.brain.base import BrainClientBase

            client = BrainClientBase()
            assert client.host == "brain.example.com:50051"
            mock_channel.assert_called_once_with(
                "brain.example.com:50051",
                options=_GRPC_OPTIONS,
            )

    def test_explicit_host_overrides_config(self, monkeypatch):
        """Explicit host= parameter should override config/env."""
        monkeypatch.setenv("CU_BRAIN_GRPC_URL", "config-host:50051")

        mock_cu_pb2 = MagicMock()
        mock_grpc_stub = MagicMock()
        with (
            patch(
                "contextunity.core.sdk.clients._base._load_protos",
                return_value=(mock_cu_pb2, mock_grpc_stub),
            ),
            patch("grpc.aio.insecure_channel") as mock_channel,
        ):
            from contextunity.core.grpc_utils import _GRPC_OPTIONS
            from contextunity.core.sdk.clients.brain.base import BrainClientBase

            client = BrainClientBase(host="explicit-host:50051")
            assert client.host == "explicit-host:50051"
            mock_channel.assert_called_once_with(
                "explicit-host:50051",
                options=_GRPC_OPTIONS,
            )
