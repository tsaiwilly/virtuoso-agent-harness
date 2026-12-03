# 常見問題

[English](../en/faq.md) | 繁體中文

關於安裝與執行 `vbsetup`（`python3 installer <指令>`）、視窗（`python3 installer gui`）和 skill 的問題。安裝步驟見[安裝](install.md)，各步驟寫入哪些檔案見[架構](architecture.md)，哪些已驗證見[驗證狀態](verification.md)。

## 為什麼經過跳板機時，connect 拒絕送出密碼？

`connect` 只在 `ssh -G` 確認是直接連線時才送出密碼。這台主機實際生效的 SSH 設定含有 `ProxyJump` 或 `ProxyCommand`，或 `ssh -G` 讀不到設定時，它會在詢問密碼之前就停下來：

```text
連到 eda.example.com 的連線會經過跳板主機或代理指令（SSH 設定中的 ProxyJump 或 ProxyCommand），或無法讀取它的實際設定，因此不送出密碼。
```

送密碼的那條連線會釘住伺服器的主機金鑰，並關閉代理、共用的 master 連線與轉送。經過跳板主機或代理指令，就多了一段這個釘選管不到的連線，所以安裝工具選擇不送出。

請改成手動登記公鑰：

1. 記下訊息裡指出的公鑰檔：`~/.ssh/id_rsa.pub`，或你的 `id_rsa` 有密碼保護時的 `~/.ssh/id_rsa_vb.pub`。
2. 用你平常的方式（經過跳板主機）登入伺服器。
3. 把那個檔案唯一的一行，附加到伺服器上的 `~/.ssh/authorized_keys`。資料夾或檔案不存在時，自己建立，`~/.ssh` 的權限設 700、`authorized_keys` 設 600，和安裝工具會用的權限相同。
4. 重新執行 `python3 installer connect --host eda.example.com --user alice`（在視窗中按「測試 SSH」）。免密碼登入可以用了，就不需要密碼。

跳板主機的設定仍留在你的 SSH 設定裡：安裝工具加入的主機設定不會改動 `ProxyJump` 或 `ProxyCommand` 那幾行。Windows 控制台送出密碼前不做這項檢查，所以主機在跳板機後面時，用控制台也請改成手動登記公鑰。

## 主機指紋不符，該怎麼辦？

送出密碼之前，`connect` 會列出 `~/.ssh/known_hosts` 裡記錄的這台伺服器的主機金鑰（例如 `ssh-ed25519 SHA256:...`），問你是否和管理員提供的指紋一致。回答「否」就什麼都不送出：「未確認主機指紋，沒有送出密碼。」

使用 `--trust-fingerprint SHA256:...` 時，和已記錄的金鑰都不相符的值一律拒絕（「--trust-fingerprint 提供的指紋與已記錄的主機金鑰都不相符。」），並列出已記錄的金鑰，結束代碼為 1。這個選項可以只給 `SHA256:...` 那一段，也可以給整筆列出的項目。

指紋一致之前不要繼續：

- 向管理員索取伺服器的主機金鑰指紋。在伺服器上，可以對主機金鑰檔執行 `ssh-keygen -lf` 來顯示。
- 如果伺服器的金鑰確實換了（例如重灌之後），用 `ssh-keygen -R eda.example.com` 刪掉舊的紀錄（其他連接埠：`ssh-keygen -R "[eda.example.com]:2222"`），在你自己的終端機連線一次、比對 ssh 顯示的指紋，再重新執行 `connect`。

兩個相關訊息：「沒有可釘住的主機金鑰」表示 `known_hosts` 裡沒有這台伺服器的紀錄，請在自己的終端機比對指紋後建立。`known_hosts` 含有憑證或撤銷標記時，也會停止上傳；請在自己的終端機驗證主機，再手動登記公鑰。

## RHEL 8 說 Python 3.6 太舊

在 RHEL 8（以及 Rocky、Alma 8）上，`python3` 通常是 Python 3.6。安裝工具會立刻停下來，不會出現錯誤追蹤，並印出：

```text
Python 3.6 版本過舊，需要 Python 3.9 或更新版本。
請用這個指令安裝 Python 3.9：sudo dnf install python39。之後改用它執行安裝工具：python3.9 installer <指令>
```

