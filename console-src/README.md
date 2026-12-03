# Windows console (C#)

**English.** The single-file Windows console that sets up the bridge, installs the skills and launches noVNC. The repo keeps the workspace rules in `templates/` and the OpenCode plugin in `integrations/`, and the console embeds them under `virtuoso-bridge-setup/`. So every build starts by staging, and then uses the staged folder for both build and verification. Run the steps from the repo root:

```powershell
$st = Join-Path $env:TEMP ('vb-stage-' + [guid]::NewGuid().ToString('N'))
powershell -NoProfile -ExecutionPolicy Bypass -File console-src\stage-skills.ps1 -RepoRoot . -Out $st
$cand = Join-Path $env:TEMP ('vb-cand-' + [guid]::NewGuid().ToString('N')); New-Item -ItemType Directory $cand | Out-Null
powershell -NoProfile -ExecutionPolicy Bypass -File console-src\build.ps1 -SkillsRoot $st -OutputPath (Join-Path $cand 'console.exe')
powershell -NoProfile -ExecutionPolicy Bypass -File console-src\verify-bundle.ps1 -Candidate (Join-Path $cand 'console.exe') -ReleaseSkills $st
```

`build.ps1` needs the .NET Framework 4 `csc.exe` that ships with Windows. Never commit the built EXE. The release workflow builds `console.exe` and attaches it to the draft release.

**繁體中文。** 這是 Windows 單檔控制台，負責設定 bridge、安裝 skill、開啟 noVNC。repo 把工作區規則放在 `templates/`、OpenCode plugin 放在 `integrations/`，控制台內嵌時放在 `virtuoso-bridge-setup/` 底下，所以建置前要先 stage，之後建置和驗證都用 stage 出來的資料夾。步驟和上面的命令相同，在 repo 根目錄依序執行：`stage-skills.ps1`、`build.ps1`、`verify-bundle.ps1`。`build.ps1` 用 Windows 內建的 .NET Framework 4 `csc.exe`。編好的 EXE 不要放進 repo；release workflow 會建置 `console.exe` 並附在草稿 release 上。
