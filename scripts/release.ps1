# コミット、push、公開をまとめて行う。
#   .\scripts\release.ps1 "fix: 直した内容"
param([Parameter(Mandatory)][string]$Message)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true # git や npm が失敗したら、そこで止める
Set-Location (Split-Path $PSScriptRoot)

foreach ($file in 'public/app.js', 'public/gait.js', 'public/ping.js', 'src/worker.js') {
    node --check $file
}

git add -A
if (git diff --cached --name-only) { git commit -m $Message } else { Write-Host 'コミットする変更はありません' }
git push
npm run deploy
Write-Host '公開しました: https://vbchat.hikari-dev.com/'

