param([string]$FixedRuntime="", [string]$MirrorRoot="", [switch]$UpgradeFrom2)
$ErrorActionPreference='Stop'
if ($env:USERNAME -notlike 'DocForge*' -or !(Test-Path C:/B09Input/setup.exe)) {throw 'Disposable Sandbox test profile required'}
$report=[ordered]@{success=$false; checks=@(); phase='install'}
function Save { $report | ConvertTo-Json -Depth 15 | Set-Content C:/B09Results/acceptance.json -Encoding UTF8 }
function Check($name,$condition) { if (!$condition) { throw "FAILED: $name" }; $report.checks += $name; Save }
function Wait-For($test) { $end=(Get-Date).AddSeconds(45); do { if (& $test) {return}; Start-Sleep -Milliseconds 250 } while ((Get-Date) -lt $end); throw 'Wait timeout' }
function Open-CDP($port) {
 $script:ws=New-Object System.Net.WebSockets.ClientWebSocket
 Wait-For {
  $candidates=Invoke-RestMethod "http://127.0.0.1:$port/json/list"
  foreach($candidate in $candidates) { if($candidate.type -eq 'page' -and $candidate.webSocketDebuggerUrl) {$script:cdpPageTarget=$candidate; return $true} }
  return $false
 }
 $null=$script:ws.ConnectAsync([Uri]$script:cdpPageTarget.webSocketDebuggerUrl,[Threading.CancellationToken]::None).GetAwaiter().GetResult()
}
$script:seq=0
function Eval($expression) {
 $script:seq++
 $message=@{id=$script:seq; method='Runtime.evaluate'; params=@{expression=$expression; awaitPromise=$true; returnByValue=$true}} | ConvertTo-Json -Depth 8 -Compress
 $bytes=[Text.Encoding]::UTF8.GetBytes($message)
 $cancel=New-Object Threading.CancellationTokenSource
 $cancel.CancelAfter(30000)
 $null=$script:ws.SendAsync([ArraySegment[byte]]::new($bytes),[Net.WebSockets.WebSocketMessageType]::Text,$true,$cancel.Token).GetAwaiter().GetResult()
 do {
  $stream=New-Object IO.MemoryStream
  do {
   $buffer=New-Object byte[] 65536
   $received=$script:ws.ReceiveAsync([ArraySegment[byte]]::new($buffer),$cancel.Token).GetAwaiter().GetResult()
   $stream.Write($buffer,0,$received.Count)
  } while (!$received.EndOfMessage)
  $reply=[Text.Encoding]::UTF8.GetString($stream.ToArray()) | ConvertFrom-Json
 } while ($reply.id -ne $script:seq)
 $cancel.Dispose()
 if ($reply.result.exceptionDetails) {throw ($reply.result.exceptionDetails | ConvertTo-Json -Depth 5)}
 return $reply.result.result.value
}

