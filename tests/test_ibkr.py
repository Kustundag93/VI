"""IBKR client testleri — ib_insync tamamen mocklanır."""
from __future__ import annotations

import sqlite3
import sys
from unittest.mock import MagicMock, patch

import pytest

from vi.broker import (
    DEFAULT_LIVE_PORT_TWS, DEFAULT_PAPER_PORT_GATEWAY, DEFAULT_PAPER_PORT_TWS,
    IBKRClient, IBKRConfig, OrderResult, place_market_order_audited,
)
from vi.db.schema import SCHEMA_SQL


# ---- Config ----

def test_default_config_is_paper():
    config = IBKRConfig()
    assert config.port == DEFAULT_PAPER_PORT_TWS
    assert config.is_paper() is True


def test_live_port_detected():
    config = IBKRConfig(port=DEFAULT_LIVE_PORT_TWS)
    assert config.is_paper() is False


def test_gateway_paper_port_detected():
    config = IBKRConfig(port=DEFAULT_PAPER_PORT_GATEWAY)
    assert config.is_paper() is True


# ---- Lazy import ----

def test_import_error_if_ib_insync_missing():
    """ib_insync yok ise connect() açık mesaj versin."""
    client = IBKRClient()
    # Force re-lazy-import path by ensuring module not available
    with patch.dict(sys.modules, {"ib_insync": None}):
        with pytest.raises(ImportError, match="ib_insync"):
            client.connect()


# ---- Connection (mocked) ----

def _mock_ib_insync():
    """ib_insync modülünü tamamen mock et — testleri izole."""
    fake = MagicMock()
    fake_ib_class = MagicMock()
    fake_ib_instance = MagicMock()
    fake_ib_instance.isConnected.return_value = True
    fake_ib_class.return_value = fake_ib_instance
    fake.IB = fake_ib_class
    fake.Stock = MagicMock()
    fake.MarketOrder = MagicMock()
    return fake, fake_ib_instance


def test_connect_and_disconnect():
    fake_mod, fake_ib = _mock_ib_insync()
    with patch.dict(sys.modules, {"ib_insync": fake_mod}):
        client = IBKRClient()
        client.connect()
        assert client._connected is True
        fake_ib.connect.assert_called_once()

        client.disconnect()
        assert client._connected is False
        fake_ib.disconnect.assert_called_once()


def test_connection_error_wraps_exception():
    fake_mod, fake_ib = _mock_ib_insync()
    fake_ib.connect.side_effect = OSError("refused")
    with patch.dict(sys.modules, {"ib_insync": fake_mod}):
        client = IBKRClient()
        with pytest.raises(ConnectionError, match="IBKR bağlantı hatası"):
            client.connect()


def test_context_manager():
    fake_mod, fake_ib = _mock_ib_insync()
    with patch.dict(sys.modules, {"ib_insync": fake_mod}):
        with IBKRClient() as client:
            assert client.is_connected
        fake_ib.disconnect.assert_called_once()


# ---- Account summary ----

def test_account_summary_parses_tags():
    fake_mod, fake_ib = _mock_ib_insync()

    def make_tag(account, tag, value):
        t = MagicMock()
        t.account = account
        t.tag = tag
        t.value = value
        return t

    fake_ib.accountSummary.return_value = [
        make_tag("DU123", "NetLiquidation", "50000"),
        make_tag("DU123", "TotalCashValue", "10000"),
        make_tag("DU123", "BuyingPower", "40000"),
        make_tag("DU123", "GrossPositionValue", "40000"),
    ]
    with patch.dict(sys.modules, {"ib_insync": fake_mod}):
        with IBKRClient() as client:
            summary = client.get_account_summary()
    assert summary.account_id == "DU123"
    assert summary.net_liquidation == 50000
    assert summary.cash_balance == 10000
    assert summary.buying_power == 40000


def test_account_summary_requires_connection():
    client = IBKRClient()
    with pytest.raises(RuntimeError, match="Connected"):
        client.get_account_summary()


# ---- Positions ----

def test_positions_parse():
    fake_mod, fake_ib = _mock_ib_insync()
    pos1 = MagicMock()
    pos1.contract.symbol = "AAPL"
    pos1.position = 10
    pos1.avgCost = 150.0
    pos1.marketPrice = 180.0
    pos1.marketValue = 1800.0
    pos1.unrealizedPNL = 300.0
    fake_ib.positions.return_value = [pos1]

    with patch.dict(sys.modules, {"ib_insync": fake_mod}):
        with IBKRClient() as client:
            positions = client.get_positions()
    assert len(positions) == 1
    assert positions[0].symbol == "AAPL"
    assert positions[0].shares == 10
    assert positions[0].average_cost == 150.0
    assert positions[0].unrealized_pnl == 300.0


