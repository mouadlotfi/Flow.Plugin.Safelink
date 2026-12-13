<#
.SYNOPSIS
    Drag a rectangle anywhere on your desktop, get a ready-to-run ffmpeg gdigrab
    command for exactly that region.

.DESCRIPTION
    ffmpeg has no region picker, so this is one. A transparent full-screen overlay
    appears; drag a box; on release it prints the ffmpeg command (and copies it to
    the clipboard unless -NoClipboard).

    Escape or right-click cancels.

.EXAMPLE
    powershell -STA -ExecutionPolicy Bypass -File tools\select_region.ps1 -OutFile demo.mp4
#>
[CmdletBinding()]
param(
    [string]$OutFile = 'demo.mp4',
    [int]$Fps = 30,
    [switch]$NoMouse,
    [switch]$NoClipboard
)

# --- WPF needs an STA thread; Windows PowerShell 5.1 is STA, pwsh 7 is not. -------
if ([System.Threading.Thread]::CurrentThread.GetApartmentState() -ne 'STA') {
    Write-Error 'Run this with: powershell.exe -STA -ExecutionPolicy Bypass -File tools\select_region.ps1'
    exit 1
}

Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase

# --- Be per-monitor DPI aware so WPF device-independent units == physical pixels,
#     which is what gdigrab expects. Without this the region is wrong on scaled displays.
try {
    Add-Type -Namespace Win32 -Name Dpi -MemberDefinition @'
[DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
'@
    [void][Win32.Dpi]::SetThreadDpiAwarenessContext([IntPtr](-4))   # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
} catch { }

$win = New-Object System.Windows.Window
$win.WindowStyle = [System.Windows.WindowStyle]::None
$win.AllowsTransparency = $true
$win.Topmost = $true
$win.ShowInTaskbar = $false
$win.Cursor = [System.Windows.Input.Cursors]::Cross
$win.Left = [System.Windows.SystemParameters]::VirtualScreenLeft
$win.Top = [System.Windows.SystemParameters]::VirtualScreenTop
$win.Width = [System.Windows.SystemParameters]::VirtualScreenWidth
$win.Height = [System.Windows.SystemParameters]::VirtualScreenHeight

$root = New-Object System.Windows.Controls.Canvas
$root.Background = [System.Windows.Media.BrushConverter]::new().ConvertFromString('#33000000')
$win.Content = $root

$band = New-Object System.Windows.Shapes.Rectangle
$band.Stroke = [System.Windows.Media.BrushConverter]::new().ConvertFromString('#FFE0443E')
$band.StrokeThickness = 1.5
$band.Fill = [System.Windows.Media.BrushConverter]::new().ConvertFromString('#22E0443E')
$band.Visibility = 'Collapsed'
$root.Children.Add($band) | Out-Null

$label = New-Object System.Windows.Controls.TextBlock
$label.Foreground = [System.Windows.Media.Brushes]::White
$label.FontFamily = 'Consolas'
$label.FontSize = 14
$label.Visibility = 'Collapsed'
$root.Children.Add($label) | Out-Null

$script:origin = $null
$script:result = $null

$win.Add_MouseLeftButtonDown({
    param($s, $e)
    $script:origin = $e.GetPosition($root)
    $band.Visibility = 'Visible'
    $label.Visibility = 'Visible'
})

$win.Add_MouseMove({
    param($s, $e)
    if ($null -eq $script:origin) { return }
    $p = $e.GetPosition($root)
    $x = [Math]::Min($script:origin.X, $p.X)
    $y = [Math]::Min($script:origin.Y, $p.Y)
    $w = [Math]::Abs($p.X - $script:origin.X)
    $h = [Math]::Abs($p.Y - $script:origin.Y)
    [System.Windows.Controls.Canvas]::SetLeft($band, $x)
    [System.Windows.Controls.Canvas]::SetTop($band, $y)
    $band.Width = $w
    $band.Height = $h
    [System.Windows.Controls.Canvas]::SetLeft($label, ($x + 4))
    [System.Windows.Controls.Canvas]::SetTop($label, [Math]::Max(0, $y - 22))
    $label.Text = ('{0} x {1}  at  {2}, {3}' -f [int]$w, [int]$h, [int]$x, [int]$y)
})

$win.Add_MouseLeftButtonUp({
    param($s, $e)
    if ($null -eq $script:origin) { return }
    $p = $e.GetPosition($root)
    $x = [Math]::Min($script:origin.X, $p.X)
    $y = [Math]::Min($script:origin.Y, $p.Y)
    $w = [Math]::Abs($p.X - $script:origin.X)
    $h = [Math]::Abs($p.Y - $script:origin.Y)
    if ($w -lt 8 -or $h -lt 8) { $script:origin = $null; return }   # accidental click

    # gdigrab offsets are measured from the primary monitor's top-left corner.
    $script:result = [pscustomobject]@{
        X = [int]([Math]::Round($x + $win.Left))
        Y = [int]([Math]::Round($y + $win.Top))
        W = [int][Math]::Floor($w) - ([int][Math]::Floor($w) % 2)   # x264 needs even sizes
        H = [int][Math]::Floor($h) - ([int][Math]::Floor($h) % 2)
    }
    $win.Close()
})

$win.Add_KeyDown({
    param($s, $e)
    if ($e.Key -eq 'Escape') { $win.Close() }
})

$win.Add_MouseRightButtonUp({ param($s, $e) $win.Close() })

$null = $win.ShowDialog()

if ($null -eq $script:result) {
    Write-Host 'Cancelled - nothing recorded.' -ForegroundColor DarkYellow
    exit 1
}

$r = $script:result
$mouse = if ($NoMouse) { ' -draw_mouse 0' } else { '' }
$cmd = 'ffmpeg -f gdigrab -framerate {0} -offset_x {1} -offset_y {2} -video_size {3}x{4}{5} -i desktop -c:v libx264 -crf 20 -pix_fmt yuv420p -movflags +faststart {6}' -f `
    $Fps, $r.X, $r.Y, $r.W, $r.H, $mouse, $OutFile

Write-Host ''
Write-Host ('Region: {0}x{1} at {2},{3}' -f $r.W, $r.H, $r.X, $r.Y) -ForegroundColor Green
Write-Host ''
Write-Host $cmd -ForegroundColor Cyan
Write-Host ''

if (-not $NoClipboard) {
    try { Set-Clipboard -Value $cmd } catch { }
}
