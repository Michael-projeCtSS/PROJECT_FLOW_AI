param(
    [string]$Exe = '',                                # program to start; empty (or '-' in-process) to attach to a running one (first action: attach).
                                                      # A bare '-' cannot be passed through powershell.exe -File (it exits with code 5).
    [Parameter(Mandatory = $true)][string]$OutDir,    # screenshots and read values
    [Parameter(Mandatory = $true)][string]$Actions,   # actions separated by ~
    [string]$Arguments = '',
    [switch]$Keep                                     # leave the program running at the end
)
# ProjectFlow AI — drives REAL windows of the installer, the maintenance tool and the launcher (Product Experience
# Rebuild, gate 1). Used by tests/test_windows_wizard_gui.py and for the screenshots of the gate reports.
# Nothing moves the mouse or types on the keyboard: buttons, check boxes and links are pressed through their
# accessibility default action (WinForms: PerformClick / LinkClicked), a text box gets WM_SETTEXT.
# Screenshots: PrintWindow (the window's own pixels).
#
# Actions: shot:<name> · click:<button text> · check:<check box text> · link:<link text> · type:<text for the first
#          text box> · until:<visible text>[|<seconds>] · wait:<ms> · attach:<process name, wildcards> ·
#          gone:<seconds> (the attached process has ended) · read:<regex> (first matching text → <OutDir>\read.txt) · close
# Starting and attaching wait out an antivirus that runs a copy of a new, unsigned program in its sandbox first (Survivor).
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing
Add-Type -ReferencedAssemblies Accessibility -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
public static class PfWin {
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr h);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, string l);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent, EnumProc f, IntPtr l);
    [DllImport("oleacc.dll")] static extern int AccessibleObjectFromWindow(IntPtr h, uint id, ref Guid iid, [MarshalAs(UnmanagedType.IUnknown)] out object o);

    public static IntPtr FirstEdit(IntPtr top) {
        IntPtr found = IntPtr.Zero;
        EnumChildWindows(top, delegate(IntPtr h, IntPtr l) {
            StringBuilder s = new StringBuilder(256); GetClassName(h, s, 256);
            string c = s.ToString().ToUpperInvariant();
            if ((c.Contains(".EDIT.") || c == "EDIT") && IsWindowVisible(h)) { found = h; return false; }
            return true; }, IntPtr.Zero);
        return found;
    }

    // The default action of a control (a button is pressed, a check box toggled; child 1 of a link label: its link),
    // called from a separate thread with a time limit: an action that opens a modal window returns only when it closes,
    // and the driver must not wait for that.
    public static string Press(IntPtr h, int child) {
        string error = null;
        Thread t = new Thread(delegate() {
            try {
                object o; Guid iid = new Guid("618736E0-3C3D-11CF-810C-00AA00389B71");
                int hr = AccessibleObjectFromWindow(h, 0xFFFFFFFC, ref iid, out o);
                if (hr != 0 || o == null) { error = "no accessible object (" + hr + ")"; return; }
                ((Accessibility.IAccessible)o).accDoDefaultAction(child);
            } catch (Exception e) { error = e.Message; }
        });
        t.SetApartmentState(ApartmentState.STA); t.IsBackground = true; t.Start(); t.Join(3000);
        return error;
    }
}
"@
[void][PfWin]::SetProcessDPIAware()
New-Item -ItemType Directory -Force $OutDir | Out-Null

# An antivirus may start a new, unsigned program twice (seen with Norton 360): a copy in its sandbox — it shows its window,
# its changes are not kept and it is ended after the verdict (~25 s) — and the program itself, held without a window until
# then. Two processes of the same name started by the same parent within 2 s are such twins: wait until one of them is left
# and use that one (the program itself); with -Window, once it shows a window.
function Survivor([scriptblock]$Match, [switch]$Window, $Fallback = $null) {
    $deadline = (Get-Date).AddSeconds(300)
    while ((Get-Date) -lt $deadline) {
        $all = @(Get-CimInstance Win32_Process | Where-Object $Match)
        if ($env:PF_UI_DEBUG) { "candidates: " + (($all | ForEach-Object { "$($_.ProcessId)<$($_.ParentProcessId) $($_.CreationDate.ToString('HH:mm:ss.fff'))" }) -join ', ') | Out-Host }
        if (-not $all -and $Fallback) { return $Fallback }  # already ended
        if ($all) {
            $newest = $all | Sort-Object CreationDate | Select-Object -Last 1
            $twins = @($all | Where-Object { $_.ParentProcessId -eq $newest.ParentProcessId -and [Math]::Abs(($_.CreationDate - $newest.CreationDate).TotalSeconds) -lt 2 })
            if ($twins.Count -eq 1) {
                $proc = Get-Process -Id $newest.ProcessId -ErrorAction SilentlyContinue
                if ($proc -and (-not $Window -or $proc.MainWindowHandle -ne [IntPtr]::Zero)) { return $proc }
            }
            elseif (-not $script:twinsSeen) { $script:twinsSeen = $true; "twins: $(($twins | ForEach-Object { $_.ProcessId }) -join ', ') — waiting for the antivirus copy to end" | Out-Host }
        }
        Start-Sleep -Milliseconds 300
    }
    throw 'no single process (with a window) within 300 s'
}

