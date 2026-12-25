$ErrorActionPreference = "Stop"
$state = Join-Path $env:RUNNER_TEMP 'HiddenOasisWindowsRoleGroupProof'
$data = Join-Path $state 'data'
$env:TRAINING_STATE_DIR = $state
New-Item -ItemType Directory -Force $data,(Join-Path $state 'private'),(Join-Path $state 'uploads'),(Join-Path $state 'approved-media') | Out-Null
$db = (Join-Path $data 'operations_training_demo_desktop.sqlite').Replace('\','/')
$env:DATABASE_URL = 'sqlite:///' + $db
$env:ENVIRONMENT = 'local'
$env:ALLOW_DEMO_SEED = 'false'
$env:ALLOW_DEFAULT_ADMIN_BOOTSTRAP = 'false'
$env:SESSION_SECRET = 'ci-role-group-fictional-session-secret-not-for-production-123'
$env:INTEGRATION_API_KEY = 'ci-role-group-fictional-api-key-not-for-production-123'
$env:ALLOWED_HOSTS = '127.0.0.1,localhost'
$env:ALLOWED_ORIGINS = 'http://127.0.0.1:3401'
$env:UPLOAD_DIR = Join-Path $state 'uploads'
$env:EXPOSE_API_DOCS = 'false'
$env:FORCE_HTTPS = 'false'
$env:TRUST_PROXY_HEADERS = 'false'
$api = (Resolve-Path 'dist/desktop/backend/training-api/training-api.exe').Path
& $api init
if ($LASTEXITCODE -ne 0) { throw 'Fictional role fixture initialization failed' }
$accounts = Get-Content (Join-Path $state 'private/accounts/PRIVATE_training_accounts.json') -Raw | ConvertFrom-Json
foreach ($group in @('staff','manager')) {
  $env:HO_TRAINING_ROLE_GROUP = $group
  Set-Content -LiteralPath (Join-Path $state 'approved-media/role-package.json') -Value ('{"group":"' + $group + '"}') -Encoding ascii
  $process = Start-Process -FilePath $api -ArgumentList 'serve' -PassThru -RedirectStandardOutput (Join-Path $state "$group-api-stdout.log") -RedirectStandardError (Join-Path $state "$group-api-stderr.log")
  try {
    $ready = $false
    for ($i=0; $i -lt 90; $i++) {
      Start-Sleep -Seconds 1
      try {
        $response = Invoke-WebRequest -Uri http://127.0.0.1:8401/api/readyz -TimeoutSec 2 -SkipHttpErrorCheck
        if ($response.StatusCode -eq 200) { $ready = $true; break }
      } catch {}
    }
    if (!$ready) { throw 'Role-group native API did not become ready' }
    foreach ($identity in @('reception-am','manager','owner','administrator','frontdesk-lead','housekeeping-lead')) {
      $account = $accounts.accounts | Where-Object { $_.email -eq ($identity + '@training.invalid') }
      if (!$account) { throw "Fictional account missing: $identity" }
      $payload = @{email=$account.email;password=$account.password} | ConvertTo-Json
      $result = Invoke-WebRequest -Uri http://127.0.0.1:8401/api/auth/login -Method Post -Body $payload -ContentType 'application/json' -SkipHttpErrorCheck
      $allowed = if ($group -eq 'staff') { $account.role -eq 'staff' } else { $account.role -in @('manager','supervisor','lead') }
      if ($allowed) {
        if ($result.StatusCode -ne 200 -or (($result.Content | ConvertFrom-Json).role -ne $account.role)) { throw "Expected fictional $identity login allowed in $group" }
      } else {
        if ($result.StatusCode -ne 403 -or $result.Headers.ContainsKey('Set-Cookie')) { throw "Forbidden fictional $identity login not safely denied in $group" }
      }
    }
    Write-Host "PASS: $group real frozen Windows API role partition, owner/admin excluded and denied role cookies absent"
  } finally {
    Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
    Wait-Process -Id $process.Id -Timeout 15 -ErrorAction SilentlyContinue
  }
}
Remove-Item Env:HO_TRAINING_ROLE_GROUP -ErrorAction SilentlyContinue
