# コミット、push、公開をまとめて行う。
#   .\scripts\release.ps1 "fix: 直した内容"
param([Parameter(Mandatory)][string]$Message)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true # git や npm が失敗したら、そこで止める
Set-Location (Split-Path $PSScriptRoot)

foreach ($file in 'public/app.js', 'public/gait.js', 'public/ping.js', 'src/worker.js', 'src/filter.js') {
    node --check $file
}

node --test test/filter.test.mjs

# 配信元が古いファイルを返すことがあるので、js と css を変えたら ?v= を新しくする
if (git status --porcelain -- 'public/*.js' 'public/*.css') {
    $v = Get-Date -Format 'yyyyMMddHHmm'
    foreach ($file in 'public/index.html', 'public/app.js') {
        $path = Join-Path $PWD $file
        $text = [IO.File]::ReadAllText($path) -replace '\?v=\d+', "?v=$v"
        [IO.File]::WriteAllText($path, $text)
    }
}

git add -A
if (git diff --cached --name-only) { git commit -m $Message } else { Write-Host 'コミットする変更はありません' }
git push
npm run deploy
Write-Host '公開しました: https://vbchat.hikari-dev.com/'

