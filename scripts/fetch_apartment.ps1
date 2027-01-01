# build_apartment.py が使う Poly Haven（CC0）の素材を、指定したフォルダーに置く。
#   .\scripts\fetch_apartment.ps1 renders\apartment\assets
param([Parameter(Mandatory)][string]$To)
$ErrorActionPreference = 'Stop'
$headers = @{ 'User-Agent' = 'asset-fetch/1.0' }
$To = (New-Item -ItemType Directory -Force $To).FullName

function Save-Asset($file, $path) {
    if (Test-Path $path) { return }
    New-Item -ItemType Directory -Force (Split-Path $path) | Out-Null
    Invoke-WebRequest $file.url -Headers $headers -OutFile "$path.part"
    if ((Get-FileHash "$path.part" -Algorithm MD5).Hash -ne $file.md5) { throw "壊れたファイル: $path" }
    Move-Item "$path.part" $path
}

$textures = @{ laminate_floor_02 = '2k'; plastered_wall = '1k'; ash_veneer = '1k'; rough_linen = '1k'; cotton_jersey = '1k'; hessian_380 = '2k' }
foreach ($name in $textures.Keys) {
    $files = Invoke-RestMethod "https://api.polyhaven.com/files/$name" -Headers $headers
    foreach ($map in 'Diffuse', 'nor_gl', 'Rough') {
        Save-Asset $files.$map.($textures[$name]).jpg "$To\textures\${name}_$map.jpg"
    }
}

$hdri = Invoke-RestMethod 'https://api.polyhaven.com/files/suburban_garden' -Headers $headers
Save-Asset $hdri.hdri.'2k'.hdr "$To\sky.hdr"
'DONE'
