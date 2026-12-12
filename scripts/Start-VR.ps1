<#
    Start-VR.ps1  --  Relativty VR preflight + launcher

    Verifies the whole chain is in the state that is known to work, repairing what is
    safely repairable, then launches SteamVR (and, only if asked, Google Earth VR).

    Every check below exists because that exact thing went wrong on 2026-08-13. See
    snapshots\2026-08-13_1049-known-good\SNAPSHOT.md for the full post-mortem.

    SOLVED 2026-08-17 - the "flat dark-red in both lenses" fault that used to affect
    EVERY third-party app was NOT about controllers. SteamVR ships
    "forceFadeOnBadTracking": true, and because this rig is 3-DoF with no positional
    tracking (the driver sets willDriftInYaw = true), SteamVR treated the tracking as
    permanently bad and faded every scene app to a flat colour. SteamVR Home looked
    fine only because it is SteamVR's own environment and is exempt.

    The fix, already applied, is in the "steamvr" section of
    C:\Program Files (x86)\Steam\config\steamvr.vrsettings:

        "forceFadeOnBadTracking" : false

    SteamVR MUST be fully stopped before editing that file - it rewrites it on exit
    and will silently clobber the change. If the flat-red fault ever comes back, check
    that setting first. Verified afterwards: DeoVR renders its full UI in correct
    stereo (lum sd ~43, 200+ distinct colours; the flat state measured sd 0.8, 4).

    Two related settings are also applied and worth leaving alone:
      - collisionBounds alpha 0 / FadeDistance 0. The play area is only 1x1m and there
        is no positional tracking, so the camera sits permanently against all four
        bounds walls; without this the chaperone draws over the whole view.
      - a "power" block (pauseCompositorOnStandby false, turnOffScreensTimeout 7200).
        SteamVR otherwise idles the panel after ~30 min and the headset goes fully
        dark, which looks exactly like a hardware failure and is not one.

    Google Earth VR is still opt-in via -Earth, but for the ORIGINAL reason only: it is
    controller-mandatory for navigation and this rig is 3-DoF with no controller support
    (per the project README), so it is of limited use without a virtual-controller
    driver like Driver4VR / OpenVR-InputEmulator. It is no longer known to be red.

    Usage:
      .\Start-VR.ps1                 full preflight, launch SteamVR + Home (recommended)
      .\Start-VR.ps1 -CheckOnly      preflight only, launch nothing
      .\Start-VR.ps1 -Earth          also launch Google Earth VR (needs controllers - see above)
      .\Start-VR.ps1 -SkipRenderTest skip the framebuffer capture check

    Exit codes: 0 ok | 1 preflight failed | 2 SteamVR failed | 3 scene/render failed
                4 Earth VR failed

    NOTE: written for Windows PowerShell 5.1 (what a .cmd shortcut / Task Scheduler
    uses). Do not use PS7-only syntax here - no [short], no ternary, no ??.
#>
[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$Earth,          # opt-in: Earth VR needs controllers to navigate; this rig is 3-DoF
    [switch]$SkipRenderTest,
    [string]$Device          = '\\.\DISPLAY7',   # was DISPLAY6 until the Dec 2026 cable change
    [int]   $Orientation     = 1,          # DMDO_90 - shell v2 mounts the screen flipped (was 3)
    [int]   $RefreshHz       = 50,
    [int]   $EarthAppId      = 348250,
    [int]   $SteamVRAppId    = 250820,
    [int]   $CompositorTimeoutSec = 90,
    [int]   $SceneTimeoutSec      = 60,
    [int]   $RenderCheckTries     = 8,     # x4s: a scene app needs ~20-30s before it really draws
    [int]   $EarthTimeoutSec      = 180,
    [string]$SteamDir        = 'C:\Program Files (x86)\Steam'   # change if Steam is installed elsewhere
)

