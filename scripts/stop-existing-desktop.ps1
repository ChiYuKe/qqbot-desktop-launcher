param(
    [Parameter(Mandatory = $true)]
    [string]$ExecutablePath
)

$targetExecutable = [System.IO.Path]::GetFullPath($ExecutablePath)

function Get-ExistingDesktopProcesses {
    @(Get-CimInstance -ClassName Win32_Process -Filter "Name = 'electron.exe'" -ErrorAction Stop |
        Where-Object {
            $_.ExecutablePath -and
            [string]::Equals(
                [System.IO.Path]::GetFullPath($_.ExecutablePath),
                $targetExecutable,
                [System.StringComparison]::OrdinalIgnoreCase
            )
        })
}

try {
    $existingProcesses = Get-ExistingDesktopProcesses
} catch {
    Write-Error "Unable to inspect running Electron processes: $($_.Exception.Message)"
    exit 1
}

if ($existingProcesses.Count -eq 0) {
    Write-Host 'No existing QQBot Desktop process found.'
    exit 0
}

foreach ($processInfo in $existingProcesses) {
    try {
        $process = [System.Diagnostics.Process]::GetProcessById([int]$processInfo.ProcessId)
        if (-not $process.CloseMainWindow()) {
            Write-Host "Process $($processInfo.ProcessId) has no closable window; it will be stopped if still running."
        }
    } catch {
        # The process may have exited between the process query and this request.
    }
}

$deadline = [DateTime]::UtcNow.AddSeconds(8)
do {
    try {
        $remainingProcesses = Get-ExistingDesktopProcesses
    } catch {
        Write-Error "Unable to check whether QQBot Desktop has exited: $($_.Exception.Message)"
        exit 1
    }

    if ($remainingProcesses.Count -eq 0) {
        Write-Host 'The existing QQBot Desktop process exited.'
        exit 0
    }

    Start-Sleep -Milliseconds 250
} while ([DateTime]::UtcNow -lt $deadline)

foreach ($processInfo in $remainingProcesses) {
    try {
        Stop-Process -Id ([int]$processInfo.ProcessId) -Force -ErrorAction Stop
        Write-Host "Stopped remaining QQBot Desktop process $($processInfo.ProcessId)."
    } catch {
        # Ignore a process that exited during the final stop request.
    }
}

exit 0
