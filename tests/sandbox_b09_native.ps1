$ErrorActionPreference='Stop'
$out='C:\B09Results\native-acceptance.json'
if ($env:USERNAME -notlike 'DocForgeNative*' -or !(Test-Path C:/B09Input/setup.exe)) {throw 'Disposable Sandbox test profile required'}
$result=[ordered]@{success=$false; mode='offline native uninstall; component receipts are test fixtures'; checks=@()}
function Save {$result | ConvertTo-Json -Depth 6 | Set-Content $out -Encoding UTF8}
function Check($name,$condition){if(!$condition){throw "FAILED: $name"};$result.checks += $name;Save}
function Digest($path){$stream=[IO.File]::OpenRead($path);try{return ([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($stream))).Replace('-','').ToLowerInvariant()}finally{$stream.Dispose()}}
$base=Join-Path $env:LOCALAPPDATA 'NativeB09'
$a=Join-Path $base A; $b=Join-Path $base B
$data=Join-Path $env:APPDATA DocForge
$custom=Join-Path $base custom
$docs=Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'B09-native-documents'
New-Item $base,$docs -ItemType Directory -Force | Out-Null
function Install($setup){$p=Start-Process $setup -ArgumentList ('/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /TASKS=sendto /DIR="'+$a+'" /LOG=C:\B09Results\native-install.log') -PassThru -Wait;Check 'installer exit 0' ($p.ExitCode -eq 0)}
function Cleanup($app,$flags){$p=Start-Process (Join-Path $app 'unins000.exe') -ArgumentList ('/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=C:\B09Results\native-uninstall.log '+$flags) -PassThru -Wait;Check 'uninstaller exit 0' ($p.ExitCode -eq 0)}
function Fixture($name,$app,$folder){
 $root=Join-Path $folder ('components\'+$name);New-Item $root -ItemType Directory -Force|Out-Null
 $entry=Join-Path $root tool.exe;[IO.File]::WriteAllText($entry,'test-only removal payload')
 @{schema=1;component=$name;owner='DocForge';install_id=[Guid]::NewGuid().ToString('N');application=$app;root=$root;entry='tool.exe';version='fixture';source='https://example.org/fixture';sha256=(Digest $entry);files=@{'tool.exe'=(Digest $entry)}} | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $root docforge-install.json) -Encoding UTF8
 return $entry
}
function Register($app,$folder){& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $app cleanup.ps1) -Application $app -DataDirectory $folder -Register;if($LASTEXITCODE){throw 'register failed'}}
function Menu($app,$ext){$key='HKCU:\Software\Classes\SystemFileAssociations\'+$ext+'\shell\DocForge\command';New-Item $key -Force|Out-Null;Set-Item $key -Value ('"'+(Join-Path $app DocForge.exe)+'" "%1"');return $key}
try {
 Save
 Install C:/B09Input/old-setup.exe
 Check 'legacy setup has no owner record' (!(Test-Path (Join-Path $a '.docforge-owner.json')))
 Install C:/B09Input/setup.exe
 Check 'upgrade registers independent cleanup' (Test-Path (Join-Path $a '.docforge-owner.json'))
 $source=Join-Path $docs 'исходник.md';$target=Join-Path $docs 'результат.html'
 [IO.File]::WriteAllText($source,"# B09`n`nДокумент.",[Text.Encoding]::UTF8)
 & (Join-Path $a '_internal\bin\pandoc.exe') $source -t html -o $target
 Check 'real bundled Pandoc conversion' ($LASTEXITCODE -eq 0 -and ([IO.File]::ReadAllText($target)).Contains('Документ'))
 $original=Digest $target
 $payload=Fixture chromium $a $data;$miktex=Fixture miktex $a $data
 $userFile=Join-Path (Split-Path $payload) 'source.md';[IO.File]::WriteAllText($userFile,'keep user document')
 $unknown=Join-Path $data 'components\unknown\keep.md';New-Item (Split-Path $unknown) -ItemType Directory -Force|Out-Null;[IO.File]::WriteAllText($unknown,'unknown')
 New-Item $b -ItemType Directory -Force|Out-Null;Copy-Item (Join-Path $a '*') $b -Recurse -Force
 Register $b $data
 $settings=Join-Path $data settings.json;[IO.File]::WriteAllText($settings,'{"pandoc/presets":{},"recent":[]}')
 $keyB=Menu $b '.b09-native';$keyA=Menu $a '.b09-old'
 New-ItemProperty 'HKCU:\Software\Classes\SystemFileAssociations\.b09-old' -Name keep -Value 'preserved' -Force|Out-Null
 $link=Join-Path ([Environment]::GetFolderPath('SendTo')) DocForge.lnk
 # Declining Inno's confirmation must leave explicitly selected data intact.
 Add-Type -AssemblyName UIAutomationTypes,UIAutomationClient
 Add-Type -Name UninstallDialog -Namespace Test -MemberDefinition @"
[System.Runtime.InteropServices.DllImport("user32.dll")]
public static extern bool PostMessage(System.IntPtr hwnd, uint msg, System.IntPtr wParam, System.IntPtr lParam);
"@
 $cancel=Start-Process (Join-Path $a unins000.exe) -ArgumentList '/REMOVEDATA /REMOVEMIKTEX /NORESTART' -PassThru
 $until=(Get-Date).AddSeconds(30)
 $no=$null
 do {
  Start-Sleep -Milliseconds 250
  foreach($window in Get-Process -Name '_unins.tmp' -ErrorAction SilentlyContinue) {
   if(!$window.Path -or !$window.Path.StartsWith($env:LOCALAPPDATA+'\Temp\',[StringComparison]::OrdinalIgnoreCase)){continue}
   if(!$window.MainWindowHandle -or $window.MainWindowTitle -notlike '*DocForge*'){continue}
   $dialog=[Windows.Automation.AutomationElement]::FromHandle($window.MainWindowHandle)
   $byId=[Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::AutomationIdProperty,'7')
   $no=$dialog.FindFirst([Windows.Automation.TreeScope]::Descendants,$byId)
   if($no){break}
  }
 } until ($no -or (Get-Date) -gt $until)
 if(!$no){throw 'Uninstall confirmation not found'}
 # WM_COMMAND / IDNO, addressed only to this test user's verified Inno dialog.
 if(![Test.UninstallDialog]::PostMessage($window.MainWindowHandle,0x111,[IntPtr]7,[IntPtr]::Zero)){throw 'Cannot decline removal'}
 Check 'interactive uninstall cancelled' ($cancel.WaitForExit(15000) -and $cancel.ExitCode -ne 0)
 Check 'cancellation preserves installation and integration' ((Test-Path (Join-Path $a DocForge.exe)) -and (Test-Path $keyA) -and (Test-Path $link))
 Check 'cancellation preserves selected data and components' ((Test-Path $settings) -and (Test-Path $payload) -and (Test-Path $miktex))
 Remove-Item $link
 $p=Start-Process (Join-Path $b DocForge.exe) -ArgumentList '--install-sendto' -PassThru -Wait
 Check 'second copy shortcut created' ($p.ExitCode -eq 0)
 $nativeHelper=Join-Path $a 'busy-test.exe';Copy-Item "$env:SystemRoot\System32\cmd.exe" $nativeHelper
 $busy=Start-Process $nativeHelper -ArgumentList '/c ping -n 20 127.0.0.1 >nul' -WindowStyle Hidden -PassThru
 $p=Start-Process (Join-Path $a unins000.exe) -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -PassThru -Wait
 Check 'running task prevents uninstall' ($p.ExitCode -ne 0 -and (Test-Path $payload))
 if(!$busy.HasExited){Stop-Process -Id $busy.Id};$busy.WaitForExit();Start-Sleep -Milliseconds 300;Remove-Item $nativeHelper
 [IO.File]::WriteAllText((Join-Path $a DocForge.exe),'broken main executable')
 Cleanup $a '/REMOVEDATA'
 Check 'broken executable does not prevent uninstall' (!(Test-Path (Join-Path $a DocForge.exe)))
 Check 'owned payload removed' (!(Test-Path $payload))
 Check 'unlisted document inside component preserved' (Test-Path $userFile)
 Check 'MiKTeX kept by default' (Test-Path $miktex)
 Check 'unknown component preserved' (Test-Path $unknown)
 Check 'shared settings kept for live second copy' (Test-Path $settings)
 Check 'second-copy integration preserved' (Test-Path $keyB)
 Check 'own old-extension integration removed' (!(Test-Path $keyA))
 Check 'association value preserved' ((Get-ItemProperty 'HKCU:\Software\Classes\SystemFileAssociations\.b09-old').keep -eq 'preserved')
 Check 'second-copy shortcut preserved' ((New-Object -ComObject WScript.Shell).CreateShortcut($link).TargetPath -eq (Join-Path $b DocForge.exe))
 Check 'documents and results preserved' ((Test-Path $source) -and (Digest $target) -eq $original)
 Install C:/B09Input/setup.exe
 Register $a $custom
 $customSettings=Join-Path $custom settings.json;[IO.File]::WriteAllText($customSettings,'{}')
 $customDoc=Join-Path $custom source.docx;[IO.File]::WriteAllText($customDoc,'document')
 Remove-Item (Join-Path $a '_internal\bin\pandoc.exe')
 Cleanup $a '/REMOVEDATA /REMOVEMIKTEX'
 Check 'selected MiKTeX payload removed' (!(Test-Path $miktex))
 Check 'selected custom settings removed' (!(Test-Path $customSettings))
 Check 'custom document preserved' (Test-Path $customDoc)
 Check 'partial installation uninstalled' (!(Test-Path (Join-Path $a DocForge.exe)))
 $payload=Fixture ffmpeg $b $data
 $p=Start-Process (Join-Path $b DocForge.exe) -ArgumentList '--prepare-removal --remove-data --remove-miktex' -PassThru -Wait
 Check 'portable CLI preparation exit 0' ($p.ExitCode -eq 0)
 Check 'portable own payload removed' (!(Test-Path $payload))
 Check 'portable settings removed' (!(Test-Path $settings))
 Check 'portable own integration removed' (!(Test-Path $keyB))
 Check 'portable own shortcut removed' (!(Test-Path $link))
 Check 'portable application retained' (Test-Path (Join-Path $b DocForge.exe))
 Check 'all source and result files retained' ((Test-Path $source) -and (Digest $target) -eq $original)
 $result.success=$true;Save
} catch {$result.error=($_|Out-String);Save;exit 1}