$ErrorActionPreference = 'Stop'
$root       = Split-Path -Parent $MyInvocation.MyCommand.Definition
$steam      = $SteamDir
$steamvr    = Join-Path $steam 'steamapps\common\SteamVR'
$logDir     = Join-Path $steam 'logs'
$driverCfg  = Join-Path $steamvr 'drivers\Relativty\resources\settings\default.vrsettings'
$driverDll  = Join-Path $steamvr 'drivers\Relativty\bin\win64\driver_Relativty.dll'
$fixScript  = Join-Path $root 'Fix-VRDisplay.ps1'

# The headset's display number changes when the HDMI is re-plugged (seen as DISPLAY6 and
# DISPLAY7, Dec 2026). Unless -Device is given, use whichever display is not the laptop's.
if (-not $PSBoundParameters.ContainsKey('Device')) {
    try {
        Add-Type -AssemblyName System.Windows.Forms
        $vrScreen = [System.Windows.Forms.Screen]::AllScreens | Where-Object { -not $_.Primary } | Select-Object -First 1
        if ($vrScreen) { $Device = $vrScreen.DeviceName }
    } catch { }
}
$runLog     = Join-Path $root 'Start-VR.log'

$script:failures = 0
$script:notes    = @()

function Say { param([string]$m,[string]$colour='Gray')
    Write-Host $m -ForegroundColor $colour
    try { Add-Content -Path $runLog -Value ("{0}  {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) -ErrorAction SilentlyContinue } catch { }
}
function Ok    { param($n,$d) Say ("  [ OK ]   {0}{1}" -f $n, $(if($d){" - $d"}else{""})) 'Green' }
function Fixed { param($n,$d) Say ("  [FIXED]  {0}{1}" -f $n, $(if($d){" - $d"}else{""})) 'Yellow'; $script:notes += $n }
function Warn  { param($n,$d) Say ("  [WARN]   {0}{1}" -f $n, $(if($d){" - $d"}else{""})) 'Yellow'; $script:notes += $n }
function Fail  { param($n,$d) Say ("  [FAIL]   {0}{1}" -f $n, $(if($d){" - $d"}else{""})) 'Red'; $script:failures++ }
function Head  { param($t) Say ""; Say ("== " + $t) 'Cyan' }

# ---------------------------------------------------------------- native interop
Add-Type -TypeDefinition @'
using System;using System.Runtime.InteropServices;using System.Text;
public class VRP {
[StructLayout(LayoutKind.Sequential,CharSet=CharSet.Ansi)]
public struct DISPLAY_DEVICE{public int cb;[MarshalAs(UnmanagedType.ByValTStr,SizeConst=32)]public string DeviceName;[MarshalAs(UnmanagedType.ByValTStr,SizeConst=128)]public string DeviceString;public int StateFlags;[MarshalAs(UnmanagedType.ByValTStr,SizeConst=128)]public string DeviceID;[MarshalAs(UnmanagedType.ByValTStr,SizeConst=128)]public string DeviceKey;}
[StructLayout(LayoutKind.Sequential,CharSet=CharSet.Ansi)]
public struct DEVMODE{[MarshalAs(UnmanagedType.ByValTStr,SizeConst=32)]public string dmDeviceName;public short dmSpecVersion;public short dmDriverVersion;public short dmSize;public short dmDriverExtra;public int dmFields;public int dmPositionX;public int dmPositionY;public int dmDisplayOrientation;public int dmDisplayFixedOutput;public short dmColor;public short dmDuplex;public short dmYResolution;public short dmTTOption;public short dmCollate;[MarshalAs(UnmanagedType.ByValTStr,SizeConst=32)]public string dmFormName;public short dmLogPixels;public int dmBitsPerPel;public int dmPelsWidth;public int dmPelsHeight;public int dmDisplayFlags;public int dmDisplayFrequency;public int dmICMMethod;public int dmICMIntent;public int dmMediaType;public int dmDitherType;public int dmReserved1;public int dmReserved2;public int dmPanningWidth;public int dmPanningHeight;}
[DllImport("user32.dll",CharSet=CharSet.Ansi)] public static extern bool EnumDisplayDevices(string d, uint i, ref DISPLAY_DEVICE dd, uint f);
[DllImport("user32.dll",CharSet=CharSet.Ansi)] public static extern bool EnumDisplaySettings(string d, int i, ref DEVMODE dm);
[DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr ctx);
}
'@
function New-Dm { $d = New-Object VRP+DEVMODE; $d.dmSize = [System.Int16][System.Runtime.InteropServices.Marshal]::SizeOf($d); return $d }
function Get-Mode { $d = New-Dm; if([VRP]::EnumDisplaySettings($Device,-1,[ref]$d)){ return $d }; return $null }

Say ""
Say "RELATIVTY VR PREFLIGHT  -  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" 'White'

# =============================================================== A. CONFIG
Head 'A. Configuration'

$cfg = $null
if (-not (Test-Path $driverCfg)) {
    Fail 'default.vrsettings' "missing at $driverCfg"
} else {
    try {
        $cfg = Get-Content $driverCfg -Raw | ConvertFrom-Json
        Ok 'default.vrsettings' 'present, valid JSON'
    } catch {
        Fail 'default.vrsettings' "INVALID JSON - $($_.Exception.Message)"
    }
}

if (-not (Test-Path $driverDll)) { Fail 'Relativty driver dll' "missing at $driverDll" }
else { Ok 'Relativty driver dll' 'present' }

# geometry the driver will ask the compositor for - drives the display checks below
$wantX = 1920; $wantY = 0; $wantW = 2560; $wantH = 1440
if ($cfg -and $cfg.Relativty_extendedDisplay) {
    $d = $cfg.Relativty_extendedDisplay
    $wantX = [int]$d.windowX; $wantY = [int]$d.windowY
    $wantW = [int]$d.windowWidth; $wantH = [int]$d.windowHeight
    Ok 'configured window' "($wantX,$wantY) ${wantW}x${wantH}, render $($d.renderWidth)x$($d.renderHeight)"
    if ([int]$d.renderWidth -ne [int]($wantW/2)) {
        Warn 'render width' "renderWidth $($d.renderWidth) is not windowWidth/2 ($([int]($wantW/2))) - eyes will not line up"
    }
}

# =============================================================== B. IMU BOARD
Head 'B. IMU board'

$hid = Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -like '*VID_2341*' }
if (-not $hid) {
    Fail 'Arduino/BNO055 board' 'no VID_2341 device present - is the headset USB plugged in?'
} else {
    $bad = $hid | Where-Object { $_.Status -ne 'OK' }
    if ($bad) { Warn 'board status' (($bad | ForEach-Object { "$($_.FriendlyName)=$($_.Status)" }) -join ', ') }

    # pull the real VID/PID off the device and compare with the config
    # NB: $pid is a read-only automatic variable in PowerShell - do not use it as a name here
    $m = [regex]::Match(($hid[0].InstanceId), 'VID_([0-9A-F]{4})&PID_([0-9A-F]{4})')
    if ($m.Success) {
        $devVid = [Convert]::ToInt32($m.Groups[1].Value,16)
        $devPid = [Convert]::ToInt32($m.Groups[2].Value,16)
        if ($cfg -and $cfg.Relativty_hmd) {
            $cv = [int]$cfg.Relativty_hmd.hmdVid; $cp = [int]$cfg.Relativty_hmd.hmdPid
            if ($devVid -eq $cv -and $devPid -eq $cp) {
                Ok 'board VID/PID' "$devVid/$devPid matches default.vrsettings"
            } else {
                Fail 'board VID/PID' "device is $devVid/$devPid but default.vrsettings says $cv/$cp - driver hid_open will fail"
            }
        } else { Ok 'board VID/PID' "$devVid/$devPid (config not readable to compare)" }
    }
}

# =============================================================== C. DISPLAY
Head 'C. VR panel'

$dm = Get-Mode
if (-not $dm) {
    Fail 'VR panel' "$Device not attached - panel powered and extended?"
} else {
    # EDID health: healthy read offers the native mode in one orientation or the other.
    $modeCount = 0; $edidOk = $false
    for ($i = 0; $i -lt 200; $i++) {
        $t = New-Dm
        if (-not [VRP]::EnumDisplaySettings($Device,$i,[ref]$t)) { break }
        $modeCount++
        if (($t.dmPelsWidth -eq 1440 -and $t.dmPelsHeight -eq 2560) -or
            ($t.dmPelsWidth -eq 2560 -and $t.dmPelsHeight -eq 1440)) { $edidOk = $true }
    }

    $geomOk = ($dm.dmPelsWidth -eq $wantW -and $dm.dmPelsHeight -eq $wantH -and
               $dm.dmPositionX -eq $wantX -and $dm.dmPositionY -eq $wantY -and
               $dm.dmDisplayOrientation -eq $Orientation)

    if ($edidOk -and $geomOk) {
        Ok 'panel geometry' "$($dm.dmPelsWidth)x$($dm.dmPelsHeight) @$($dm.dmDisplayFrequency) pos=($($dm.dmPositionX),$($dm.dmPositionY)) orient=$($dm.dmDisplayOrientation), $modeCount modes"
    } else {
        if (-not $edidOk) {
            Warn 'EDID' "only $modeCount modes offered and native mode absent - link came up without reading EDID"
        } else {
            Warn 'panel geometry' "$($dm.dmPelsWidth)x$($dm.dmPelsHeight) orient=$($dm.dmDisplayOrientation) - not the configured geometry"
        }
        if (Test-Path $fixScript) {
            Say '           running Fix-VRDisplay.ps1 ...'
            & $fixScript -Quiet -Device $Device -Orientation $Orientation | Out-Null
            $rc = $LASTEXITCODE
            $dm = Get-Mode
            $geomOk = ($dm -and $dm.dmPelsWidth -eq $wantW -and $dm.dmPelsHeight -eq $wantH -and
                       $dm.dmPositionX -eq $wantX -and $dm.dmPositionY -eq $wantY -and
                       $dm.dmDisplayOrientation -eq $Orientation)
            if ($geomOk) {
                Fixed 'panel geometry' "repaired to $($dm.dmPelsWidth)x$($dm.dmPelsHeight) orient=$($dm.dmDisplayOrientation)"
            } elseif ($rc -eq 3) {
                Fail 'EDID' 'panel still not advertising real modes after renegotiation - THIS IS NOW PHYSICAL. Reseat the video cable at both ends and power-cycle the panel driver board.'
            } else {
                Fail 'panel geometry' "Fix-VRDisplay.ps1 exited $rc and geometry is still wrong"
            }
        } else {
            Fail 'panel geometry' "wrong, and $fixScript not found to repair it"
        }
    }
}

if ($script:failures -gt 0) {
    Say ""
    Say "PREFLIGHT FAILED - $($script:failures) problem(s). Not launching." 'Red'
    exit 1
}
Say ""
Say "Preflight clean." 'Green'
if ($CheckOnly) { Say 'CheckOnly set - stopping here.'; exit 0 }

# =============================================================== D. STEAMVR
Head 'D. SteamVR'

function Get-LogTail {
    param([string]$Path,[long]$FromOffset)
    if (-not (Test-Path $Path)) { return '' }
    $len = (Get-Item $Path).Length
    if ($len -lt $FromOffset) { $FromOffset = 0 }   # rotated
    $fs = [System.IO.File]::Open($Path,'Open','Read','ReadWrite')
    try {
        [void]$fs.Seek($FromOffset,'Begin')
        $sr = New-Object System.IO.StreamReader($fs)
        return $sr.ReadToEnd()
    } finally { $fs.Dispose() }
}

$compLog = Join-Path $logDir 'vrcompositor.txt'
$srvLog  = Join-Path $logDir 'vrserver.txt'

$alreadyUp = [bool](Get-Process -Name vrcompositor -ErrorAction SilentlyContinue)
if ($alreadyUp) {
    Ok 'SteamVR' 'already running - not relaunching'
} else {
    $compOffset = 0; if (Test-Path $compLog) { $compOffset = (Get-Item $compLog).Length }
    $srvOffset  = 0; if (Test-Path $srvLog)  { $srvOffset  = (Get-Item $srvLog).Length }

    Say "           launching SteamVR (appid $SteamVRAppId) ..."
    Start-Process "steam://rungameid/$SteamVRAppId"

    $deadline = (Get-Date).AddSeconds($CompositorTimeoutSec)
    $verdict  = $null
    while ((Get-Date) -lt $deadline) {
        $txt = Get-LogTail -Path $compLog -FromOffset $compOffset
        if ($txt -match 'Startup Complete \(([\d.]+) seconds\)') { $verdict = "up in $($Matches[1])s"; break }
        if ($txt -match 'Invalid adapter output specified') { $verdict = 'ADAPTER'; break }
        if ($txt -match 'Failed to start compositor: (\w+)') {
            if ($Matches[1] -ne 'VRInitError_Init_ShuttingDown') { $verdict = "COMPFAIL:$($Matches[1])"; break }
        }
        Start-Sleep -Seconds 2
    }

    if ($verdict -eq 'ADAPTER') {
        Fail 'compositor' 'Invalid adapter output (-1) - the panel geometry no longer matches the configured window. The display dropped between preflight and launch.'
        exit 2
    } elseif ($verdict -like 'COMPFAIL:*') {
        Fail 'compositor' ($verdict -replace '^COMPFAIL:','failed: ')
        exit 2
    } elseif ($null -eq $verdict) {
        Fail 'compositor' "no verdict within ${CompositorTimeoutSec}s - check vrcompositor.txt"
        exit 2
    }
    Ok 'compositor' $verdict

    $srvTxt = Get-LogTail -Path $srvLog -FromOffset $srvOffset
    if ($srvTxt -match 'Active HMD set to relativty\.zero') { Ok 'Relativty HMD' 'activated' }
    else { Warn 'Relativty HMD' 'no "Active HMD set to relativty.zero" seen this session' }
    if ($srvTxt -match 'relativty: Thread1: successfully started') { Ok 'IMU HID thread' 'streaming (hid_open succeeded)' }
    else { Warn 'IMU HID thread' 'Thread1 not confirmed - head tracking may be dead' }
}

# =============================================================== E. SCENE
Head 'E. Scene'

# Room Setup steals the scene and renders nothing to the HMD. Completing it is not
# required - closing it hands the scene to SteamVR Home within ~2s.
$rs = Get-Process -Name steamvr_room_setup -ErrorAction SilentlyContinue
if ($rs) {
    Say '           Room Setup holds the scene - closing it (not required to complete)'
    $rs | ForEach-Object { try { Stop-Process -Id $_.Id -Force -ErrorAction Stop } catch { } }
    Start-Sleep -Seconds 6
    Fixed 'Room Setup' 'closed'
}

# a dead Home from a previous failed attempt sits there showing an error dialog
$deadHome = Get-Process -Name steamtours -ErrorAction SilentlyContinue |
            Where-Object { $_.MainWindowTitle -match 'initialization failed' }
if ($deadHome) {
    $deadHome | ForEach-Object { try { Stop-Process -Id $_.Id -Force -ErrorAction Stop } catch { } }
    Start-Sleep -Seconds 5
    Fixed 'stale SteamVR Home' 'cleared a "SteamVR initialization failed!" instance'
}

$deadline = (Get-Date).AddSeconds($SceneTimeoutSec)
$scene = $null
while ((Get-Date) -lt $deadline) {
    $p = Get-Process -Name steamtours,Earth -ErrorAction SilentlyContinue | Where-Object { $_.Responding }
    if ($p) { $scene = $p[0]; break }
    Start-Sleep -Seconds 3
}
if ($scene) { Ok 'scene app' "$($scene.ProcessName) (pid $($scene.Id))" }
else { Warn 'scene app' "none within ${SceneTimeoutSec}s - headset may show an empty distortion mesh" }

# =============================================================== F. RENDER

# Captures the VR panel once and characterises what is on it.
# Returns @{ Trusted; Pct; Sd; Distinct }.
#
# Independent-flip defeat: when the compositor's Headset Window is alone and
# fullscreen on the panel, DWM gives it an independent-flip present path and
# CopyFromScreen - and PrintWindow, tested - return 100% PURE BLACK regardless of
# what is really on the panel. That produced two false "the panel is dead" readings
# on 2026-08-17. Showing a small TOPMOST window over one corner forces DWM to
# composite the display, which restores GDI capture. That window is painted magenta
# so every capture carries its own proof of validity: no magenta corner in
# last-render-check.png means the numbers are meaningless, not that the panel is dark.
function Measure-Panel {
    param([int]$X,[int]$Y,[int]$W,[int]$H,[string]$ShotPath)

    $overlaySize = 96
    $overlaySkip = $overlaySize + 14      # sample well clear of the probe
    $overlay = $null
    try {
        Add-Type -AssemblyName System.Windows.Forms
        $overlay = New-Object System.Windows.Forms.Form
        $overlay.FormBorderStyle = 'None'
        $overlay.TopMost         = $true
        $overlay.ShowInTaskbar   = $false
        $overlay.StartPosition   = 'Manual'
        $overlay.Location        = New-Object System.Drawing.Point($X,$Y)
        $overlay.Size            = New-Object System.Drawing.Size($overlaySize,$overlaySize)
        $overlay.BackColor       = [System.Drawing.Color]::Magenta
        $overlay.Show()
        for ($i = 0; $i -lt 24; $i++) { [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 50 }
    } catch {
        $overlay = $null    # fall back to a plain capture; it may read a false black
    }

    $bmp = New-Object System.Drawing.Bitmap($W,$H)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($X,$Y,0,0,(New-Object System.Drawing.Size($W,$H)))
    $g.Dispose()
    if ($overlay) { $overlay.Close(); $overlay.Dispose() }

    # did the probe actually land? if not, a black reading proves nothing
    $corner = $bmp.GetPixel(20,20)
    $trusted = ($corner.R -gt 200 -and $corner.B -gt 200 -and $corner.G -lt 100)

    $lit = 0; $tot = 0
    $lum = New-Object System.Collections.ArrayList
    $seen = @{}
    for ($y = 0; $y -lt $H; $y += 24) {
        for ($x = 0; $x -lt $W; $x += 24) {
            if ($x -lt $overlaySkip -and $y -lt $overlaySkip) { continue }   # skip the probe
            $c = $bmp.GetPixel($x,$y); $tot++
            if ($c.R -gt 12 -or $c.G -gt 12 -or $c.B -gt 12) {
                $lit++
                [void]$lum.Add((0.299*$c.R + 0.587*$c.G + 0.114*$c.B))
                # quantise to 32-level buckets to count genuinely distinct colours
                $seen["$([int]($c.R/32)),$([int]($c.G/32)),$([int]($c.B/32))"] = 1
            }
        }
    }
    $bmp.Save($ShotPath,[System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()

    # "lit" alone is not enough: a solid-colour loading/error screen fills the mesh
    # completely and would sail through a brightness-only test. Measure variation too.
    $sd = 0.0
    if ($lum.Count -gt 1) {
        $mean = ($lum | Measure-Object -Average).Average
        $acc = 0.0; foreach ($v in $lum) { $acc += [math]::Pow($v - $mean,2) }
        $sd = [math]::Round([math]::Sqrt($acc/$lum.Count),1)
    }
    return @{
        Trusted  = $trusted
        Pct      = [math]::Round(100*$lit/$tot,1)
        Sd       = $sd
        Distinct = $seen.Keys.Count
    }
}

if (-not $SkipRenderTest) {
    Head 'F. Render check'
    try {
        [void][VRP]::SetThreadDpiAwarenessContext([IntPtr](-4))  # PER_MONITOR_AWARE_V2: true physical px
        Add-Type -AssemblyName System.Drawing
        $shot = Join-Path $root 'last-render-check.png'
        $fn   = [IO.Path]::GetFileName($shot)

        # A scene app needs ~20-30s after taking the scene before it is actually drawing.
        # Sampling once at +3s reported "empty" on every healthy launch, which trains you
        # to ignore this warning - so poll, and stop at the first good reading.
        $r = $null
        for ($attempt = 1; $attempt -le $RenderCheckTries; $attempt++) {
            Start-Sleep -Seconds 4
            $r = Measure-Panel -X $wantX -Y $wantY -W $wantW -H $wantH -ShotPath $shot
            if ($r.Trusted -and $r.Pct -ge 3 -and $r.Sd -ge 4 -and $r.Distinct -gt 2) { break }
        }

        # References measured on this rig:
        #   SteamVR Home, working ....... 62-74% lit, sd 28-42, 53-59 colours
        #   DeoVR, working (2026-08-17) . 77% lit, sd 43, 210 colours
        #   the old forceFadeOnBadTracking flat red ... 78% lit, sd 0.8, 4 colours
        if (-not $r.Trusted) {
            Warn 'render check' "capture NOT trustworthy - the magenta probe never landed, so DWM composition was not forced and this $($r.Pct)% reading may be a false black. Judge by eye through the lenses instead. see $fn"
        } elseif ($r.Pct -lt 3) {
            Warn 'panel rendering' "still only $($r.Pct)% lit after $($RenderCheckTries*4)s - distortion mesh is empty (capture self-verified). Is a scene app actually running? see $fn"
        } elseif ($r.Sd -lt 4 -or $r.Distinct -le 2) {
            Warn 'panel rendering' "$($r.Pct)% lit but FLAT (sd=$($r.Sd), $($r.Distinct) distinct colours) - solid-colour screen, not a real view. FIRST CHECK: steamvr.vrsettings -> steamvr -> forceFadeOnBadTracking must be false, or SteamVR fades every non-Home app to a flat colour on this 3-DoF rig. see $fn"
        } else {
            Ok 'panel rendering' "$($r.Pct)% lit, sd=$($r.Sd), $($r.Distinct) distinct colours - real scene content (saved $fn)"
        }
    } catch {
        Warn 'render check' "could not capture - $($_.Exception.Message)"
    }
}

# =============================================================== G. EARTH VR
if ($Earth) {
    Head 'G. Google Earth VR (opt-in - needs controller emulation to navigate)'
    if (Get-Process -Name Earth -ErrorAction SilentlyContinue) {
        Ok 'Earth VR' 'already running'
    } else {
        Say "           launching Earth VR (appid $EarthAppId) ..."
        Start-Process "steam://rungameid/$EarthAppId"
        $deadline = (Get-Date).AddSeconds($EarthTimeoutSec)
        $up = $false
        while ((Get-Date) -lt $deadline) {
            $e = Get-Process -Name Earth -ErrorAction SilentlyContinue
            if ($e -and $e[0].Responding) { $up = $true; break }
            Start-Sleep -Seconds 3
        }
        if ($up) { Ok 'Earth VR' 'running and responding' }
        else { Fail 'Earth VR' "did not start within ${EarthTimeoutSec}s"; Say ""; exit 4 }
    }
}

# =============================================================== summary
Say ""
if ($script:notes.Count -gt 0) {
    Say ("Done, with $($script:notes.Count) thing(s) repaired or flagged:") 'Yellow'
    $script:notes | ForEach-Object { Say "   - $_" 'Yellow' }
} else {
    Say 'Done. Everything was already in order.' 'Green'
}
Say ""
exit 0
