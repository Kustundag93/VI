"""Gmail Inbox'ını tara — 'EVET <TICKER>' / 'HAYIR <TICKER>' replyleri yakalayıp
pending_approvals'a uygula, gerekliyse IBKR order gönder.

Akış:
    1. Inbox'tan son 7 gün içindeki VI reply'ları tara
    2. Her reply için:
       - ticker + decision eşleşmesi → pending_approvals[status='pending']
       - EVET → open_position + place_market_order_audited (dry_run=False)
       - HAYIR → status='rejected'
    3. İşlem sonrası confirmation email gönder

Kullanım:
    python scripts/check_inbox_approvals.py              # normal (dry-run order)
    python scripts/check_inbox_approvals.py --live       # gerçek paper order
    python scripts/check_inbox_approvals.py --no-email   # test: confirmation gönderme

Scheduler: VI_ApprovalCheck saatlik çalıştırır.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.db.connection import connect                     # noqa: E402
from vi.notifications.inbox import scan_approval_replies  # noqa: E402

log = logging.getLogger(__name__)


def _find_pending(conn, ticker: str) -> Optional[dict]:
    """En son pending approval'ı dön (ticker için)."""
    row = conn.execute(
        """SELECT approval_id, proposed_shares, proposed_price, proposed_dollar,
                  proposal_json, conviction, risk, kelly_pct
           FROM pending_approvals
           WHERE ticker = ? AND status = 'pending'
           ORDER BY created_at DESC LIMIT 1""",
        (ticker,),
    ).fetchone()
    if row is None:
        return None
    return dict(row)


def _mark_approval(conn, approval_id: int, *, status: str,
                   position_id: Optional[int] = None) -> None:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute(
        """UPDATE pending_approvals
           SET status = ?, responded_at = ?, response_source = 'gmail',
               executed_position_id = COALESCE(?, executed_position_id)
           WHERE approval_id = ?""",
        (status, now, position_id, approval_id),
    )
    conn.commit()


def _send_confirmation(ticker: str, decision: str,
                       *, extra: str = "", proposal: Optional[dict] = None) -> None:
    try:
        from vi.notifications import send_email
        if decision == "EVET":
            subject = f"[VI] ✓ {ticker} pozisyonu açıldı (paper)"
        elif decision == "HAYIR":
            subject = f"[VI] ✗ {ticker} teklifi reddedildi"
        else:
            subject = f"[VI] {ticker} — {decision}"

        body_lines = [
            f"<h2>{subject}</h2>",
            f"<p>{extra}</p>" if extra else "",
        ]
        if proposal:
            shares = proposal.get("proposed_shares", 0)
            price = proposal.get("proposed_price", 0)
            dolar = proposal.get("proposed_dollar", 0)
            body_lines.append(
                f"<p>Teklif: <b>{shares}</b> adet @ <b>${price:.2f}</b> = <b>${dolar:,.0f}</b></p>"
            )
        body_lines.append(
            '<p style="color:#666;font-size:13px;">Otomatik mesaj — VI agent tarafından gönderildi.</p>'
        )
        send_email(subject=subject, body="".join(body_lines), html=True)
        log.info("  confirmation email: %s", subject)
    except Exception as e:       # noqa: BLE001
        log.warning("  confirmation email başarısız: %s", e)


