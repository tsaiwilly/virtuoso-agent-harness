# 安裝 Virtuoso AI Skills

[English](../en/install.md) | 繁體中文

這一頁把 [README](../../README.zh-TW.md) 的四種安裝方式寫得更完整，並說明 `vbsetup` 的命令列與視窗、Windows 控制台、各 Linux 發行版需要的套件、離線安裝、noVNC、怎麼確認可以使用、出問題時怎麼辦，以及怎麼還原變更。`vbsetup` 的所有指令與選項也列在 [installer/README.zh-TW.md](../../installer/README.zh-TW.md)。範例主機是 `eda.example.com`，範例帳號是 `alice`。

## 本頁用語

- **skill（代理技能）**：含 `SKILL.md` 的資料夾，告訴 agent 怎麼完成一件工作；和 Cadence 的腳本語言 **SKILL**（Virtuoso 執行的語言）不同。
- **CIW**：Virtuoso 的 Command Interpreter Window，SKILL 指令在這裡輸入。
- **bridge**：`virtuoso-bridge-lite`，另一個開源專案。用戶端在你的電腦上建立 SSH 通道並送出 SKILL 指令；daemon 以你的帳號在伺服器上執行，把指令交給你貼過 `load("...")` 那一行的 CIW。
- **連線（profile）**：`~/.virtuoso-bridge/.env` 裡的一組伺服器設定（主機、帳號、連接埠組），指令用 `-p NAME` 選擇。
- **MCP**：Model Context Protocol，agent 呼叫本機工具的標準方式。`analog` MCP server 提供知識搜尋與離線計算工具。
- **掛鉤（hook）**：agent 在固定時機（每則訊息、寫入之前）執行的小程式。設計流程掛鉤會提醒 agent 目前未完成的設計關卡。
- **noVNC**：在瀏覽器裡執行的 VNC 檢視器，這裡用來顯示伺服器上的 Virtuoso 桌面。

## 該選哪一種方式

| 方式 | agent 在哪裡執行 | 會安裝什麼 |
|---|---|---|
| 1. Claude Code plugin | Claude Code，任何系統 | skill、`analog` MCP server 與設計流程掛鉤 |
| 2. 發布的 zip 加 `install_skills.py` | 任何會讀 `SKILL.md` 資料夾的 agent（Claude Code、OpenCode、Codex） | skill；可選擇加裝 OpenCode 的設計流程掛鉤與工作區規則（`AGENTS.md`） |
| 3. Windows 控制台 | Windows，Virtuoso 在 Linux 伺服器上 | 免密碼 SSH、bridge 用戶端、給 OpenCode 的 skill、noVNC |
| 4. `vbsetup`（`python3 installer <指令>`） | Linux 或 Windows（macOS：預期可用，並在 CI 的 macOS 上測試），Virtuoso 在遠端伺服器上 | 免密碼 SSH、bridge 用戶端與 `.env`、skill、`AGENTS.md`、noVNC |

方式 1 和 2 只安裝 agent 這一端。要操作另一台機器上的 Virtuoso，agent 還需要 bridge 用戶端，由方式 3 或方式 4 安裝。各步驟彼此獨立，例如可以用方式 1 安裝 skill，再用 `python3 installer install-bridge` 安裝 bridge。

agent 就在 Virtuoso 主機上執行時，先安裝 skill（方式 1 或 2），再對這台機器本身執行方式 4：`python3 installer connect --host localhost --user <你的帳號>`、`python3 installer install-bridge --host localhost --user <你的帳號>` 與 `python3 installer start`，然後把印出的 `load("...")` 那一行貼到你的 CIW。這個做法需要這台機器上有 SSH 伺服器，而且還沒有驗證過（見[驗證狀態](verification.md)）。

## 1. Claude Code plugin

```text
claude plugin marketplace add tsaiwilly/virtuoso-agent-harness
claude plugin install virtuoso-agent-harness@virtuoso-agent-harness
```

plugin 包含三樣東西：

- `skills/` 底下的六個 skill 資料夾。
- `analog` MCP server，宣告在 `.claude-plugin/plugin.json`。它執行 `skills/analog-design-methodology/scripts/skill_mcp_server.py`，讓 agent 以工具的形式使用知識搜尋與離線計算工具。
- 設計流程掛鉤，接線寫在 `hooks/hooks.json`（工作階段開始時、每則訊息、`Write` 之前，以及工具呼叫之後）。

