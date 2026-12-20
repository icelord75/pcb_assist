[Setup]
AppId=PCB-Assist-User
AppName=PCB Assist
AppVersion={#AppRelease}
VersionInfoVersion={#AppRelease}.0
DefaultDirName={localappdata}\Programs\PCB Assist
DisableDirPage=yes
UsePreviousAppDir=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.18362
OutputDir=..\build
OutputBaseFilename=PCB-Assist-Setup-x64
Compression=lzma2/fast
SolidCompression=yes
UninstallDisplayIcon={app}\PCB Assist.exe
[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
[Tasks]
Name: "plugin"; Description: "KiCad 10 - PCB Editor plugin"
[Files]
Source: "..\build\portable\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\tools\pcb_assist_action.py"; DestDir: "{userdocs}\KiCad\10.0\scripting\plugins"; Tasks: plugin; Flags: ignoreversion; BeforeInstall: BackupPlugin
[Icons]
Name: "{userprograms}\PCB Assist"; Filename: "{app}\PCB Assist.exe"
[Code]
procedure BackupPlugin;
var FileName: string;
begin
  FileName := ExpandConstant('{userdocs}\KiCad\10.0\scripting\plugins\pcb_assist_action.py');
  if FileExists(FileName) then
    if not FileCopy(FileName,FileName+'.bak-'+GetDateTimeString('yyyymmdd','-','-')+'-pcb-assist-'+GetDateTimeString('hhnnss','-','-'),True) then
      RaiseException('Cannot back up KiCad plugin');
end;
