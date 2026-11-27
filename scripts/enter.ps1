[CmdletBinding(DefaultParameterSetName='Entry')]
param(
  [Parameter(Mandatory)][string]$InputPath,
  [Parameter(Mandatory,ParameterSetName='Entry')][string]$ExpectedTitle,
  [Parameter(ParameterSetName='Entry')][string]$AuditImage,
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
function MathOn { if($script:mode -ne 'math'){ Key 117; Start-Sleep -Milliseconds 30; $script:mode='math' } }
function PlainOn { if($script:mode -eq 'math'){ Key 32; Start-Sleep -Milliseconds 30; $script:mode='plain' } }
function ColorAt([int]$x,[int]$y){
  $pixel=[Drawing.Bitmap]::new(1,1)
  $graphics=[Drawing.Graphics]::FromImage($pixel)
  try { $graphics.CopyFromScreen($x,$y,0,0,$pixel.Size); $pixel.GetPixel(0,0).Name }
  finally { $graphics.Dispose(); $pixel.Dispose() }
}
function Ribbon([string]$name) {
  Confirm-Document
  $tabX=switch($name){ 'text'{135} 'formula'{773} 'symbols'{856} }
  for($attempt=0;$attempt -lt 4;$attempt++){
    if((ColorAt $tabX 49) -eq 'fffafafa'){ return }
    Click ($tabX+24) 60
    [void][UI]::SetCursorPos(10,12)
    Start-Sleep -Milliseconds 150
  }
  if((ColorAt $tabX 49) -ne 'fffafafa'){ throw "Ribbon not active: $name" }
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
  Start-Sleep -Milliseconds 210
  Ribbon 'symbols'
  $point=$script:points[$symbol]; Confirm-Document; Click $point[0] $point[1]; Start-Sleep -Milliseconds 220
}
function SystemOfEquations([string[]]$rows) {
  MathOn; Ribbon 'formula'; Click 103 141; Key 77 4
  $dialog=Dialog '稀疏矩阵'
  Input-Control (Control $dialog '5571') '1'
  Input-Control (Control $dialog '5573') '3'
  Click-Control (Control $dialog '5016')
  Click-Control (Control $dialog '1')
  Start-Sleep -Milliseconds 180
  Confirm-EE
  foreach($row in $rows) { Render $row -MathOnly; Key 9; Start-Sleep -Milliseconds 80 }
  Key 9
}
function Render([string]$line,[switch]$Validate,[switch]$MathOnly){
  $remaining=$line
  $delimiters=[Collections.Generic.Stack[string]]::new()
  while($remaining.Length -gt 0){
    $consumed=1
    $ch=$remaining.Substring(0,1)
    if(!$MathOnly -and $remaining.StartsWith('@blank')){
      if(!$Validate){ MathOn; Type-Text ('　'*4) }; $consumed=6
    }
    elseif($remaining -match '^«([^«»|]+)\|([^«»|]+)»'){
      $consumed=$Matches[0].Length; $numerator=$Matches[1]; $denominator=$Matches[2]
      if($Validate){ Render $numerator -Validate -MathOnly; Render $denominator -Validate -MathOnly }
      else { MathOn; Key 189 2; Render $numerator -MathOnly; Key 9; Render $denominator -MathOnly; Key 9 }
    }
    elseif($remaining -match '^\^(\d+|[a-z])'){
      $consumed=$Matches[0].Length; $power=$Matches[1]
      if(!$Validate){ MathOn; Key 85 4; Type-Ascii $power; Key 9; Start-Sleep -Milliseconds 85 }
    }
    elseif($remaining -match '^_(?:\{([a-zA-Z0-9+\-]+)\}|(\d+|[a-z]))'){
      $consumed=$Matches[0].Length; $index=if($Matches[1]){$Matches[1]}else{$Matches[2]}
      if(!$Validate){ MathOn; Key 78 4; Type-Ascii $index; Key 9; Start-Sleep -Milliseconds 85 }
    }
    elseif($script:points.ContainsKey($ch)){ if(!$Validate){ MathOn; NativeSymbol $ch } }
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
    elseif($remaining -match '^([A-Za-z0-9=,+\-]+)'){
      $chunk=$Matches[1]; $consumed=$chunk.Length; if(!$Validate){ MathOn; Type-Ascii $chunk }
    }
    elseif($ch -eq ' '){
      $consumed=$remaining.Length-$remaining.TrimStart(' ').Length
      if(!$Validate -and !$MathOnly -and $remaining.Length -eq $line.Length){ PlainOn; Type-Text (' '*$consumed) }
    }
    elseif(!$MathOnly -and !$delimiters.Count -and $remaining -match '^([\u3400-\u9FFF，.。；：、？！“”‘’（）【】]+)'){
      $chunk=$Matches[1]; $consumed=$chunk.Length; if(!$Validate){ PlainOn; Type-Text ($chunk.Replace('。','.')) }
    }
    else { throw "Unexpected input: $remaining" }
    $remaining=$remaining.Substring($consumed)
  }
  if($delimiters.Count){ throw "Missing closing delimiter '$($delimiters.Peek())'" }
}
$points=@{'α'=@(1512,105);'β'=@(1555,105);'γ'=@(1598,105);'π'=@(1814,143);'∈'=@(956,116);'≠'=@(145,105);'⩽'=@(360,105);'⩾'=@(403,105);'×'=@(145,179);'·'=@(230,179)}
$points['≤']=$points['⩽']
$points['≥']=$points['⩾']
$path=(Resolve-Path -LiteralPath $InputPath).ProviderPath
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
      [pscustomobject]@{ Number=$number; Rows=$rows; Text='' }
      $offset+=3
    } else {
      Render $line -Validate
      [pscustomobject]@{ Number=$number; Rows=$null; Text=$line }
    }
  } catch { throw "Draft line ${number}: $_" }
}
if($CheckOnly){ "Validated $($lines.Count) draft lines; no window input sent."; return }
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
$mode='plain'
foreach($entry in $entries){
  Confirm-Document
  Keep-English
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
if($AuditImage){ Save-AuditImage $AuditImage }
