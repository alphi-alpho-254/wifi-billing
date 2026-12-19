$c = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]::GetInternetConnectionProfile()
if ($c) {
    $t = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]::CreateFromConnectionProfile($c)
    if ($t.TetheringOperationalState -eq "On") {
        $null = $t.StopTetheringAsync()
        Start-Sleep -Seconds 2
    }
}
