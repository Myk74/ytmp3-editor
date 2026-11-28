; Inno-Setup-Skript für YTMP3 Editor.
; Wird von installer\build.py aufgerufen:  ISCC /DAppVersion=<Version> installer\YTMP3Editor.iss
; Erwartet den fertigen PyInstaller-Ordner unter dist\YTMP3Editor\.
; Datei als UTF-8 mit BOM speichern (Umlaute).

#ifndef AppVersion
  #error "AppVersion fehlt – bitte über installer\build.py bauen."
#endif

#define AppName "YTMP3 Editor"
#define AppExe "YTMP3Editor.exe"
#define AppUserModelID "YTMP3Editor"

[Setup]
; Die AppId nie ändern – sonst erkennt der Installer frühere Installationen nicht mehr.
AppId={{7303AFA5-3EF5-4578-91F6-EB69F49D5B1E}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppName}
AppComments=Audio laden, in Tracks zerlegen, taggen und speichern
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} Setup
; Ohne Administratorrechte nach %LOCALAPPDATA%\Programs installieren; „Für alle Benutzer“ ist wählbar.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; Laufendes Programm erkennen und vor dem Aktualisieren schließen lassen
AppMutex=YTMP3EditorRunning
CloseApplications=yes
RestartApplications=no
OutputDir=..\dist
OutputBaseFilename=YTMP3Editor-Setup-{#AppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=no

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Bibliotheken der Vorversion entfernen, damit keine veralteten Dateien liegen bleiben
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\YTMP3Editor\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModelID}"; Comment: "Audio laden, in Tracks zerlegen, taggen und speichern"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "{#AppUserModelID}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent then
  begin
    if MsgBox('Sollen auch Einstellungen, Profile, Verlauf, Protokolle und temporäre Dateien von YTMP3 Editor gelöscht werden?' + #13#10#13#10 +
              'Deine gespeicherte Musik bleibt in jedem Fall erhalten.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      DelTree(ExpandConstant('{userappdata}\YTMP3Editor'), True, True, True);
      DelTree(ExpandConstant('{localappdata}\YTMP3Editor'), True, True, True);
    end;
  end;
end;
