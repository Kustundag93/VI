$npmPath = "$env:APPDATA\npm"
$userPath = [Environment]::GetEnvironmentVariable("PATH", "User")
if ($userPath -notlike "*$npmPath*") {
    [Environment]::SetEnvironmentVariable("PATH", $userPath + ";$npmPath", "User")
    Write-Host "Eklendi: $npmPath"
} else {
    Write-Host "Zaten var: $npmPath"
}
