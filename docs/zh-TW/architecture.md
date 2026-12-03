# 架構

[English](../en/architecture.md) | 繁體中文

這一頁說明 repo 的各個部分、一個指令怎麼從 agent 走到 Virtuoso，以及安裝工具會寫哪些檔案、什麼時候寫、寫之前怎麼詢問。安裝步驟見[安裝](install.md)。

## 元件

| 最上層的項目 | 內容 |
|---|---|
| `skills/` | 六個 skill 資料夾，是 skill 唯一的正式來源 |
| `hooks/` | 設計流程掛鉤的 Claude Code 端，以及也負責啟動 MCP server 的 `run_python.sh` |
| `commands/` | plugin 的 `/setup-workspace` 指令 |
| `.claude-plugin/` | Claude Code plugin 的清單（`plugin.json`，也宣告了 `analog` MCP server）與 marketplace 清單（`marketplace.json`） |
| `integrations/` | 給 OpenCode 的設計流程掛鉤 |
| `installer/` | 跨平台設定工具 `vbsetup`（`python3 installer <指令>`） |
| `tools/` | `install_skills.py`，把 skill 複製到 agent 的 skills 資料夾 |
| `templates/` | 工作區規則範本與起手式 |
| `console-src/` | C# Windows 控制台與它的建置腳本 |
| `dev/` | 檢查、測試與發布工具（見 [CONTRIBUTING](../../CONTRIBUTING.zh-TW.md)） |
| `docs/` | 這些說明頁，有英文與繁體中文 |
| `index.html`、`assets/` | 由 GitHub Pages 提供的簡介網頁，以及 README 用的圖片 |
| `.github/` | CI 與草稿 release 的 workflow、問題回報表單、pull request 範本與 Dependabot 設定 |
| `README`、`CONTRIBUTING`、`SECURITY.md`、`CHANGELOG.md`、`LICENSE`、`THIRD_PARTY_NOTICES.md` | 專案文件、授權與第三方聲明 |
| `.gitattributes`、`.gitignore`、`.nojekyll` | 換行設定、忽略的檔案，以及讓 GitHub Pages 原樣提供 `index.html` 的標記 |

`.claude-plugin/`、`commands/` 與 `hooks/` 放在最上層，因為 Claude Code 會在 plugin 的根目錄找它們。

**`skills/`**：六個資料夾，是 skill 唯一的正式來源。其中五個含有 Agent Skills 格式的 `SKILL.md`：`virtuoso-bridge-setup`、`virtuoso-control`、`analog-design-methodology`、`serdes-circuit-anatomy` 與 `virtuoso-design-sim`。第六個 `vnc-connect` 放的是其他 skill 會呼叫的 SSH 與 noVNC 輔助腳本。腳本只用 Python 標準函式庫（3.9 以上）。知識卡與離線計算工具在 agent 的機器上執行，從不碰 Virtuoso。對 Virtuoso 的寫入只經過 `virtuoso-design-sim` 裡的 `vb_helpers.py` 包裝函式，每次寫入都會回讀比對。`analog-design-methodology/scripts/skill_mcp_server.py` 是 `analog` MCP server：它經 stdio 使用 MCP 協定，提供 `skill_list`、`skill_search`、`skill_read` 與 `run_tool`；`run_tool` 只執行允許清單上的離線工具。設計進度工具 `design_flow.py` 把每個設計的狀態記在 `design_state.md` 檔案裡。

**`hooks/`**：設計流程掛鉤的 Claude Code 端。

- `hooks.json` 把它接到工作階段開始、每則訊息、`Write` 與其他工具呼叫。
- `design_flow_hook.py` 在每則訊息執行 `design_flow.py brief`，把結果（目前未完成的關卡、怎麼完成、停滯或停止的提醒）加進對話。每次執行進度工具之後（包括 `analog` MCP server 的 `run_tool`），它會更新這段文字。
- 對設計做了很多次工具呼叫、或在設計資料夾新增了腳本卻沒有執行進度工具時，它會加上 `DRIFT` 提醒；到了停止等級，拒絕在設計資料夾樹裡 `Write` 新的腳本。
- 任何錯誤都以結束代碼 0、不輸出任何東西收場，所以掛鉤絕不會擋住訊息。
- 它的狀態存在 `CLAUDE_PLUGIN_DATA`，沒有時存在使用者自己的暫存資料夾。在 Linux 與 macOS 上，暫存資料夾若是連結、屬於別人或對其他人開放，就不使用，掛鉤此時什麼也不做。
- `run_python.sh` 為掛鉤與 MCP server 挑一個 Python 3.9 以上的版本。找不到時，它會在標準錯誤輸出印一行訊息，並以 0 結束。

