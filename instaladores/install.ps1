$ErrorActionPreference = "Stop"
$project = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
python -m pip install --user $project
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Mini instalado no ambiente de usuário do Python."
Write-Host "Se necessário, adicione a pasta Scripts do Python ao PATH."

