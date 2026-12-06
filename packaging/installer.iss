; KL Stay Finder AI API bundle installer (requires prebuilt dist/KLStayFinderAPI)
[Setup]
AppId={{A9C2A8E1-70B0-4D5A-9B13-7D9A1F4E2B10}
AppName=KL Stay Finder AI API
AppVersion=0.1.0
DefaultDirName={autopf}\KL Stay Finder AI
DefaultGroupName=KL Stay Finder AI
OutputDir=..\dist\installer
OutputBaseFilename=KLStayFinderAI-API-Setup
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest
[Files]
Source: "..\dist\KLStayFinderAPI\*"; DestDir: "{app}"; Flags: recursesubdirs
[Icons]
Name: "{group}\KL Stay Finder AI API"; Filename: "{app}\KLStayFinderAPI.exe"
