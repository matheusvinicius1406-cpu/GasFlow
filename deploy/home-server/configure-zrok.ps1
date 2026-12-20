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
        $environmentFiles = @(
            (Join-Path $env:USERPROFILE ".zrok\environment.json"),
            "C:\Users\mathe\.zrok\environment.json",
            "C:\Users\marcos_gas\.zrok\environment.json"
        )
        if (-not ($environmentFiles | Where-Object { Test-Path $_ })) {
            Write-Output "ZROK_STATUS=DISABLED_OR_NOT_CONFIGURED"
            exit 0
        }
        Write-Output "ZROK_STATUS=ENVIRONMENT_PRESENT"
        exit 0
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
