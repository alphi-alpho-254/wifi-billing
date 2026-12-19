$ErrorActionPreference = "Stop"

try {
    $profile = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]::GetInternetConnectionProfile()
    if (-not $profile) {
        throw "No active internet connection profile is available."
    }

    $manager = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]::CreateFromConnectionProfile($profile)
    $clients = @($manager.GetTetheringClients() | ForEach-Object { $_.MacAddress })
    ConvertTo-Json -InputObject $clients -Compress
    exit 0
}
catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
