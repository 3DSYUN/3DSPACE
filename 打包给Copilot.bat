@echo off
title Pack project for Copilot
powershell -NoProfile -ExecutionPolicy Bypass -Command "$f='%~f0'; $s=[IO.File]::ReadAllText($f,[Text.Encoding]::UTF8); $i=$s.IndexOf('#PS'+'_START'); iex $s.Substring($i)"
echo.
pause
exit /b
#PS_START
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $f

# ===== 设置 =====
$textExt = @('.js','.mjs','.cjs','.ts','.jsx','.tsx','.html','.htm','.css','.scss','.json','.py','.bat','.cmd','.ps1','.vbs','.md','.txt','.xml','.yml','.yaml','.ini','.cfg','.conf','.toml','.glsl','.vert','.frag','.csv','.svg','.webmanifest','.gitignore','.env')
$skipDirs = @('node_modules','.git','__pycache__','.venv','venv','.vs','.vscode','.idea','.cache')
$maxFileBytes = 2MB          # 超过这个大小的文本文件只列名字；2MB 可以把 runtime/scene.html 一起打包
$maxPartChars = 1500000      # 每个输出文件大约 1.5MB，太大就自动分卷
$outPrefix = 'project_bundle'

Write-Host ''
Write-Host '=== 打包给 Copilot ===' -ForegroundColor Cyan
Write-Host "项目目录: $root"
Write-Host ''

# 删掉旧的输出
Get-ChildItem -LiteralPath $root -Filter "$outPrefix*.txt" -File -ErrorAction SilentlyContinue | Remove-Item -Force

# 收集文件
$all = Get-ChildItem -LiteralPath $root -Recurse -File -Force -ErrorAction SilentlyContinue | Where-Object {
    $rel = $_.FullName.Substring($root.Length).TrimStart('\')
    $parts = $rel.Split('\')
    $bad = $false
    foreach ($p in $parts[0..($parts.Length-2)]) { if ($skipDirs -contains $p) { $bad = $true; break } }
    -not $bad -and -not ($_.Name -like "$outPrefix*.txt")
} | Sort-Object FullName

$utf8Strict = New-Object System.Text.UTF8Encoding($false, $true)
$gbk = [Text.Encoding]::GetEncoding(936)

function Read-Text($path) {
    $bytes = [IO.File]::ReadAllBytes($path)
    if ($bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF) {
        return [Text.Encoding]::UTF8.GetString($bytes, 3, $bytes.Length - 3)
    }
    try { return $utf8Strict.GetString($bytes) } catch { return $gbk.GetString($bytes) }
}

$included = New-Object System.Collections.ArrayList
$tree = New-Object System.Text.StringBuilder
$skippedBig = 0; $skippedBin = 0

foreach ($fi in $all) {
    $rel = $fi.FullName.Substring($root.Length).TrimStart('\').Replace('\','/')
    $ext = $fi.Extension.ToLower()
    if ($fi.Name -like '.*' -and $ext -eq '') { $ext = $fi.Name.ToLower() }
    $kb = [math]::Round($fi.Length / 1KB, 1)
    if ($textExt -contains $ext) {
        if ($fi.Length -gt $maxFileBytes -or $fi.Name -like '*.min.*') {
            [void]$tree.AppendLine("[大文件-未包含] $rel  ($kb KB)"); $skippedBig++
        } else {
            [void]$tree.AppendLine("[代码] $rel  ($kb KB)"); [void]$included.Add($fi)
        }
    } else {
        [void]$tree.AppendLine("[资源-未包含] $rel  ($kb KB)"); $skippedBin++
    }
}

# 写出
$part = 1
$sb = New-Object System.Text.StringBuilder
$outFiles = New-Object System.Collections.ArrayList
$header = "##### PROJECT BUNDLE #####`r`n项目: $(Split-Path -Leaf $root)`r`n生成时间: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')`r`n包含代码文件: $($included.Count)   未包含大文件: $skippedBig   未包含资源: $skippedBin`r`n`r`n##### FILE TREE #####`r`n" + $tree.ToString() + "`r`n##### FILES #####`r`n"
[void]$sb.Append($header)

function Flush-Part {
    $name = if ($script:part -eq 1) { "$outPrefix.txt" } else { "${outPrefix}_part$($script:part).txt" }
    $p = Join-Path $root $name
    [IO.File]::WriteAllText($p, $script:sb.ToString(), (New-Object System.Text.UTF8Encoding($false)))
    [void]$script:outFiles.Add($p)
}

foreach ($fi in $included) {
    $rel = $fi.FullName.Substring($root.Length).TrimStart('\').Replace('\','/')
    try { $txt = Read-Text $fi.FullName } catch { $txt = "!!! 读取失败: $($_.Exception.Message)" }
    $block = "`r`n<<<FILE: $rel>>>`r`n" + $txt + "`r`n<<<END FILE: $rel>>>`r`n"
    if ($sb.Length -gt 0 -and ($sb.Length + $block.Length) -gt $maxPartChars) {
        Flush-Part
        $part++
        $sb = New-Object System.Text.StringBuilder
        [void]$sb.Append("##### PROJECT BUNDLE - 第 $part 部分 #####`r`n")
    }
    [void]$sb.Append($block)
    Write-Host "  + $rel"
}
Flush-Part

# 如果分了卷，把总卷数写进第 1 个文件开头
if ($outFiles.Count -gt 1) {
    $first = $outFiles[0]
    $c = [IO.File]::ReadAllText($first, [Text.Encoding]::UTF8)
    [IO.File]::WriteAllText($first, "共 $($outFiles.Count) 个分卷，请全部上传`r`n" + $c, (New-Object System.Text.UTF8Encoding($false)))
}

Write-Host ''
Write-Host '=== 完成 ===' -ForegroundColor Green
Write-Host "包含代码文件 $($included.Count) 个；大文件 $skippedBig 个、模型/图片等资源 $skippedBin 个只列了名字。"
Write-Host '请把下面的文件上传到 Copilot 对话框：' -ForegroundColor Yellow
foreach ($o in $outFiles) {
    $mb = [math]::Round((Get-Item -LiteralPath $o).Length / 1MB, 2)
    Write-Host "  $o  ($mb MB)" -ForegroundColor Yellow
}
Start-Process explorer.exe "/select,`"$($outFiles[0])`""
