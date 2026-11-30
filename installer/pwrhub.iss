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
; Uygulama açıkken kurulum/kaldırma yapılmasın: uygulama "PwRHubRunningMutex"
; adlı bir mutex tutar; denetim [Code] bölümünde (güncellemede kapanması beklenir).

[CustomMessages]
turkish.AppRunning=PwR Hub şu an açık (saatin yanındaki bildirim alanında olabilir). Kuruluma devam etmek için kapatılsın mı?
english.AppRunning=PwR Hub is running (it may be in the notification area next to the clock). Close it to continue?
turkish.AppStillRunning=PwR Hub kapatılamadı. Bildirim alanındaki simgesine sağ tıklayıp Çıkış'ı seç ve kurulumu yeniden çalıştır.
english.AppStillRunning=PwR Hub could not be closed. Right-click its icon in the notification area, choose Quit and run setup again.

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
const
  PwRHubMutex = 'PwRHubRunningMutex';

function IsPwRHubUpdate: Boolean;
begin
  Result := ExpandConstant('{param:PWRHUBUPDATE|0}') = '1';
end;

// PwR Hub açıkken kurulum yapılmaz. PwR Hub kendini güncellerken kurulumu
// başlatıp hemen kapanır; bu durumda kapanması beklenir (en fazla 30 sn).
// Elle kurulumda PwR Hub (ör. tepside kalmış eski sürüm) açıksa kapatılması
// önerilir; kabul edilirse kurulum onu kendisi kapatır.
procedure ClosePwRHub;
var
  ResultCode, I: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /T /IM PwRHub.exe', '', SW_HIDE,
       ewWaitUntilTerminated, ResultCode);
  for I := 1 to 40 do
  begin
    if not CheckForMutexes(PwRHubMutex) then
      Exit;
    Sleep(250);
  end;
end;

function WaitUntilClosed(AllowRetry: Boolean): Boolean;
var
  I: Integer;
begin
  Result := True;
  if not CheckForMutexes(PwRHubMutex) then
    Exit;
  if IsPwRHubUpdate then
  begin
    for I := 1 to 120 do
    begin
      if not CheckForMutexes(PwRHubMutex) then
        Exit;
      Sleep(250);
    end;
    ClosePwRHub;
  end
  else if SuppressibleMsgBox(CustomMessage('AppRunning'), mbConfirmation, MB_YESNO, IDYES) = IDYES then
    ClosePwRHub;
  Result := not CheckForMutexes(PwRHubMutex);
  if not Result then
    SuppressibleMsgBox(CustomMessage('AppStillRunning'), mbError, MB_OK, IDOK);
end;

function InitializeSetup(): Boolean;
begin
  Result := WaitUntilClosed(True);
end;

function InitializeUninstall(): Boolean;
begin
  Result := WaitUntilClosed(True);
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
