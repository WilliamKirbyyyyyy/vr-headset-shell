<#
    Fix-VRDisplay.ps1  --  Relativty VR panel (YDK WS-55-2K) display-mode guard

    Problem this solves:
      On some boots the VR panel's DisplayPort/HDMI link comes up without a
      successful EDID read. Windows then falls back to a generic non-PnP monitor
      profile offering only 640x480 / 800x600 / 1024x768. In that state the real
      panel timings (including 1440x2560 @50Hz) are not on offer at all, so the
      2560x1440 desktop rectangle at (1920,0) that the Relativty driver asks for
      does not correspond to any DXGI output. SteamVR's compositor then fails with
        Invalid adapter output specified! (-1) 887A0002
        VRInitError_Compositor_InvalidOutputDesktop
      and every client sees VRInitError_IPC_CompositorConnectFailed (306).

    What it does:
      1. Checks whether the panel is currently negotiating properly (proxy: does
         it offer the real 1440x2560 mode?).
      2. If not, forces a full topology re-enumeration (internal-only -> extend),
         which makes the link re-read EDID.
      3. Applies 2560x1440 @50Hz, rotated 270, at desktop position (1920,0).

    It is a no-op when the panel is already correct, so it is safe to run at logon
    or by hand at any time.

    Target geometry must stay in sync with:
      ...\SteamVR\drivers\Relativty\resources\settings\default.vrsettings
      (Relativty_extendedDisplay: windowX/windowY/windowWidth/windowHeight)
