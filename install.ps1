<#
  دوا — تثبيت التشغيل التلقائي مع بداية ويندوز
  Dawa — register the reminder to start with Windows.

  شغّله بالزر اليمين ← Run with PowerShell.
#>

$ErrorActionPreference = 'Stop'

function Speak([string]$text) {
    try {
        Add-Type -AssemblyName System.Speech
        $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
        try {
            $arabic = $synth.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'ar*' } | Select-Object -First 1
            if ($arabic) { $synth.SelectVoice($arabic.VoiceInfo.Name) }
        } catch {}
        $synth.Rate = -1
        $synth.Speak($text)
    } catch {
        Write-Host $text
    }
}

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $here 'dawa.py'

if (-not (Test-Path $script)) {
    Speak 'مش لاقي ملف البرنامج جنب ملف التثبيت. فك الضغط كله في فولدر واحد وجرب تاني.'
    exit 1
}

$python = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source }
if (-not $python) {
    Speak 'بايثون مش متثبت على الجهاز. نزله من موقع بايثون وعلّم على خيار الإضافة إلى المسار، وبعدين شغل التثبيت تاني.'
    exit 1
}

Write-Host "Python: $python"
Write-Host "Script: $script"

$action = New-ScheduledTaskAction -Execute $python -Argument "`"$script`" --daemon" -WorkingDirectory $here
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName 'DawaMedicineReminder' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'دوا — منبه أدوية بيتكلم' -Force | Out-Null

Start-ScheduledTask -TaskName 'DawaMedicineReminder'

Speak 'تم تثبيت دوا. المنبه هيشتغل لوحده مع كل تشغيل للجهاز، وهيفكرك بمواعيد الأدوية بالصوت.'
Write-Host ''
Write-Host 'تم التثبيت. / Installed as scheduled task "DawaMedicineReminder".'
Write-Host 'للتجربة دلوقتي: python dawa.py --today'
