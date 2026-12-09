param(
    [Parameter(Mandatory=$true)][string]$DesktopName,
    [Parameter(Mandatory=$true)][string]$DocumentPath
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
public static class TestWordWindow {
    public delegate bool EnumProc(IntPtr window, IntPtr data);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    public static extern IntPtr OpenDesktop(string name, uint flags, bool inherit, uint access);
    [DllImport("user32.dll")] public static extern bool CloseDesktop(IntPtr desktop);
    [DllImport("user32.dll")] public static extern bool EnumDesktopWindows(IntPtr desktop, EnumProc callback, IntPtr data);
    [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr parent, EnumProc callback, IntPtr data);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    public static extern int GetClassName(IntPtr window, StringBuilder text, int size);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr window, out uint pid);
    [DllImport("oleacc.dll")]
    public static extern int AccessibleObjectFromWindow(IntPtr window, uint id, ref Guid iid,
        [MarshalAs(UnmanagedType.IDispatch)] out object result);
    public static object[] Models(string desktopName) {
        var result = new List<object>();
        IntPtr desktop = OpenDesktop(desktopName, 0, false, 0x41);
        if (desktop == IntPtr.Zero) throw new Exception("Cannot open test desktop");
        try {
            EnumDesktopWindows(desktop, (parent, unused) => {
                var name = new StringBuilder(256);
                GetClassName(parent, name, 256);
                if (name.ToString() != "OpusApp") return true;
                EnumChildWindows(parent, (child, ignored) => {
                    var klass = new StringBuilder(256);
                    GetClassName(child, klass, 256);
                    if (klass.ToString() == "_WwG") {
                        object model;
                        Guid iid = new Guid("00020400-0000-0000-C000-000000000046");
                        if (AccessibleObjectFromWindow(child, unchecked((uint)-16), ref iid, out model) == 0)
                            result.Add(model);
                    }
                    return true;
                }, IntPtr.Zero);
                return true;
            }, IntPtr.Zero);
        } finally { CloseDesktop(desktop); }
        return result.ToArray();
    }
}
'@
$expected = [IO.Path]::GetFullPath($DocumentPath)
$deadline = [DateTime]::UtcNow.AddSeconds(35)
do {
    foreach ($model in [TestWordWindow]::Models($DesktopName)) {
        $document = $model.Document
        if ([IO.Path]::GetFullPath($document.FullName) -ine $expected) { continue }
        $text = $document.Content.Text
        if (-not $text.Contains(([string][char]0x411) + '05')) { throw 'Opened document content differs from the fixture' }
        $application = $document.Application
        $count = $application.Documents.Count
        $document.Close(0)
        # This is the app obtained from the exact document on our private desktop.
        # Never quit a Word instance containing another document.
        $quit = $count -eq 1 -and $application.Documents.Count -eq 0
        if ($quit) { $application.Quit(0) }
        [pscustomobject]@{success=$true; path=$expected; text_checked=$true; closed_without_saving=$true; empty_instance_quit=$quit} | ConvertTo-Json -Compress
        exit 0
    }
    Start-Sleep -Milliseconds 300
} while ([DateTime]::UtcNow -lt $deadline)
throw 'The exact generated document did not appear in Word on the private test desktop'
