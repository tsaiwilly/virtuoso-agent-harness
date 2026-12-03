# 驗證狀態

[English](../en/verification.md) | 繁體中文

哪些已經驗證、由哪些自動測試涵蓋，以及哪些還需要實際執行或實機 Virtuoso。測試在 `dev/tests/`，用 `python -X utf8 -m unittest discover -s dev/tests` 執行；CI 在 Ubuntu 與 Windows 上以 Python 3.9 和 3.12、在 macOS 上以 Python 3.12 執行，並在 Ubuntu 與 Rocky Linux 8 容器上檢查安裝工具；整套測試也在 Ubuntu 26.04 桌面上通過。

## 狀態值

狀態欄沿用英文的固定字樣，方便兩個語言版本互相對照：

- `verified offline`（已離線驗證）：自動測試不需要 Virtuoso、伺服器或網路就能通過。對 ssh、bridge 或 Virtuoso 的呼叫都換成假的，而且行為和作業系統無關。
- `verified on Windows and Linux`（已在 Windows 與 Linux 驗證）：行為和作業系統有關，它的測試在 Windows 與 Linux 上都通過（Linux 是一台有顯示器的 Ubuntu 26.04 桌面；CI 的 Ubuntu 沒有顯示器，會略過這些測試）。
- `verified on Windows`（已在 Windows 驗證）：行為和作業系統有關，目前只在 Windows 上檢查過。
- `verified on Linux`（已在 Linux 驗證）：行為只出現在 Linux 與 macOS 上；它的測試在 CI 的 Ubuntu 或 CI 的 Rocky Linux 8 容器上通過，或已在一台 Ubuntu 26.04 桌面上檢查過。
- `needs a real run`（需要實際執行）：只用假的元件測試過，或只測試了一部分；還需要對真的 SSH 伺服器、真的 bridge 用戶端、PyPI、真的 Linux 桌面工作階段、真的 agent 工作階段或正式發布的 release 實際執行。
- `needs a live Virtuoso`（需要實機 Virtuoso）：只能在執行中的 Virtuoso 上確認，而且還沒有用這一版與它固定的 bridge 用戶端確認過。

## 功能

