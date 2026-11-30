; PwR Hub kurulum sihirbazı (Inno Setup 6)
;
; Derleme (önce klasör sürümünü üretin: PWRHUB_ONEDIR=1 pyinstaller pwrhub.spec):
;   iscc /DAppVersion=1.0.0 installer\pwrhub.iss
; Çıktı: dist\PwRHub-Kurulum-<sürüm>.exe
;
; Yönetici izni istemez; varsayılan olarak yalnızca geçerli kullanıcıya kurar.
; Kaldırırken kullanıcının verileri (%APPDATA%\PwRHub) silinmez.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6F1E2C3A-9B4D-4E7A-8C21-5A0D3B7F9E11}
AppName=PwR Hub
AppVersion={#AppVersion}
AppVerName=PwR Hub {#AppVersion}
AppPublisher=BagwelPower
AppPublisherURL=https://github.com/BagwelPower/PwR-Hub
AppSupportURL=https://github.com/BagwelPower/PwR-Hub/issues
AppUpdatesURL=https://github.com/BagwelPower/PwR-Hub/releases
DefaultDirName={autopf}\PwR Hub
DefaultGroupName=PwR Hub
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=PwRHub-Kurulum-{#AppVersion}
SetupIconFile=..\pwrhub\assets\pwrhub.ico
UninstallDisplayIcon={app}\PwRHub.exe
UninstallDisplayName=PwR Hub
VersionInfoVersion={#AppVersion}
VersionInfoProductName=PwR Hub
VersionInfoDescription=PwR Hub kurulumu
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; Uygulama açıkken kurulum/kaldırma yapılmasın (uygulama bu adla bir mutex tutar).
AppMutex=PwRHubRunningMutex

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\PwRHub\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\PwR Hub"; Filename: "{app}\PwRHub.exe"
Name: "{group}\{cm:UninstallProgram,PwR Hub}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\PwR Hub"; Filename: "{app}\PwRHub.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PwRHub.exe"; Description: "{cm:LaunchProgram,PwR Hub}"; Flags: nowait postinstall skipifsilent
; PwR Hub'ın kendi güncellemesi (/PWRHUBUPDATE=1 ile sessiz kurulum): bitince yeniden aç.
Filename: "{app}\PwRHub.exe"; Flags: nowait; Check: IsPwRHubUpdate

[Code]
function IsPwRHubUpdate: Boolean;
begin
  Result := ExpandConstant('{param:PWRHUBUPDATE|0}') = '1';
end;

// Kaldırılırken "Windows açılınca başlat" kaydını da temizle; ama yalnızca bu
// kuruluma aitse (taşınabilir PwRHub.exe'nin kaydına dokunma).
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Value: String;
begin
  if (CurUninstallStep = usUninstall) and
     RegQueryStringValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'PwRHub', Value) and
     (Pos(Lowercase(ExpandConstant('{app}')), Lowercase(Value)) > 0) then
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'PwRHub');
end;