**`integrations/opencode/design-flow/`**：給 OpenCode 的同一個掛鉤（`index.ts`）。它把 brief 放進工作階段指示，鍵名是 `design-flow`。`install_skills.py --with-hook` 會把它複製到 OpenCode skills 資料夾旁的 `plugins/design-flow/`；刪除該資料夾就關掉了。

**`installer/`**：跨平台設定工具 `vbsetup`，用 `python3 installer <指令>` 啟動。

- `__main__.py` 與 `_pycheck.py` 在 Python 3.6 上仍能解析，所以舊的直譯器會印出「請安裝 Python 3.9」的提示，而不是錯誤追蹤。
- `vbsetup/core/` 放所有邏輯，不含使用者介面：
  - `prereq.py`：前置條件檢查與各發行版的提示；
  - `sshsetup.py`，加上獨立的 `askpass.py`：OpenSSH 選項、`~/.ssh/config` 的主機設定、金鑰選擇、主機金鑰釘選與一次性的公鑰上傳；
  - `bridge.py`：固定版本並核對雜湊的 bridge 用戶端，以及它的 venv 與 pip 步驟；
  - `envfile.py`：與 Windows 控制台相同格式的 `.env` 文字編輯；
  - `fsutil.py`：帶備份的寫入，以及拒絕連結與共用資料夾；
  - `messages.py`：訊息代碼與語言偵測；
  - `logbook.py`：執行紀錄；
  - `runner.py`：子行程（測試時換成假的）；
  - `kit.py`：套件位置；
  - `starters.py`：起手式。
- `vbsetup/flows.py` 放命令列與視窗共用的設定步驟。每個步驟先檢查輸入、列出要做的事、透過前端詢問，之後才變更任何東西。
- `vbsetup/cli.py` 是命令列：解析引數、用法錯誤（結束代碼 2）、在終端機上詢問，以及原樣轉交的指令 `install-skills`、`rules` 與 `vnc`。
- `vbsetup/gui.py`、`gui_dialogs.py`、`gui_tasks.py` 與 `gui_worker.py` 是 tkinter 視窗。步驟在背景執行緒上執行（`gui_worker.py`），詢問則在視窗的執行緒上進行。只有 `gui.py` 與 `gui_dialogs.py` 會載入 tkinter，所以命令列不需要它。
- `vbsetup/i18n/en.json` 與 `zh-TW.json` 放使用者看得到的每一句話，兩檔的鍵完全一致。

**`tools/install_skills.py`**：把 skill（以及 OpenCode 掛鉤）複製到 agent 的 skills 資料夾，並把 `AGENTS.md` 寫進專案。發布的 zip、`vbsetup` 的 `install-skills` 與 `rules`、視窗，以及 plugin 的 `/setup-workspace` 指令都用它。

**`templates/`**：`AGENTS.template.md`（工作區規則，只有英文，最多 12,000 位元組），以及起手式 `starters.en.json` 與 `starters.zh-TW.json`。

**`console-src/`**：C# Windows 控制台，Windows 上的圖形安裝工具。`stage-skills.ps1`、`build.ps1` 與 `verify-bundle.ps1` 負責準備（stage）、建置與驗證；CI 在 Windows 上做同樣的事。它和 `vbsetup` 讀寫同一份 `.env`，`dev/check_starters.py` 會檢查它的起手式和 `templates/` 一致。

**`virtuoso-bridge-lite`**：上游的 MIT 專案，不屬於本 repo。安裝工具在固定的 commit `672b451416b1ef3cc560db4196365075e94c8d4e` 取得它，並核對壓縮檔的 SHA-256。它的用戶端在 agent 的機器上、在虛擬環境裡執行；它的 daemon 在 Virtuoso 主機上以你自己的帳號執行，不需要 root。

## 資料流

讀取或修改設計的指令會這樣走：

```text
agent
  -> skill 腳本（例如 vb_helpers.py）
  -> bridge 用戶端       <toolkit>/virtuoso-bridge-lite/.venv，設定取自 ~/.virtuoso-bridge/.env
  -> SSH 通道            本機連接埠 VB_LOCAL_PORT 到遠端連接埠 VB_REMOTE_PORT，用你的免密碼金鑰
  -> bridge daemon       在 Virtuoso 主機上，你的帳號，不需要 root
  -> 你的 Virtuoso CIW   在你貼上 load("...") 那一行之後
```

結果循原路回來。`python3 installer start` 建立通道並印出 `load("...")` 那一行；這一行會在你貼上的那個 CIW 裡啟動 bridge 的那一端（也就是 `status` 檢查的「CIW daemon」）。在那個 CIW 貼 `RBStop()` 會把它停掉，`python3 installer stop` 則關閉通道。`.env` 裡每組具名連線都有自己的主機、帳號與連接埠組，用 `-p NAME` 選擇。

另外兩條路徑不會碰到 Virtuoso：

