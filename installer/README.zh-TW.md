# vbsetup：跨平台安裝工具

[English](README.md) | 繁體中文

`vbsetup` 經 SSH 設定 Virtuoso bridge 與 agent 工具。它在 Linux 與 Windows 上執行，在 macOS 上預期可用（並在 CI 的 macOS 上測試）。從 repo 根目錄或解壓縮後的 release 資料夾（`virtuoso-agent-harness-skills-<version>/`）內執行：

```text
python3 installer <指令> [選項]
```

在 Windows 上，請改打 `py installer <指令>`（或 `python installer <指令>`）。

需求：Python 3.9 以上（只用標準函式庫）與 OpenSSH 用戶端（`ssh`、`ssh-keygen`）。Tk（tkinter）只有視窗版 `python3 installer gui` 才需要。在 Windows 上也可以改用 `console-src/` 的 Windows 控制台，兩者讀寫同一份 `.env`。

如果 `python3` 比 3.9 舊（例如 RHEL 8 的 Python 3.6），安裝工具會停下來，印出在你的發行版上安裝 Python 3.9 的指令。之後改用那個直譯器執行：`python3.9 installer <指令>`。

最短流程：

```text
python3 installer check
python3 installer connect --host eda.example.com --user alice
python3 installer install-bridge --host eda.example.com --user alice
python3 installer install-skills --agent claude --scope user
python3 installer start
```

每個指令都接受 `-h`。訊息語言用 `python3 installer lang` 切換。

## 指令

### check

檢查 Python、虛擬環境模組與 OpenSSH。缺少東西時，會印出你所用發行版的安裝指令，但不會執行。

```text
python3 installer check
```

### connect

設定到 Virtuoso 主機的免密碼 SSH：必要時建立金鑰，在 `~/.ssh/config` 加一段 `Host`，並把公鑰上傳到伺服器的 `authorized_keys`。

- `--host HOST`、`--user USER`（都必填）、`--port N`（預設 22）
- `--password-stdin`：從標準輸入的第一行讀取 SSH 密碼
- `--trust-fingerprint SHA256:...`：只接受指紋完全相同的主機金鑰（沒有終端機時必須提供）
- `--yes`：寫入前不詢問（主機指紋仍會核對）

如果連線會經過跳板主機或代理指令（SSH 設定中的 `ProxyJump` 或 `ProxyCommand`），`connect` 不會送出密碼。請改成手動登記公鑰：把 `connect` 指出的公鑰（例如 `~/.ssh/id_rsa.pub`）附加到伺服器上的 `~/.ssh/authorized_keys`，再重新執行 `connect`。

```text
python3 installer connect --host eda.example.com --user alice
```

### install-bridge

安裝或更新 bridge 用戶端（`virtuoso-bridge-lite`）與 `.env`。

- `--host HOST`、`--user USER`：`.env` 尚未存在時必填；已存在時用來更新連線
- `-p, --profile NAME`：具名連線（省略時為預設連線）
- `--toolkit DIR`：放置 `virtuoso-bridge-lite` 的資料夾
- `--zip FILE` 與 `--sha256 HEX`：從本機壓縮檔安裝而不下載（兩者要一起給）
- `--yes`

安裝用戶端需要能連到 PyPI，因為 pip 要安裝它的相依套件；即使用 `--zip` 也一樣。

toolkit 資料夾不能是其他使用者能變更的資料夾：在 Linux 與 macOS 上，只要該資料夾或它上層的任何資料夾屬於其他使用者，或群組、所有人都能寫入且沒有 sticky 位元，`install-bridge` 就會拒絕。群組是你自己的私人群組時（你的主要群組、名稱和你的帳號相同、成員清單上沒有其他人），群組可寫入不受影響（Ubuntu 與 Debian 會為每位使用者建立一個，它們的 umask 0002 會讓你新建的資料夾可由群組寫入）。它也拒絕透過符號連結安裝；在 Linux 與 macOS 上，家目錄本身或更上層的連結（例如放在 NFS 上的家目錄）不受影響。

```text
python3 installer install-bridge --host eda.example.com --user alice
```

### profile

列出、新增、刪除或選擇 `.env` 裡的連線。

- `profile list`
- `profile add NAME --host HOST --user USER [--yes]`
- `profile delete NAME [--yes]`（會先停止該連線；`default` 不能刪除）
- `profile default NAME|default [--yes]`：省略 `-p` 時使用的連線

```text
python3 installer profile add lab2 --host eda.example.com --user alice
```

### start

啟動 bridge，並印出要貼到你自己 Virtuoso CIW 的 `load("...")` 那一行。

- `-p, --profile NAME`
- `--copy`：同時把 `load(...)` 那一行複製到剪貼簿

```text
python3 installer start --copy
```

### stop

停止 SSH 通道。選項：`-p, --profile NAME`。

```text
python3 installer stop
```

### status

顯示本機設定與 bridge 狀態。選項：`-p, --profile NAME`。

```text
python3 installer status
```

### doctor

執行前置條件檢查與 bridge 健康檢查。選項：`-p, --profile NAME`。

```text
python3 installer doctor
```

### eval

透過 bridge 執行一個 SKILL 運算式。選項：`-p, --profile NAME`。

```text
python3 installer eval "1+2"
```

### install-skills