$script:p = $null
if ($Exe -and $Exe -ne '-') {
    $started = if ($Arguments) { Start-Process -FilePath $Exe -ArgumentList $Arguments -PassThru } else { Start-Process -FilePath $Exe -PassThru }
    $exeName = [IO.Path]::GetFileName($Exe)
    Start-Sleep -Milliseconds 1000
    $script:p = Survivor -Match { $_.Name -eq $exeName -and $_.ParentProcessId -eq $PID } -Fallback $started
}
$root = [System.Windows.Automation.AutomationElement]::RootElement
$TS = [System.Windows.Automation.TreeScope]
$AE = [System.Windows.Automation.AutomationElement]

function Top-Window {
    # the window of the attached process; a dialog (message box) in front of it first
    for ($i = 0; $i -lt 600; $i++) {
        $cond = New-Object System.Windows.Automation.PropertyCondition($AE::ProcessIdProperty, $script:p.Id)
        $all = @($root.FindAll($TS::Children, $cond))
        $dialog = $all | Where-Object { $_.Current.ClassName -eq '#32770' } | Select-Object -First 1
        if ($dialog) { return $dialog }
        $main = $all | Where-Object { $_.Current.BoundingRectangle.Width -gt 50 -and $_.Current.Name } | Select-Object -First 1
        if ($main) { return $main }
        Start-Sleep -Milliseconds 100
    }
    throw "no window for process $($script:p.Id)"
}

function Find-Named([string]$name) {
    for ($i = 0; $i -lt 150; $i++) {
        $w = Top-Window
        $cond = New-Object System.Windows.Automation.PropertyCondition($AE::NameProperty, $name)
        $hits = @($w.FindAll($TS::Descendants, $cond)) | Where-Object { $_.Current.NativeWindowHandle -ne 0 -and $_.Current.IsEnabled }
        if ($hits) { return $hits[0] }
        Start-Sleep -Milliseconds 100
    }
    throw "element '$name' not found (or disabled)"
}

function Shot([string]$name) {
    Start-Sleep -Milliseconds 400
    $w = Top-Window
    $h = [IntPtr]$w.Current.NativeWindowHandle
    $r = New-Object PfWin+RECT; [void][PfWin]::GetWindowRect($h, [ref]$r)
    $bmp = New-Object System.Drawing.Bitmap ($r.Right - $r.Left), ($r.Bottom - $r.Top)
    $g = [System.Drawing.Graphics]::FromImage($bmp); $hdc = $g.GetHdc()
    [void][PfWin]::PrintWindow($h, $hdc, 2); $g.ReleaseHdc($hdc); $g.Dispose()
    $bmp.Save((Join-Path $OutDir "$name.png"), [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
    "shot $name $($r.Right - $r.Left)x$($r.Bottom - $r.Top) dpi=$([PfWin]::GetDpiForWindow($h)) title='$($w.Current.Name)'"
}

try {
    foreach ($a in ($Actions -split '~')) {
        $verb, $arg = $a -split ':', 2
        switch ($verb) {
            'shot' { Shot $arg }
            { $_ -in 'click', 'check', 'link' } {
                $e = Find-Named $arg
                $err = [PfWin]::Press([IntPtr]$e.Current.NativeWindowHandle, $(if ($verb -eq 'link') { 1 } else { 0 }))
                if ($err) { throw "$verb '$arg': $err" }
                "$verb $arg"
            }
            'gone' {  # the attached process has ended (e.g. the installer closes once the launcher has really started)
                if (-not $script:p.WaitForExit([int]$arg * 1000)) { throw "process $($script:p.Id) still running after $arg s" }
                "gone $($script:p.Id)"
            }
            'type' {
                $edit = [PfWin]::FirstEdit([IntPtr](Top-Window).Current.NativeWindowHandle)
                if ($edit -eq [IntPtr]::Zero) { throw 'no text box' }
                [void][PfWin]::SendMessage($edit, 0x000C, [IntPtr]::Zero, $arg)  # WM_SETTEXT (raises the box's change event)
                "type $arg"
            }
            'attach' {  # the newest process of that name, once it is the only one of its twins and shows a window
                $script:p = Survivor -Match { [IO.Path]::GetFileNameWithoutExtension($_.Name) -like $arg } -Window
                "attach $($script:p.ProcessName) pid=$($script:p.Id)"
            }
            'read' {
                $all = @((Top-Window).FindAll($TS::Descendants, [System.Windows.Automation.Condition]::TrueCondition))
                $hit = $all | Where-Object { $_.Current.Name -match $arg } | Select-Object -First 1
                if (-not $hit) { throw "nothing matches $arg" }
                Set-Content -Path (Join-Path $OutDir 'read.txt') -Value $hit.Current.Name -Encoding ASCII -NoNewline
                "read $($hit.Current.Name)"
            }
            'wait' { Start-Sleep -Milliseconds ([int]$arg) }
            'until' {
                $text, $secs = $arg -split '\|', 2
                if (-not $secs) { $secs = 300 }
                $deadline = (Get-Date).AddSeconds([int]$secs); $found = $false
                while ((Get-Date) -lt $deadline) {
                    $cond = New-Object System.Windows.Automation.PropertyCondition($AE::NameProperty, $text)
                    if ((Top-Window).FindFirst($TS::Descendants, $cond)) { $found = $true; break }
                    Start-Sleep -Milliseconds 300
                }
                if (-not $found) { throw "timeout waiting for '$text'" }
                "seen $text"
            }
            'close' { (Top-Window).GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close(); 'close' }
            default { throw "unknown action $verb" }
        }
    }
}
finally {
    if (-not $Keep -and $script:p) { Start-Sleep -Milliseconds 300; if (-not $script:p.HasExited) { $script:p.Kill() } }
}