- **知識與計算**：agent 呼叫 `analog` MCP server，或直接執行腳本。所有東西都留在 agent 的機器上。
- **即時畫面**：瀏覽器開啟 `http://127.0.0.1:<連接埠>`，由 agent 機器上的 websockify 提供，再轉送到 `主機:59xx` 的 VNC 伺服器。VNC 密碼只在 noVNC 頁面輸入。

## 安裝工具會寫入的檔案

| 檔案 | 由誰寫入 | 什麼時候 | 怎麼詢問 |
|---|---|---|---|
| `~/.ssh/config` | `connect`、視窗的「設定免密碼登入」 | 缺少主機設定，或缺少需要的設定項時 | 列在計畫裡，寫入前詢問；舊檔備份成 `config.bak-<UTC 時間>-<8 碼十六進位>` |
| `~/.ssh/id_rsa`（或 `id_rsa_vb`）與 `.pub` | `connect` | 沒有可用、且沒有密碼保護的金鑰時 | 列在計畫裡（「建立新的 SSH 金鑰」） |
| 伺服器上的 `~/.ssh/authorized_keys` | `connect` | 免密碼登入還不能用時 | 列在計畫裡；你確認主機指紋之後才送出密碼；只附加一行，絕不改寫整個檔案 |
| `~/.ssh/known_hosts` | `ssh` 本身，不是安裝工具 | 第一次測試免密碼登入時，ssh 會記錄新的主機金鑰（OpenSSH 7.6 以上；更舊的版本會拒絕未知的金鑰） | 不詢問：這是 OpenSSH `accept-new` 的行為 |
| `~/.virtuoso-bridge/.env` | `install-bridge`；`profile add`、`profile delete`、`profile default` | 不存在時建立；新增、刪除、更新連線或改變預設連線時變更 | 每次變更都有一行計畫和一個詢問；舊檔備份成 `.env.bak-<UTC 時間>-<8 碼十六進位>` |
| `<toolkit>/virtuoso-bridge-lite/` 與它的 `.venv` | `install-bridge` | 缺少用戶端原始碼，或 venv 不能用時 | 下載前的詢問會列出固定的 commit；被取代的資料夾或 venv 保留成 `.bak-<UTC 時間>-<8 碼十六進位>`。用 `--zip` 安裝時不問下載 |
| `~/.virtuoso-bridge/toolkit_dir.txt` | `install-bridge` | 安裝成功之後 | 不詢問：只記錄用戶端的位置 |
| `~/.virtuoso-bridge/vbsetup.json` | `lang`、視窗的語言切換 | 你選擇語言時 | 不詢問：只存語言 |
| `~/.virtuoso-bridge/vbsetup.log` | 每個指令與視窗 | 每則訊息（不含密碼，也不含 bridge 的輸出） | 不詢問；超過 1 MB 輪替成 `vbsetup.log.1` |
| agent 的 skills 資料夾 | `install-skills`、`install_skills.py skills`、視窗的「安裝 skill…」 | 你執行時 | 計畫列出每個 skill 是新增或取代；被取代的 skill 移到 `<skills 資料夾>.backup/<stamp>/` |
| `plugins/design-flow/`（OpenCode） | 同上，加上 `--with-hook` 或勾選掛鉤 | 你執行時 | 列在計畫裡；被取代的掛鉤移到 `plugins.backup/<stamp>/` |
| 專案裡的 `AGENTS.md`、`AGENTS.new.md`、`CLAUDE.md` | `rules`、`install_skills.py rules`、視窗的「建立 AGENTS.md…」、`/setup-workspace` | 你執行時 | 計畫列出每個檔案；既有的 `AGENTS.md` 絕不覆蓋 |
| `~/.virtuoso-bridge/noVNC-1.5.0/`、websockify | `vnc`、視窗的「啟動 noVNC」 | 第一次，缺少時 | 不會再詢問：第一次按「啟動」就是同意（見[安裝](install.md)） |

`--yes` 會對上表的詢問一律回答 yes，但絕不略過主機指紋核對：有終端機時仍會詢問，沒有時只接受 `--trust-fingerprint`。視窗裡每個詢問的預設答案都是「否」。沒有任何步驟會執行 `sudo`。

在 Linux 與 macOS 上，上傳密碼時用的暫存檔放在 `~/.virtuoso-bridge/` 底下的私人資料夾，用完就刪除。`vbsetup` 改寫 `~/.ssh/config` 或 `.env` 時，檔案保留原本的權限，但去掉群組與其他人的寫入權限；新建的 `~/.ssh/config` 權限是 0600。toolkit 路徑上的資料夾都不能是連結（在 Linux 與 macOS 上，家目錄本身或更上層的連結不受限制）；在 Linux 與 macOS 上，路徑上也不能有其他使用者能變更的資料夾。
