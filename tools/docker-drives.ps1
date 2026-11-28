# Erzeugt docker-compose.override.yml für docker-start.bat:
# alle lokalen Laufwerke (außer C:) und der eigene Benutzerordner werden im Container unter /host eingebunden,
# damit man im Programm jeden Musikordner wählen kann (Anzeige als Windows-Pfad, z. B. F:\Musik).
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $root 'docker-compose.override.yml'

function Q([string]$s) { "'" + $s.Replace("'", "''") + "'" }

$lines = @(
  '# Automatisch erzeugt von docker-start.bat (tools\docker-drives.ps1) - nicht von Hand bearbeiten',
  'services:',
  '  ytmp3:',
  '    volumes:'
)
$drives = Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Sort-Object DeviceID
$mounted = @()
foreach ($d in $drives) {
  $letter = $d.DeviceID.Substring(0, 1).ToUpper()
  if ($letter -eq 'C') { continue }
  $lines += '      - type: bind'
  $lines += '        source: ' + (Q ($letter + ':\'))
  $lines += '        target: /host/' + $letter
  $mounted += ($letter + ':')
}
$profileDir = $env:USERPROFILE
$profileRel = $profileDir.Substring(3).Replace('\', '/')
$lines += '      - type: bind'
$lines += '        source: ' + (Q $profileDir)
$lines += '        target: ' + (Q ('/host/C/' + $profileRel))
$lines += '    environment:'
$lines += '      YTMP3_HOST_ROOT: /host'
$lines += '      YTMP3_BROWSE_ROOT: /host'
$lines += '      YTMP3_MUSIC_DIR: ' + (Q ('/host/C/' + $profileRel + '/Music/YTMP3'))

[System.IO.File]::WriteAllLines($out, [string[]]$lines)   # UTF-8 ohne BOM
Write-Host ('Eingebunden: ' + (($mounted + $profileDir) -join ', '))
