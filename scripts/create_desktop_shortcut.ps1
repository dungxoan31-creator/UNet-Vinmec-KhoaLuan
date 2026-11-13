$WshShell = New-Object -ComObject WScript.Shell
$workingDir = "E:\UNet-Vinmec-KhoaLuan"
$pythonExe = Join-Path $workingDir ".venv\Scripts\python.exe"
$serveScript = Join-Path $workingDir "scripts\serve.py"
$iconPath = Join-Path $workingDir "frontend\assets\brand\app_icon.ico"

# 1. Desktop Shortcut
$desktopPath = [System.Environment]::GetFolderPath("Desktop")
$desktopLink = Join-Path $desktopPath "Sieu Am Buong Trung AI.lnk"
$s1 = $WshShell.CreateShortcut($desktopLink)
$s1.TargetPath = $pythonExe
$s1.Arguments = "`"$serveScript`""
$s1.WorkingDirectory = $workingDir
$s1.IconLocation = "$iconPath, 0"
$s1.Description = "He thong Ho tro Chan doan Sieu am Buong trung Human-in-the-Loop (AI)"
$s1.WindowStyle = 7
$s1.Save()

# 2. Local Shortcut in Project Root
$localLink = Join-Path $workingDir "Sieu Am Buong Trung AI.lnk"
$s2 = $WshShell.CreateShortcut($localLink)
$s2.TargetPath = $pythonExe
$s2.Arguments = "`"$serveScript`""
$s2.WorkingDirectory = $workingDir
$s2.IconLocation = "$iconPath, 0"
$s2.Description = "He thong Ho tro Chan doan Sieu am Buong trung Human-in-the-Loop (AI)"
$s2.WindowStyle = 7
$s2.Save()

Write-Host "Da tao thanh cong icon shortcut tren Desktop tai: $desktopLink" -ForegroundColor Green