| 功能 | 自動測試 | 狀態 |
|---|---|---|
| skill 結構：frontmatter、連結、大小上限與可攜的路徑（加上 `dev/check_skill.py`） | test_portability.py, test_portable.py | `verified offline` |
| 工作區規則範本：大小、第 1 到 7 節、腳本名稱、專案資訊只有佔位字 | test_templates.py | `verified offline` |
| 離線計算工具（`analog_calc.py`、`serdes_calc.py`、`spec_check.py`、`gmid_lut.py`）對照解析解 | test_scripts.py, test_serdes.py, test_dac.py, test_step.py, test_tuning_tools.py, test_offline_tools.py | `verified offline` |
| 常見使用錯誤的回歸案例，使用合成資料 | test_usage_regressions.py, test_usage_regressions_2.py | `verified offline` |
| 讀網表（`netlist_anatomy.py`、`netlist_tool.py`）與解剖卡規則 | test_anatomy.py, test_design_sim.py | `verified offline` |
| 解剖卡的知識覆蓋：每張卡都有探針題，答案需要的詞要留在指定章節 | test_anatomy_coverage.py | `verified offline` |
| 章節搜尋，以及經 stdio 的 `analog` MCP server | test_skill_search.py, test_skill_mcp.py | `verified offline` |
| skill 文件裡完整的範例指令都能執行 | test_doc_commands.py | `verified offline` |
| `skills/`、`dev/`、`hooks/` 與 `tools/` 的 Python 3.9 語法與型別註記（`installer/` 由 CI 矩陣的 Python 3.9 與 `installer-rocky8` job 執行） | test_py39.py | `verified offline` |
| 設計進度工具（`design_flow.py`）：關卡順序、證據檔、停滯與停止 | test_design_flow.py | `verified offline` |
| Claude Code 設計流程掛鉤：每則訊息的 brief、`DRIFT` 提醒、停止等級的拒絕、`run_python.sh` | test_claude_hook.py, test_plugin_manifest.py | `verified offline` |
| 多人共用 Linux 主機上的掛鉤狀態資料夾：每人一個私人資料夾，拒絕別人的或開放的資料夾 | test_claude_hook.py | `verified on Linux` |
| Claude Code plugin：marketplace add、安裝、MCP server 與掛鉤啟動 | test_plugin_manifest.py, test_claude_hook.py（只有清單與掛鉤腳本） | `needs a real run` |
| 原生 Windows 上的 Claude Code plugin：`where bash` 先列出 Git Bash、再列出 WSL 的 `bash` 時，`analog` MCP server 經 Git Bash 啟動 | 無 | `needs a real run` |
| OpenCode 設計流程 plugin（`index.ts`），有 Node.js 22.6 以上時實際執行 | test_design_flow.py | `verified offline` |
| 實體元件稽核會計入 `lvsIgnore` 寄生電容；`parcap` 會略過既有的 `CPAR_*` 電容 | test_offline_tools.py, test_audit_dut.py | `verified offline` |
| Maestro corner 寫入（`setup_maestro_corners`）：送出的 SKILL 與回讀檢查，對假的 bridge | test_design_flow.py | `verified offline` |
| 經 Maestro 輸出回讀工作點，對假的 bridge | test_design_sim_op.py | `verified offline` |
| Maestro corner 設定（`setup_maestro_corners`）寫進真的 Maestro view | test_design_flow.py（只有假的 bridge） | `needs a live Virtuoso` |
| `open_and_fit_schematic` 沿用已經開啟的電路圖視窗 | test_offline_tools.py（只檢查預設唯讀） | `needs a live Virtuoso` |
| 標成 `lvsIgnore` 的 `CPAR_<net>` 寄生電容能通過實際的 LVS | test_offline_tools.py（只有估算器與稽核） | `needs a live Virtuoso` |
| 裝好 plugin 之後，本機推論伺服器的第一個 token 時間 | 無 | `needs a live Virtuoso` |
| agent 跑在 Virtuoso 主機上（bridge 與 Virtuoso 在同一台）：`virtuoso-bridge-setup` skill 的做法，經這台機器自己的 SSH 伺服器以 `--host localhost` 執行 `connect` 與 `install-bridge`，再 `start`，把 `load(...)` 那一行貼到使用者的 CIW | 無 | `needs a live Virtuoso` |
| `vb_helpers.py` 的電路圖、符號、Maestro 與 Spectre 包裝函式，搭配固定版本的 bridge 用戶端 | test_design_sim_op.py, test_usage_regressions.py, test_offline_tools.py（假的 bridge；沒有 `virtuoso_bridge` 套件時略過符號測試） | `needs a live Virtuoso` |
| 以 noVNC 即時檢視 Virtuoso 工作階段 | test_connection_helpers.py（不連網） | `needs a live Virtuoso` |
| 安裝工具的訊息檔鍵完全一致，以及語言偵測 | test_vbsetup_base.py | `verified offline` |
| 帶備份的寫入（`.bak-<UTC 時間>-<8 碼十六進位>`）、拒絕連結與共用的 toolkit 資料夾 | test_vbsetup_base.py | `verified offline` |
| Windows 上唯讀的 `.env`：變更被拒絕，不留下任何東西 | test_vbsetup_base.py | `verified on Windows` |
| 與 Windows 控制台相同格式的 `.env` 連線，以及連接埠組 | test_vbsetup_envfile.py | `verified offline` |
| 命令列：指令、選項、詢問、結束代碼與密碼規則 | test_vbsetup_cli.py, test_vbsetup_flows.py | `verified offline` |
| 前置條件檢查、各發行版的提示、執行紀錄與套件位置 | test_vbsetup_prereq.py | `verified offline` |
| 在真的 RHEL 8 主機上，為其他 Python 列出的 Tk 套件（`python3.9` 用 `python39-tkinter`） | test_vbsetup_prereq.py | `needs a real run` |
| Python 比 3.9 舊時，停下來並印出 Python 3.9 的提示（模擬版本、Python 3.6 語法） | test_vbsetup_base.py | `verified offline` |
| 在真的 Python 3.6（RHEL 8 系列）上印出同樣的提示 | test_vbsetup_base.py; CI job `installer-rocky8` | `verified on Linux` |
| SSH 邏輯：依 OpenSSH 版本的選項、主機設定、金鑰選擇、指紋釘選、拒絕跳板主機 | test_vbsetup_ssh.py | `verified offline` |
| 對伺服器實際執行 ssh、ssh-keygen 與 askpass | test_vbsetup_ssh.py（只有假的 runner） | `needs a real run` |
| OpenSSH 8.4 以下的 askpass 路徑（另開 session 並設定 `DISPLAY`） | test_vbsetup_ssh.py | `needs a real run` |
| bridge 用戶端：固定 commit、SHA-256 核對、安全解壓縮、venv 與 pip 步驟，對假的 runner | test_vbsetup_bridge.py | `verified offline` |
| 在 Linux 上實際建立 venv 並用 pip 安裝 | test_vbsetup_bridge.py（只有假的 runner） | `needs a real run` |
| umask 與檔案權限：私人檔案、不給群組寫入、私人的 askpass 資料夾、只有使用者私人群組能寫入的 toolkit 資料夾（umask 0002）會被接受 | test_vbsetup_base.py, test_vbsetup_ssh.py | `verified on Linux` |
| 真的 bridge 輸出：`profile show`、`load(...)` 那一行、`[daemon] OK`，以及其他通道還在時的 `stop -p` | test_vbsetup_bridge.py, test_vbsetup_cli.py（只有預期的輸出） | `needs a real run` |
| Linux 上的剪貼簿：`start --copy` 與視窗交給 wl-copy、xclip 或 xsel | test_vbsetup_cli.py, test_vbsetup_gui.py | `needs a real run` |
| 視窗：版面、按鈕狀態、預設為「否」的對話框、清空密碼欄、Tk 縮放 2.0 時的大小 | test_vbsetup_gui.py, test_vbsetup_gui_worker.py | `verified on Windows and Linux` |
| 較矮螢幕上的視窗（模擬 1024x768、1280x800、1600x900 與 1024x560）：不超過可用高度、控制項可捲動、訊息區保留三行並顯示最新一行 | test_vbsetup_gui.py | `verified on Windows and Linux` |
| Linux 上的視窗：高 DPI 螢幕上的 tkinter 外觀與字型 | test_vbsetup_gui.py | `needs a real run` |
| 兩種語言的起手式，標題和 Windows 控制台一致（加上 `dev/check_starters.py`） | test_vbsetup_starters.py | `verified offline` |
| 安裝 skill：計畫、詢問、備份到 `<skills 資料夾>.backup/<stamp>/`、工作區規則 | test_install_skills.py | `verified offline` |
| noVNC 輔助程式：位址解析、只監聽 127.0.0.1 的代理、不接收密碼、核對下載內容 | test_connection_helpers.py, test_vbsetup_gui.py | `verified offline` |
| 由套件管理工具管理的系統 Python 上的 noVNC（PEP 668：Debian 12、Ubuntu 23.04 以後）：改列系統套件（`python3-websockify`），不給 pip 的建議 | test_connection_helpers.py | `verified on Linux` |
| 發布的 zip：只含已提交的檔案；可重現：相同的 commit 與 Python 版本會產生相同位元組的 zip | test_build_release.py | `verified offline` |
| 從發布的 zip 安裝：解開正式發布的 release，在它的資料夾裡執行 `install_skills.py` 與 `python3 installer` | test_build_release.py（只有 zip 的內容）, test_install_skills.py | `needs a real run` |
| repo 的隱私掃描 | test_check_public.py | `verified offline` |
| README 與 docs：成對的大綱、互相連結、狀態值 | test_readme.py, test_docs.py | `verified offline` |
| Windows 控制台：stage、建置與 bundle 檢查（`console-src/verify-bundle.ps1`、CI job `console`） | 無 | `verified on Windows` |
| Windows 控制台：連到真的伺服器與執行中的 Virtuoso（ssh、bridge、CIW） | 無：經多次實際使用確認，不是自動測試；控制台的原始碼此後沒有變更 | `verified on Windows` |
| 在乾淨的 Windows 上執行 `console.exe`（尚未安裝 Python 與 OpenSSH；第一次執行時的 SmartScreen） | 無 | `needs a real run` |
