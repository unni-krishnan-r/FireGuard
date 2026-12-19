# Invoke in PowerShell from the repository root. No discovery or upload commands.
param(
  [string]$Libraries = 'D:\Final Year\Project Development\Ardruno\libraries',
  [string]$Cli = "$env:LOCALAPPDATA\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe",
  [string]$Clang = 'C:\Program Files\Unity\Hub\Editor\6000.3.30f1\Editor\Data\PlaybackEngines\AndroidPlayer\NDK\toolchains\llvm\prebuilt\windows-x86_64\bin\clang++.exe'
)
$ErrorActionPreference='Stop'
$work=(New-Item -ItemType Directory -Path ("detection-engine/generated/fg3-" + [guid]::NewGuid())).FullName
$shared=(Resolve-Path 'firmware/libraries/FireGuardCommon').Path
$target='esp32:esp32:esp32:UploadSpeed=921600,CPUFreq=240,FlashFreq=80,FlashMode=qio,FlashSize=4M,PartitionScheme=default,DebugLevel=none,PSRAM=disabled,LoopCore=1,EventsCore=1,EraseFlash=none,JTAGAdapter=default,ZigbeeMode=default'
Set-Content -LiteralPath "$work/offline.yaml" -Encoding Ascii -Value "updater:`n  enable_notification: false"
Write-Output $work
& $Clang --target=x86_64-linux-android24 -std=c++17 -Wall -Wextra -Ifirmware/libraries/FireGuardCommon/src -fsyntax-only firmware/tests/host_checks.cpp
if ($LASTEXITCODE) { throw "C++ host checks failed" }
Write-Output 'Host checks passed'
foreach ($name in 'Room1','MainUnit') {
  New-Item -ItemType Directory -Path "$work/$name" | Out-Null
  Copy-Item -LiteralPath "firmware/$name/$name.ino" -Destination "$work/$name"
  $binding=if($name -eq 'Room1'){'static constexpr Binding gatewayPeer = {{2,0,0,0,0,4},"B9-F1-R1"};'}else{'static constexpr Binding registry[] = {{{2,0,0,0,0,1},"B9-F1-R1"},{{2,0,0,0,0,2},"B9-F1-R2"},{{2,0,0,0,0,3},"B9-F1-R3"}};'}
  Set-Content -LiteralPath "$work/$name/LocalConfig.h" -Encoding Ascii -Value $binding
  $watch=[Diagnostics.Stopwatch]::StartNew()
  $ErrorActionPreference='Continue'
  & $Cli compile --config-file "$work/offline.yaml" --fqbn $target --library $shared --libraries $Libraries --warnings all --jobs 4 --build-path "$work/build-$name" "$work/$name" *> "$work/$name.log"
  $code=$LASTEXITCODE
  $ErrorActionPreference='Stop'
  Write-Output "$name exit=$code seconds=$($watch.Elapsed.TotalSeconds)"
  Get-Content "$work/$name.log" | Select-String 'Sketch uses|Global variables|error:|warning:|Error during'
  if ($code) { throw "$name compile failed" }
}
