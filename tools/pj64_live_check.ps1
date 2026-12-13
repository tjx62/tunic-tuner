# UI side of the Project64 live check: drives Project64's windows with window messages and UI Automation, so it
# needs no keyboard focus. Test only. Run from WSL:
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w tools/pj64_live_check.ps1)" <action> ...
# Actions:
#   windows                     list Project64's top-level windows
#   menu <text>                 post the main-window menu command whose text matches (regex), e.g. "Soft Reset"
#   menus                       list the main-window menu commands
#   shot <title regex> <png>    PrintWindow of one window
#   console                     text of the Scripts window's console
#   script <name> run|stop      select a script in the Scripts window and press Run/Stop
#   autorun <name> [png]        right-click > Autorun... > Add > OK for a script (png: the dialog, before OK)
#   click <title regex> <text>  press the button with that text in a window
#   close                       close the main window
param([Parameter(Mandatory = $true)][string]$Action, [string]$A, [string]$B)

Add-Type -AssemblyName System.Drawing, UIAutomationClient, UIAutomationTypes
Add-Type @'
using System;
using System.Text;
using System.Runtime.InteropServices;
using System.Collections.Generic;
public class W {
    public delegate bool EnumProc(IntPtr h, IntPtr p);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc f, IntPtr p);
    [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr h, EnumProc f, IntPtr p);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] public static extern IntPtr GetMenu(IntPtr h);
    [DllImport("user32.dll")] public static extern int GetMenuItemCount(IntPtr m);
    [DllImport("user32.dll")] public static extern IntPtr GetSubMenu(IntPtr m, int i);
    [DllImport("user32.dll")] public static extern uint GetMenuItemID(IntPtr m, int i);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetMenuString(IntPtr m, uint i, StringBuilder s, int n, uint flags);
    [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint msg, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint msg, IntPtr w, IntPtr l);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageW")] public static extern IntPtr SendText(IntPtr h, uint msg, IntPtr w, StringBuilder l);
    [DllImport("user32.dll")] public static extern IntPtr GetDlgItem(IntPtr h, int id);
    [DllImport("user32.dll")] public static extern int GetDlgCtrlID(IntPtr h);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
    public struct RECT { public int Left, Top, Right, Bottom; }

    public static string Text(IntPtr h) { var s = new StringBuilder(512); GetWindowText(h, s, 512); return s.ToString(); }
    public static string Class(IntPtr h) { var s = new StringBuilder(256); GetClassName(h, s, 256); return s.ToString(); }
    public static List<IntPtr> Top(uint pid) {
        var list = new List<IntPtr>();
        EnumWindows((h, p) => { uint id; GetWindowThreadProcessId(h, out id); if (id == pid && IsWindowVisible(h)) list.Add(h); return true; }, IntPtr.Zero);
        return list;
    }
}
'@

$proc = Get-Process Project64 -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '*\pj64-test\*' } | Select-Object -First 1
if (-not $proc) { 'no Project64 from pj64-test is running'; exit 1 }
$windows = [W]::Top($proc.Id)

