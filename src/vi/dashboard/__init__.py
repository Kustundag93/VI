"""Monitoring HTML dashboard — static, self-contained, no JS.

Agent `render_dashboard()` çağırır; HTML string dönerler. Opsiyonel olarak
diske yazılır. Browser'da açılır.

Kullanım:
    from vi.dashboard import render_dashboard
    html = render_dashboard(conn, output_path=Path("data/reports/dash.html"))
"""
from vi.dashboard.html import render_dashboard

__all__ = ["render_dashboard"]