def _open_and_submit(conn, approval: dict, proposal_full: dict,
                     *, live: bool = False) -> Optional[int]:
    """Pozisyonu aç + IBKR order gönder. position_id dön (veya None)."""
    from vi.thesis import PremortemScenario, Thesis, save_thesis
    from vi.catalyst import Catalyst, save_catalyst
    from vi.portfolio import open_position

    ticker = proposal_full["ticker"]
    today = datetime.now(timezone.utc).date().isoformat()

    # 1) Catalyst kaydet
    cat = proposal_full.get("catalyst", {})
    catalyst_id = None
    try:
        c = Catalyst(
            ticker=ticker,
            catalyst_type=cat.get("tip", "secular_trend_shift"),
            description=cat.get("aciklama", "Agent auto-proposal"),
            expected_timeline_months=int(cat.get("timeline_ay", 18)),
            value_realization_mechanism=cat.get("aciklama", "agent"),
            probability=float(cat.get("olasilik", 0.5)),
            invalidation_conditions=(proposal_full.get("invalidation", ["n/a"]) or ["n/a"])[0],
            status="active",
            created_date=today,
        )
        catalyst_id = save_catalyst(conn, c)
    except Exception as e:       # noqa: BLE001
        log.warning("  catalyst save başarısız: %s", e)

    # 2) Thesis kaydet
    thesis_text = proposal_full.get("thesis", {})
    pm_raw = proposal_full.get("pre_mortem", [])
    pm_list: list[PremortemScenario] = []
    for item in pm_raw:
        try:
            pm_list.append(PremortemScenario(
                description=str(item.get("senaryo", "n/a")),
                probability=float(item.get("olasilik", 0.1)),
                expected_loss_pct=float(item.get("kayip_pct", 0.4)),
            ))
        except Exception:
            continue

    inv = proposal_full.get("invalidation", [])
    if not inv:
        inv = ["Agent invalidation not provided — manuel review gerekli"]

    tid = None
    try:
        t = Thesis(
            ticker=ticker,
            created_date=today,
            market_view=thesis_text.get("piyasa", ""),
            own_view=thesis_text.get("kendi_gorusum", ""),
            divergence_reason=thesis_text.get("fark_nedeni", ""),
            invalidation_criteria=list(inv),
            conviction_score=int(approval["conviction"] or 3),
            risk_score=int(approval["risk"] or 3),
            premortem_scenarios=pm_list,
            catalyst_ids=[catalyst_id] if catalyst_id else [],
            moat_tier=proposal_full.get("moat_tier"),
            management_tier="good",    # agent mgmt eval'ı yok; conservative default
            dcf_per_share=None,        # opsiyonel; snapshot'a çeviriyoruz sonra
            relative_per_share=None,
            pessimistic_floor=None,
            spot_at_creation=approval.get("proposed_price"),
            status="complete",
            assessed_by="claude_headless_auto",
            notes=proposal_full.get("rationale_tr", "")[:500],
        )
        tid = save_thesis(conn, t)
    except Exception as e:      # noqa: BLE001
        log.exception("  thesis save başarısız: %s", e)
        return None

    # 3) Pozisyon aç
    shares = int(approval["proposed_shares"] or 0)
    price = float(approval["proposed_price"] or 0)
    if shares <= 0 or price <= 0:
        log.warning("  shares/price geçersiz, açma iptal")
        return None
    try:
        pid = open_position(
            conn, ticker=ticker, thesis_id=tid,
            entry_date=today, entry_price=price, shares=shares,
            notes="auto-approved via email reply",
        )
    except Exception as e:      # noqa: BLE001
        log.exception("  open_position başarısız: %s", e)
        return None

    # 4) IBKR order (dry_run veya live)
    from vi.broker import IBKRClient, IBKRConfig, place_market_order_audited
    try:
        with IBKRClient(IBKRConfig()) as client:
            res = place_market_order_audited(
                conn, client,
                ticker=ticker, shares=shares, action="BUY",
                rationale="Email-approved auto proposal",
                thesis_id=tid,
                dry_run=not live,
            )
            log.info("  IBKR order: %s (dry_run=%s)", res.status, res.dry_run)
    except Exception as e:      # noqa: BLE001
        log.warning("  IBKR order başarısız: %s — pozisyon DB'de, order elle submit et", e)

    return pid


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--hours", type=int, default=168,
                   help="Kaç saat öncesine kadar mail taransın (default 168 = 7 gün)")
    p.add_argument("--live", action="store_true",
                   help="IBKR order'ı dry_run=False ile submit et (gerçek paper order)")
    p.add_argument("--no-email", action="store_true")
    p.add_argument("--mark-seen", action="store_true",
                   help="İşlenen mailleri \\Seen flag ile işaretle")
    args = p.parse_args()

    log.info("Inbox taranıyor (son %d saat)...", args.hours)
    replies = scan_approval_replies(hours_back=args.hours, mark_seen=args.mark_seen)
    log.info("Bulunan reply sayısı: %d", len(replies))
    if not replies:
        return 0

    conn = connect()
    processed = 0
    for r in replies:
        log.info("%s %s (subject: %s)", r.decision, r.ticker, r.subject[:60])
        approval = _find_pending(conn, r.ticker)
        if approval is None:
            log.info("  Pending approval yok — skip.")
            continue

        proposal_full = json.loads(approval["proposal_json"])
        if r.decision == "HAYIR":
            _mark_approval(conn, approval["approval_id"], status="rejected")
            if not args.no_email:
                _send_confirmation(
                    r.ticker, "HAYIR",
                    extra="Teklif reddedildi, pozisyon açılmadı.",
                    proposal=approval,
                )
            processed += 1
            continue

        if r.decision == "EVET":
            pid = _open_and_submit(conn, approval, proposal_full, live=args.live)
            if pid:
                _mark_approval(conn, approval["approval_id"],
                               status="executed", position_id=pid)
                if not args.no_email:
                    mode = "LIVE paper" if args.live else "DRY-RUN"
                    _send_confirmation(
                        r.ticker, "EVET",
                        extra=f"Pozisyon açıldı ({mode}). Position ID: {pid}",
                        proposal=approval,
                    )
                processed += 1
            else:
                _mark_approval(conn, approval["approval_id"], status="pending")
                log.warning("  %s: açma başarısız, pending kaldı", r.ticker)

    conn.close()
    log.info("=== İşlenen: %d / %d reply ===", processed, len(replies))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