把 skill 複製到 agent 的 skills 資料夾。選項原樣交給 `tools/install_skills.py skills`：`--agent {claude,opencode,codex}`、`--scope {user,project}`、`--project DIR`、`--dest DIR`、`--with-hook`、`--yes`、`--dry-run`。`--scope user` 會裝到 agent 的使用者資料夾：`~/.claude/skills`、`~/.config/opencode/skills` 或 `~/.agents/skills`（Codex）。

```text
python3 installer install-skills --agent claude --scope user
```

### rules

把 `AGENTS.md` 寫進專案。選項原樣交給 `tools/install_skills.py rules`：`--project DIR`（必填）、`--yes`、`--dry-run`。已有的 `AGENTS.md` 絕不覆蓋。

```text
python3 installer rules --project /path/to/project
```

### vnc

設定 noVNC 遠端桌面。選項原樣交給 `skills/vnc-connect/setup_vnc.py`；密碼只在瀏覽器裡輸入。

```text
python3 installer vnc --help
```

### gui

用視窗做同樣的步驟（`python3 installer gui`）。

```text
python3 installer gui
```

視窗包含：

- 連線選擇器（來自 `.env`）、主機、連接埠、帳號與一次性密碼欄；啟動時會執行前置條件檢查。
- 「檢查必要項目」「測試 SSH」「設定免密碼登入」「安裝／更新 Bridge」按鈕，以及「啟動」「停止」「狀態」「診斷」「測試：eval 1+2」按鈕。bridge 只能從固定的下載來源安裝；本機 zip 安裝（`--zip`）只存在於命令列。
- 按「啟動」之後會顯示 `load(...)` 這一行和「複製」按鈕（只貼進你自己的 CIW），另有「複製 RBStop()」按鈕。
- 已存的連線：「新增…」「刪除」「設為預設」。
- skill：「安裝 skill…」為 agent 安裝（使用者或專案範圍，可選設計流程掛鉤），以及「建立 AGENTS.md…」。已有 `AGENTS.md` 時，規則會寫進 `AGENTS.new.md`，由你手動合併。
- noVNC：輸入 `主機:顯示編號` 後按「啟動 noVNC」；提示說明也可以用系統的 VNC 檢視器連到 `主機:59xx`。
- 「AI 對話起手式…」開啟 20 個起手式：選一個、修改後按「複製這則起手式」；還有沒填的 `<...>` 時會先警告。
- 語言切換（English / 繁體中文，會記住）與執行紀錄。

視窗需要 tkinter。Python 沒有 tkinter 時，`installer gui` 會印出安裝方式（Debian、Ubuntu、openSUSE 用 `python3-tk`，Fedora、RHEL 用 `python3-tkinter`；RHEL 8 到 10 上用其他 Python 時，是那個 Python 的套件，例如 `python39-tkinter`），並建議改用上面的命令列指令，它們不需要 tkinter。

### lang

顯示或設定語言（`en` 或 `zh-TW`）。

```text
python3 installer lang zh-TW
```

## 安全規則

- 密碼不儲存、不記錄。它只經由一次性的 askpass 環境變數交給 `ssh`，不會出現在命令列或任何檔案。
- 送出密碼之前，你必須先確認取自 `known_hosts` 的主機指紋。`--yes` 不會略過這一步。沒有終端機時（例如輸入來自管線）不會詢問：請提供 `--trust-fingerprint SHA256:...`，否則不送出密碼。`--trust-fingerprint` 和已記錄的金鑰都不相符時，一律拒絕。找不到可釘住的主機金鑰時，不送出密碼。
- 密碼絕不經過跳板主機或代理指令送出；這種情況請手動登記公鑰（見 `connect`）。
- 不執行 `sudo`。`check` 只印出你所用發行版的安裝指令。
- 寫入 `~/.ssh/config`、伺服器的 `authorized_keys`、`.env`、agent 資料夾或 `AGENTS.md` 之前，先列出計畫並詢問。`--yes` 會略過這些詢問。
- `~/.ssh/config` 與 `.env` 變更前會先備份成 `<file>.bak-<UTC 時間>-<8 碼>`。伺服器的 `authorized_keys` 只會多附加一行你的公鑰。
- bridge 用戶端固定安裝在 commit `672b451416b1ef3cc560db4196365075e94c8d4e`。替換任何東西之前，先以 SHA-256 驗證它的 zip；不符時舊的用戶端保持原樣。
- 視窗版遵守同樣的規則：每次寫入前都先列出並詢問，所有是非問題的預設答案都是「否」。在指紋對話框中，按 Enter、Escape 或關閉視窗都視為「否」。密碼欄一讀取就立刻清空。
- 對預設連線，`start`、`stop`、`status`、`doctor`、`eval` 會先確認 bridge CLI 解析得到預設連線；解析不到就拒絕執行。

## 結束代碼

| 代碼 | 意義 |
|---|---|
| 0 | 成功 |
| 1 | 失敗，或你拒絕了某個詢問 |
| 2 | 用法錯誤（引數錯誤或缺少） |

## 檔案

都在你家目錄的 `~/.virtuoso-bridge/` 底下：

- `.env`：連線設定，與 Windows 控制台共用
- `toolkit_dir.txt`：`virtuoso-bridge-lite` 所在位置
- `vbsetup.json`：語言設定
- `vbsetup.log`：工具做過的事（不含密碼）；超過 1 MB 會輪替成 `vbsetup.log.1`
