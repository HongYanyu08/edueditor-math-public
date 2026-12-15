[CmdletBinding(DefaultParameterSetName='Entry')]
param(
  [Parameter(Mandatory)][string]$InputPath,
  [Parameter(Mandatory,ParameterSetName='Entry')][string]$ExpectedTitle,
  [Parameter(ParameterSetName='Entry')][string]$AuditImage,
  [Parameter(ParameterSetName='Entry')][switch]$InitFont,
  [Parameter(ParameterSetName='Entry')][string]$SavePath,
  [Parameter(ParameterSetName='Entry')][switch]$Overwrite,
  [Parameter(Mandatory,ParameterSetName='Check')][switch]$CheckOnly
)
$ErrorActionPreference='Stop'
$lastClicks=@{}
$clock=[Diagnostics.Stopwatch]::StartNew()
function Click([int]$x,[int]$y) {
  $location="$x,$y"
  if($script:lastClicks.ContainsKey($location)){
    $pause=[Windows.Forms.SystemInformation]::DoubleClickTime+22-($script:clock.ElapsedMilliseconds-$script:lastClicks[$location]); if($pause -gt 0){Start-Sleep -Milliseconds $pause}
  }
  Confirm-EE; [UI]::Click($x,$y); $script:lastClicks[$location]=$script:clock.ElapsedMilliseconds; Start-Sleep -Milliseconds 68
}
function Key([int]$code,[int]$mods=0) { Confirm-Document; [UI]::Key($code,$mods) }
function Type-Ascii([string]$value) { Confirm-Document; [UI]::Ascii($value) }
function Type-Text([string]$value) { Confirm-Document; [UI]::Text($value) }
function Keep-English {
  if(([UI]::GetKeyboardLayout($script:editThread).ToInt64() -band 65535) -ne 0x409){
    [void][UI]::Post([UI]::GetForegroundWindow(),0x50,[IntPtr]0,[IntPtr]0x04090409)
    Start-Sleep -Milliseconds 110
    if(([UI]::GetKeyboardLayout($script:editThread).ToInt64() -band 65535) -ne 0x409){throw 'English input switch failed'}
  }
}
function MathOn { if($script:mode -ne 'math'){ Key 117; Start-Sleep -Milliseconds 40; $script:mode='math' } }
function PlainOn { if($script:mode -eq 'math'){ Key 32; Start-Sleep -Milliseconds 40; $script:mode='plain' } }
function ColorAt([int]$x,[int]$y){
  $pixel=[Drawing.Bitmap]::new(1,1)
  $graphics=[Drawing.Graphics]::FromImage($pixel)
  try { $graphics.CopyFromScreen($x,$y,0,0,$pixel.Size); $pixel.GetPixel(0,0).Name }
  finally { $graphics.Dispose(); $pixel.Dispose() }
}
function Ribbon([string]$name) {
  Confirm-Document
  $tabX=switch($name){ 'text'{135} 'style'{614} 'formula'{773} 'symbols'{856} }
  for($attempt=0;$attempt -lt 4;$attempt++){
    if((ColorAt $tabX 49) -eq 'fffafafa'){ return }
    Click ($tabX+24) 60
    [void][UI]::SetCursorPos(10,12)
    Start-Sleep -Milliseconds 150
  }
  if((ColorAt $tabX 49) -ne 'fffafafa'){ throw "Ribbon not active: $name" }
}
function Init-Font {
  Ribbon 'style'
  Click 1646 100; Start-Sleep -Milliseconds 250
  $styleDlg = Dialog '文字样式'
  $qBtn = $styleDlg.FindFirst([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::NameProperty,'快速配置...'))
  if(!$qBtn){ throw 'Missing 快速配置... button' }
  Click-Control $qBtn; Start-Sleep -Milliseconds 220
  $quickDlg = Dialog '快速设置'
  $cb = Control $quickDlg '5013'
  $idx = [UI]::SetTextMessage([IntPtr]$cb.Current.NativeWindowHandle, 0x014D, [IntPtr](-1), 'Times New Roman')
  if($idx.ToInt64() -lt 0){ throw 'Times New Roman not found in 快速设置 font list' }
  Click-Control (Control $quickDlg '1'); Start-Sleep -Milliseconds 150
  Click-Control (Control $styleDlg '1'); Start-Sleep -Milliseconds 180

  Ribbon 'text'
  if((ColorAt 475 102) -ne 'ffffffff'){ Click 475 100; Start-Sleep -Milliseconds 100 }
  Click 495 140; Start-Sleep -Milliseconds 100
  Click 1066 105; Start-Sleep -Milliseconds 220
  if((ColorAt 1000 180) -ne 'ffffffff'){ throw 'Font dropdown did not open at (1066,105)' }
  Click 860 142; Start-Sleep -Milliseconds 140
  Click 850 330; Start-Sleep -Milliseconds 120
}
function Ensure-BracketsExpanded {
  Ribbon 'formula'
  if((ColorAt 200 95) -eq 'fffafafa'){
    Click 42 172
    Start-Sleep -Milliseconds 260
  }
}
function Ensure-RootsExpanded {
  Ensure-BracketsExpanded
  if((ColorAt 636 95) -eq 'fffafafa'){
    Click 624 172
    [void][UI]::SetCursorPos(10,12)
    Start-Sleep -Milliseconds 180
  }
}
function Find-LinkHeaderX {
  $bmp = [Drawing.Bitmap]::new(1900, 35)
  $g = [Drawing.Graphics]::FromImage($bmp)
  try {
    $g.CopyFromScreen(0, 80, 0, 0, $bmp.Size)
    for($y=4; $y -lt 30; $y++) {
      $xs = @()
      for($x=800; $x -lt 1880; $x++) {
        $p = $bmp.GetPixel($x, $y)
        if($p.B -gt 160 -and ($p.B - $p.R) -gt 80 -and $p.G -gt 100) { $xs += $x }
      }
      if($xs.Count -ge 25) {
        $runStart = $xs[0]; $runLen = 1; $maxRun = 1; $maxStart = $xs[0]
        for($i=1; $i -lt $xs.Count; $i++) {
          if($xs[$i] -eq $xs[$i-1] + 1) { $runLen++ }
          else { if($runLen -gt $maxRun){ $maxRun=$runLen; $maxStart=$runStart }; $runStart=$xs[$i]; $runLen=1 }
        }
        if($runLen -gt $maxRun){ $maxRun=$runLen; $maxStart=$runStart }
        if($maxRun -ge 30) { return [int]($maxStart + $maxRun/2) }
      }
    }
    return -1
  } finally { $g.Dispose(); $bmp.Dispose() }
}
function Ensure-LinkExpanded {
  Ribbon 'formula'
  $hx = Find-LinkHeaderX
  if($hx -lt 0){ throw 'Could not locate 连体 panel on Formula ribbon.' }
  if((ColorAt ($hx + 60) 95) -eq 'fffafafa'){
    Click $hx 172
    [void][UI]::SetCursorPos(10,12)
    Start-Sleep -Milliseconds 200
    $hx = Find-LinkHeaderX
    if($hx -lt 0){ throw 'Could not re-locate 连体 panel after expanding.' }
  }
  return $hx
}
function Dialog([string]$name) {
  for($attempt=0;$attempt -lt 20;$attempt++){
    Confirm-EE
    $element=[Windows.Automation.AutomationElement]::FromHandle([UI]::GetForegroundWindow())
    if($element.Current.Name -eq $name){ return $element }
    Start-Sleep -Milliseconds 45
  }
  throw "Expected dialog: $name; found: $($element.Current.Name)"
}
function Control($dialog,[string]$id){
  $control=$dialog.FindFirst([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::AutomationIdProperty,$id))
  if(!$control){throw "Missing control $id"}; $control
}
function Click-Control($control){$bounds=$control.Current.BoundingRectangle; Click ($bounds.Left + 12) ($bounds.Top + $bounds.Height/2)}
function Input-Control($control,[string]$value){
  [void][UI]::SetTextMessage([IntPtr]$control.Current.NativeWindowHandle,12,[IntPtr]::Zero,$value)
  if($control.Current.Name -ne $value){throw "Value not set to $value"}
}
function NativeSymbol([string]$symbol){
  if($symbol -eq '×'){ Key 56 4; Start-Sleep -Milliseconds 125; return }
  Start-Sleep -Milliseconds 180
  Ribbon 'symbols'
  $point=$script:points[$symbol]; Confirm-Document; Click $point[0] $point[1]; Start-Sleep -Milliseconds 200
}
function SystemOfEquations([string[]]$rows) {
  MathOn; Ensure-BracketsExpanded; Click 103 141; Key 77 4
  $dialog=Dialog '稀疏矩阵'
  Input-Control (Control $dialog '5571') '1'
  Input-Control (Control $dialog '5573') "$($rows.Count)"
  Click-Control (Control $dialog '5016')
  Click-Control (Control $dialog '1')
  Start-Sleep -Milliseconds 180
  Confirm-EE
  foreach($row in $rows) { Render $row -MathOnly; Key 9; Start-Sleep -Milliseconds 80 }
  Key 9
}
function Find-BalancedGroup([string]$s, [int]$startIdx, [char]$openCh, [char]$closeCh) {
  $depth = 0
  for($i = $startIdx; $i -lt $s.Length; $i++) {
    if($s[$i] -eq $openCh){ $depth++ }
    elseif($s[$i] -eq $closeCh){
      $depth--
      if($depth -eq 0){ return $s.Substring($startIdx + 1, $i - $startIdx - 1) }
    }
  }
  throw "Unclosed '$openCh$closeCh' group in: $s"
}
function Render([string]$line,[switch]$Validate,[switch]$MathOnly){
  $remaining=$line
  $delimiters=[Collections.Generic.Stack[string]]::new()
  while($remaining.Length -gt 0){
    $consumed=1
    $ch=$remaining.Substring(0,1)
    if(!$MathOnly -and $remaining -match '^@isystem\{'){
      $body = Find-BalancedGroup $remaining 8 '{' '}'
      $consumed = 9 + $body.Length + 1
      $rows = @($body -split ';')
      if($rows.Count -lt 2){ throw '@isystem requires at least 2 semicolon-separated rows.' }
      foreach($r in $rows){
        if([string]::IsNullOrWhiteSpace($r)){ throw 'Equation rows cannot be blank.' }
        Render $r -Validate -MathOnly
      }
      if(!$Validate){ SystemOfEquations $rows }
    }
    elseif(!$MathOnly -and $remaining -match '^@line(?:\[(\d+)\])?'){
      $consumed=$Matches[0].Length
      $w = if($Matches[1]){ [int]$Matches[1] } else { 4 }
      if($w -lt 1 -or $w -gt 20){ throw '@line width must be 1..20.' }
      if(!$Validate){ PlainOn; Key 85 2; Start-Sleep -Milliseconds 40; Type-Text ('　'*$w); Key 85 2; Start-Sleep -Milliseconds 40 }
    }
    elseif(!$MathOnly -and $remaining.StartsWith('@blank')){
      if(!$Validate){ MathOn; Type-Text ('　'*4) }; $consumed=6
    }
    elseif($remaining.StartsWith('√[')){
      $idxBody = Find-BalancedGroup $remaining 1 '[' ']'
      $afterIdx = 2 + $idxBody.Length + 1
      if($afterIdx -ge $remaining.Length -or $remaining[$afterIdx] -ne '('){ throw 'Expected (radicand) after √[n]' }
      $radBody = Find-BalancedGroup $remaining $afterIdx '(' ')'
      $consumed = $afterIdx + $radBody.Length + 2
      if($Validate){ Render $idxBody -Validate -MathOnly; Render $radBody -Validate -MathOnly }
      else { MathOn; Key 89 4; Start-Sleep -Milliseconds 100; Render $idxBody -MathOnly; Key 9; Render $radBody -MathOnly; Key 9; Start-Sleep -Milliseconds 80 }
    }
    elseif($remaining.StartsWith('√(')){
      $radBody = Find-BalancedGroup $remaining 1 '(' ')'
      $consumed = 2 + $radBody.Length + 1
      if($Validate){ Render $radBody -Validate -MathOnly }
      else { MathOn; Ensure-RootsExpanded; Click 678 105; Start-Sleep -Milliseconds 120; Render $radBody -MathOnly; Key 9; Start-Sleep -Milliseconds 80 }
    }
    elseif($remaining.StartsWith('vec(')){
      $vecBody = Find-BalancedGroup $remaining 3 '(' ')'
      $consumed = 4 + $vecBody.Length + 1
      if($Validate){ Render $vecBody -Validate -MathOnly }
      else {
        MathOn
        $hx = Ensure-LinkExpanded
        Click ($hx + 190) 134; Start-Sleep -Milliseconds 120
        Render $vecBody -MathOnly; Key 9; Start-Sleep -Milliseconds 80
      }
    }
    elseif($remaining.StartsWith('overline(')){
      $ovBody = Find-BalancedGroup $remaining 8 '(' ')'
      $consumed = 9 + $ovBody.Length + 1
      if($Validate){ Render $ovBody -Validate -MathOnly }
      else { MathOn; Key 76 4; Start-Sleep -Milliseconds 100; Render $ovBody -MathOnly; Key 9; Start-Sleep -Milliseconds 80 }
    }
    elseif($remaining.StartsWith('\frac{')){
      $numerator = Find-BalancedGroup $remaining 5 '{' '}'
      $afterNum = 6 + $numerator.Length + 1
      if($afterNum -ge $remaining.Length -or $remaining[$afterNum] -ne '{'){ throw 'Expected {denominator} after \frac{numerator}' }
      $denominator = Find-BalancedGroup $remaining $afterNum '{' '}'
      $consumed = $afterNum + $denominator.Length + 2
      if($Validate){ Render $numerator -Validate -MathOnly; Render $denominator -Validate -MathOnly }
      else { MathOn; Key 189 2; Start-Sleep -Milliseconds 60; Render $numerator -MathOnly; Key 9; Start-Sleep -Milliseconds 60; Render $denominator -MathOnly; Key 9; Start-Sleep -Milliseconds 70 }
    }
    elseif($remaining -match '^«([^«»|]+)\|([^«»|]+)»'){
      $consumed=$Matches[0].Length; $numerator=$Matches[1]; $denominator=$Matches[2]
      if($Validate){ Render $numerator -Validate -MathOnly; Render $denominator -Validate -MathOnly }
      else { MathOn; Key 189 2; Start-Sleep -Milliseconds 60; Render $numerator -MathOnly; Key 9; Start-Sleep -Milliseconds 60; Render $denominator -MathOnly; Key 9; Start-Sleep -Milliseconds 70 }
    }
    elseif($remaining -match '^\^(?:\{([^{}]+)\}|(\d+|[a-zA-Z]))'){
      $consumed=$Matches[0].Length; $power=if($Matches[1]){$Matches[1]}else{$Matches[2]}
      if($Validate){ Render $power -Validate -MathOnly }
      else { MathOn; Key 85 4; Render $power -MathOnly; Key 9; Start-Sleep -Milliseconds 85 }
    }
    elseif($remaining -match '^_(?:\{([^{}]+)\}|(\d+|[a-zA-Z]))'){
      $consumed=$Matches[0].Length; $index=if($Matches[1]){$Matches[1]}else{$Matches[2]}
      if($Validate){ Render $index -Validate -MathOnly }
      else { MathOn; Key 78 4; Render $index -MathOnly; Key 9; Start-Sleep -Milliseconds 85 }
    }
    elseif($script:points.ContainsKey($ch)){ if(!$Validate){ MathOn; NativeSymbol $ch } }
    elseif($ch -eq '|'){
      if($delimiters.Count -and $delimiters.Peek() -eq '|'){
        [void]$delimiters.Pop()
        if(!$Validate){ MathOn; Key 9; Start-Sleep -Milliseconds 70 }
      } else {
        $delimiters.Push('|')
        if(!$Validate){ MathOn; Ensure-BracketsExpanded; Click 254 142; Start-Sleep -Milliseconds 120 }
      }
    }
    elseif($ch -eq '('){
      $delimiters.Push(')'); if(!$Validate){ MathOn; Key 57 2 }
    }
    elseif($ch -eq '['){
      $delimiters.Push(']'); if(!$Validate){ MathOn; Type-Ascii $ch }
    }
    elseif($ch -eq ')' -or $ch -eq ']'){
      if(!$delimiters.Count -or $delimiters.Pop() -ne $ch){ throw "Unmatched delimiter '$ch'" }
      if(!$Validate){ MathOn; if($ch -eq ')'){ Key 48 2 } else { Type-Ascii $ch } }
    }
    elseif($remaining -match "^((?:(?!vec\(|overline\()[A-Za-z0-9=,+\-*/<>'])+)"){
      $chunk=$Matches[1]; $consumed=$chunk.Length; if(!$Validate){ MathOn; Type-Ascii $chunk }
    }
    elseif($ch -eq ' '){
      $consumed=$remaining.Length-$remaining.TrimStart(' ').Length
      if(!$Validate -and !$MathOnly -and $remaining.Length -eq $line.Length){ PlainOn; Type-Text (' '*$consumed) }
    }
    elseif(!$MathOnly -and !$delimiters.Count -and $remaining -match '^([\u3400-\u9FFF，.。；：、？！“”‘’（）【】《》—…]+)'){
      $chunk=$Matches[1]; $consumed=$chunk.Length; if(!$Validate){ PlainOn; Type-Text ($chunk.Replace('。','.')) }
    }
    else { throw "Unexpected input: $remaining" }
    $remaining=$remaining.Substring($consumed)
  }
  if($delimiters.Count){ throw "Missing closing delimiter '$($delimiters.Peek())'" }
}
$points=@{
  '≠'=@(133,105);'≡'=@(169,105);'≈'=@(205,105);'±'=@(241,105);'∓'=@(277,105);'⩽'=@(313,105);'⩾'=@(349,105);
  '×'=@(133,179);'÷'=@(169,179);'·'=@(205,179);'∞'=@(277,179);'∝'=@(313,179);'°'=@(97,179);
  '△'=@(504,116);'⊙'=@(576,116);'⊥'=@(685,116);'∥'=@(721,116);'∠'=@(576,168);'∽'=@(685,168);'≌'=@(721,168);
  '∈'=@(839,116);'∉'=@(876,116);'∪'=@(912,116);'∩'=@(948,116);'⊂'=@(1055,116);'⊃'=@(1092,116);'⊆'=@(1127,116);'⊇'=@(839,168);'∅'=@(1127,168);
  'α'=@(1333,105);'β'=@(1369,105);'γ'=@(1405,105);'δ'=@(1441,105);'ε'=@(1477,105);'ζ'=@(1513,105);'η'=@(1549,105);'θ'=@(1585,105);
  'λ'=@(1405,142);'μ'=@(1441,142);'π'=@(1585,142);'ρ'=@(1333,179);'σ'=@(1369,179);'τ'=@(1405,179);'φ'=@(1477,179);'ω'=@(1585,179)
}
$points['≤']=$points['⩽']
$points['≥']=$points['⩾']
$path=(Resolve-Path -LiteralPath $InputPath).ProviderPath
$draftDir=Split-Path -Parent $path
$lines=[IO.File]::ReadAllLines($path,[Text.UTF8Encoding]::new($false,$true))
if(!$lines.Count){ throw 'The input draft is empty.' }
$entries = for($offset=0; $offset -lt $lines.Count; $offset++){
  $number=$offset+1
  $line=$lines[$offset]
  try {
    if($line -ceq '@system'){
      if($offset+3 -ge $lines.Count){ throw 'Expected three equation rows after @system.' }
      $rows=$lines[($offset+1)..($offset+3)]
      foreach($row in $rows){
        if([string]::IsNullOrWhiteSpace($row)){ throw 'Equation rows cannot be blank.' }
        Render $row -Validate -MathOnly
      }
      [pscustomobject]@{ Number=$number; Rows=$rows; Figure=$null; Wrap='inline'; Text='' }
      $offset+=3
    }
    elseif($line -match '^@figure(?:\[(inline|right|left)\])?\s+(.+)$'){
      $wrap = if($Matches[1]){ $Matches[1] } else { 'inline' }
      $rawSpec = $Matches[2].Trim()
      $specPath = if([IO.Path]::IsPathRooted($rawSpec)){ $rawSpec } else { Join-Path $draftDir $rawSpec }
      if(!(Test-Path -LiteralPath $specPath -PathType Leaf)){ throw "Missing figure spec: $specPath" }
      [pscustomobject]@{ Number=$number; Rows=$null; Figure=(Resolve-Path -LiteralPath $specPath).ProviderPath; Wrap=$wrap; Text='' }
    }
    else {
      Render $line -Validate
      [pscustomobject]@{ Number=$number; Rows=$null; Figure=$null; Wrap='inline'; Text=$line }
    }
  } catch { throw "Draft line ${number}: $_" }
}
function Resolve-Python {
  foreach($cmd in @('python', 'py')) {
    $c = Get-Command $cmd -ErrorAction SilentlyContinue | Where-Object { $_.Source -notlike '*\WindowsApps\*' } | Select-Object -First 1
    if($c){ return $c.Source }
  }
  $localPyRoot = Join-Path $env:LOCALAPPDATA 'Programs\Python'
  if(Test-Path -LiteralPath $localPyRoot){
    $found = Get-ChildItem -LiteralPath $localPyRoot -Filter python.exe -Recurse -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
    if($found){ return $found.FullName }
  }
  throw 'Python 3 executable not found; install Python or add it to PATH.'
}
if($CheckOnly){
  $py = Resolve-Python
  foreach($e in $entries | Where-Object Figure){
    $tmp = Join-Path $env:TEMP ("ee-chk-{0}.emf" -f $e.Number)
    & $py (Join-Path $PSScriptRoot 'figure.py') $e.Figure --out $tmp --strict | Out-Null
    if($LASTEXITCODE -ne 0){ throw "Draft line $($e.Number): figure.py failed or overlap detected on $($e.Figure)" }
  }
  "Validated $($lines.Count) draft lines; no window input sent."; return
}
if($SavePath){
  $SavePath=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($SavePath)
  if([IO.Path]::GetExtension($SavePath) -ne '.wsd' -or !(Test-Path -LiteralPath (Split-Path $SavePath) -PathType Container)){
    throw 'SavePath must be a .wsd path in an existing directory.'
  }
  if((Test-Path -LiteralPath $SavePath) -and !$Overwrite){
    throw "SavePath already exists (pass -Overwrite to replace): $SavePath"
  }
}
if($AuditImage){
  $AuditImage=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($AuditImage)
  if((Test-Path -LiteralPath $AuditImage) -or !(Test-Path -LiteralPath (Split-Path $AuditImage) -PathType Container) -or [IO.Path]::GetExtension($AuditImage) -ne '.png'){
    throw 'Audit image must be a new .png in an existing directory.'
  }
}
. "$PSScriptRoot\ui.ps1"
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
Focus-EE
$area=[Windows.Forms.Screen]::PrimaryScreen.WorkingArea
if(![UI]::IsZoomed($editorWindow) -or $area.X -ne 0 -or $area.Y -ne 0 -or $area.Width -ne 2560 -or $area.Height -ne 1528){
  throw 'The ribbon geometry is not the tested profile. Use manual entry.'
}
if(@(135,773,856 | Where-Object { (ColorAt $_ 49) -eq 'fffafafa' }).Count -ne 1){
  throw 'Open the Text, Formula, or Symbols tab on the tested ribbon layout.'
}
$owningProcess=0
$editThread=[UI]::GetWindowThreadProcessId($editorWindow,[ref]$owningProcess)
if($InitFont){ Init-Font }
$mode='plain'
$pyCmd = Resolve-Python
foreach($entry in $entries){
  Confirm-Document
  Keep-English
  if($entry.Figure){
    PlainOn
    $tmpEmf = Join-Path $env:TEMP ("ee-fig-{0}.emf" -f $entry.Number)
    & $pyCmd (Join-Path $PSScriptRoot 'figure.py') $entry.Figure --out $tmpEmf --paste --title $ExpectedTitle --wrap $entry.Wrap | Out-Null
    if($LASTEXITCODE -ne 0){ throw "figure.py failed on $($entry.Figure)" }
    $script:mode='plain'
    if($entry.Wrap -eq 'inline'){ Key 13; Start-Sleep -Milliseconds 90 }
    "Entered figure line $($entry.Number) ($($entry.Wrap))"
    continue
  }
  if($entry.Rows){ SystemOfEquations $entry.Rows }
  else { Render $entry.Text }
  PlainOn
  Start-Sleep -Milliseconds 125
  Key 13
  Start-Sleep -Milliseconds 90
  "Entered draft line $($entry.Number)"
}
Start-Sleep -Milliseconds 400
Confirm-Document
if($SavePath){
  if($Overwrite -and (Test-Path -LiteralPath $SavePath)){ Remove-Item -LiteralPath $SavePath -Force }
  Key 83 2
  $saveDlg = Dialog '另存为'
  $fnBox = Control $saveDlg '1001'
  Click-Control $fnBox; Start-Sleep -Milliseconds 100
  [UI]::Key(65, 2); Start-Sleep -Milliseconds 50
  [UI]::Text($SavePath); Start-Sleep -Milliseconds 120
  [UI]::Key(13)
  for($w=0; $w -lt 40; $w++){
    Start-Sleep -Milliseconds 100
    if((Test-Path -LiteralPath $SavePath) -and ([UI]::GetForegroundWindow() -eq $editorWindow)){ break }
  }
  if(!(Test-Path -LiteralPath $SavePath) -or (Get-Item -LiteralPath $SavePath).Length -le 0){
    throw "Save failed: $SavePath not created."
  }
  $ExpectedTitle = [UI]::Title($editorWindow)
  "Saved document: $SavePath ($ExpectedTitle)"
}
if($AuditImage){ Save-AuditImage $AuditImage }
