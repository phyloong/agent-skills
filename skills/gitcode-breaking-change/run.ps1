#!/usr/bin/env pwsh
# Thin launcher for scripts/bcr.py. Prefer pwsh 7; this also runs on
# Windows PowerShell 5.1. Probe order: $env:PYTHON -> python -> py -3 ->
# python3 -> uv. The Microsoft Store `python` alias is rejected by the probe.

$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $here 'scripts/bcr.py'

function Test-PythonCommand {
    param([string[]]$Command)
    try {
        $exe = $Command[0]
        $rest = @()
        if ($Command.Length -gt 1) {
            $rest = $Command[1..($Command.Length - 1)]
        }
        $output = & $exe @rest -c 'import sys; print(sys.executable)' 2>&1
        if ($LASTEXITCODE -ne 0) { return $false }
        $text = ($output | Out-String)
        if ($text -match 'Microsoft Store|Windows Store') { return $false }
        return [bool]$text.Trim()
    } catch {
        return $false
    }
}

$candidates = @()
if ($env:PYTHON) { $candidates += ,@($env:PYTHON) }
$candidates += ,@('python')
$candidates += ,@('py', '-3')
$candidates += ,@('python3')
$candidates += ,@('uv', 'run', '--no-project', '--python', '3.12', 'python')

foreach ($command in $candidates) {
    $cmdInfo = $null
    try {
        $cmdInfo = Get-Command $command[0] -ErrorAction SilentlyContinue
    } catch {
        continue
    }
    if (-not $cmdInfo) { continue }
    if (-not (Test-PythonCommand $command)) { continue }

    $exe = $command[0]
    $rest = @()
    if ($command.Length -gt 1) {
        $rest = $command[1..($command.Length - 1)]
    }
    & $exe @rest $script @args
    exit $LASTEXITCODE
}

[Console]::Error.WriteLine('[gitcode-breaking-change] No usable Python interpreter found.')
[Console]::Error.WriteLine('  - Tried in order: $env:PYTHON, python, py -3, python3, uv')
[Console]::Error.WriteLine('  - On Windows, ''python'' may be a Microsoft Store alias; the probe skips it.')
[Console]::Error.WriteLine('  - Install uv and retry: winget install astral-sh.uv')
exit 127
