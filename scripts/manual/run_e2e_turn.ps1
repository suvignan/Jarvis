$recording = "c:\Users\srisu\Downloads\recording.webm"
$bytes = [System.IO.File]::ReadAllBytes($recording)
$b64 = [System.Convert]::ToBase64String($bytes)

$body = @{
    capture_seconds = 5
    playback = $false
    language = "en"
    audio_data = $b64
} | ConvertTo-Json

$resp = Invoke-WebRequest -Uri 'http://127.0.0.1:8002/api/voice/turn' -Method Post -Body $body -ContentType 'application/json' -UseBasicParsing -TimeoutSec 180

$result = $resp.Content | ConvertFrom-Json

Write-Output "Status: $($resp.StatusCode)"
Write-Output ""
Write-Output "========================================================================"
Write-Output "VOICE TURN RESPONSE"
Write-Output "========================================================================"
Write-Output ""
Write-Output "Transcript: $($result.transcript)"
Write-Output "Response: $($result.response_text)"
Write-Output "Audio Path: $($result.audio_path)"
Write-Output "Playback Completed: $($result.playback_completed)"
Write-Output ""
Write-Output "------------------------------------------------------------------------"
Write-Output "TIMING METRICS (milliseconds)"
Write-Output "------------------------------------------------------------------------"

$timings = $result.timings
foreach ($key in ($timings.PSObject.Properties | Sort-Object -Property Name | Select-Object -ExpandProperty Name)) {
    $val = $timings.$key
    if ($val -ne $null) {
        Write-Output "  $key : $val ms"
    }
}

Write-Output "------------------------------------------------------------------------"