掛鉤和 MCP server 都經由 `hooks/run_python.sh` 用 `bash` 啟動，所以 PATH 上要有 `bash`（Windows 用 Git Bash）。這支腳本會使用找到的第一個 Python 3.9 以上版本：先試 `python3`，再從 `python3.14` 一路試到 `python3.9`，然後是 `python` 和 `py -3`（在 Git Bash、MSYS、Cygwin 上會先試 `py -3`、`python`、`python3`）。都找不到時，它會在標準錯誤輸出印一行英文「virtuoso-agent-harness: Python 3.9 or newer was not found on PATH, so nothing was run.」，並以 0 結束：掛鉤絕不會擋住你的訊息，`analog` MCP server 則不會啟動。

在 Windows 上，Git Bash 必須排在前面。請在「命令提示字元」執行 `where bash`（在 PowerShell 要打 `where.exe bash`；只打 `where` 在那裡是別的意思，什麼都不會印出）：清單必須先列出 `C:\Program Files\Git\bin\bash.exe`，再列出 `C:\Windows\System32\bash.exe`，後者啟動的是 WSL，不是 Git Bash。順序不對時，請把 `C:\Program Files\Git\bin` 加到系統 PATH 裡、排在 `C:\Windows\System32` 之上（在 Windows 搜尋「編輯系統環境變數」，按「環境變數…」，選「系統變數」裡的 Path；系統 PATH 會比使用者 PATH 先被搜尋，修改它需要系統管理員權限），再重新啟動 Claude Code（狀態見[驗證狀態](verification.md)）。

需要工作區規則時，在專案裡執行 `/setup-workspace`（顯示為 `/virtuoso-agent-harness:setup-workspace`）。它會先用 `--dry-run` 列出計畫並詢問，你明確同意後才寫入 `AGENTS.md`，以及一份內含 `@AGENTS.md` 這一行的 `CLAUDE.md`。已經有 `AGENTS.md` 時保持原樣，規則改寫進 `AGENTS.new.md`，由你自己合併。

要關掉掛鉤時，停用 plugin（`/plugin disable virtuoso-agent-harness@virtuoso-agent-harness`），改用方式 2 安裝 skill。

## 2. 發布的 zip 加 install_skills.py

