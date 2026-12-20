param(
    [Parameter(Mandatory = $false)]
    [ValidateSet("enable", "status")]
    [string]$Action = "status",

    [string]$TokenFile = "C:\etc\gasflow\zrok-enable-token"
)

$ErrorActionPreference = "Stop"
$zrok = "C:\ProgramData\GasFlow\bin\zrok.exe"
if (-not (Test-Path $zrok)) {
    throw "zrok não está instalado em $zrok"
}

switch ($Action) {
    "status" {
        & $zrok status
        exit $LASTEXITCODE
    }
    "enable" {
        if (-not (Test-Path $TokenFile)) {
            throw "Token zrok ausente em $TokenFile"
        }
        $token = (Get-Content $TokenFile -Raw).Trim()
        if (-not $token) {
            throw "Token zrok vazio"
        }
        & $zrok enable $token --headless
        exit $LASTEXITCODE
    }
}
