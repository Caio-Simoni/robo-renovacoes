# CONFERIR JANELA - diagnostico de quando a janela nao abre.
# Nao toca no i-Manager e nao grava nada no sistema.
# Uso:  powershell -ExecutionPolicy Bypass -File ".\CONFERIR JANELA.ps1"

$p=$null; foreach($c in (Get-Location).Path,"$env:USERPROFILE\Desktop\AUTOMAÇÃO RENOVAÇÕES","$env:USERPROFILE\Desktop\AUTOMACAO RENOVACOES","$env:PUBLIC\Desktop\AUTOMAÇÃO RENOVAÇÕES"){ if($c -and (Test-Path (Join-Path $c 'interface.py'))){$p=$c;break} }
if(-not $p){ $f=Get-ChildItem "$env:USERPROFILE\Desktop","$env:USERPROFILE\Documents" -Recurse -Filter interface.py -EA SilentlyContinue | Select-Object -First 1; if($f){$p=$f.DirectoryName} }
if(-not $p){ Write-Output "NAO ACHEI A PASTA DO PROGRAMA. Va ate ela com: cd 'caminho' e cole de novo."; return }
Write-Output "PASTA: $p"
Write-Output ""
Write-Output "--- 1. LAUNCHER (quem o duplo clique usa) ---"
$id=(Get-ItemProperty 'HKCU:\Software\Classes\.pyw' -EA SilentlyContinue).'(default)'
if(-not $id){ $id=(Get-ItemProperty 'HKLM:\SOFTWARE\Classes\.pyw' -EA SilentlyContinue).'(default)' }
if(-not $id){ Write-Output "  >>> PROBLEMA: .pyw sem associacao nenhuma" } else { Write-Output "  .pyw abre como: $id" }
$cmd=$null; foreach($r in 'HKCU:\Software\Classes','HKLM:\SOFTWARE\Classes'){ $k="$r\$id\shell\open\command"; if($id -and (Test-Path $k)){ $cmd=(Get-ItemProperty $k).'(default)'; break } }
if($cmd){ Write-Output "  comando: $cmd" }
if($cmd -match '"([^"]+\.exe)"'){ $exe=$Matches[1]
  if(Test-Path $exe){ Write-Output "  ok - o executavel existe"
    $l=Join-Path (Split-Path $exe) 'py.exe'
    if(Test-Path $l){ $v=(& $l -0 2>&1|Out-String).Trim(); if($v){ Write-Output "  o launcher enxerga: $v" } else { Write-Output "  >>> PROBLEMA: launcher existe mas NAO acha Python" } }
  } else { Write-Output "  >>> PROBLEMA: aponta para $exe, que NAO existe" } }
Write-Output ""
Write-Output "--- 2. PYTHON ---"
$py=$null; foreach($c in "$env:LOCALAPPDATA\Programs\Python\Python313","$env:LOCALAPPDATA\Programs\Python\Python312","$env:LOCALAPPDATA\Programs\Python\Python311","$env:ProgramFiles\Python313","$env:ProgramFiles\Python312","$env:ProgramFiles\Python311"){ if(Test-Path "$c\python.exe"){$py="$c\python.exe";break} }
if(-not $py){ $g=Get-Command python -EA SilentlyContinue; if($g){$py=$g.Source} }
if($py){ Write-Output "  $py"; Write-Output "  $(& $py -V)"; $w=Join-Path (Split-Path $py) 'pythonw.exe'; Write-Output "  pythonw existe: $(Test-Path $w)" } else { Write-Output "  >>> PROBLEMA: Python nao encontrado - rode o INSTALAR.bat" }
Write-Output ""
Write-Output "--- 3. A PASTA ACEITA ESCRITA? ---"
try{ $t=Join-Path $p '.t'; [IO.File]::WriteAllText($t,'x'); Remove-Item $t -Force; Write-Output "  ok" }catch{ Write-Output "  >>> PROBLEMA: nao grava aqui - $($_.Exception.Message)" }
Write-Output ""
Write-Output "--- 4. BIBLIOTECAS ---"
if($py){ foreach($m in 'tkinter','pywinauto','comtypes','openpyxl','PIL'){ & $py -c "import $m" 2>$null; if($?){ Write-Output "  ok    $m" } else { Write-Output "  FALTA $m" } } }
Write-Output ""
Write-Output "--- 5. RODANDO (aqui o erro aparece) ---"
if($py){ Push-Location $p; & $py (Join-Path $p 'abrir_janela.py'); Write-Output "  saida: $LASTEXITCODE"; Pop-Location
  foreach($e in (Join-Path $p 'erro.txt'),(Join-Path $env:TEMP 'erro-renovacoes.txt')){ if(Test-Path $e){ Write-Output ""; Write-Output "  --- $e ---"; Get-Content $e } } }
