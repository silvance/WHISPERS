; LITMUS Setup (Inno Setup 6.3 or later).
;
; Makes LITMUS-Setup.exe from the folder PyInstaller built. The release
; workflow runs it:
;
;   ISCC /DAppVersion=1.0.0 /DVersionQuad=1.0.0.0 /DBuildId=123-1 ^
;        /DSourceDir=C:\...\dist\LITMUS /DOutputDir=C:\...\dist\installer ^
;        [/DSpan] packaging\installer\litmus.iss
;
; What Setup does:
;   - installs for the whole machine, in Program Files (it asks for an
;     administrator), with a Start menu entry, so Windows search finds it;
;   - run again in a newer build, replaces the copy that is there: the program
;     and its models (they are inside its _internal folder) are removed and
;     written afresh, so nothing of the older build is left to be loaded by
;     mistake;
;   - leaves each user's settings, speaker profiles and comparison records
;     alone. They are in %APPDATA%\LITMUS, never in the program's folder;
;   - will not replace or remove the program while it is open (AppMutex; the
;     program holds the names, see litmus/winapp.py);
;   - replaces a copy installed under the program's earlier name, WHISPERS.
;     It is the same program to Windows (the same AppId), so it is updated
;     where it is, in the folder it was installed in: Program Files\WHISPERS
;     on a machine that had it, Program Files\LITMUS on one that did not.
;     Its WHISPERS.exe and its WHISPERS shortcuts are removed;
;   - checks the installed files against the build's own inventory
;     (LITMUS.exe --verify) and says so if they do not match.
;
; Nothing is fetched: Setup holds everything it installs.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef VersionQuad
  #define VersionQuad "0.0.0.0"
#endif
#ifndef BuildId
  #define BuildId "unidentified"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\LITMUS"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist\installer"
#endif

[Setup]
; NEVER change AppId. It is how a newer Setup finds the copy to replace; with
; another, the two would be installed side by side as different programs.
AppId={{8B2F6C1E-5D47-4A39-9E0B-7C3D1F4A6B25}
AppName=LITMUS
AppVersion={#AppVersion} (build {#BuildId})
AppVerName=LITMUS {#AppVersion}
VersionInfoVersion={#VersionQuad}
VersionInfoProductName=LITMUS
VersionInfoDescription=LITMUS Setup
DefaultDirName={autopf}\LITMUS
DisableDirPage=yes
UsePreviousAppDir=yes
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; The second pair is what a copy from before the rename holds while open.
AppMutex=LITMUS.Running,Global\LITMUS.Running,WHISPERS.Running,Global\WHISPERS.Running
CloseApplications=no
OutputDir={#OutputDir}
OutputBaseFilename=LITMUS-Setup
SetupIconFile=..\..\litmus\gui\litmus.ico
UninstallDisplayIcon={app}\LITMUS.exe
UninstallDisplayName=LITMUS
WizardStyle=modern
; The program's own code packs to a fraction of its size. The models do not
; (they are numbers, already dense), and are stored as they are: see [Files].
Compression=lzma2/fast
SolidCompression=no
SetupLogging=yes
#ifdef Span
; A build with the large models is more than one file can hold. Setup then
; comes as LITMUS-Setup.exe with LITMUS-Setup-1.bin, -2.bin and so on,
; which are kept in one folder. Each stays under what a release can carry.
DiskSpanning=yes
DiskSliceSize=1900000000
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; Flags: unchecked

[InstallDelete]
; What an older build put here and this one may not: a library that was since
; dropped would still be loaded, and a model that was since replaced would
; still be offered. The models are inside _internal, with the libraries. These
; two folders are only ever Setup's own.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\licenses"
; What a copy installed as WHISPERS left that this one does not write over:
; its program file, and the shortcuts that would go on starting it.
Type: files; Name: "{app}\WHISPERS.exe"
Type: files; Name: "{autoprograms}\WHISPERS.lnk"
Type: files; Name: "{autodesktop}\WHISPERS.lnk"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Excludes: "\_internal\litmus_assets\*,\_internal\litmus_assets"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#SourceDir}\_internal\litmus_assets\*"; DestDir: "{app}\_internal\litmus_assets"; Flags: recursesubdirs createallsubdirs ignoreversion nocompression

[Icons]
Name: "{autoprograms}\LITMUS"; Filename: "{app}\LITMUS.exe"
Name: "{autodesktop}\LITMUS"; Filename: "{app}\LITMUS.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\LITMUS.exe"; Description: "Start LITMUS"; Flags: nowait postinstall skipifsilent

[Code]
const
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{8B2F6C1E-5D47-4A39-9E0B-7C3D1F4A6B25}_is1';

{ The version of the copy installed now, as Windows lists it; '' if none. }
function InstalledVersion(): String;
begin
  Result := '';
  if not RegQueryStringValue(HKLM64, UninstallKey, 'DisplayVersion', Result) then
    Result := '';
end;

{ What Setup is about to do, on its last page before it starts. }
function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo,
  MemoTypeInfo, MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
var
  Was: String;
begin
  Result := 'Installs:' + NewLine + Space +
    'LITMUS {#AppVersion} (build {#BuildId})' + NewLine;
  Was := InstalledVersion();
  if Was <> '' then
    Result := Result + NewLine + 'Replaces the copy installed now:' + NewLine +
      Space + 'LITMUS ' + Was + NewLine + NewLine +
      'Settings, speaker profiles and comparison records are kept.' + NewLine;
  Result := Result + NewLine + MemoDirInfo;
  if MemoTasksInfo <> '' then
    Result := Result + NewLine + NewLine + MemoTasksInfo;
end;

{ Check what was installed against the inventory the build shipped with it.
  A copy damaged on its way to this machine is found here, not at whichever
  file the program happens to reach first. }
procedure CheckInstalledFiles();
var
  Code: Integer;
  Exe, Folder, Report: String;
begin
  Exe := ExpandConstant('{app}\LITMUS.exe');
  WizardForm.StatusLabel.Caption := 'Checking the installed files...';
  WizardForm.FilenameLabel.Caption := '';
  if not Exec(Exe, '--verify', '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Code := -1;
  Log('LITMUS.exe --verify returned ' + IntToStr(Code));
  if Code = 0 then
    exit;
  { Run it once more to keep what it says: the program has no window to
    say it in. }
  Folder := ExpandConstant('{commonappdata}\LITMUS');
  Report := Folder + '\install-check.txt';
  ForceDirectories(Folder);
  Exec(ExpandConstant('{cmd}'),
    '/C "start "" /wait /b "' + Exe + '" --verify > "' + Report + '" 2>&1"',
    '', SW_HIDE, ewWaitUntilTerminated, Code);
  SuppressibleMsgBox(
    'LITMUS was installed, but the installed files did not pass their check.' + #13#10 + #13#10 +
    'A copy damaged on its way here (on removable media, for example) is the ' +
    'usual cause. Copy the Setup files again and run Setup again.' + #13#10 + #13#10 +
    'What the check found is in:' + #13#10 + Report,
    mbError, MB_OK, IDOK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    CheckInstalledFiles();
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    SuppressibleMsgBox(
      'LITMUS was removed.' + #13#10 + #13#10 +
      'Settings, speaker profiles and comparison records were kept. They are ' +
      'in each user''s AppData\Roaming\LITMUS folder and are not removed ' +
      'with the program.',
      mbInformation, MB_OK, IDOK);
end;