從 [Releases 頁面](https://github.com/tsaiwilly/virtuoso-agent-harness/releases)下載 `virtuoso-agent-harness-skills-<version>.zip` 並解壓縮。解開後是一個資料夾 `virtuoso-agent-harness-skills-<version>/`，裡面有 `skills/`、`templates/`、`integrations/`、`installer/`、`tools/install_skills.py`、`LICENSE`、`THIRD_PARTY_NOTICES.md`、兩份 README、`docs/`、兩份 `CONTRIBUTING`、`SECURITY.md` 與 `CHANGELOG.md`。在該資料夾內執行：

```text
python tools/install_skills.py skills --agent claude   --scope user
python tools/install_skills.py skills --agent opencode --scope project --project <你的專案> --with-hook
python tools/install_skills.py skills --agent codex    --scope project --project <你的專案>
python tools/install_skills.py rules  --project <你的專案>
```

在 Linux 與 macOS 上請把 `python` 換成 `python3`（RHEL 8 上是 `python3.9`）。在 Windows 上，請改打 `py tools/install_skills.py …`（或 `python tools/install_skills.py …`）：從 python.org 安裝 Python 時若保留預設選項，PATH 上只有 `py`，`python` 則會導向 Microsoft Store。

要核對下載的檔案，把同一個 release 的 `SHA256SUMS.txt` 存在 zip 旁邊，執行 `sha256sum -c --ignore-missing SHA256SUMS.txt`。`sha256sum` 不支援 `--ignore-missing` 時（GNU coreutils 早於 8.25 的版本，例如 RHEL 7），改執行 `sha256sum <zip>`，把輸出和該檔案裡 zip 那一行比對。在 Windows 或 macOS 上，把 `Get-FileHash <zip> -Algorithm SHA256`（PowerShell）或 `shasum -a 256 <zip>` 的輸出，和該檔案裡 zip 那一行比對；`Get-FileHash` 印出的雜湊是大寫字母，和檔案裡的小寫是同一個值。

`skills` 的選項：`--agent {claude,opencode,codex}`（必填）、`--scope {user,project}`（預設 `user`）、`--project DIR`（預設為目前的資料夾）、`--dest DIR`（改裝到這個資料夾）、`--with-hook`、`--yes`、`--dry-run`。`rules` 的選項：`--project DIR`（必填）、`--yes`、`--dry-run`。

skill 會裝到哪裡：

| agent | `--scope user` | `--scope project` |
|---|---|---|
| `claude` | `~/.claude/skills` | `<專案>/.claude/skills` |
| `opencode` | `~/.config/opencode/skills` | `<專案>/.opencode/skills` |
| `codex` | `~/.agents/skills` | `<專案>/.agents/skills` |

會發生什麼事：

- 先列出計畫：每個 skill 標成 `new` 或 `replace`。回答 `y`（或 `yes`）之前什麼都不寫；`--dry-run` 只印計畫就結束，`--yes` 略過詢問。
- 同名的 skill 資料夾會被移走而不是刪除，移到 `<skills 資料夾>.backup/<stamp>/`，也就是 agent 不會掃描的位置。資料夾裡的其他 skill 不會被動到。
- 對 `opencode` 加上 `--with-hook`，會把設計流程掛鉤複製到 skills 資料夾旁的 `plugins/design-flow/`（例如 `.opencode/plugins/design-flow/`）；已經有的會先移到 `plugins.backup/<stamp>/design-flow`。對 `claude` 則改為印出 plugin 的安裝指令，因為掛鉤隨 plugin 提供。Codex 沒有掛鉤，skill 不靠它也能使用。
- `rules` 寫入 `AGENTS.md`。已經有 `AGENTS.md` 時絕不覆蓋，規則改存成 `AGENTS.new.md`（會取代先前的 `AGENTS.new.md`）。它也會建立內含 `@AGENTS.md` 這一行的 `CLAUDE.md`，或把這一行附加到既有的 `CLAUDE.md`；已經有這一行時就不動。
- 裝好後，請重新載入 agent 的 skills（OpenCode：`/reload`），或開新的工作階段。

結束代碼：0 完成，1 拒絕或失敗，2 用法錯誤（例如目的地在套件本身的 `skills/` 資料夾裡）。

## 3. Windows：C# 控制台

Windows 控制台是 Windows 上的圖形安裝工具。可以使用 [Releases 頁面](https://github.com/tsaiwilly/virtuoso-agent-harness/releases)上 release 附的 EXE（檔名是 `console.exe`），或照 [console-src/README.md](https://github.com/tsaiwilly/virtuoso-agent-harness/blob/main/console-src/README.md) 的步驟從 `console-src/` 建置。`build.ps1` 用的是 Windows 內建的 .NET Framework 4 `csc.exe`，編好的 EXE 名稱就是 `-OutputPath` 指定的名稱，例如 `VirtuosoBridge控制台.exe`。

`console.exe` 沒有程式碼簽章，第一次執行時 Windows SmartScreen 可能顯示「Windows 已保護您的電腦」。請先用 release 頁面上的 `SHA256SUMS.txt` 核對檔案（在 PowerShell 執行 `Get-FileHash console.exe -Algorithm SHA256`；它印出的雜湊是大寫字母，和檔案裡的小寫是同一個值），再按「其他資訊」→「仍要執行」；或從 `console-src/` 自行建置。

控制台的視窗只有繁體中文；需要英文介面時，請用 `vbsetup` 的視窗（`py installer gui`，方式 4）。它會：

- 啟動時檢查 OpenSSH 與 Python 3.9 以上版本，缺少時先詢問，再幫你安裝；
- 輸入主機、SSH 連接埠、帳號與一次性密碼，測試 SSH 並設定免密碼 SSH（不儲存密碼）；
- 以和 `vbsetup` 相同的固定 commit 安裝 `virtuoso-bridge-lite`，並管理多組 Virtuoso 連線；
- 複製 `load(...)` 那一行與 `RBStop()`，執行狀態檢查、診斷與 `eval 1+2`；
- 為 OpenCode 安裝 skill（單一專案或使用者全域），可選擇一併安裝設計流程掛鉤；
- 啟動 noVNC，並提供 20 個起手式。

控制台和 `vbsetup` 讀寫同一份 `.env`（在家目錄的 `.virtuoso-bridge` 資料夾裡），所以在其中一邊建立的連線，另一邊也看得到。

## 4. vbsetup 命令列（Linux 或其他系統，經 SSH）

`vbsetup` 需要 Python 3.9 以上（只用標準函式庫）與 OpenSSH 用戶端（`ssh`、`ssh-keygen`）。它在 Linux 與 Windows 上執行，在 macOS 上預期可用（並在 CI 的 macOS 上測試）。在解壓縮後的 release 資料夾內，或在 clone 下來的 repo 裡執行。要改用 clone：`git clone https://github.com/tsaiwilly/virtuoso-agent-harness.git`。

```text
python3 installer check
python3 installer connect --host eda.example.com --user alice
python3 installer install-bridge --host eda.example.com --user alice
python3 installer install-skills --agent claude --scope user
python3 installer start
```

在 Windows 上，請改打 `py installer <指令>`（或 `python installer <指令>`）。

每一步做什麼：

1. `check` 檢查 Python、虛擬環境模組與 OpenSSH。缺少東西時，會印出你所用發行版的安裝指令（見後面兩節），但不會執行。
2. `connect` 設定免密碼 SSH。它會先列出計畫（用哪把金鑰、`~/.ssh/config` 是否變更、要上傳到伺服器）並詢問。沒有金鑰時建立 `~/.ssh/id_rsa`；`id_rsa` 設有密碼保護時，改用 `~/.ssh/id_rsa_vb`。免密碼登入還不能用時，它會列出 `known_hosts` 裡記錄的主機金鑰指紋，請你和管理員提供的比對。你回答 yes 之後，才會送出一次密碼，把你的公鑰附加到伺服器上的 `~/.ssh/authorized_keys`。
3. `install-bridge` 把 bridge 用戶端裝到 `<toolkit>/virtuoso-bridge-lite/`（預設 toolkit 是 `~/virtuoso-toolkit`，或先前安裝時記錄的資料夾；`--toolkit DIR` 可以指定其他資料夾）。你同意後才下載固定的 commit，接著核對 zip 的 SHA-256、在那裡建立 `.venv`、用 pip 把用戶端裝進去；還沒有 `~/.virtuoso-bridge/.env` 時，為預設連線建立它。已經有 `.env` 時，給新的 `--host` 或 `--user` 會更新那組連線。建立或變更 `.env` 之前都會先詢問。
4. `install-skills` 把選項原樣交給 `tools/install_skills.py skills`（方式 2），`rules` 則交給 `tools/install_skills.py rules`。已經用方式 1 安裝 Claude Code plugin 時，請略過 `install-skills`：plugin 已經帶有 skill。
5. `start` 啟動 bridge，並印出 `load("...")` 那一行。只貼到你自己的 Virtuoso CIW。加上 `--copy` 會同時把它放到剪貼簿。

接著用 `python3 installer status`、`python3 installer doctor` 或 `python3 installer eval "1+2"` 檢查連線（見[確認可以使用](#確認可以使用)）。其他指令：`stop`、`profile list|add|delete|default`、`vnc`、`gui` 與 `lang`。

沒有終端機時（例如在腳本裡），`connect` 用 `--password-stdin` 從標準輸入的第一行讀取密碼，並需要 `--trust-fingerprint SHA256:...` 才會接受主機金鑰。`--yes` 會略過寫入前的詢問，但絕不略過指紋核對。結束代碼：0 成功，1 失敗或拒絕了某個詢問，2 用法錯誤。

訊息有英文與繁體中文。`python3 installer lang zh-TW`（或 `lang en`）會設定語言並記住；環境變數 `VBSETUP_LANG` 比記住的選擇優先。

## vbsetup 視窗

`python3 installer gui` 會用視窗做同樣的步驟。它需要 tkinter；沒有時會印出安裝方式，並建議改用命令列，命令列不需要 tkinter。

視窗包含：

- 連線選擇器（來自 `.env`）、主機、SSH 連接埠、帳號與一次性密碼欄；開啟視窗時會執行前置條件檢查；
- 「檢查必要項目」「測試 SSH」「設定免密碼登入」「安裝／更新 Bridge」，以及「啟動」「停止」「狀態」「診斷」和「測試：eval 1+2」等按鈕；
- 按「啟動」之後，顯示 `load(...)` 那一行和「複製」按鈕，另有「複製 RBStop()」按鈕；
- 已存的連線：「新增…」「刪除」「設為預設」；
- skill：「安裝 skill…」為 agent 安裝（使用者或專案範圍，可選設計流程掛鉤），以及「建立 AGENTS.md…」；
- noVNC：輸入 `主機:顯示編號`，按「啟動 noVNC」；
- 「AI 對話起手式…」：從 20 個起手式選一個，填好 `<...>` 欄位，再按「複製這則起手式」；
- 語言切換（English／繁體中文，會記住）與訊息紀錄。

視窗遵守和命令列相同的規則：每次寫入前都先列出並詢問，所有是非問題的預設答案都是「否」。在指紋對話框中，按 Enter、Escape 或關閉視窗都視為「否」。密碼欄一讀取就立刻清空。bridge 只能從固定的下載來源安裝；本機 zip 安裝（`--zip`）只存在於命令列。

## 各發行版的前置套件

`check` 與 `gui` 會讀 `/etc/os-release` 的 `ID` 與 `ID_LIKE`，針對你的套件管理工具印出一個指令。缺少 OpenSSH 用戶端或 venv 支援（`gui` 另外檢查 tkinter）時，印出的是：

| 套件管理工具 | 認得的發行版 | 印出的指令 |
|---|---|---|
| apt | Debian、Ubuntu | `sudo apt install openssh-client python3-venv python3-tk` |
| dnf | RHEL、Fedora、CentOS、Rocky、AlmaLinux | `sudo dnf install openssh-clients python3-tkinter` |
| zypper | SUSE | `sudo zypper install openssh python3-tk` |

在 RHEL、CentOS、Rocky 與 AlmaLinux 8、9、10 上，`python3-tkinter` 屬於系統的 `python3`（8 是 Python 3.6，9 是 3.9，10 是 3.12）。由其他 Python 執行安裝工具時，指令改列那個 Python 的 Tk 套件：RHEL 8 上的 `python3.9` 是 `python39-tkinter`，`python3.11` 是 `python3.11-tkinter`。

執行安裝工具的 Python 比 3.9 舊時，改為印出：

| 套件管理工具 | 印出的指令 |
|---|---|
| apt | `sudo apt install python3.9 python3.9-venv` |
| dnf | `sudo dnf install python39` |
| zypper | `sudo zypper install python39` |

之後改用那個直譯器執行：`python3.9 installer <指令>`。其他發行版上，安裝工具會請你用套件管理工具安裝 OpenSSH 用戶端、支援 venv 的 Python 3.9 以上版本，以及 Tk。在 Windows 上，它會建議使用 Windows 控制台，或手動安裝 Python 3.9 以上版本與 OpenSSH。安裝工具自己絕不執行 `sudo`。

## 用 --zip 離線安裝

`install-bridge --zip FILE --sha256 HEX` 從本機壓縮檔安裝 bridge 用戶端，而不下載。兩者要一起給：壓縮檔，以及你從可信來源取得的 SHA-256。雜湊不符、不是 bridge 用戶端原始碼的壓縮檔，或含有不安全路徑或連結的壓縮檔，都會被拒絕，而且不會取代任何東西。

用 `--zip` 安裝仍然需要能連到 PyPI：即使原始碼來自壓縮檔，pip 也要把用戶端的相依套件裝進虛擬環境。連不到 PyPI（也連不到 pip 設定使用的 PyPI 鏡像站）的機器，無法完成 `install-bridge`。

## noVNC：第一次按「啟動」

noVNC 會在你的瀏覽器裡顯示 Virtuoso 工作階段的遠端桌面，經過這台機器上一個只監聽 127.0.0.1 的代理程式。在視窗中輸入 `主機:顯示編號` 形式的 VNC 位址（例如 `eda.example.com:12`；顯示編號 0 到 99 代表連接埠 5900 加上該編號，更大的數字就是連接埠），再按「啟動 noVNC」。在命令列上，`python3 installer vnc` 把選項原樣交給 `skills/vnc-connect/setup_vnc.py`（選項見 `python3 installer vnc --help`）。

第一次按「啟動 noVNC」（或第一次執行 `python3 installer vnc`），就等於同意以下兩項安裝，不會再另外詢問：

- `websockify` 還沒安裝時，用 pip 裝進執行安裝工具的那個 Python（如果你是在虛擬環境裡啟動安裝工具，就是那個虛擬環境）。那個 Python 沒有 pip 時，先用 `ensurepip` 補上。在 Debian 12、Ubuntu 23.04 以後的版本，以及其他由套件管理工具管理系統 Python 的系統上（PEP 668），pip 與 `ensurepip` 都不接受那個 Python；這時輸出會改列要安裝的系統套件，例如 `sudo apt install python3-websockify`，裝好後再按一次「啟動 noVNC」（見[常見問題](faq.md)）。
- 下載 noVNC 1.5.0 到 `~/.virtuoso-bridge/noVNC-1.5.0`，除非先找到了既有的副本。解壓縮之前，先以固定的 SHA-256 核對壓縮檔的內容。

這可能需要一分鐘。有東西裝不起來時，什麼都不會啟動，輸出會列出缺少什麼、怎麼手動補上。之後再按就沿用已經裝好的。VNC 密碼只在瀏覽器裡的 noVNC 頁面輸入，安裝工具不會詢問。系統的 VNC 檢視器也可以直接連到 `主機:59xx`。

## 確認可以使用

1. `python3 installer status`（Windows 上是 `py installer status`）顯示你的連線與 bridge 狀態。
2. 把 `load("...")` 那一行貼到 CIW 之後，`python3 installer eval "1+2"`（Windows 上是 `py installer eval "1+2"`）會顯示結果 `3`。
3. 在 agent 裡問「檢查 Virtuoso bridge 連線並列出我的 library」，`virtuoso-control` skill 會執行檢查。
4. 離線工具不需要 bridge：在解壓縮後的 release 資料夾或 clone 下來的 repo 裡執行 `python3 installer gui`（Windows 上是 `py installer gui`），開啟「AI 對話起手式…」試一則。

## 出問題時

1. 先看指令最後印出的幾行，大多數的拒絕訊息都會寫出解法。
2. 執行 `python3 installer doctor`（Windows 上是 `py installer doctor`）。
3. 查看 `~/.virtuoso-bridge/vbsetup.log`（Windows 上是 `%USERPROFILE%\.virtuoso-bridge\vbsetup.log`）；裡面不含密碼。
4. 看[常見問題](faq.md)。
5. 還是不行時，到 GitHub 開 [issue](https://github.com/tsaiwilly/virtuoso-agent-harness/issues)，附上指令、輸出、作業系統與 Python 版本；先把主機名稱、帳號與路徑換成 `eda.example.com`、`alice` 與 `<path>`。

## 還原變更

`vbsetup` 和 `install_skills.py` 會保留被取代的東西。要還原時：

- **`~/.ssh/config` 與 `~/.virtuoso-bridge/.env`**：變更之前，舊檔會複製成 `<檔案>.bak-<UTC 時間>-<8 碼十六進位>`，例如 `.env.bak-20261202-093000-1a2b3c4d`。要還原，把備份複製回原檔即可。
- **bridge 用戶端**：被取代的用戶端資料夾保留在旁邊，名稱是 `virtuoso-bridge-lite.bak-<UTC 時間>-<8 碼十六進位>`；必須重建的虛擬環境保留成 `.venv.bak-<UTC 時間>-<8 碼十六進位>`。要還原，把備份改回原來的名稱。
- **skill**：被取代的 skill 在 `<skills 資料夾>.backup/<stamp>/<skill 名稱>`，`<stamp>` 是 UTC 時間加上 8 碼十六進位（例如 `~/.claude/skills.backup/20261202T093000Z-1a2b3c4d/`）。要還原，把資料夾移回 skills 資料夾。被取代的 OpenCode 掛鉤在 `plugins.backup/<stamp>/design-flow`。
- **`AGENTS.md`**：它從不被覆蓋，所以沒有需要還原的東西；合併完 `AGENTS.new.md` 之後刪掉即可。
- **伺服器的 `authorized_keys`**：只多附加了一行你的公鑰。刪掉那一行就還原了。

不再需要時，備份可以刪除。怎麼移除所有東西，見[常見問題](faq.md)。
