"""IBKR paper trading integration.

External dependency: `ib_insync` (opsiyonel, broker kullanılacaksa kur:
`pip install ib_insync`). Lazy import — vi.broker modülünün importu ib_insync
gerektirmez; bağlantıda hata verirse açık mesaj.

Prerequisites (kullanıcı tarafında):
  1. IB TWS veya Gateway kurulu (Interactive Brokers masaüstü uygulaması)
  2. Paper trading hesabı açılmış
  3. API ayarları: Settings → API → Enable ActiveX and Socket Clients
  4. Paper port (default 7497 TWS, 4002 Gateway) trusted IP listesinde

Kullanım:
    from vi.broker import IBKRClient, IBKRConfig

    with IBKRClient() as client:
        summary = client.get_account_summary()
        # Paper order (dry-run default)
        result = client.place_market_order("AAPL", shares=10, action="BUY")
        # Real submission (user bilinçli kullanır)
        result = client.place_market_order("AAPL", 10, "BUY", dry_run=False)

Safety defaults:
  - port: 7497 (TWS paper)
  - dry_run=True: order submission bayrağı
  - Live port detection → warning log
"""
from vi.broker.ibkr import (
    DEFAULT_LIVE_PORT_GATEWAY, DEFAULT_LIVE_PORT_TWS,
    DEFAULT_PAPER_PORT_GATEWAY, DEFAULT_PAPER_PORT_TWS,
    IBKRAccountSummary, IBKRClient, IBKRConfig,
    IBKRPosition, OrderResult,
    place_market_order_audited,
)

__all__ = [
    "DEFAULT_LIVE_PORT_GATEWAY",
    "DEFAULT_LIVE_PORT_TWS",
    "DEFAULT_PAPER_PORT_GATEWAY",
    "DEFAULT_PAPER_PORT_TWS",
    "IBKRAccountSummary",
    "IBKRClient",
    "IBKRConfig",
    "IBKRPosition",
    "OrderResult",
    "place_market_order_audited",
]
