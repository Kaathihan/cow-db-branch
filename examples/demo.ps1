$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $ScriptDir

$Cli = Get-Command cow-db-branch -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source
if (-not $Cli) {
    $VenvCli = Join-Path $RepoRoot ".venv\Scripts\cow-db-branch.exe"
    if (Test-Path $VenvCli) {
        $Cli = $VenvCli
    } else {
        Write-Error "cow-db-branch not found in PATH or $VenvCli"
        exit 1
    }
}

$Py = if (Get-Command python3 -ErrorAction SilentlyContinue) { "python3" } else { "python" }

$TmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("cow-db-branch-demo-" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $TmpDir | Out-Null

try {
    Push-Location $TmpDir

    & $Py -c @"
import sqlite3
conn = sqlite3.connect("app.db")
conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT)")
conn.executemany("INSERT INTO users (email) VALUES (?)", [(f"user{i}@example.com",) for i in range(1, 21)])
conn.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, user_id INTEGER, amount INTEGER)")
conn.executemany("INSERT INTO orders (user_id, amount) VALUES (?, ?)", [(i, i * 100) for i in range(1, 21)])
conn.commit()
conn.close()
"@
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "=== 1. Initialize store ==="
    & $Cli init --db app.db
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "`n=== 2. Create CoW branch ==="
    & $Cli branch feat-migration
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "`n=== 3. Create subsetted branch (max 5 rows/table) ==="
    & $Cli subset main dev-seed --limit 5
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "`n=== 4. Diff main vs dev-seed ==="
    & $Cli diff main dev-seed
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "`n=== 5. List branches ==="
    & $Cli list
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
finally {
    Pop-Location -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force $TmpDir -ErrorAction SilentlyContinue
}