# ---- Order placement ----

def test_place_market_order_dry_run_default():
    """Default dry_run=True — gerçek order SUBMIT ETMEZ."""
    fake_mod, fake_ib = _mock_ib_insync()
    with patch.dict(sys.modules, {"ib_insync": fake_mod}):
        with IBKRClient() as client:
            result = client.place_market_order("AAPL", 10, "BUY")
    assert result.dry_run is True
    assert result.status == "dry_run"
    assert result.order_id is None
    # Gerçek placeOrder çağrılmadı
    fake_ib.placeOrder.assert_not_called()


def test_place_market_order_submits_when_dry_run_false():
    fake_mod, fake_ib = _mock_ib_insync()
    trade = MagicMock()
    trade.order.orderId = 42
    fake_ib.placeOrder.return_value = trade
    with patch.dict(sys.modules, {"ib_insync": fake_mod}):
        with IBKRClient() as client:
            result = client.place_market_order("AAPL", 10, "BUY", dry_run=False)
    assert result.dry_run is False
    assert result.status == "submitted"
    assert result.order_id == 42
    fake_ib.placeOrder.assert_called_once()


def test_place_market_order_invalid_action():
    client = IBKRClient()
    with pytest.raises(ValueError, match="BUY or SELL"):
        client.place_market_order("AAPL", 10, "PANIC")


def test_place_market_order_negative_shares():
    client = IBKRClient()
    with pytest.raises(ValueError, match="shares"):
        client.place_market_order("AAPL", -5, "BUY")


def test_place_market_order_error_returns_result():
    fake_mod, fake_ib = _mock_ib_insync()
    fake_ib.placeOrder.side_effect = RuntimeError("market closed")
    with patch.dict(sys.modules, {"ib_insync": fake_mod}):
        with IBKRClient() as client:
            result = client.place_market_order("AAPL", 10, "BUY", dry_run=False)
    assert result.status == "error"
    assert "market closed" in (result.error or "")


def test_live_port_warns_when_submitting(caplog):
    """Paper olmayan portta dry_run=False → warning."""
    fake_mod, fake_ib = _mock_ib_insync()
    trade = MagicMock()
    trade.order.orderId = 99
    fake_ib.placeOrder.return_value = trade
    with patch.dict(sys.modules, {"ib_insync": fake_mod}):
        import logging as _log
        with IBKRClient(IBKRConfig(port=DEFAULT_LIVE_PORT_TWS)) as client:
            with caplog.at_level(_log.WARNING, logger="vi.broker.ibkr"):
                client.place_market_order("AAPL", 10, "BUY", dry_run=False)
    assert any("LIVE PORT" in r.message for r in caplog.records)


# ---- Audit integration ----

def _temp_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def test_audited_order_logs_decision():
    conn = _temp_db()
    fake_mod, fake_ib = _mock_ib_insync()
    with patch.dict(sys.modules, {"ib_insync": fake_mod}):
        with IBKRClient() as client:
            result = place_market_order_audited(
                conn, client,
                ticker="AAPL", shares=10, action="BUY",
                rationale="Thesis approved, constraints clean",
            )
    assert result.dry_run is True

    # Decision log'da kayıt var mı
    rows = conn.execute(
        "SELECT ticker, decision, rationale FROM decision_logs"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0]["ticker"] == "AAPL"
    assert rows[0]["decision"] == "opened"


def test_audited_sell_maps_to_closed():
    conn = _temp_db()
    fake_mod, fake_ib = _mock_ib_insync()
    with patch.dict(sys.modules, {"ib_insync": fake_mod}):
        with IBKRClient() as client:
            place_market_order_audited(
                conn, client,
                ticker="AAPL", shares=10, action="SELL",
                rationale="Fair value reached",
            )
    row = conn.execute(
        "SELECT decision FROM decision_logs WHERE ticker='AAPL'"
    ).fetchone()
    assert row["decision"] == "closed"


def test_audited_order_records_error_in_summary():
    conn = _temp_db()
    fake_mod, fake_ib = _mock_ib_insync()
    fake_ib.placeOrder.side_effect = RuntimeError("rate limit")
    with patch.dict(sys.modules, {"ib_insync": fake_mod}):
        with IBKRClient() as client:
            result = place_market_order_audited(
                conn, client,
                ticker="X", shares=5, action="BUY",
                rationale="test", dry_run=False,
            )
    assert result.status == "error"
    row = conn.execute(
        "SELECT summary FROM decision_logs WHERE ticker='X'"
    ).fetchone()
    import json as _json
    summary = _json.loads(row["summary"])
    assert summary["status"] == "error"
    assert "rate limit" in summary.get("error", "")
