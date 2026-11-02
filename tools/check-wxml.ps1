$ErrorActionPreference = 'Stop'
$root = Join-Path $PSScriptRoot '..\miniprogram\pages'
$count = 0
Get-ChildItem $root -Recurse -Filter '*.wxml' | ForEach-Object {
  $source = Get-Content -LiteralPath $_.FullName -Raw -Encoding UTF8
  $xmlText = $source -replace 'wx:', 'wx_' -replace '\bwx_else(?=[\s>])', 'wx_else="true"' -replace '&(?!(amp|lt|gt|quot|apos);)', '&amp;'
  try { $null = [xml]("<root>$xmlText</root>") }
  catch { throw "WXML 标签结构错误: $($_.FullName): $($_.Exception.Message)" }
  $count++
}
Write-Output "WXML structure PASS: $count files"
