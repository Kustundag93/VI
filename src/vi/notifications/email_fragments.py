"""Email HTML parçaları — scripts arasında paylaşılan küçük template'ler.

CSS sınıfları (.agent-warn .head .body) her scripting tarafında hâlâ inline
tanımlı; buradaki fonksiyonlar yalnızca HTML yapısını verir. CSS konsolidasyonu
ayrı adım (bkz. refactor plan §D3).
"""
from __future__ import annotations


_AGENT_WARN_PROPOSAL = (
    "Aşağıdaki thesis, moat ve Kelly değerlendirmeleri <b>Claude'un otomatik "
    "ön önerileridir</b>. Onayladığında IBKR <b>paper hesabına</b> order "
    "gönderilir (gerçek para değil; süreç test ediliyor). Her karar "
    "<b>decision_logs</b>'a düşer."
)

_AGENT_WARN_ANALYSIS = (
    "Aşağıdaki thesis, moat, pre-mortem ve Kelly değerlendirmeleri "
    "<b>Claude'un otomatik ön önerileridir</b> — başlangıç noktası. Kendi "
    "değerlendirmeni yapmadan pozisyon açma. Thesis'i finalize etmek için "
    "<b>manuel Claude Code oturumu</b> gerekir (bkz. USAGE.md Bölüm 3). "
    "Son karar senin."
)


def render_agent_warning(tone: str = "proposal") -> str:
    """⚠️ Agent uyarı bloğu. tone: 'proposal' (onay) | 'analysis' (sadece rapor)."""
    if tone == "proposal":
        head = "⚠️ Agent önerisi — nihai karar senin"
        body = _AGENT_WARN_PROPOSAL
    elif tone == "analysis":
        head = "⚠️ Agent önerisi — nihai karar değil"
        body = _AGENT_WARN_ANALYSIS
    else:
        raise ValueError(f"tone must be 'proposal' or 'analysis', got {tone!r}")
    return f"""
    <div class="agent-warn">
      <div class="head">{head}</div>
      <p class="body">{body}</p>
    </div>"""
