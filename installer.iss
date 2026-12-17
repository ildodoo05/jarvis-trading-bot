; ============================================================
; Installer di Jarvis Trading Bot (Inno Setup)
; Compilare con:  ISCC.exe installer.iss
; Produce:        installer-output\JarvisTradingBot-Setup.exe
; Installa senza chiedere diritti di amministratore
; (nella cartella utente %LOCALAPPDATA%\JarvisTradingBot).
; ============================================================

#define MyAppName "Jarvis Trading Bot"
#define MyAppVersion "1.0.0"
#define MyAppExeName "JarvisTradingBot.exe"

[Setup]
AppId={{8F3A2B6C-1D4E-4A7B-9C2A-5E6F7A8B9C0D}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=Jarvis Trading Bot
DefaultDirName={localappdata}\JarvisTradingBot
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=installer-output
OutputBaseFilename=JarvisTradingBot-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#MyAppName}
; Modalità paper di default: nessun dato personale viene installato
; (niente chiavi API: il file .env NON è incluso nel setup)

[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktopicon"; Description: "Crea un collegamento sul Desktop"; GroupDescription: "Collegamenti:"

[Files]
Source: "dist\JarvisTradingBot.exe"; DestDir: "{app}"; Flags: ignoreversion
; config.yaml viene installato solo se non esiste già (non sovrascrive
; le modifiche dell'utente in caso di aggiornamento)
Source: "config.yaml"; DestDir: "{app}"; Flags: onlyifdoesntexist
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Avvia Jarvis Trading Bot"; \
    Flags: nowait postinstall skipifsilent
