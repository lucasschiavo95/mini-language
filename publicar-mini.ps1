# Execute no seu terminal, com o GitHub CLI autenticado.
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    & gh auth status
    if ($LASTEXITCODE -ne 0) { throw 'Autentique o gh neste terminal antes de publicar.' }
    $owner = (& gh api user --jq .login)
    if ($LASTEXITCODE -ne 0 -or -not $owner) { throw 'Não foi possível identificar a conta.' }
    $repo = "$owner/Mini-Lang"
    $remote = (& git remote)
    if ($LASTEXITCODE -ne 0 -or $remote -contains 'origin') { throw 'O remoto origin já existe ou o Git falhou. Confira git remote -v.' }
    & git rev-parse --verify HEAD *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Faça um commit local antes de publicar.' }
    & gh repo create $repo --private --source . --remote origin
    if ($LASTEXITCODE -ne 0) { throw 'A criação do repositório falhou.' }
    & git -c 'credential.helper=' -c 'credential.helper=!gh auth git-credential' push -u origin main
    if ($LASTEXITCODE -ne 0) { throw "O repositório $repo foi criado, mas o push falhou." }
    Write-Host "Publicado em https://github.com/$repo"
    $sha = (& git rev-parse HEAD).Trim()
    for ($i = 0; $i -lt 12; $i++) {
        $run = (& gh run list --repo $repo --commit $sha --limit 1 --json databaseId --jq '.[0].databaseId')
        if ($LASTEXITCODE -eq 0 -and $run) {
            & gh run watch $run --repo $repo --exit-status
            if ($LASTEXITCODE -ne 0) { throw 'O CI falhou ou não pôde ser acompanhado.' }
            return
        }
        Start-Sleep -Seconds 5
    }
    Write-Host "CI ainda não apareceu. Consulte https://github.com/$repo/actions"
} finally {
    Pop-Location
}
