param(
 [Parameter(Mandatory=$true)][string]$Application,
 [string]$DataDirectory = (Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'DocForge'),
 [int]$IgnoreProcessId = 0, [int]$WaitForProcess = 0,
 [switch]$Register, [switch]$Preflight, [switch]$CheckMiKTeX, [switch]$RemoveData, [switch]$RemoveMiKTeX,
 [string]$Report = (Join-Path $env:TEMP 'DocForge-cleanup.json')
)
$ErrorActionPreference='Stop'
$result=[ordered]@{success=$false; phase='starting'; removed=@(); preserved=@(); error=$null}
function Canonical([string]$path) {
 if (![IO.Path]::IsPathRooted($path)) {throw 'Absolute paths required'}
 $full=[IO.Path]::GetFullPath($path).TrimEnd('\')
 if ($full -eq [IO.Path]::GetPathRoot($full).TrimEnd('\')) {throw 'Volume root is not an application directory'}
 return $full
}
function No-Links([string]$path) {
 $current=$path
 while($current) {
  if(Test-Path -LiteralPath $current) {
   $item=Get-Item -LiteralPath $current -Force
   if($item.Attributes -band [IO.FileAttributes]::ReparsePoint){throw "Link or junction: $current"}
  }
  $current=[IO.Path]::GetDirectoryName($current)
 }
}
function Tree([string]$path) {
 No-Links $path
 if(!(Test-Path -LiteralPath $path)){return}
 foreach($item in Get-ChildItem -LiteralPath $path -Force) {
  No-Links $item.FullName
  if($item.PSIsContainer){Tree $item.FullName}else{$item.FullName}
 }
}
function Hash([string]$path) {
 $stream=[IO.File]::OpenRead($path)
 try {return ([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($stream))).Replace('-','').ToLowerInvariant()} finally {$stream.Dispose()}
}
function Empty-Directories([string]$path) {
 if(!(Test-Path -LiteralPath $path)){return}
 No-Links $path
 foreach($item in Get-ChildItem -LiteralPath $path -Directory -Force){Empty-Directories $item.FullName}
 if(@(Get-ChildItem -LiteralPath $path -Force).Count -eq 0){[IO.Directory]::Delete($path,$false)}
}
function Save { $result | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $Report -Encoding UTF8 }
function Verified-Receipt($root,$name) {
 $marker=Join-Path $root 'docforge-install.json'
 No-Links $marker
 if(!(Test-Path -LiteralPath $marker -PathType Leaf)){$result.preserved += "$root (unknown origin)";return}
 try {$receipt=Get-Content -LiteralPath $marker -Raw -Encoding UTF8 | ConvertFrom-Json} catch {$result.preserved += "$root (unreadable receipt)";return}
 if($receipt.schema -ne 1 -or $receipt.install_id -notmatch '^[0-9a-f]{32}$' -or !$receipt.version -or $receipt.source -notmatch '^https://' -or $receipt.owner -ne 'DocForge' -or $receipt.application -ne $Application -or $receipt.root -ne $root -or $receipt.component -ne $name -or !$receipt.files -or !$receipt.entry){$result.preserved += "$root (unverified or legacy receipt)";return}
 $entry=Canonical (Join-Path $root $receipt.entry)
 if(!$entry.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'Unsafe entry path'}
 No-Links $entry
 if(!(Test-Path -LiteralPath $entry -PathType Leaf) -or $receipt.files.PSObject.Properties[$receipt.entry].Value -ne $receipt.sha256 -or (Hash $entry) -ne $receipt.sha256){$result.preserved += "$root (entry changed)";return}
 return $receipt
}
try {
 $Application=Canonical $Application
 $DataDirectory=Canonical $DataDirectory
 No-Links $Application; No-Links $DataDirectory
 if($WaitForProcess){
  $result.phase='waiting'; Save
  $process=Get-Process -Id $WaitForProcess -ErrorAction SilentlyContinue
  if($process){
   $executable=$null
   try {$executable=$process.MainModule.FileName} catch {if(!$process.HasExited){throw}}
   if($executable){
    if(!$executable.StartsWith($Application+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'Invalid cleanup parent'}
   } elseif(!$process.HasExited){throw 'Cannot identify cleanup parent'}
   if(!$process.HasExited -and !$process.WaitForExit(60000)){throw 'Application did not close in time'}
  }
 }
 $sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
 $ownerFile=Join-Path $Application '.docforge-owner.json'
 No-Links $ownerFile
 $bytes=[Text.Encoding]::UTF8.GetBytes($Application.ToLowerInvariant())
 $id=([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($bytes))).Replace('-','').ToLowerInvariant()
 $client=Join-Path $DataDirectory ('.owners\'+$id+'.json')
 if($Register) {
  if(Test-Path -LiteralPath $ownerFile){
   $owner=Get-Content -LiteralPath $ownerFile -Raw -Encoding UTF8 | ConvertFrom-Json
   if($owner.sid -ne $sid){throw 'Owner or profile mismatch'}
   if($owner.application -ne $Application){@{schema=1; sid=$sid; application=$Application; data=$DataDirectory} | ConvertTo-Json | Set-Content -LiteralPath $ownerFile -Encoding UTF8}
  } else {
   @{schema=1; sid=$sid; application=$Application; data=$DataDirectory} | ConvertTo-Json | Set-Content -LiteralPath $ownerFile -Encoding UTF8
  }
  $owner=Get-Content -LiteralPath $ownerFile -Raw -Encoding UTF8 | ConvertFrom-Json
  $profiles=@($owner.data)+@($owner.profiles)+@($DataDirectory) | Where-Object {$_} | Select-Object -Unique
  @{schema=1; sid=$sid; application=$Application; data=$owner.data; profiles=@($profiles)} | ConvertTo-Json | Set-Content -LiteralPath $ownerFile -Encoding UTF8
  No-Links $client
  New-Item -ItemType Directory -Path (Split-Path $client) -Force | Out-Null
  @{application=$Application; sid=$sid} | ConvertTo-Json | Set-Content -LiteralPath $client -Encoding UTF8
  $result.phase='registered'; $result.success=$true; Save; exit 0
 }
 if(!(Test-Path -LiteralPath $ownerFile)){throw 'Missing installation owner record; automatic removal refused'}
 $owner=Get-Content -LiteralPath $ownerFile -Raw -Encoding UTF8 | ConvertFrom-Json
 if(!$PSBoundParameters.ContainsKey('DataDirectory')){$DataDirectory=Canonical $owner.data; No-Links $DataDirectory; $client=Join-Path $DataDirectory ('.owners\'+$id+'.json')}
 if($owner.schema -ne 1 -or $owner.sid -ne $sid -or $owner.application -ne $Application -or (@($owner.data)+@($owner.profiles)) -notcontains $DataDirectory){throw 'Owner or profile mismatch'}
 if($CheckMiKTeX){
  $directories=@($DataDirectory)
  if(!$PSBoundParameters.ContainsKey('DataDirectory')){$directories=@($owner.profiles)+@($owner.data)}
  foreach($directory in ($directories | Select-Object -Unique)){
   $root=Join-Path (Canonical $directory) 'components\miktex'
   if(Verified-Receipt $root 'miktex'){exit 0}
  }
  exit 2
 }
 if(!$PSBoundParameters.ContainsKey('DataDirectory') -and @($owner.profiles).Count -gt 1){
  foreach($profile in $owner.profiles){
   $arguments=@{Application=$Application; DataDirectory=$profile; Report=$Report; Preflight=$true; RemoveMiKTeX=[bool]$RemoveMiKTeX; RemoveData=[bool]$RemoveData}
   & $PSCommandPath @arguments
   if($LASTEXITCODE -ne 0){exit 1}
  }
  if(!$Preflight){
   foreach($profile in $owner.profiles){
    $arguments=@{Application=$Application; DataDirectory=$profile; Report=$Report; RemoveData=[bool]$RemoveData; RemoveMiKTeX=[bool]$RemoveMiKTeX}
    & $PSCommandPath @arguments
    if($LASTEXITCODE -ne 0){exit 1}
    $child=Get-Content -LiteralPath $Report -Raw -Encoding UTF8 | ConvertFrom-Json
    $result.removed += @($child.removed); $result.preserved += @($child.preserved)
   }
  }
  if($Preflight){$result.phase='preflight'}else{$result.phase='complete'}
  $result.success=$true; Save; exit 0
 }
 $appFiles=@(Tree $Application)
 foreach($path in $appFiles){
  if(!$IgnoreProcessId -and [IO.Path]::GetFileName($path) -notmatch '^unins[0-9]+\.(exe|dat|tmp)$'){$handle=[IO.File]::Open($path,'Open','Read','None'); $handle.Dispose()}
 }
 $null=@(Tree $DataDirectory)
 $processes=@(Get-CimInstance Win32_Process)
 $running=@($processes | Where-Object {$_.ProcessId -ne $IgnoreProcessId -and $_.ExecutablePath -and $_.ExecutablePath.StartsWith($Application+'\',[StringComparison]::OrdinalIgnoreCase) -and $_.Name -notmatch '^unins[0-9]+\.(exe|tmp)$'})
 if($running.Count){throw 'Close DocForge and its tasks before removal'}
 $installLock=Join-Path $DataDirectory 'components/.install.lock'
 if(Test-Path -LiteralPath $installLock){$handle=[IO.File]::Open($installLock,'Open','ReadWrite','None');$handle.Dispose()}
 $plans=@()
 foreach($name in @('pandoc','ffmpeg','chromium','miktex')) {
  $root=Join-Path $DataDirectory ('components\'+$name)
  if(!(Test-Path -LiteralPath $root)){continue}
  if($name -eq 'miktex' -and !$RemoveMiKTeX){$result.preserved += "$root (MiKTeX is kept by default)";continue}
  $marker=Join-Path $root 'docforge-install.json'
  $receipt=Verified-Receipt $root $name
  if(!$receipt){continue}
  $entry=Canonical (Join-Path $root $receipt.entry)
  $files=@()
  foreach($property in $receipt.files.PSObject.Properties) {
   $path=Canonical (Join-Path $root $property.Name)
   if(!$path.StartsWith($root+'\',[StringComparison]::OrdinalIgnoreCase) -or $path -eq $marker){throw 'Unsafe receipt path'}
   if(Test-Path -LiteralPath $path){
    if((Hash $path) -eq $property.Value){$files += $path}else{$result.preserved += "$path (changed file)"}
   }
  }
  if($files -notcontains $entry){$result.preserved += "$root (payload changed)";continue}
  $plans += @{root=$root; files=@($files | Where-Object {$_ -ne $entry})+@($entry); marker=$marker}
 }
 # Preflight all eligible files before changing registry or removing any file.
 foreach($plan in $plans){
  if(@($processes | Where-Object {$_.ExecutablePath -and $_.ExecutablePath.StartsWith($plan.root+'\',[StringComparison]::OrdinalIgnoreCase)}).Count){throw "Component is in use: $($plan.root)"}
 }
 foreach($plan in $plans){foreach($path in $plan.files){$handle=[IO.File]::Open($path,'Open','Read','None');$handle.Dispose()}}
 if($Preflight){$result.phase='preflight'; $result.success=$true; Save; exit 0}
 $result.phase='cleanup'; Save
 $base='HKCU:\Software\Classes\SystemFileAssociations'
 $expected='"'+(Join-Path $Application 'DocForge.exe')+'" "%1"'
 foreach($extension in Get-ChildItem $base -ErrorAction SilentlyContinue) {
  $verb=Join-Path $extension.PSPath 'shell\DocForge'
  $command=Join-Path $verb 'command'
  if(Test-Path $command){
   if((Get-Item $command).GetValue('') -eq $expected){
    if(@(Get-ChildItem $verb).Count -ne 1 -or @(Get-ChildItem $command).Count -ne 0){throw 'Unknown integration subtree'}
    Remove-Item -LiteralPath $command
    Remove-Item -LiteralPath $verb
    $result.removed += $verb
   }
  }
 }
 $link=Join-Path ([Environment]::GetFolderPath('SendTo')) 'DocForge.lnk'
 No-Links $link
 if(Test-Path -LiteralPath $link){
  $shortcut=(New-Object -ComObject WScript.Shell).CreateShortcut($link)
  if($shortcut.TargetPath -eq (Join-Path $Application 'DocForge.exe') -and !$shortcut.Arguments){Remove-Item -LiteralPath $link; $result.removed += $link}
 }
 foreach($plan in $plans){
  foreach($path in $plan.files){No-Links $path; Remove-Item -LiteralPath $path; $result.removed += $path}
  Remove-Item -LiteralPath $plan.marker
  Empty-Directories $plan.root
 }
 $others=@()
 foreach($record in Get-ChildItem (Join-Path $DataDirectory '.owners') -Filter '*.json' -ErrorAction SilentlyContinue){
  if($record.FullName -ne $client){
   $other=Get-Content -LiteralPath $record.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
   if(!$other.application -or (Test-Path -LiteralPath $other.application)){$others += $record.FullName}
  }
 }
 if(!$others.Count -and (Test-Path -LiteralPath $installLock) -and (Get-Item -LiteralPath $installLock).Length -eq 0){Remove-Item -LiteralPath $installLock; $result.removed += $installLock}
 if($RemoveData -and !$others.Count){
  $known=@('settings.json','logs\docforge.log','logs\docforge.log.1','logs\docforge.log.2','logs\docforge.log.3')
  foreach($relative in $known){$path=Join-Path $DataDirectory $relative; if(Test-Path -LiteralPath $path){No-Links $path; Remove-Item -LiteralPath $path; $result.removed += $path}}
 } elseif($RemoveData){$result.preserved += 'Settings and logs are shared with another copy'}
 if(Test-Path -LiteralPath $client){Remove-Item -LiteralPath $client}
 $result.phase='complete'; $result.success=$true; Save; exit 0
} catch { $result.phase='error'; $result.success=$false; $result.error=($_ | Out-String); Save; exit 1 }
