# SessionStart-хук для Windows (PowerShell 5.1+ / pwsh 7).
# Переменные: AGENTS_SETUP / AGENTS_TEST - команды; AGENTS_SKIP_TESTS=1 - не гонять тесты.
$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$root = if ($env:CLAUDE_PROJECT_DIR) { $env:CLAUDE_PROJECT_DIR } else { (Get-Location).Path }
Set-Location $root
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
$lint = Join-Path $PSScriptRoot 'agents_lint.py'

Write-Output '## Проверка среды (SessionStart)'
if ($py) {
  & $py.Source $lint -q .
  if ($LASTEXITCODE -eq 0) { Write-Output '- AGENTS.md: ok' } else { Write-Output '- AGENTS.md: есть замечания, см. выше' }
} else { Write-Output '- python не найден, проверка AGENTS.md пропущена' }

function Invoke-Step($name, $cmd) {
  $log = Join-Path $env:TEMP "agents-$name.log"
  cmd /c "$cmd" *> $log
  if ($LASTEXITCODE -eq 0) { Write-Output "- ${name}: ok" }
  else { Write-Output "- ${name}: FAIL (хвост лога):"; Get-Content $log -Tail 20 }
}
if ($env:AGENTS_SETUP) { Invoke-Step 'setup' $env:AGENTS_SETUP }
if ($env:AGENTS_TEST -and $env:AGENTS_SKIP_TESTS -ne '1') { Invoke-Step 'test' $env:AGENTS_TEST }
exit 0