function Find-Window([string]$pattern) {
    $windows | Where-Object { [W]::Text($_) -match $pattern } | Select-Object -First 1
}
function Get-Main { Find-Window '^(?!Scripts).*Project64' }
function Get-Menus($menu) {
    for ($i = 0; $i -lt [W]::GetMenuItemCount($menu); $i++) {
        $s = New-Object System.Text.StringBuilder 256
        [W]::GetMenuString($menu, $i, $s, 256, 0x400) | Out-Null
        $sub = [W]::GetSubMenu($menu, $i)
        if ($sub -ne [IntPtr]::Zero) { Get-Menus $sub }
        else { [pscustomobject]@{ Id = [W]::GetMenuItemID($menu, $i); Text = $s.ToString().Replace('&', '') } }
    }
}
function Save-Shot($h, [string]$file) {
    $r = New-Object W+RECT
    [W]::GetWindowRect($h, [ref]$r) | Out-Null
    $bmp = New-Object System.Drawing.Bitmap ($r.Right - $r.Left), ($r.Bottom - $r.Top)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $dc = $g.GetHdc()
    [W]::PrintWindow($h, $dc, 2) | Out-Null
    $g.ReleaseHdc($dc)
    $bmp.Save($file, [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose(); $bmp.Dispose()
}
function Get-Element($h) { [System.Windows.Automation.AutomationElement]::FromHandle($h) }
# The list is drawn by the dialog itself and hides its rows from UI Automation, so pick a row with arrow keys
# posted to it: the rows are the Scripts folder's .js files, sorted by name.
function Select-Script([string]$name) {
    $dlg = Find-Window '^Scripts$'
    if (-not $dlg) { throw 'the Scripts window is not open (menu "Scripts")' }
    $list = [W]::GetDlgItem($dlg, (Get-Ids).list)
    $files = @(Get-ChildItem (Join-Path (Split-Path $proc.Path) 'Scripts') -Filter *.js | Sort-Object { $_.Name.ToLower() })
    $index = [array]::IndexOf(@($files.Name), $name)
    if ($index -lt 0) { throw "script $name is not in the Scripts folder" }
    # 0x100 / 0x101 = key down / up; 0x24 = Home, 0x28 = Down
    foreach ($key in @(0x24) + @(0x28) * $index) {
        [W]::SendMessage($list, 0x100, [IntPtr]$key, [IntPtr]1) | Out-Null
        [W]::SendMessage($list, 0x101, [IntPtr]$key, [IntPtr]1) | Out-Null
    }
    @{ dialog = $dlg; list = $list }
}
# The Scripts dialog's controls, found by class and text so no resource numbers are needed.
function Get-Ids {
    $dlg = Find-Window '^Scripts$'
    $ids = @{}
    $cb = [W+EnumProc] {
        param($h, $p)
        $class = [W]::Class($h); $id = (Get-Element $h).Current.AutomationId
        if ($class -eq 'SysListView32') { $ids.list = [int]$id }
        if ($class -eq 'Edit' -and (Get-Element $h).Current.BoundingRectangle.Height -gt 100) { $ids.console = [int]$id }
        if ($class -eq 'Button' -and [W]::Text($h) -match '^(Run|Stop)$') { $ids.run = [int]$id }
        return $true
    }
    [W]::EnumChildWindows($dlg, $cb, [IntPtr]::Zero) | Out-Null
    $ids
}

switch ($Action) {
    'windows' { $windows | ForEach-Object { '{0} [{1}] {2}' -f $_, [W]::Class($_), [W]::Text($_) } }
    'menus' { Get-Menus ([W]::GetMenu((Get-Main))) | ForEach-Object { '{0} {1}' -f $_.Id, $_.Text } }
    'menu' {
        $main = Get-Main
        $item = Get-Menus ([W]::GetMenu($main)) | Where-Object { $_.Text -match $A } | Select-Object -First 1
        if (-not $item) { "no menu command matches $A"; exit 1 }
        [W]::PostMessage($main, 0x111, [IntPtr][int]$item.Id, [IntPtr]::Zero) | Out-Null
        "posted $($item.Text)"
    }
    'shot' { $h = Find-Window $A; if (-not $h) { "no window $A"; exit 1 }; Save-Shot $h $B; "saved $B" }
    'console' {
        $dlg = Find-Window '^Scripts$'
        $edit = [W]::GetDlgItem($dlg, (Get-Ids).console)
        $s = New-Object System.Text.StringBuilder 65536
        [W]::SendText($edit, 0x0D, [IntPtr]65536, $s) | Out-Null
        $s.ToString()
    }
    'script' {
        $sel = Select-Script $A
        Start-Sleep -Milliseconds 300
        $button = [W]::GetDlgItem($sel.dialog, (Get-Ids).run)
        $label = [W]::Text($button)
        if (($B -eq 'run' -and $label -ne 'Run') -or ($B -eq 'stop' -and $label -ne 'Stop')) { "button says $label, nothing pressed" }
        else { [W]::PostMessage($button, 0xF5, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null; "pressed $label for $A" }
    }
    'autorun' {
        $sel = Select-Script $A
        # 40121 = the script list's right-click "Autorun..." command (ID_POPUP_AUTORUN)
        [W]::PostMessage($sel.dialog, 0x111, [IntPtr]40121, [IntPtr]::Zero) | Out-Null
        Start-Sleep -Seconds 1
        $windows = [W]::Top($proc.Id)
        $dlg = Find-Window '^Autorun scripts$'
        if (-not $dlg) { 'the Autorun dialog did not open'; exit 1 }
        $found = @{}
        $cb = [W+EnumProc] { param($c, $p) if ([W]::Text($c) -eq 'Add') { $found.add = $c }; return $true }
        [W]::EnumChildWindows($dlg, $cb, [IntPtr]::Zero) | Out-Null
        # Add's command, sent to the dialog: the button itself stays greyed until a list has the keyboard focus
        [W]::PostMessage($dlg, 0x111, [IntPtr][W]::GetDlgCtrlID($found.add), [IntPtr]::Zero) | Out-Null
        Start-Sleep -Seconds 1
        if ($B) { Save-Shot $dlg $B }
        [W]::PostMessage($dlg, 0x111, [IntPtr]1, [IntPtr]::Zero) | Out-Null
        "added $A to Autorun"
    }
    'click' {
        $h = Find-Window $A
        if (-not $h) { "no window $A"; exit 1 }
        $found = @{}
        $cb = [W+EnumProc] { param($c, $p) if ([W]::Class($c) -eq 'Button' -and [W]::Text($c).Replace('&', '') -match $B) { $found.h = $c; return $false }; return $true }
        [W]::EnumChildWindows($h, $cb, [IntPtr]::Zero) | Out-Null
        if (-not $found.h) { "no button $B"; exit 1 }
        [W]::PostMessage($found.h, 0xF5, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null
        "clicked $B"
    }
    'close' { [W]::PostMessage((Get-Main), 0x10, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null; 'closing' }
}
