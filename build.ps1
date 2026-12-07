# Builds the signed app using the keystore and pass.env in the project folder.
$key = "$PSScriptRoot\wordretrieval.jks"
$envFile = "$PSScriptRoot\pass.env"

if (-not (Test-Path $key)) { Write-Error "Keystore not found: $key"; exit 1 }
if (-not (Test-Path $envFile)) { Write-Error "Env file not found: $envFile"; exit 1 }

# Read the first non-empty line from pass.env
$line = Get-Content $envFile | Where-Object { $_.Trim() -ne '' -and $_ -notmatch '^\s*#' } | Select-Object -First 1

if ($line -match '=') {
    # Extract only the value after the first '='
    $env:FLET_ANDROID_SIGNING_KEY_STORE_PASSWORD = ($line -split '=', 2)[1].Trim().Trim('"').Trim("'")
} else {
    $env:FLET_ANDROID_SIGNING_KEY_STORE_PASSWORD = $line.Trim().Trim('"').Trim("'")
}

try {
    .venv\Scripts\flet build apk --arch arm64-v8a --python-version 3.12 `
        --android-signing-key-store $key --android-signing-key-alias upload
} finally {
    Remove-Item Env:FLET_ANDROID_SIGNING_KEY_STORE_PASSWORD -ErrorAction SilentlyContinue
}
