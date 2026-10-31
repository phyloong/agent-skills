#!/usr/bin/env pwsh
# Thin launcher for scripts/doctor.py. Prefer pwsh 7; this also runs on
# Windows PowerShell 5.1. Probe order: $env:PYTHON -> python -> py -3 ->
# python3 -> uv. The Microsoft Store `python` alias is rejected by the probe.

$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $here 'scripts/doctor.py'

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
    if (-not (Get-Command $command[0] -ErrorAction SilentlyContinue)) { continue }
    if (-not (Test-PythonCommand $command)) { continue }

    $exe = $command[0]
    $rest = @()
    if ($command.Length -gt 1) {
        $rest = $command[1..($command.Length - 1)]
    }
    & $exe @rest $script @args
    exit $LASTEXITCODE
}

[Console]::Error.WriteLine('[deveco-plugin-doctor] 找不到可用的 Python。')
[Console]::Error.WriteLine('  - 已按顺序尝试: $env:PYTHON、python、py -3、python3、uv')
[Console]::Error.WriteLine('  - Windows 上 python 可能只是 Microsoft Store 的占位别名，探测会跳过它')
[Console]::Error.WriteLine('  - 安装 uv 后重试: winget install astral-sh.uv')
exit 127