裝好之後，每個指令都改用 `python3.9 installer` 開頭。系統的 `python3` 維持原樣。Claude Code 的掛鉤會自己找到 `python3.9`，因為 `run_python.sh` 也會從 `python3.14` 一路試到 `python3.9`。

## python3 installer gui 說缺少 tkinter

沒有 tkinter 時，`python3 installer gui` 會印出「缺少必要項目：tkinter。」、你所用發行版的安裝指令，以及「設定視窗需要 tkinter。每個步驟都能改用命令列完成：python3 installer --help」，結束代碼為 1。套件在 Debian、Ubuntu、openSUSE 上是 `python3-tk`，在 Fedora、RHEL 上是 `python3-tkinter`；印出的指令也會一併列出其他前置套件。

套件必須屬於執行安裝工具的那個 Python。在 RHEL、CentOS、Rocky 與 AlmaLinux 8 到 10 上，印出的指令已經列出它：RHEL 8 上用 `python3.9` 時是 `sudo dnf install openssh-clients python39-tkinter`。其他發行版上，用系統 `python3` 以外的 Python 執行安裝工具時，請安裝那個 Python 的 tkinter 套件，並查一下你的發行版的套件清單（RHEL 8 這個套件的狀態見[驗證狀態](verification.md)）。

有 tkinter 但沒有顯示器時（例如沒有開 X 轉送的 SSH 工作階段），視窗無法開啟，安裝工具會說明原因，並指向命令列，命令列能完成每個步驟。

## 高 DPI 螢幕上視窗看起來太小或太大

視窗會依目前的 Tk 縮放比例，調整成內容需要的大小，以螢幕可用的範圍為上限（螢幕扣掉面板、工作列與標題列的空間），而且絕不會小於內容需要的大小。螢幕較矮時，訊息區先縮小，最少保留三行，接著上方的控制項改為可捲動，有捲軸也能用滑鼠滾輪；訊息區始終看得到。文字的換行寬度用螢幕單位計算，所以會跟著縮放。安裝工具不自行設定縮放比例，由 Tk 從顯示器取得。

版面已在 Windows 上以 Tk 縮放 2.0、兩種語言檢查過，較矮的螢幕也在 Windows 與 Linux 上檢查過（其他情況見[驗證狀態](verification.md)）。視窗放不下時，每個步驟也都能用命令列完成。

## 怎麼使用多組 Virtuoso 連線？

`.env` 存著預設（未命名）連線，以及任意數量的具名連線：

```text
python3 installer profile add lab2 --host eda.example.com --user alice
python3 installer start -p lab2
```

- `profile add` 會在 65000-65499 之間挑一組沒人用的本機與遠端連接埠，寫入前先詢問。名稱是 1 到 24 個英文字母、數字或底線，不能是 `default`，比對時不分大小寫。
- `-p NAME` 為 `start`、`stop`、`status`、`doctor`、`eval` 與 `install-bridge` 選定連線。把 `start -p lab2` 印出的 `load(...)` 那一行，貼到那一支 Virtuoso 的 CIW。
- 要把同一個 CIW 改連另一支 Virtuoso 時，先在原本那個 CIW 貼 `RBStop()`，再貼新的 `load(...)` 那一行。
- `profile list` 列出所有連線，`*` 標示 `.env` 裡的預設連線。`profile delete NAME` 會先停止那組連線的通道，再刪除它；預設連線不能刪除。
- `install-bridge -p NAME` 需要已經有 `.env`。在新的機器上，先設定預設連線，之後再加具名連線。

在視窗中，連線選擇器和「新增…」「刪除」「設為預設」做同樣的事，各個按鈕都作用在選定的連線上。按「設為預設」之後，要執行那組連線，請在清單中選它：`.env` 指定其他預設連線時，名為 `default` 的項目（沒有名稱的那條連線）會拒絕執行。

## VB_PROFILE 指向別的連線時會怎樣？

`python3 installer profile default lab2` 會把 `VB_PROFILE=lab2` 寫進 `.env`；`profile default default` 會再把它刪掉。沒有帶 `-p` 執行 bridge 的 agent 工作，從下一個步驟起就會使用那組連線（環境變數或 venv 設定仍可能優先）。變更之前，先讓執行中的工作結束。

