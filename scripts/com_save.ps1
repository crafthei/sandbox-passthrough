# Run this script inside the sandbox (inject it with Start.exe).
# Saved=$false forces a real save; opening and saving without edits may be a no-op.
# -ProgId selects the COM server; it must be registered inside the box.
param(
    [Parameter(Mandatory = $true)][string]$Path,
    [string]$ProgId = "Word.Application",
    [switch]$Visible
)

$ErrorActionPreference = "Stop"
$log = Join-Path $env:TEMP "com_save.log"
$app = $null

try {
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "file not found: $Path"
    }
    $app = New-Object -ComObject $ProgId
    if ($app.Documents.Count -gt 0) {
        throw "the COM server already has documents; refusing to attach or quit"
    }
    $app.Visible = [bool]$Visible
    $doc = $app.Documents.Open($Path)
    $doc.Saved = $false
    $doc.Save()
    $doc.Close()
    if ($app.Documents.Count -eq 0) {
        $app.Quit()
    }
    "ok: $Path" | Out-File -FilePath $log -Encoding utf8
    Write-Output "ok: $Path"
}
catch {
    "error: $($_.Exception.Message)" | Out-File -FilePath $log -Encoding utf8
    Write-Output "error: $($_.Exception.Message)"
    exit 1
}
finally {
    if ($null -ne $app) {
        try { [System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) | Out-Null } catch { }
    }
}