$base=Join-Path $env:LOCALAPPDATA 'DocForgeB09'
$a=Join-Path $base 'A'; $b=Join-Path $base 'B'
$data=Join-Path ([Environment]::GetFolderPath('ApplicationData')) 'DocForge'
$custom=Join-Path $base 'custom-data'
$files=Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'B09-documents'
New-Item $base,$files -ItemType Directory -Force | Out-Null
function Install-A {
 $params='/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /TASKS=sendto /DIR="'+$a+'" /LOG=C:\B09Results\installer.log'
 $p=Start-Process -WindowStyle Hidden C:/B09Input/setup.exe -ArgumentList $params -PassThru -Wait
 Check 'install/reinstall exit 0' ($p.ExitCode -eq 0)
}
function Start-App($root,$port,$profile) {
 if($profile){$env:DOCFORGE_DATA=$profile}else{Remove-Item Env:DOCFORGE_DATA -ErrorAction SilentlyContinue}
 $env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--remote-debugging-port=$port --remote-debugging-address=127.0.0.1"
 $env:WEBVIEW2_USER_DATA_FOLDER=Join-Path $base "webview-$port"
 $p=Start-Process -WindowStyle Hidden (Join-Path $root 'DocForge.exe') -PassThru
 Wait-For {try{$null=Invoke-RestMethod "http://127.0.0.1:$port/json/list";return $true}catch{return $false}}
 Open-CDP $port
 Wait-For {Eval '!!(window.pywebview && window.pywebview.api && document.querySelector("#panFormatSelect").options.length>5)'}
 return $p
}
function Close-App($p) {
 try {$null=Eval 'window.pywebview.api.on_closing()'}catch{if($_.Exception.InnerException -isnot [Net.WebSockets.WebSocketException]){throw}}
 $script:ws.Dispose()
 Wait-For {$p.HasExited}
 Check 'normal application exit' ($p.ExitCode -eq 0)
}
function Digest($path) {
 $stream=[IO.File]::OpenRead($path)
 try{return ([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($stream))).Replace('-','').ToLowerInvariant()}finally{$stream.Dispose()}
}
function Fixture($name,$application,$dataRoot) {
 $root=Join-Path $dataRoot ('components\'+$name)
 New-Item $root -ItemType Directory -Force | Out-Null
 $entry=Join-Path $root 'tool.exe'; [IO.File]::WriteAllText($entry,'test-only removal fixture')
 $receipt=@{schema=1; owner='DocForge'; install_id=[Guid]::NewGuid().ToString('N'); version='fixture'; source='https://example.org/fixture'; component=$name; application=$application; root=$root; entry='tool.exe'; sha256=(Digest $entry); files=@{'tool.exe'=(Digest $entry)}}
 if($name -eq 'miktex'){$auxiliary=Join-Path $root 'runtime.log';[IO.File]::WriteAllText($auxiliary,'initial log');$receipt.files['runtime.log']=Digest $auxiliary}
 $receipt | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $root 'docforge-install.json') -Encoding UTF8
 if($name -eq 'miktex'){[IO.File]::WriteAllText($auxiliary,'log changed after usage')}
 return $entry
}
function Uninstall-A($options) {
 $params='/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=C:\B09Results\uninstaller.log '+$options
 $p=Start-Process -WindowStyle Hidden (Join-Path $a 'unins000.exe') -ArgumentList $params -PassThru -Wait
 Check 'uninstall exit 0' ($p.ExitCode -eq 0)
}
try {
 Save
 if($FixedRuntime){$env:WEBVIEW2_BROWSER_EXECUTABLE_FOLDER=$FixedRuntime; $report.fixed_runtime=$FixedRuntime}
 if($MirrorRoot){
  $env:PLAYWRIGHT_DOWNLOAD_HOST='http://127.0.0.1:8809'
  $mirror=Start-Process -WindowStyle Hidden powershell.exe -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File "'+$PSScriptRoot+'\mirror.ps1" -Root "'+$MirrorRoot+'"') -PassThru
  $report.download_mode='offline localhost mirror of official Playwright archives'
 }
 $runtime=Get-ChildItem (Join-Path ([Environment]::GetEnvironmentVariable('ProgramFiles(x86)')) 'Microsoft/EdgeWebView/Application') -Filter msedgewebview2.exe -Recurse | Select-Object -First 1 -ExpandProperty FullName
 $runtimeHash=Digest $runtime
 $systemPandoc=Join-Path $env:LOCALAPPDATA 'Pandoc/pandoc.exe'
 New-Item (Split-Path $systemPandoc) -ItemType Directory -Force | Out-Null
 Copy-Item C:/B09Input/system-pandoc.exe $systemPandoc
 $systemHash=Digest $systemPandoc
 $oldParams='/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /TASKS=sendto /DIR="'+$a+'"'
 $old=Start-Process -WindowStyle Hidden C:/B09Input/old-setup.exe -ArgumentList $oldParams -PassThru -Wait
 Check 'previous installer exit 0' ($old.ExitCode -eq 0)
 if ($UpgradeFrom2) {
  $exe=Join-Path $a 'DocForge.exe'
  $settings=Join-Path $data 'settings.json'
  Check 'released 2.0.0 installed' ((Get-Item $exe).VersionInfo.ProductVersion -eq '2.0.0')
  $p=Start-App $a 9221 ''
  $null=Eval 'window.pywebview.api.set_language("en")'
  $null=Eval 'window.pywebview.api.save_setting("ui/theme","light")'
  $null=Eval 'window.pywebview.api.save_preset("Upgrade",{format:"html",toc:true})'
  $response=Eval 'window.pywebview.api.set_windows_integration(true,true)'
  Check '2.0.0 Explorer integration enabled' ($response.status -eq 'ok')
  Close-App $p
  $before=Digest $settings
 } else {
  Check 'pre-B09 install has no cleanup owner record' (!(Test-Path (Join-Path $a '.docforge-owner.json')))
 }
 Install-A
 if ($UpgradeFrom2) {
  $version=(Get-Item C:/B09Input/setup.exe).VersionInfo.ProductVersion.Trim()
  Check 'upgraded binary matches installer version' (([version]$version -gt [version]'2.0.0') -and (Get-Item $exe).VersionInfo.ProductVersion -eq $version)
  Check 'settings file preserved' ((Digest $settings) -eq $before)
 }
 $p=Start-App $a 9222 ''
 if ($UpgradeFrom2) {
  $state=Eval 'window.pywebview.api.get_initial_state().then(s => ({language:s.language,settings:s.settings,presets:s.presets}))'
  Check 'language, theme and preset preserved' ($state.language -eq 'en' -and $state.settings.'ui/theme' -eq 'light' -and $state.presets.Upgrade.format -eq 'html' -and $state.presets.Upgrade.toc)
  $state=Eval 'window.pywebview.api.get_windows_integration()'
  Check 'integration preserved' ($state.context_menu -and $state.sendto)
  $icon=Join-Path $a '_internal\resources\app.ico'
  $link=Join-Path ([Environment]::GetFolderPath('SendTo')) 'DocForge.lnk'
  $shortcut=(New-Object -ComObject WScript.Shell).CreateShortcut($link)
  $key=Get-Item 'HKCU:\Software\Classes\SystemFileAssociations\.md\shell\DocForge'
  Check 'Explorer command and SendTo use installed icon' ((Test-Path $icon) -and $key.GetValue('Icon') -eq $icon -and $shortcut.IconLocation.Split(',')[0] -eq $icon)
  $shell=New-Object -ComObject Shell.Application
  $first=Join-Path $files 'после обновления.md'
  $second=Join-Path $files 'через ярлык.md'
  [IO.File]::WriteAllText($first,'# Upgrade')
  Copy-Item $first $second
  $item=$shell.NameSpace($files).ParseName((Split-Path $first -Leaf))
  $verb=$item.Verbs() | Where-Object {$_.Name.Replace('&','') -eq 'Convert with DocForge'} | Select-Object -First 1
  Check 'Explorer enumerates context verb' ($null -ne $verb)
  $verb.DoIt()
  Wait-For {(Eval 'document.querySelector("#panInputs .source-info")?.title') -eq $first}
  $shell.ShellExecute($link,('"'+$second+'"'),$files,'open',0)
  Wait-For {(Eval 'document.querySelector("#panInputs .source-info")?.title') -eq $second}
  Check 'both Explorer actions delivered Cyrillic paths' $true
 }
 $response=Eval 'window.pywebview.api.set_windows_integration(true,true)'
 Check 'integration enabled in application' ($response.status -eq 'ok')
 $report.phase='real Chromium install'; Save
 Wait-For { $state=Eval 'window.pywebview.api.check_components()'; return !$state.checking }
 $response=Eval 'window.pywebview.api.install_component("chromium")'
 Check 'Chromium installation started' ($response.status -eq 'started')
 $end=(Get-Date).AddMinutes(8)
 do {
  Start-Sleep -Seconds 2
  $state=Eval 'window.pywebview.api.get_installation_state()'
  if($state.status -in @('error','cancelled')){throw ($state | ConvertTo-Json -Depth 5)}
 }while($state.status -ne 'ready' -and (Get-Date) -lt $end)
 Check 'real Chromium installed' ($state.status -eq 'ready')
 $source=Join-Path $files 'исходный файл.md'; [IO.File]::WriteAllText($source,"# B09`n`nДокумент сохранён.",[Text.Encoding]::UTF8)
 $target=Join-Path $files 'результат.html'
 $args=@($source,$target) | ConvertTo-Json -Compress
 $response=Eval "window.pywebview.api.start_pandoc([$args[0]],'html',$args[1],{},'ask')"
 Check 'conversion started' ($response.status -eq 'started')
 Wait-For {Test-Path $target}
 Check 'converted document content' (([IO.File]::ReadAllText($target)).Contains('Документ сохранён'))
 $original=Digest $target
 $busy=Start-Process -WindowStyle Hidden (Join-Path $a 'unins000.exe') -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -PassThru -Wait
 Check 'busy uninstall refused' ($busy.ExitCode -ne 0 -and (Test-Path (Join-Path $a 'DocForge.exe')))
 $response=Eval 'window.pywebview.api.set_windows_integration(false,false)'
 Check 'first copy integration disabled before transfer' ($response.status -eq 'ok')
 Close-App $p
 $report.phase='second copy'; Save
 New-Item $b -ItemType Directory -Force | Out-Null
 if ($UpgradeFrom2) {
  Expand-Archive -LiteralPath C:/B09Input/portable.zip -DestinationPath $b
  Check 'portable and installed EXEs match' ((Digest (Join-Path $b 'DocForge.exe')) -eq (Digest $exe))
 } else {
  Copy-Item (Join-Path $a '*') $b -Recurse -Force
 }
 $p=Start-App $b 9223 ''
 $null=Eval 'window.pywebview.api.set_language("en")'
 $response=Eval 'window.pywebview.api.set_windows_integration(true,true)'
 Check 'second copy owns integration' ($response.status -eq 'ok')
 Close-App $p
 $settings=Join-Path $data 'settings.json'
 $miktex=Fixture 'miktex' $a $data
 $unknown=Join-Path $data 'components\legacy\keep.txt'; New-Item (Split-Path $unknown) -ItemType Directory -Force | Out-Null; [IO.File]::WriteAllText($unknown,'unknown')
 $commandPath='HKCU:\Software\Classes\SystemFileAssociations\.md\shell\DocForge\command'
 $secondCommand=(Get-Item $commandPath).GetValue('')
 $command='"'+(Join-Path $a 'DocForge.exe')+'" "%1"'
 New-Item 'HKCU:\Software\Classes\SystemFileAssociations\.b09-old\shell\DocForge\command' -Force | Out-Null
 Set-Item 'HKCU:\Software\Classes\SystemFileAssociations\.b09-old\shell\DocForge\command' -Value $command
 New-ItemProperty 'HKCU:\Software\Classes\SystemFileAssociations\.b09-old' -Name keep -Value 'preserved' -Force | Out-Null
 [IO.File]::WriteAllText((Join-Path $a 'DocForge.exe'),'broken exe')
 Uninstall-A '/REMOVEDATA'
 Check 'uninstall works with broken main exe' (!(Test-Path (Join-Path $a 'DocForge.exe')))
 Check 'real Chromium removed' (!(Test-Path (Join-Path $data 'components\chromium')))
 Check 'second-copy integration preserved by uninstall' ((Get-Item $commandPath).GetValue('') -eq $secondCommand)
 Check 'MiKTeX kept by default' (Test-Path $miktex)
 Check 'unknown component preserved' (Test-Path $unknown)
 Check 'shared settings kept for copy B' (Test-Path $settings)
 Check 'old extension command removed' (!(Test-Path 'HKCU:\Software\Classes\SystemFileAssociations\.b09-old\shell\DocForge'))
 Check 'association value preserved' ((Get-ItemProperty 'HKCU:\Software\Classes\SystemFileAssociations\.b09-old').keep -eq 'preserved')
 Check 'documents and results preserved' ((Test-Path $source) -and (Digest $target) -eq $original)
 $report.phase='reinstall and explicit cleanup'; Save
 Install-A
 $p=Start-App $a 9224 $custom
 $null=Eval 'window.pywebview.api.set_language("ru")'
 $state=Eval 'window.pywebview.api.get_initial_state().then(s => ({format_count:s.formats.length}))'
 Check 'reinstalled application works' ($state.format_count -gt 5)
 $conflict=Start-Process -WindowStyle Hidden (Join-Path $a 'DocForge.exe') -ArgumentList '--install-sendto' -PassThru -Wait
 Check 'foreign SendTo is controlled conflict without crash' ($conflict.ExitCode -eq 3)
 Close-App $p
 $customSettings=Join-Path $custom 'settings.json'; Check 'custom settings exist' (Test-Path $customSettings)
 $customDoc=Join-Path $custom 'keep.md'; [IO.File]::WriteAllText($customDoc,'document')
 Uninstall-A '/REMOVEDATA /REMOVEMIKTEX'
 Check 'explicit MiKTeX fixture removed' (!(Test-Path $miktex))
 Check 'changed MiKTeX log retained' (Test-Path (Join-Path (Split-Path $miktex) 'runtime.log'))
 Check 'explicit custom settings removed' (!(Test-Path $customSettings))
 Check 'custom document kept' (Test-Path $customDoc)
 $report.phase='portable preparation'; Save
 $p=Start-App $b 9225 ''
 $report.exe_sha256=Digest (Join-Path $b 'DocForge.exe')
 $report.setup_sha256=Digest C:/B09Input/setup.exe
 $report.script_sha256=Digest $PSCommandPath
 $visible='document.querySelector("#cleanupMiKTeX").closest("label").getClientRects().length > 0'
 $null=Eval 'document.querySelector("#btnIntegration").onclick()'
 $null=Eval 'document.querySelector("#removal").open=true'
 Check 'no MiKTeX choice without receipt' (!(Eval $visible))
 $null=Eval 'document.querySelector("#navTabs button").click()'
 $privateTeX=Fixture 'miktex' $b $data
 $null=Eval 'document.querySelector("#btnIntegration").onclick()'
 $null=Eval 'document.querySelector("#removal").open=true'
 Check 'verified MiKTeX offered and unchecked' ((Eval $visible) -and !(Eval 'document.querySelector("#cleanupMiKTeX").checked'))
 $null=Eval 'document.querySelector("#navTabs button").click()'
 $response=Eval 'window.pywebview.api.set_windows_integration(true,true)'
 Check 'portable integration enabled' ($response.status -eq 'ok')
 $payload=Fixture 'ffmpeg' $b $data
 $response=Eval 'window.pywebview.api.prepare_removal(true,false)'
 Check 'portable preparation scheduled' ($response.status -eq 'preparing')
 $cleanupReport=$response.report
 Close-App $p
 Wait-For {Test-Path $cleanupReport}
 Wait-For {try{$terminal=Get-Content $cleanupReport -Raw | ConvertFrom-Json; return $terminal.phase -in @('complete','error')}catch{return $false}}
 $terminal=Get-Content $cleanupReport -Raw | ConvertFrom-Json
 Check 'portable cleanup completed' ($terminal.success -and $terminal.phase -eq 'complete')
 Check 'portable component removed' (!(Test-Path $payload))
 Check 'portable unselected MiKTeX kept' (Test-Path $privateTeX)
 Copy-Item $cleanupReport C:/B09Results/portable-complete.json -Force
 Check 'portable shell command removed' (!(Test-Path 'HKCU:\Software\Classes\SystemFileAssociations\.md\shell\DocForge'))
 Check 'portable SendTo removed' (!(Test-Path (Join-Path ([Environment]::GetFolderPath('SendTo')) 'DocForge.lnk')))
 Check 'portable settings removed' (!(Test-Path $settings))
 Check 'portable files remain for manual folder removal' (Test-Path (Join-Path $b 'DocForge.exe'))
 Check 'all source and result files preserved' ((Test-Path $source) -and (Digest $target) -eq $original)
 Check 'shared WebView2 preserved' ((Digest $runtime) -eq $runtimeHash)
 Check 'existing external Pandoc preserved' ((Digest $systemPandoc) -eq $systemHash)
 $report.success=$true; $report.phase='complete'; Save
} catch {$report.error=($_ | Out-String); $report.stack=$_.ScriptStackTrace; Save; exit 1} finally {if($mirror -and !$mirror.HasExited){Stop-Process -Id $mirror.Id}}
