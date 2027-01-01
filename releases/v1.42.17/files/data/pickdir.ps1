param([string]$OutFile)

Add-Type -AssemblyName System.Windows.Forms | Out-Null
$dlg = New-Object System.Windows.Forms.FolderBrowserDialog
$dlg.Description = '选一个文件夹，以后本期的视频都输出到这里'
$dlg.ShowNewFolderButton = $true

if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
    [System.IO.File]::WriteAllText($OutFile, $dlg.SelectedPath, [System.Text.Encoding]::UTF8)
}