安裝工具自己的 `start`、`stop`、`status`、`doctor` 與 `eval` 不帶 `-p` 時，一律指未命名的連線。執行之前，它們會先問 bridge 用戶端解析到哪一組連線（`profile show`），不是未命名的連線就拒絕執行：

```text
無法確認預設連線，因此沒有執行指令（可能是 Bridge CLI 太舊、不支援 profile show，或 VB_PROFILE 指向其他連線）。
```

請用 `-p lab2` 操作具名連線，或執行 `profile default default`，或清除 `.env`、環境變數或 venv 裡的 `VB_PROFILE`。bridge 用戶端太舊、不支援 `profile show` 時，請先更新。`VB_PROFILE` 指定的連線不在檔案裡時，`profile list` 會發出警告；`VB_PROFILE` 讓預設連線不是你選的那一組時，視窗的起手式也會發出警告。

## 為什麼還有其他通道時，stop -p 回傳 1？

`python3 installer stop -p NAME` 會對那組連線執行 bridge 用戶端的 `stop`，用戶端以非零結束代碼結束時就回報失敗。固定版本的用戶端，在其他連線的通道還在執行時，`stop -p NAME` 預期會以 1 結束；Windows 控制台的行為也一樣（狀態見[驗證狀態](verification.md)）。此時安裝工具印出「Bridge 的「stop」指令失敗（結束代碼 1）。」並回傳 1。

`profile delete NAME` 會先停止通道。停止失敗時，它以「無法確認「NAME」的通道已停止，因此沒有刪除它的設定。」結束，`.env` 不變。

光看結束代碼無法知道通道是否還在；`python3 installer status -p NAME` 才看得出來。要刪除一組連線，先停止其他連線的通道，讓它的通道成為最後一個，再重新執行 `profile delete NAME`。

## .env 是唯讀檔

在 Windows 上，`~/.virtuoso-bridge/.env` 設了唯讀屬性時，變更它會失敗，訊息是「<路徑> 是唯讀檔，請改成可寫入後再試一次。」檔案保持原樣，資料夾裡也不會留下暫存檔或備份檔。請清除唯讀屬性（在檔案的「內容」裡，或對該檔案執行 `attrib -r`），再重新執行指令。

在 Linux 與 macOS 上，檔案本身的寫入權限擋不住改寫，因為由資料夾的權限決定：變更會完成，檔案保留唯讀的權限。有測試涵蓋這一點，並在 CI 的 Ubuntu 上通過。

不是 UTF-8 的 `.env` 不會被讀取或變更：請把它另存為 UTF-8（內容不變），再試一次。

## log 在哪裡？

在 `~/.virtuoso-bridge/vbsetup.log`（Windows 上是使用者資料夾裡的 `.virtuoso-bridge`）。每一行有 UTC 時間、等級，以及英文訊息，不論你看到的是哪種語言。密碼和 bridge 用戶端自己的輸出絕不會寫進去。超過 1 MB 時，紀錄檔會改名為 `vbsetup.log.1`，所以會保留一份較舊的檔案。視窗的「訊息」區顯示同樣的訊息，外加 bridge 的輸出。`install_skills.py`（包括透過 `install-skills` 或 `rules` 執行時）只印在終端機上。

## 怎麼移除所有東西？