#>
[CmdletBinding()]
param(
    [string]$Device       = '\\.\DISPLAY6',
    [int]   $TargetWidth  = 2560,
    [int]   $TargetHeight = 1440,
    [int]   $TargetHz     = 50,
    [int]   $Orientation  = 3,     # DMDO_270
    [int]   $PosX         = 1920,
    [int]   $PosY         = 0,
    [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
$logFile = Join-Path $PSScriptRoot 'Fix-VRDisplay.log'

function Write-Log {
    param([string]$Message)
    $line = "{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
    try { Add-Content -Path $logFile -Value $line -ErrorAction SilentlyContinue } catch { }
    if (-not $Quiet) { Write-Output $line }
}

Add-Type -TypeDefinition @'
using System;using System.Runtime.InteropServices;
public class VRD {
[StructLayout(LayoutKind.Sequential,CharSet=CharSet.Ansi)]
public struct DEVMODE{[MarshalAs(UnmanagedType.ByValTStr,SizeConst=32)]public string dmDeviceName;public short dmSpecVersion;public short dmDriverVersion;public short dmSize;public short dmDriverExtra;public int dmFields;public int dmPositionX;public int dmPositionY;public int dmDisplayOrientation;public int dmDisplayFixedOutput;public short dmColor;public short dmDuplex;public short dmYResolution;public short dmTTOption;public short dmCollate;[MarshalAs(UnmanagedType.ByValTStr,SizeConst=32)]public string dmFormName;public short dmLogPixels;public int dmBitsPerPel;public int dmPelsWidth;public int dmPelsHeight;public int dmDisplayFlags;public int dmDisplayFrequency;public int dmICMMethod;public int dmICMIntent;public int dmMediaType;public int dmDitherType;public int dmReserved1;public int dmReserved2;public int dmPanningWidth;public int dmPanningHeight;}
[DllImport("user32.dll",CharSet=CharSet.Ansi)] public static extern bool EnumDisplaySettings(string lpDevice, int iMode, ref DEVMODE dm);
[DllImport("user32.dll",CharSet=CharSet.Ansi)] public static extern int ChangeDisplaySettingsEx(string lpszDeviceName, ref DEVMODE lpDevMode, IntPtr hwnd, uint dwflags, IntPtr lParam);
}
'@

function New-Devmode {
    $dm = New-Object VRD+DEVMODE
    # [System.Int16] not [short]: the latter is a PS7-only type accelerator and this
    # script runs under Windows PowerShell 5.1 when launched by Task Scheduler.
    $dm.dmSize = [System.Int16][System.Runtime.InteropServices.Marshal]::SizeOf($dm)
    return $dm
}

function Get-CurrentMode {
    $dm = New-Devmode
    if ([VRD]::EnumDisplaySettings($Device, -1, [ref]$dm)) { return $dm }
    return $null
}

# The panel's real EDID advertises 1440x2560 @50Hz (portrait native). If that mode
# is absent we are on the generic fallback profile and the link needs renegotiating.
function Test-EdidHealthy {
    for ($m = 0; $m -lt 200; $m++) {
        $dm = New-Devmode
        if (-not [VRD]::EnumDisplaySettings($Device, $m, [ref]$dm)) { break }
        if ($dm.dmPelsWidth -eq 1440 -and $dm.dmPelsHeight -eq 2560) { return $true }
        if ($dm.dmPelsWidth -eq 2560 -and $dm.dmPelsHeight -eq 1440) { return $true }
    }
    return $false
}

function Invoke-Renegotiate {
    Write-Log 'EDID not healthy - forcing topology re-enumeration (internal -> extend)'
    & "$env:WINDIR\System32\DisplaySwitch.exe" /internal
    Start-Sleep -Seconds 5
    & "$env:WINDIR\System32\DisplaySwitch.exe" /extend
    Start-Sleep -Seconds 8
}

function Set-TargetMode {
    $dm = Get-CurrentMode
    if ($null -eq $dm) { Write-Log "ERROR: cannot read current mode for $Device"; return $false }

    $dm.dmPelsWidth          = $TargetWidth
    $dm.dmPelsHeight         = $TargetHeight
    $dm.dmDisplayFrequency   = $TargetHz
    $dm.dmDisplayOrientation = $Orientation
    $dm.dmPositionX          = $PosX
    $dm.dmPositionY          = $PosY
    # DM_POSITION | DM_DISPLAYORIENTATION | DM_PELSWIDTH | DM_PELSHEIGHT | DM_DISPLAYFREQUENCY
    $dm.dmFields = 0x20 -bor 0x80 -bor 0x80000 -bor 0x100000 -bor 0x400000

    $rc = [VRD]::ChangeDisplaySettingsEx($Device, [ref]$dm, [IntPtr]::Zero, 0x01, [IntPtr]::Zero)
    if ($rc -ne 0) { Write-Log "ChangeDisplaySettingsEx failed rc=$rc"; return $false }
    return $true
}

function Test-AtTarget {
    $dm = Get-CurrentMode
    if ($null -eq $dm) { return $false }
    return ($dm.dmPelsWidth -eq $TargetWidth -and
            $dm.dmPelsHeight -eq $TargetHeight -and
            $dm.dmDisplayOrientation -eq $Orientation -and
            $dm.dmPositionX -eq $PosX -and
            $dm.dmPositionY -eq $PosY)
}

# ---- main -------------------------------------------------------------------

$before = Get-CurrentMode
if ($null -eq $before) {
    Write-Log "ERROR: $Device not present. Is the VR panel connected and extended?"
    exit 2
}
Write-Log ("current: {0}x{1}@{2} pos=({3},{4}) orient={5}" -f `
    $before.dmPelsWidth, $before.dmPelsHeight, $before.dmDisplayFrequency, `
    $before.dmPositionX, $before.dmPositionY, $before.dmDisplayOrientation)

if (Test-AtTarget) {
    Write-Log 'already at target geometry - nothing to do'
    exit 0
}

if (-not (Test-EdidHealthy)) {
    Invoke-Renegotiate
    if (-not (Test-EdidHealthy)) {
        Write-Log 'ERROR: panel still not advertising its real modes after renegotiation.'
        Write-Log '       This is the point where the cause is physical - reseat the video'
        Write-Log '       cable at both ends and power-cycle the panel driver board.'
        exit 3
    }
    Write-Log 'EDID recovered'
}

if (-not (Set-TargetMode)) { exit 4 }
Start-Sleep -Seconds 2

if (Test-AtTarget) {
    $a = Get-CurrentMode
    Write-Log ("OK: now {0}x{1}@{2} pos=({3},{4}) orient={5}" -f `
        $a.dmPelsWidth, $a.dmPelsHeight, $a.dmDisplayFrequency, `
        $a.dmPositionX, $a.dmPositionY, $a.dmDisplayOrientation)
    exit 0
}

Write-Log 'ERROR: mode did not stick after apply'
exit 5
