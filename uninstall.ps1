<#
  دوا — إزالة التشغيل التلقائي
  Dawa — remove the startup task.
#>

$ErrorActionPreference = 'Stop'

try {
    Unregister-ScheduledTask -TaskName 'DawaMedicineReminder' -Confirm:$false
    $message = 'تم إزالة المنبه من بداية ويندوز. البرنامج نفسه لسه موجود، تقدر تشغله بنفسك في أي وقت.'
} catch {
    $message = 'المنبه مش متثبت أصلاً.'
}

try {
    Add-Type -AssemblyName System.Speech
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    try {
        $arabic = $synth.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'ar*' } | Select-Object -First 1
        if ($arabic) { $synth.SelectVoice($arabic.VoiceInfo.Name) }
    } catch {}
    $synth.Speak($message)
} catch {
    Write-Host $message
}

Write-Host $message