1. 在你的 CIW 貼 `RBStop()`。然後執行 `python3 installer stop`，並對每組具名連線執行 `stop -p NAME`。
2. skill：從 agent 的 skills 資料夾刪除六個資料夾（`analog-design-methodology`、`serdes-circuit-anatomy`、`virtuoso-bridge-setup`、`virtuoso-control`、`virtuoso-design-sim`、`vnc-connect`），不再需要時也刪除 `<skills 資料夾>.backup/`。OpenCode 掛鉤：刪除 `plugins/design-flow/`（以及 `plugins.backup/`）。
3. Claude Code plugin：用 `/plugin disable virtuoso-agent-harness@virtuoso-agent-harness` 停用，或用 Claude Code 自己的 plugin 指令移除。
4. 工作區規則：手動刪除 `AGENTS.md`、`AGENTS.new.md`，以及 `CLAUDE.md` 裡 `@AGENTS.md` 那一行；它們可能有你自己改過的內容。
5. bridge 用戶端：刪除 `<toolkit>/virtuoso-bridge-lite/` 以及所有 `virtuoso-bridge-lite.bak-*` 資料夾。toolkit 資料夾是 `~/virtuoso-toolkit`，除非 `~/.virtuoso-bridge/toolkit_dir.txt` 記錄的是別的資料夾。
6. `~/.virtuoso-bridge/`：裡面有 `.env` 與它的備份、`toolkit_dir.txt`、`vbsetup.json`、紀錄檔與 `noVNC-1.5.0/`。Windows 控制台用同一份 `.env`，刪掉它也會刪掉控制台的連線。
7. websockify：用當初安裝它的那個 Python 執行 `python3 -m pip uninstall websockify`。
8. SSH：`~/.ssh/config` 裡的主機設定（以及 `config.bak-*` 檔案）、只為這套工具建立的金鑰（`~/.ssh/id_rsa` 或 `~/.ssh/id_rsa_vb`；其他工具可能也在用 `id_rsa`），以及伺服器上 `~/.ssh/authorized_keys` 裡那把公鑰的那一行。

bridge 用戶端放在伺服器上的檔案屬於 `virtuoso-bridge-lite`，請參考它自己的說明文件。

## 在 Linux 上複製後關掉視窗，剪貼簿還在嗎？

有安裝 `wl-copy`、`xclip` 或 `xsel` 時會留著；沒有時，請在關閉視窗前貼上。

- **視窗**：在 Linux 上，Tk 自己的剪貼簿在視窗關閉時就會清空，除非有剪貼簿管理程式接手。所以視窗也會把文字交給 `wl-copy`、`xclip` 或 `xsel`：依序嘗試 PATH 上找得到的工具，第一個接手的工具會在視窗關閉後繼續保留文字。一個都沒有，或全部失敗時，視窗會提示：「請在關閉這個視窗前貼上」。在 Windows 與 macOS 上，複製的文字在視窗關閉後仍然保留。
- **命令列**：`python3 installer start --copy` 依序嘗試 `wl-copy`、`xclip -selection clipboard`、`xsel --clipboard --input`（macOS 用 `pbcopy`，Windows 用 `clip`）。全部不能用時，訊息是「沒有可用的剪貼簿工具，請手動複製上面的 load(...) 這一行。」

在實際的 Linux 桌面（X11 或 Wayland）上的狀態見[驗證狀態](verification.md)。

## Claude Code 裡看不到 analog 工具或設計流程提醒

plugin 經由 `hooks/run_python.sh`，用 `bash` 啟動 `analog` MCP server 與設計流程掛鉤。請檢查兩件事：

- PATH 上有 `bash`。在 Windows 上，Git Bash 必須排在前面：在「命令提示字元」執行 `where bash`（在 PowerShell 要打 `where.exe bash`），必須先列出 `C:\Program Files\Git\bin\bash.exe`，再列出 `C:\Windows\System32\bash.exe`。順序不對時怎麼修正，見[安裝](install.md)。
- PATH 上有 Python 3.9 以上：`python3 --version`（Windows 上用 `py -3 --version`）。腳本一個都找不到時，會在標準錯誤輸出印出「virtuoso-agent-harness: Python 3.9 or newer was not found on PATH, so nothing was run.」並以 0 結束，所以不會擋住任何東西，也不會啟動任何東西。

在 Claude Code 裡，`/mcp` 會顯示 `analog` server 的狀態。修好 PATH 之後，請重新啟動 Claude Code。設計流程提醒只會出現在有進行中設計的專案，也就是有 `design_state.md` 檔案的專案。

## Claude Code 以外的 agent 怎麼註冊 analog MCP server？

Claude Code plugin 在 `.claude-plugin/plugin.json` 裡宣告了 `analog` server，所以 Claude Code 會自己啟動它。`install_skills.py` 與 `vbsetup` 會複製 skill，但不會替任何 agent 註冊這個 server。

