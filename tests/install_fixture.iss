; Isolated deployment fixture: no registry, shortcuts or uninstaller.
; The production installer lifecycle is accepted separately in B08-B11.
[Setup]
AppId=DocForge-B07-Fixture
AppName=DocForge B07 fixture
AppVersion={#GetStringFileInfo(SourceBundle + "\DocForge.exe", "ProductVersion")}
DefaultDirName={#InstallTarget}
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
Uninstallable=no
CreateUninstallRegKey=no
DisableProgramGroupPage=yes
DisableReadyPage=yes
Compression=lzma2/fast
OutputBaseFilename=DocForge-B07-Fixture

[Files]
Source: "{#SourceBundle}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
