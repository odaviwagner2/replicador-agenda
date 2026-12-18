; Instalador do Replicador de Agenda (Inno Setup 6).
; Gerar: "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" instalador\replicador.iss
; Antes: PyInstaller (dist\Replicador) e "publicar.py montar" (copia o código para dist\Replicador\app).

#define Versao Trim(FileRead(FileOpen(AddBackslash(SourcePath) + "..\app\VERSAO")))

[Setup]
AppId={{7C2B7E9A-3F1D-4C1B-9A57-REPLICADOR01}
AppName=Replicador de Agenda
AppVersion={#Versao}
AppPublisher=Igreja Crer+Ser - Mídia
DefaultDirName={localappdata}\Programs\Replicador de Agenda
DefaultGroupName=Replicador de Agenda
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
OutputDir=Output
OutputBaseFilename=Instalar Replicador de Agenda
SetupIconFile=..\app\ui\icone.ico
UninstallDisplayIcon={app}\Replicador.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "atalho"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "dist\Replicador\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Replicador de Agenda"; Filename: "{app}\Replicador.exe"
Name: "{userdesktop}\Replicador de Agenda"; Filename: "{app}\Replicador.exe"; Tasks: atalho

[Run]
Filename: "{app}\Replicador.exe"; Description: "Abrir o Replicador de Agenda"; Flags: nowait postinstall skipifsilent

[InstallDelete]
; reinstalar substitui o código por esta versão (atualizações antigas pendentes saem)
Type: filesandordirs; Name: "{app}\app_novo"
Type: filesandordirs; Name: "{app}\app_antigo"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\app_novo"
Type: filesandordirs; Name: "{app}\app_antigo"