server 是你安裝的 skills 資料夾裡、`analog-design-methodology/scripts/` 底下的 `skill_mcp_server.py`。它只用 Python 標準函式庫、不需要網路，經 stdio 使用 MCP 協定（一行一則 JSON-RPC 訊息）。它的命令列是一個 Python 3.9 以上的直譯器，加上腳本路徑，不需要引數：

```text
python3 <skills 資料夾>/analog-design-methodology/scripts/skill_mcp_server.py
```

在你的 agent 的 MCP 設定裡，把這個指令註冊成名為 `analog` 的本機（stdio）MCP server；確切格式依 agent 而定，請照它的說明文件。之後 agent 會自己啟動這個 server。有兩個選項可以幫忙：

- `--selftest` 啟動 server、每個工具呼叫一次，印出 `SELFTEST PASS` 或失敗的項目。
- `--opencode-config` 用這台機器的路徑，印出 OpenCode 的註冊方式（`--name` 可以改印出的 server 名稱，預設是 `analog`）。

這個 server 提供四個工具：`skill_list`、`skill_search`、`skill_read` 與 `run_tool`（只執行允許清單上的離線工具）。

## 啟動 noVNC 時說這個 Python 由系統的套件管理工具管理

在 Debian 12、Ubuntu 23.04 以後的版本（包括 24.04 LTS），以及其他把 Python 標成由外部管理的系統上（PEP 668），pip 拒絕安裝到系統的 `python3`（「externally-managed-environment」），沒有 pip 時，`ensurepip` 也對那個 Python 停用。websockify 的自動安裝在這些系統上會失敗，原本建議的 pip 與 wheel 資料夾做法也一樣行不通，所以輸出改列系統套件：

```text
fix:   this Python is managed by the system's package manager (PEP 668), so pip may not install into it.
       Install the system package: sudo apt install python3-websockify
```

執行那個指令（Fedora 與 RHEL 系列是 `sudo dnf install python3-websockify`；其他系統請用套件管理工具安裝 websockify），再按一次「啟動 noVNC」，或重新執行 `python3 installer vnc`。安裝工具絕不自己執行 `sudo`，也絕不用 `--break-system-packages` 強迫 pip 安裝。虛擬環境不受影響：從虛擬環境啟動安裝工具時，pip 會把 websockify 裝進那個虛擬環境（狀態見[驗證狀態](verification.md)）。

## 沒有網路可以安裝嗎？

部分可以：

- **skill**：發布的 zip 與 `install_skills.py` 不需要網路。
- **bridge 用戶端**：`install-bridge --zip FILE --sha256 HEX` 從本機壓縮檔取得原始碼，但 pip 仍要從 PyPI 安裝用戶端的相依套件，所以這台機器需要能連到 PyPI。
- **noVNC 與 websockify**：自動安裝失敗時，輸出會說明怎麼手動補上。websockify：在另一台電腦執行 `pip download websockify -d wheels`，把資料夾複製過來，再用執行安裝工具的那個 Python 執行 `<python> -m pip install --no-index --find-links wheels websockify`。那個 Python 由套件管理工具管理時（見上一題），請改從發行版的套件安裝 `python3-websockify`。noVNC：用瀏覽器下載 1.5.0 的 zip，解壓縮到讓 `~/.virtuoso-bridge/noVNC-1.5.0/vnc.html` 存在的位置。

## install-bridge 因雜湊不符而停止

`install-bridge` 會在固定的 commit 下載 bridge 用戶端，並以固定的 SHA-256 核對壓縮檔。兩者不符時，它會以「bridge 用戶端壓縮檔的 SHA-256 與固定值不符，沒有替換任何檔案。」停止，已安裝的用戶端保持原樣。

這個壓縮檔是 GitHub 為那個 commit 產生的。如果 GitHub 日後重新產生、位元組不同，即使原始碼相同，雜湊也會不符；不符也可能表示下載途中有東西（例如代理伺服器）改動了檔案。請不要繞過這項核對。可以從可信的來源取得壓縮檔，再用 `python3 installer install-bridge --zip FILE --sha256 HEX` 安裝，HEX 是你從同一個可信來源取得的 SHA-256（見[安裝](install.md)）；或更新到帶有新雜湊的本套件 release。
