# Register / remove the Windows task that runs phone_import.py --git (plan A in Desktop\regime\renndou_kintore.md section 6).
# NOT registered yet. Run only after the owner decides plan A.
#   register: powershell -ExecutionPolicy Bypass -File phone_import_task.ps1
#   remove  : powershell -ExecutionPolicy Bypass -File phone_import_task.ps1 -Remove
# Runs at logon and every night 23:30, as the current user (gh / git login of this PC). No elevation needed.
param([switch]$Remove)
$name = "Hometraining-PhoneImport"
if ($Remove) {
  Unregister-ScheduledTask -TaskName $name -Confirm:$false
  return
}
$dir = "C:\Users\PC_User\Desktop\Claude\hometraining"
$py = (Get-Command pythonw.exe).Source
$act = New-ScheduledTaskAction -Execute $py -Argument "phone_import.py --git" -WorkingDirectory $dir
$trg = @(
  (New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME),
  (New-ScheduledTaskTrigger -Daily -At "23:30")
)
$set = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -Priority 7
Register-ScheduledTask -TaskName $name -Action $act -Trigger $trg -Settings $set -Description "iPhone training records -> KB (phone_import.py --git)"
