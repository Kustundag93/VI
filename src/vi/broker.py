"""IBKR paper trading — ib_insync sync wrapper + audited order helper.

External dep (opsiyonel): pip install ib_insync. Lazy import — modül kendi
başına ib_insync olmadan importable.

Prerequisites:
  1. IB TWS veya Gateway kurulu
  2. Paper trading hesabı
  3. Settings → API → Enable ActiveX and Socket Clients
  4. Paper port (TWS 7497 / Gateway 4002) trusted IP listesinde

Safety: port 7497 (TWS paper) + dry_run=True default; live port → warning log.
"""
from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Optional

log = logging.getLogger(__name__)


# IB default portları (Paper Trading ayrı)
DEFAULT_PAPER_PORT_TWS: int = 7497
DEFAULT_PAPER_PORT_GATEWAY: int = 4002
DEFAULT_LIVE_PORT_TWS: int = 7496
DEFAULT_LIVE_PORT_GATEWAY: int = 4001

_PAPER_PORTS: frozenset[int] = frozenset({
    DEFAULT_PAPER_PORT_TWS, DEFAULT_PAPER_PORT_GATEWAY,
})


@dataclass
class IBKRConfig:
    host: str = "127.0.0.1"
    port: int = DEFAULT_PAPER_PORT_TWS
    client_id: int = 1
    timeout_sec: float = 10.0

    def is_paper(self) -> bool:
        return self.port in _PAPER_PORTS


@dataclass(frozen=True)
class IBKRAccountSummary:
    account_id: str
    net_liquidation: Optional[float]
    cash_balance: Optional[float]
    buying_power: Optional[float]
    total_positions_value: Optional[float]


@dataclass(frozen=True)
class IBKRPosition:
    symbol: str
    shares: float
    average_cost: float
    market_price: Optional[float]
    market_value: Optional[float]
    unrealized_pnl: Optional[float]


@dataclass(frozen=True)
class OrderResult:
    dry_run: bool
    ticker: str
    action: str                  # 'BUY' | 'SELL'
    shares: float
    order_id: Optional[int]
    status: str                  # 'submitted' | 'dry_run' | 'error'
    error: Optional[str] = None


def _import_ib_insync():
    """Lazy import — ib_insync olmadan modül importable.

    Python 3.10+ (özellikle 3.14): `asyncio.get_event_loop()` artık otomatik
    loop yaratmıyor; eventkit (ib_insync bağımlılığı) bunu top-level import'ta
    çağırıyor. Import öncesi manuel loop yaratıp atıyoruz.
    """
    import asyncio
    try:
        asyncio.get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())

    try:
        import ib_insync
    except ImportError as e:
        raise ImportError(
            "ib_insync kurulu değil. IBKR entegrasyonu için: "
            "`pip install ib_insync`. Kurulum sonrası TWS/Gateway'i başlat "
            "ve API ayarlarından Socket Clients'ı enable et."
        ) from e
    return ib_insync


