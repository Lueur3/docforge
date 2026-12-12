$ErrorActionPreference='Stop'
$report=[ordered]@{success=$false; checks=@(); phase='install'}
function Save { $report | ConvertTo-Json -Depth 15 | Set-Content C:/DocForgeOutput/acceptance.json -Encoding UTF8 }
function Check($name,$condition) { if (!$condition) { throw "FAILED: $name" }; $report.checks += $name; Save }
function Wait-For($test) { $end=(Get-Date).AddSeconds(45); do { if (& $test) {return}; Start-Sleep -Milliseconds 250 } while ((Get-Date) -lt $end); throw 'Wait timeout' }
function Open-CDP($port) {
 $script:ws=New-Object System.Net.WebSockets.ClientWebSocket
 Wait-For {
  $candidates=Invoke-RestMethod "http://127.0.0.1:$port/json/list"
  foreach($candidate in $candidates) { if($candidate.type -eq 'page' -and $candidate.webSocketDebuggerUrl) {$script:target=$candidate; return $true} }
  return $false
 }
 $null=$script:ws.ConnectAsync([Uri]$target.webSocketDebuggerUrl,[Threading.CancellationToken]::None).GetAwaiter().GetResult()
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
try {
 Save
 $installer=Start-Process C:/DocForgeInput/setup.exe -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /TASKS=sendto /DIR=C:\DocForgeA /LOG=C:\DocForgeOutput\installer.log' -PassThru -Wait
 Check 'installer exit 0' ($installer.ExitCode -eq 0)
 $sendto=[Environment]::GetFolderPath('SendTo')+'\DocForge.lnk'
 $shortcut=(New-Object -ComObject WScript.Shell).CreateShortcut($sendto)
 Check 'installer SendTo target' ($shortcut.TargetPath -eq 'C:\DocForgeA\DocForge.exe' -and !$shortcut.Arguments)
 $env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1'
 $env:DOCFORGE_DATA='C:\DocForgeDataA'
 $env:WEBVIEW2_USER_DATA_FOLDER='C:\WebviewA'
 $app=Start-Process C:/DocForgeA/DocForge.exe -PassThru
 Wait-For { try { $null=Invoke-RestMethod http://127.0.0.1:9222/json/list; $true } catch {$false} }
 Open-CDP 9222
 Wait-For { Eval '!!(window.pywebview && window.pywebview.api && document.querySelector("#panFormatSelect").options.length>5)' }
 $report.phase='integration'; Save
 $response=Eval 'window.pywebview.api.set_windows_integration(true,true)'
 Check 'enable real shell integration' ($response.status -eq 'ok' -and $response.context_menu -and $response.sendto)
 $null=Eval 'window.pywebview.api.set_language("en")'
 New-Item C:/Files -ItemType Directory -Force | Out-Null
 $file='C:\Files\проверка с пробелами.md'
 [IO.File]::WriteAllText($file,"# Sandbox B08`r`n`r`nКириллица.",[Text.Encoding]::UTF8)
 $shell=New-Object -ComObject Shell.Application
 $item=$shell.NameSpace('C:\Files').ParseName('проверка с пробелами.md')
 $verbs=@($item.Verbs() | ForEach-Object {$_.Name})
 $report.verbs=$verbs; Save
 $verb=$item.Verbs() | Where-Object { $_.Name.Replace('&','') -eq 'Convert with DocForge' } | Select-Object -First 1
 Check 'Explorer enumerates context verb' ($null -ne $verb)
 $verb.DoIt()
 Wait-For { (Eval 'document.querySelector("#panInputs .source-info")?.title') -eq $file }
 Check 'Explorer context verb delivered file' $true
 $target='C:\Files\result.html'
 if(Test-Path $target){Remove-Item -LiteralPath $target}
 $paths=@($file,$target) | ConvertTo-Json -Compress
 $response=Eval "window.pywebview.api.start_pandoc([$paths[0]],'html',$paths[1],{},'ask')"
 # Construct through JSON.parse to avoid interpolating array index syntax in PowerShell.
 if ($response.status -ne 'started') {throw ($response|ConvertTo-Json)}
 Wait-For { Test-Path $target }
 Check 'converted Cyrillic document' (([IO.File]::ReadAllText($target)).Contains('Кириллица'))
 $second='C:\Files\второй файл.md'
 Copy-Item $file $second
 # Invoke the actual SendTo shortcut through Explorer's shell, with selected file arguments.
 $shell.ShellExecute($sendto,('"'+$second+'"'),'C:\Files','open',0)
 Wait-For { (Eval 'document.querySelector("#panInputs .source-info")?.title') -eq $second }
 Check 'Explorer SendTo shortcut delivered file' $true
 $command=(Get-Item 'HKCU:\Software\Classes\SystemFileAssociations\.md\shell\DocForge\command').GetValue('')
 New-Item 'HKCU:\Software\Classes\SystemFileAssociations\.docforge-old\shell\DocForge\command' -Force | Out-Null
 Set-Item 'HKCU:\Software\Classes\SystemFileAssociations\.docforge-old\shell\DocForge\command' -Value $command
 New-ItemProperty 'HKCU:\Software\Classes\SystemFileAssociations\.docforge-old' -Name 'keep' -Value 'preserved' -Force | Out-Null
 $report.phase='other copy'; Save
 New-Item C:/DocForgeB -ItemType Directory -Force | Out-Null
 Copy-Item C:/DocForgeA/* C:/DocForgeB -Recurse -Force
 $env:DOCFORGE_DATA='C:\DocForgeDataB'
 $env:WEBVIEW2_USER_DATA_FOLDER='C:\WebviewB'
 $env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-port=9223 --remote-debugging-address=127.0.0.1'
 $other=Start-Process C:/DocForgeB/DocForge.exe -PassThru
 $wsA=$script:ws
 Wait-For { try { $null=Invoke-RestMethod http://127.0.0.1:9223/json/list; $true } catch {$false} }
 Open-CDP 9223
 Wait-For { Eval '!!(window.pywebview && window.pywebview.api && document.querySelector("#panFormatSelect").options.length>5)' }
 $response=Eval 'window.pywebview.api.set_windows_integration(true,true)'
 Check 'other copy refuses overwrite' ($response.status -eq 'error')
 $null=Eval 'window.pywebview.api.set_language("ru")'
 $null=Eval 'window.pywebview.api.prepare_removal()'
 Check 'other copy preserves command' ((Get-Item 'HKCU:\Software\Classes\SystemFileAssociations\.md\shell\DocForge\command').GetValue('') -eq $command)
 Check 'other copy preserves shortcut' (Test-Path $sendto)
 try { $null=Eval 'window.pywebview.api.on_closing()' } catch { if ($_.Exception.InnerException -isnot [Net.WebSockets.WebSocketException]) {throw} }
 Wait-For {$other.HasExited}
 Check 'other copy closes normally' ($other.ExitCode -eq 0)
 $script:ws.Dispose(); $script:ws=$wsA
 $report.phase='prepare removal'; Save
 try { $null=Eval 'window.pywebview.api.on_closing()' } catch { if ($_.Exception.InnerException -isnot [Net.WebSockets.WebSocketException]) {throw} }
 $script:ws.Dispose()
 Wait-For {$app.HasExited}
 Check 'owner copy closes normally' ($app.ExitCode -eq 0)
 $cleanup=Start-Process C:/DocForgeA/DocForge.exe -ArgumentList '--prepare-removal' -PassThru -Wait
 Check 'portable prepare-removal exit 0' ($cleanup.ExitCode -eq 0)
 Check 'own menu removed' (!(Test-Path 'HKCU:\Software\Classes\SystemFileAssociations\.md\shell\DocForge'))
 Check 'legacy menu removed' (!(Test-Path 'HKCU:\Software\Classes\SystemFileAssociations\.docforge-old\shell\DocForge'))
 Check 'association value preserved' ((Get-ItemProperty 'HKCU:\Software\Classes\SystemFileAssociations\.docforge-old').keep -eq 'preserved')
 Check 'own SendTo removed' (!(Test-Path $sendto))
 $report.success=$true; $report.phase='complete'; Save
} catch { $report.error=($_ | Out-String); Save }
