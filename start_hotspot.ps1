$ErrorActionPreference = "Stop"

$profile = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]::GetInternetConnectionProfile()
if (-not $profile) {
    Write-Error "No active internet connection profile was found. Connect the PC to the internet, then try again."
    exit 1
}

$tethering = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]::CreateFromConnectionProfile($profile)
if ($tethering.TetheringOperationalState -ne "On") {
    $operation = $tethering.StartTetheringAsync()
    $deadline = (Get-Date).AddSeconds(30)
    while ($tethering.TetheringOperationalState -ne "On" -and (Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 500
    }
    if ($tethering.TetheringOperationalState -ne "On") {
        Write-Error "Windows did not turn on the mobile hotspot within 30 seconds. Check Mobile hotspot settings and try again."
        exit 1
    }
}

Write-Output "Mobile hotspot is on."
exit 0
