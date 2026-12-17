@echo off
title Pack runtime assets for Copilot
powershell -NoProfile -ExecutionPolicy Bypass -Command "$f='%~f0'; $s=[IO.File]::ReadAllText($f,[Text.Encoding]::UTF8); $i=$s.IndexOf('#PS'+'_START'); iex $s.Substring($i)"
echo.
pause
exit /b
#PS_START
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $f
$outPrefix = 'assets_bundle'
$maxPartChars = 4000000    # 每个分卷约 4MB
$maxChunkChars = 3000000   # 单个文件太大时拆成多段
$patterns = @(
  @{dir='runtime\rocketbox'; filter='*.glb'},
  @{dir='runtime\hdri';      filter='*.hdr'},
  @{dir='runtime\ktx2';      filter='*.wasm'}
)
Write-Host ''
Write-Host '=== 打包运行资源给 Copilot ===' -ForegroundColor Cyan
Write-Host "项目目录: $root"
Get-ChildItem -LiteralPath $root -Filter "$outPrefix*.txt" -File -ErrorAction SilentlyContinue | Remove-Item -Force
$files = @()
foreach ($p in $patterns) {
  $d = Join-Path $root $p.dir
  if (Test-Path -LiteralPath $d) { $files += Get-ChildItem -LiteralPath $d -Recurse -File -Filter $p.filter }
  else { Write-Host "  ! 找不到目录 $($p.dir)" -ForegroundColor Red }
}
$files = $files | Sort-Object FullName
if ($files.Count -eq 0) { Write-Host '没有找到任何资源文件。' -ForegroundColor Red; return }
$chunks = New-Object System.Collections.ArrayList
foreach ($fi in $files) {
  $rel = $fi.FullName.Substring($root.Length).TrimStart('\').Replace('\','/')
  $bytes = [IO.File]::ReadAllBytes($fi.FullName)
  $sha = (Get-FileHash -LiteralPath $fi.FullName -Algorithm SHA256).Hash.ToLower()
  $b64 = [Convert]::ToBase64String($bytes)
  $n = [math]::Max(1, [math]::Ceiling($b64.Length / $maxChunkChars))
  for ($k = 0; $k -lt $n; $k++) {
    $start = $k * $maxChunkChars
    $len = [math]::Min($maxChunkChars, $b64.Length - $start)
    $piece = $b64.Substring($start, $len)
    $sb = New-Object System.Text.StringBuilder ($len + $len / 76 * 2 + 200)
    [void]$sb.Append("<<<B64: $rel | $($k+1)/$n | $($bytes.Length) | $sha>>>`r`n")
    for ($o = 0; $o -lt $piece.Length; $o += 76) {
      [void]$sb.Append($piece.Substring($o, [math]::Min(76, $piece.Length - $o))).Append("`r`n")
    }
    [void]$sb.Append("<<<END B64: $rel | $($k+1)/$n>>>`r`n")
    [void]$chunks.Add($sb.ToString())
  }
  Write-Host ("  + {0}  ({1:N0} KB)" -f $rel, ($bytes.Length/1KB))
}
$parts = New-Object System.Collections.ArrayList
$cur = New-Object System.Text.StringBuilder
foreach ($c in $chunks) {
  if ($cur.Length -gt 0 -and ($cur.Length + $c.Length) -gt $maxPartChars) { [void]$parts.Add($cur.ToString()); $cur = New-Object System.Text.StringBuilder }
  [void]$cur.Append($c)
}
if ($cur.Length -gt 0) { [void]$parts.Add($cur.ToString()) }
$total = $parts.Count
$enc = New-Object System.Text.UTF8Encoding($false)
$out = @()
for ($i = 0; $i -lt $total; $i++) {
  $name = "{0}_{1:D2}of{2:D2}.txt" -f $outPrefix, ($i+1), $total
  $path = Join-Path $root $name
  $head = "##### ASSETS BUNDLE  第 $($i+1)/$total 卷  项目: $(Split-Path -Leaf $root)  生成: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') #####`r`n"
  [IO.File]::WriteAllText($path, $head + $parts[$i], $enc)
  $out += $path
}
Write-Host ''
Write-Host '=== 完成 ===' -ForegroundColor Green
Write-Host "共 $($files.Count) 个资源文件，分成 $total 个 txt，请全部上传：" -ForegroundColor Yellow
foreach ($o in $out) { Write-Host ("  {0}  ({1:N1} MB)" -f (Split-Path -Leaf $o), ((Get-Item -LiteralPath $o).Length/1MB)) -ForegroundColor Yellow }
Start-Process explorer.exe "/select,`"$($out[0])`""
