$ErrorActionPreference = 'Stop'
$root = Join-Path $env:RUNNER_TEMP 'MotionPing-upgrade-test'
$dir = Join-Path $root 'installed'
$env:LOCALAPPDATA = Join-Path $root 'profile'
$data = Join-Path $env:LOCALAPPDATA 'MotionPing'
$env:MOTIONPING_UPDATE_SMOKE_MARKER = Join-Path $root 'updated.txt'
$log = Join-Path $root 'update.log'
$version = python -c "from version import VERSION; print(VERSION)"
$baseline = 'v1.0.7'
$previousName = "MotionPing_Setup_$baseline.exe"
$previous = Join-Path $root $previousName
$setup = (Resolve-Path "dist/MotionPing_Setup_v$version.exe").Path

New-Item -ItemType Directory -Path $root | Out-Null
gh release download $baseline --repo jimhatesyou/MotionPing --pattern "$previousName*" --dir $root
if ($LASTEXITCODE -ne 0) { throw 'Could not download the baseline release' }
$expected = (Get-Content "$previous.sha256" -Raw).Split(' ', [StringSplitOptions]::RemoveEmptyEntries)[0]
if ((Get-FileHash $previous -Algorithm SHA256).Hash -ne $expected) { throw 'Baseline checksum mismatch' }

$installArgs = @('/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', ('/DIR="' + $dir + '"'))
$install = Start-Process $previous -ArgumentList (@('/VERYSILENT') + $installArgs) -PassThru
if (-not $install.WaitForExit(90000) -or $install.ExitCode -ne 0) { throw 'Baseline installation failed' }
$exe = Join-Path $dir 'MotionPing.exe'
$snapshot = Join-Path $data 'Captures/Driveway/Snapshot/sample.jpg'
$video = Join-Path $data 'Captures/Driveway/Video/sample.mp4'
$settings = Join-Path $data 'settings.json'
New-Item -ItemType Directory -Path (Split-Path $snapshot), (Split-Path $video) -Force | Out-Null
'{"autostart":false,"cameras":[{"id":"b3931dde830640b7a1edbb7e5c438b56","name":"Driveway","enabled":false,"capture_dir":"Driveway","zone":[[0,0],[1,0],[1,1]]}]}' | Set-Content $settings
'snapshot fixture' | Set-Content $snapshot
'video fixture' | Set-Content $video
$before = Get-FileHash $snapshot, $video

function Wait-ForCondition($Description, [scriptblock]$Condition) {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ($clock.Elapsed.TotalSeconds -lt 45) {
        if (& $Condition) { return }
        Start-Sleep -Milliseconds 200
    }
    throw "Timed out waiting for $Description"
}

$old = Start-Process $exe -PassThru
try {
    Wait-ForCondition 'the previous version to acquire the instance lock' { Test-Path (Join-Path $data 'instance.lock') }
    $env:PYINSTALLER_RESET_ENVIRONMENT = '1'
    $updateArgs = @('/SILENT', "/MOTIONPINGUPDATEPID=$($old.Id)", ('/LOG="' + $log + '"'))
    $update = Start-Process $setup -ArgumentList ($updateArgs + $installArgs) -PassThru
    Wait-ForCondition 'the installer to wait for the previous version' {
        (Test-Path $log) -and (Select-String -Path $log -SimpleMatch "Waiting for MotionPing process $($old.Id) to exit." -Quiet)
    }
    if ($old.HasExited -or $update.HasExited) { throw 'The upgrade did not wait for the running app' }
    # The published baseline has no automated exit hook. End it after observing the wait.
    $old.Kill()
    $old.WaitForExit()
    if (-not $update.WaitForExit(90000) -or $update.ExitCode -ne 0) { throw 'Upgrade installer failed' }
    Wait-ForCondition 'the upgraded dashboard' { Test-Path $env:MOTIONPING_UPDATE_SMOKE_MARKER }
    if ((Get-Content $env:MOTIONPING_UPDATE_SMOKE_MARKER -Raw) -ne "OK $version") { throw 'Unexpected version after relaunch' }
    $restored = Get-Content $settings -Raw | ConvertFrom-Json
    $camera = $restored.cameras[0]
    if ($restored.autostart -ne $false -or $restored.cameras.Count -ne 1 -or $camera.name -ne 'Driveway' -or $camera.enabled -ne $false -or
        (ConvertTo-Json -InputObject $camera.zone -Compress) -ne '[[0,0],[1,0],[1,1]]') {
        throw 'Upgrade changed the saved camera settings or detection zone'
    }
    foreach ($file in $before) {
        if ((Get-FileHash -LiteralPath $file.Path).Hash -ne $file.Hash) { throw "Upgrade changed $($file.Path)" }
    }
} finally {
    if (-not $old.HasExited) { $old.Kill() }
    if (Test-Path $log) { Get-Content $log -Tail 60 }
}