class IBKRClient:
    """Thin sync wrapper over ib_insync.IB."""

    def __init__(self, config: Optional[IBKRConfig] = None):
        self.config = config or IBKRConfig()
        self._ib = None   # ib_insync.IB instance (lazy)
        self._connected = False

    # --- Connection lifecycle --------------------------------------------

    def connect(self) -> None:
        """TWS/Gateway'e bağlan. Bağlantı hatasında ConnectionError."""
        ib_insync = _import_ib_insync()
        if self._ib is None:
            self._ib = ib_insync.IB()
        try:
            self._ib.connect(
                self.config.host, self.config.port, self.config.client_id,
                timeout=self.config.timeout_sec,
            )
            self._connected = True
            if not self.config.is_paper():
                log.warning(
                    "LIVE TRADING PORT DETECTED (port=%d). Paper portlar: %s",
                    self.config.port, sorted(_PAPER_PORTS),
                )
        except Exception as e:
            raise ConnectionError(
                f"IBKR bağlantı hatası ({self.config.host}:{self.config.port}). "
                f"TWS/Gateway çalışıyor mu? API Socket Clients enable mi? "
                f"Orijinal hata: {e}"
            ) from e

    def disconnect(self) -> None:
        if self._ib is not None and self._connected:
            try:
                self._ib.disconnect()
            except Exception:   # noqa: BLE001
                pass
            self._connected = False

    def __enter__(self) -> "IBKRClient":
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.disconnect()

    @property
    def is_connected(self) -> bool:
        return self._connected and self._ib is not None and self._ib.isConnected()

    # --- Queries ---------------------------------------------------------

    def get_account_summary(self) -> IBKRAccountSummary:
        """ib_insync.IB.accountSummary() → parse tags."""
        if not self.is_connected:
            raise RuntimeError("Connected değil. Önce connect() çağır.")
        tags = self._ib.accountSummary()

        def _get(tag: str) -> Optional[float]:
            for t in tags:
                if t.tag == tag:
                    try:
                        return float(t.value)
                    except (TypeError, ValueError):
                        return None
            return None

        account_id = ""
        if tags:
            account_id = tags[0].account or ""

        return IBKRAccountSummary(
            account_id=account_id,
            net_liquidation=_get("NetLiquidation"),
            cash_balance=_get("TotalCashValue"),
            buying_power=_get("BuyingPower"),
            total_positions_value=_get("GrossPositionValue"),
        )

    def get_positions(self) -> list[IBKRPosition]:
        if not self.is_connected:
            raise RuntimeError("Connected değil.")
        ib_positions = self._ib.positions()
        out: list[IBKRPosition] = []
        for p in ib_positions:
            out.append(IBKRPosition(
                symbol=p.contract.symbol,
                shares=float(p.position),
                average_cost=float(p.avgCost),
                market_price=getattr(p, "marketPrice", None),
                market_value=getattr(p, "marketValue", None),
                unrealized_pnl=getattr(p, "unrealizedPNL", None),
            ))
        return out

    # --- Order placement -------------------------------------------------

    def place_market_order(
        self,
        ticker: str,
        shares: float,
        action: str,
        *,
        dry_run: bool = True,
        exchange: str = "SMART",
        currency: str = "USD",
    ) -> OrderResult:
        """Market order gönder veya dry-run raporla.

        dry_run=True (default): gerçek order YAPMAZ, sadece OrderResult döner.
        dry_run=False: gerçek placeOrder (paper ise paper, live ise live!).
        """
        if action not in ("BUY", "SELL"):
            raise ValueError(f"action must be BUY or SELL, got {action!r}")
        if shares <= 0:
            raise ValueError(f"shares > 0 olmalı, got {shares}")
        ticker = ticker.upper()

        if dry_run:
            return OrderResult(
                dry_run=True, ticker=ticker, action=action, shares=shares,
                order_id=None, status="dry_run",
            )

        if not self.is_connected:
            raise RuntimeError("Connected değil — order gönderilemez.")

        if not self.config.is_paper():
            log.warning(
                "%s %d %s → LIVE PORT %d (GERÇEK PARA). dry_run=False verildi.",
                action, shares, ticker, self.config.port,
            )

        ib_insync = _import_ib_insync()
        contract = ib_insync.Stock(ticker, exchange, currency)
        order = ib_insync.MarketOrder(action, shares)
        try:
            trade = self._ib.placeOrder(contract, order)
            order_id = trade.order.orderId if hasattr(trade, "order") else None
            return OrderResult(
                dry_run=False, ticker=ticker, action=action, shares=shares,
                order_id=order_id, status="submitted",
            )
        except Exception as e:   # noqa: BLE001
            return OrderResult(
                dry_run=False, ticker=ticker, action=action, shares=shares,
                order_id=None, status="error", error=str(e)[:200],
            )


# --- Audit-integrated wrapper --------------------------------------------

def place_market_order_audited(
    conn: sqlite3.Connection,
    client: IBKRClient,
    *,
    ticker: str,
    shares: float,
    action: str,
    rationale: str,
    layer_reached: str = "checklist",
    dry_run: bool = True,
    thesis_id: Optional[int] = None,
) -> OrderResult:
    """Order + decision_logs'a denetim kaydı. Her durumda logger (dry_run dahil).

    Spec Part VI "düzenli kayıt": her karar izlenir.
    """
    from vi.audit import log_decision

    result = client.place_market_order(ticker, shares, action, dry_run=dry_run)

    decision = {
        "BUY": "opened",
        "SELL": "closed",
    }[action]

    summary = {
        "action": action,
        "shares": shares,
        "order_id": result.order_id,
        "status": result.status,
        "dry_run": result.dry_run,
        "is_paper_port": client.config.is_paper(),
    }
    if result.error:
        summary["error"] = result.error

    log_decision(
        conn,
        ticker=ticker,
        decision=decision,
        layer_reached=layer_reached,
        thesis_id=thesis_id,
        rationale=rationale,
        summary=summary,
    )
    return result
