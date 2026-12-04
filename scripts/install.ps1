<#
검사 PC 설치 스크립트. 압축을 푼 폴더(vision-inspection-<버전>)에서 PowerShell 로 실행한다.

  .\install.ps1                         설치하고 이 버전을 자동 실행으로 등록한다
  .\install.ps1 -ListVersions           설치된 버전 목록
  .\install.ps1 -Activate 0.1.0         설치된 다른 버전으로 되돌린다 (롤백)
  .\install.ps1 -InstallRoot D:\vision  설치 위치 지정 (기본 C:\vision-inspection)
  .\install.ps1 -NoTask                 자동 실행 등록 없이 파일만 복사한다

설치 위치 구조:
  <InstallRoot>\app\<버전>\          프로그램 (버전마다 따로, 덮어쓰지 않는다)
  <InstallRoot>\configs\             config.local.yaml (업데이트해도 그대로 유지)
이미지, 로그는 설정 파일에 적은 경로에 저장되며 이 스크립트가 건드리지 않는다.
#>
[CmdletBinding()]
param(
    [string]$InstallRoot = "C:\vision-inspection",
    [string]$Activate,
    [switch]$ListVersions,
    [switch]$NoTask
)

$ErrorActionPreference = "Stop"
$TaskName = "VisionInspection"
$appRoot = Join-Path $InstallRoot "app"
$configPath = Join-Path $InstallRoot "configs\config.local.yaml"

function Register-AutoStart([string]$Version) {
    $exe = Join-Path $appRoot "$Version\vision-inspection.exe"
    if (-not (Test-Path $exe)) { throw "설치되지 않은 버전입니다: $Version ($exe)" }
    $action = New-ScheduledTaskAction -Execute $exe -Argument "--config `"$configPath`"" -WorkingDirectory (Split-Path $exe)
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
    Write-Host "자동 실행 등록 완료: 버전 $Version (로그인할 때 시작)"
}

if ($ListVersions) {
    if (Test-Path $appRoot) { Get-ChildItem $appRoot -Directory | ForEach-Object { $_.Name } } else { Write-Host "설치된 버전이 없습니다." }
    return
}

if ($Activate) {
    Register-AutoStart $Activate
    return
}

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$version = (Get-Content (Join-Path $here "VERSION") -TotalCount 1).Trim()
$source = Join-Path $here "app"
if (-not (Test-Path (Join-Path $source "vision-inspection.exe"))) { throw "app 폴더에 vision-inspection.exe 가 없습니다: $source" }

$target = Join-Path $appRoot $version
if (Test-Path $target) { throw "이미 설치된 버전입니다: $version (다시 설치하려면 $target 폴더를 지우세요)" }

New-Item -ItemType Directory -Force -Path $appRoot, (Join-Path $InstallRoot "configs") | Out-Null
Copy-Item $source $target -Recurse
Write-Host "설치 완료: $target"

if (-not (Test-Path $configPath)) {
    Copy-Item (Join-Path $target "configs\config.example.yaml") $configPath
    Write-Host "설정 파일을 만들었습니다. 카메라와 DB 값을 채우세요: $configPath"
}

if (-not $NoTask) { Register-AutoStart $version }
