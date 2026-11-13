# 创建仓库根目录的实验虚拟环境，并安装三个本地包。
# 在仓库根目录执行：  .\scripts\setup-experiment-env.ps1
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    $SystemPython = Get-Command python -ErrorAction SilentlyContinue
    if (-not $SystemPython) {
        throw "找不到 python。请先安装 Python 3.12 或 3.13。"
    }
    & python -m venv (Join-Path $RepoRoot ".venv")
}

& $VenvPython -m pip install -U pip
& $VenvPython -m pip install -e ".\odin-foundation" -e ".\odin-sim" -e ".\odin-expand"

& $VenvPython -c @"
import numpy
import odin_expand
import odin_foundation
import odin_sim
print('python', __import__('sys').version.split()[0])
print('numpy', numpy.__version__)
print('odin_foundation', odin_foundation.__version__)
print('odin_sim', odin_sim.__version__)
print('odin_expand', odin_expand.__version__)
if numpy.__version__ != '2.3.4':
    raise SystemExit('numpy 必须是 2.3.4，当前是 %s' % numpy.__version__)
"@
