<#
.SYNOPSIS
  VI Value Investment Agent için Windows zamanlayıcı kurulumu/kaldırılması.

.DESCRIPTION
  `schtasks.exe` üzerinden 3 adet named task register eder:
    - VI_Weekly     → Pazartesi 09:00 local  (weekly refresh)
    - VI_Daily      → Her gün 12:00 local    (daily refresh)
    - VI_Damodaran  → 15 Ocak 09:00 local    (yıllık Damodaran refresh)

  Saatler local time (Europe/Istanbul = UTC+3 varsayımı ile spec Bölüm 11.1
  UTC takvimine uyumlu: weekly 06 UTC = 09 TR, daily 09 UTC = 12 TR).

  Tasklar kullanıcı seviyesinde kaydedilir — admin gerekmez. /F flag ile
  idempotent: aynı ad varsa overwrite.

.PARAMETER Action
  install   (default) — 3 task'i register eder
  uninstall           — 3 task'i kaldırır
  status              — Mevcut task durumunu gösterir

.PARAMETER ProjectRoot
  VI repo kök dizini. Default = script'in bulunduğu scripts\'in üst dizini.

.EXAMPLE
  # Kurulum
  .\scripts\setup_schedule.ps1

.EXAMPLE
  # Durum kontrolü
  .\scripts\setup_schedule.ps1 -Action status

.EXAMPLE
  # Kaldırma
  .\scripts\setup_schedule.ps1 -Action uninstall
#>
[CmdletBinding()]
param(
    [ValidateSet("install", "uninstall", "status")]
    [string]$Action = "install",

    [string]$ProjectRoot = ""
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    if ($PSScriptRoot) {
        $ProjectRoot = Split-Path -Parent $PSScriptRoot
    } else {
        # Pipeline'dan (e.g. -File kullanmadan) çağrılmışsa fallback
        $ProjectRoot = (Get-Location).Path
    }
}

$python  = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$script  = Join-Path $ProjectRoot "scripts\run_scheduled.py"
$reportScript = Join-Path $ProjectRoot "scripts\weekly_report.py"

$taskDef = @(
    @{
        Name     = "VI_Weekly"
        Script   = $script
        Args     = "weekly --email-on-issues"
        Schedule = "/SC WEEKLY /D MON /ST 09:00"
        Descr    = "S&P 500 weekly refresh (universe + fundamentals + prices + metrics + stages)"
    },
    @{
        Name     = "VI_Daily"
        Script   = $script
        Args     = "daily --email-on-issues"
        Schedule = "/SC DAILY /ST 12:00"
        Descr    = "Daily refresh (FRED macro + yfinance incremental prices)"
    },
    @{
        Name     = "VI_Damodaran"
        Script   = $script
        Args     = "damodaran --email-on-issues"
        Schedule = "/SC MONTHLY /M JAN /D 15 /ST 09:00"
        Descr    = "Yearly Damodaran dataset refresh (15 January)"
    },
    @{
        Name     = "VI_WeeklyReport"
        Script   = $reportScript
        Args     = "--email --no-open"
        Schedule = "/SC WEEKLY /D MON /ST 09:15"
        Descr    = "Pazartesi 09:15: haftalik Layer 1 tarama raporunu email ile gonder"
    },
    @{
        Name     = "VI_DeepDive"
        Script   = (Join-Path $ProjectRoot "scripts\deep_dive_email.py")
        Args     = ""
        Schedule = "/SC WEEKLY /D MON /ST 09:30"
        Descr    = "Pazartesi 09:30: quality-gate'i gecen adaylar icin Claude headless thesis analizi + email"
    },
    @{
        Name     = "VI_Propose"
        Script   = (Join-Path $ProjectRoot "scripts\propose_positions.py")
        Args     = ""
        Schedule = "/SC WEEKLY /D MON /ST 09:45"
        Descr    = "Pazartesi 09:45: otonom pozisyon onerisi + onay emaili (EVET/HAYIR reply bekle)"
    }
    # NOT: ApprovalCheck scheduler olarak kaldirildi — kullanici reply sonrasi
    # Claude Code oturumunda manuel tetikler:
    #   python scripts/check_inbox_approvals.py --live
)

function Test-Paths {
    if (-not (Test-Path $python)) {
        throw "Python interpreter bulunamadı: $python`nÖnce .venv kur: python -m venv .venv"
    }
    foreach ($t in $taskDef) {
        if (-not (Test-Path $t.Script)) {
            throw "Script bulunamadı: $($t.Script)"
        }
    }
}

function Install-Tasks {
    Test-Paths
    foreach ($t in $taskDef) {
        $cmd = "`"$python`" `"$($t.Script)`" $($t.Args)"
        $schtasksArgs = @(
            "/Create", "/TN", $t.Name,
            "/TR", $cmd
        ) + ($t.Schedule -split " ") + @("/F")
        Write-Host "Installing $($t.Name) ..."
        & schtasks @schtasksArgs | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "schtasks /Create $($t.Name) exit=$LASTEXITCODE"
        }
    }
    Write-Host ""
    Show-Status
}

function Uninstall-Tasks {
    foreach ($t in $taskDef) {
        Write-Host "Removing $($t.Name) ..."
        & schtasks /Delete /TN $t.Name /F 2>&1 | Out-Null
    }
    Write-Host "Done."
}

function Show-Status {
    foreach ($t in $taskDef) {
        # schtasks stderr'i ErrorActionPreference ile ilgilenmez — try/catch yeterli değil;
        # komutu ayrı bir scope'ta çalıştır ve stderr'i yut.
        $prev = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        $out = (& schtasks /Query /TN $t.Name /FO LIST 2>&1 | Out-String)
        $code = $LASTEXITCODE
        $ErrorActionPreference = $prev

        if ($code -eq 0 -and $out) {
            $nextLine   = ($out -split "`n") | Where-Object { $_ -match "Next Run Time:" } | Select-Object -First 1
            $statusLine = ($out -split "`n") | Where-Object { $_ -match "Status:" }        | Select-Object -First 1
            $next   = if ($nextLine)   { $nextLine.Trim() }   else { "" }
            $status = if ($statusLine) { $statusLine.Trim() } else { "" }
            Write-Host "[$($t.Name)]  $status  |  $next"
        } else {
            Write-Host "[$($t.Name)]  NOT REGISTERED"
        }
    }
}

switch ($Action) {
    "install"   { Install-Tasks }
    "uninstall" { Uninstall-Tasks }
    "status"    { Show-Status }
}
