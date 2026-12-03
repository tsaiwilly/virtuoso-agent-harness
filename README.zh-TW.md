# Virtuoso AI Skills（virtuoso-agent-harness）

[English](README.md) | 繁體中文

<p align="center">
  <a href="https://tsaiwilly.github.io/virtuoso-agent-harness/#zh"><img src="assets/banner.png" alt="Virtuoso AI Skills：把類比設計的做法，變成 AI 讀得懂的工具箱" width="100%"></a>
</p>

<p align="center">
  <a href="https://github.com/tsaiwilly/virtuoso-agent-harness/actions/workflows/ci.yml"><img src="https://github.com/tsaiwilly/virtuoso-agent-harness/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="授權：MIT"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B%20(standard%20library%20only)-blue.svg" alt="Python 3.9 以上，只用標準函式庫">
  <img src="https://img.shields.io/badge/agents-Claude%20Code%20%7C%20OpenCode%20%7C%20Codex%20%7C%20local%20LLM-8A2BE2.svg" alt="支援 Claude Code、OpenCode、Codex 與本機 LLM">
</p>

<p align="center">
  <a href="https://tsaiwilly.github.io/virtuoso-agent-harness/#zh"><img src="assets/button-open-slides-zh.png" alt="▶ 開啟中文投影片" width="310"></a>
  <a href="https://tsaiwilly.github.io/virtuoso-agent-harness/"><img src="assets/button-open-slides.png" alt="▶ Open the slides (English / 中文)" width="310"></a>
</p>

<p align="center">作者：<b>蔡騰輝 Willy Tsai</b> · tsaiwilly0911 [at] gmail [dot] com<br><sub>個人獨立架構研究（開源），與任何雇主或商業機構無關。</sub></p>

**把類比設計的做法，變成 AI 讀得懂的工具箱。**

Virtuoso AI Skills 教 AI 程式助理像細心的類比設計工程師一樣操作 **Cadence Virtuoso 與 Spectre**：先查證再動手、用工具計算而不心算、證據沒存檔之前不說「通過」。

支援 Claude Code、OpenCode、Codex，以及其他會讀 `SKILL.md` 資料夾的 agent，包括**跑在 Windows 本機的 LLM**，經 **SSH 操作 Linux 伺服器**上的 Virtuoso。

👉 **[開啟中文投影片](https://tsaiwilly.github.io/virtuoso-agent-harness/#zh)**：18 頁簡報加 12 章技術報告，中英文可切換。

## 這是什麼

六個 agent skill 資料夾：知識卡、離線計算工具，以及安全的 Virtuoso 包裝函式。把它們裝在 agent 執行的機器上，讓 agent 連到你的 Virtuoso，再用一般的話提出需求，例如「*設計一個兩級 OTA，負載 5 pF，相位裕度 60°*」。agent 接著會：

1. **先查證。** 讀取真實的 PDK 元件名稱、腳位與 CDF 參數，並從伺服器上的 Cadence 文件查詢正確的 SKILL 語法。
2. **用工具計算。** 尺寸來自用你自己的 PDK 建立的 gm/ID 查表；每條公式都在 Python 裡算，不靠模型心算。
3. **建置與模擬。** 畫出電路圖、符號與測試平台，用 Spectre 或 Maestro 跑至少 17 個 PVT corner 與蒙地卡羅，結果轉成 CSV 讀回。
4. **拿出證據。** 只有 `spec_check.py` 判定每項規格在每個 corner 都 PASS，而且 21 道簽核關卡都已用證據檔關閉，設計才算通過。

**適合誰：** 已經有 Virtuoso、Spectre 與 PDK 的類比、混訊與 SerDes 設計工程師，想讓 AI agent 跑繁瑣的迴圈（定尺寸、掃描、corner、出圖），又不想盲目相信它。

**不是什麼：** 這不是 Cadence 的產品，不含任何 PDK 或 Cadence 軟體，也不會取代工程師的設計決定。

## 為什麼：「零報錯」不等於「正確」

通用 AI 懂課本，但不認識你的 Virtuoso、你的 PDK，也分不出什麼樣的模擬結果才可信。

簡報裡的真實例子：Spectre 跑完穩定度（STB）模擬，回報 **0 errors**，通用 AI 卻讀回 **−89°** 的相位裕度。真正的裕度是 **+91°**：它照抄的量測式差了 180°。沒有任何東西失敗，所以也沒有任何警告。這套技能就是要在任何人相信這個數字之前，把這類錯誤攔下來。

<p align="center"><img src="assets/zh-slide-01-overview.png" alt="第 1 頁：總覽與 −89° 相位裕度實例，有無技能的對照" width="100%"></p>

同樣的情況出現在整個流程：介面不熟、結果看似正常其實不對、長對話裡忘記進度、心算出錯。每一種都有對應的無聲陷阱，也都有對應的防護。

<p align="center"><img src="assets/slide-02-silent-traps.png" alt="第 2 頁：四個現場缺口與六個無聲陷阱" width="100%"></p>

## 你會得到什麼

- **模糊需求也有清楚的下一步。** 每回合固定四步：找出下一步、讀對應的知識卡、用工具執行、以證據結束這一步。未知項先自己查、問一次（最多 3 個問題），或標成 `ASSUMED`，不會偷偷用猜的。
- **長對話不會忘記進度。** 設計狀態存在 `design_state.md` 檔案裡。換新對話、隔天繼續或換一個模型，都從同一步接續。卡關時，兩段煞車（STALLED → STOP）把控制權交還給你。
- **用 gm/ID 定尺寸，不用猜。** 先選 gm/ID，再從你的 PDK 建立的查表找出 W、L 與 I<sub>D</sub>；查表含低 V<sub>DS</sub> 欄位，不會高估 cascode 的增益。
- **電路卡住時有方法。** 每個候選修法（某個參數 +20%）各模擬一次，選出能修好失敗規格、代價最低的那一個。
- **幾秒讀懂任意網表。** 唯讀解析階層、電流鏡比例、高阻抗節點，以及哪顆元件會影響哪顆。
- **畫出乾淨的電路圖，不碰你的螢幕。** 元件擺在固定格點上，符號的電源在上、輸出在右，PNG 在背景匯出：不搶滑鼠、不鎖視窗。
- **佈局前先補寄生。** `parcap` 加上標記 `lvsIgnore=t` 的繞線電容估計值：Spectre 會算進去、LVS 會忽略，萃取之後效能依然站得住。
- **如實簽核。** 九個階段（S1–S9）、21 道證據關卡、至少 17 個 PVT corner 與真正的蒙地卡羅良率。不接受三個 corner 或 30 次模擬的捷徑：30 次全過只證明良率約 90%。

| | |
|---|---|
| **6 個 skill 資料夾** | 連線、即時畫面、網表解剖、設計方法與計算工具、電路圖建置與模擬 |
| **98 份文件** | 五大電路家族的知識卡，加上非典型情況的處理手冊 |
| **30 支腳本** | 29 支 Python（約 16,000 行，**只用標準函式庫**：本機不需要授權、PDK 或 numpy）與 1 支 C shell 腳本 |
| **21 道證據關卡** | S1–S9 簽核；每道關卡都靠存檔的證據關閉，不靠模型的記憶 |

電路家族：放大器、電源與參考電壓、資料轉換器與濾波器、高速 SerDes、時脈與射頻（PLL、CDR、VCO、LNA）。在四個測試設計上，gm/ID 手算預測的直流增益與第一次模擬相差在 1.5 dB 以內。

<table>
  <tr>
    <td width="50%"><img src="assets/slide-09-gm-id.png" alt="第 9 頁：gm/ID 定尺寸"><br><sub><b>gm/ID 定尺寸。</b>先選 gm/ID，再從 PDK 查表找出 W、L 與 I<sub>D</sub>。</sub></td>
    <td width="50%"><img src="assets/slide-16-parasitic-cap.png" alt="第 16 頁：佈局前寄生電容計算器"><br><sub><b>佈局前寄生。</b>逐顆元件的 W／nf／L／m 計算器，與 <code>parcap</code> 一致。</sub></td>
  </tr>
</table>

<p align="center"><img src="assets/slide-17-signoff.png" alt="第 17 頁：S1–S9 簽核，21 道證據子關卡、17 個 PVT corner 與誠實良率" width="100%"></p>

## 快速開始

完整的設定分成兩部分：**skill** 裝在 agent 執行的機器上；**bridge** 讓 agent 連到伺服器上的 Virtuoso。找出符合你環境的那一列：

| 你的環境 | skill | bridge |
|---|---|---|
| Claude Code，Virtuoso 在 Linux 伺服器 | 方式 1 | 方式 4（Windows 也可用方式 3） |
| Windows 上的 OpenCode，Virtuoso 在 Linux 伺服器 | 方式 3 兩者都裝 | |
| Linux 或 macOS 上的任何 agent，Virtuoso 在伺服器 | 方式 2，或方式 4 的 `install-skills` | 方式 4 |

skill、CIW、bridge、MCP 等用語的說明，在[安裝說明](docs/zh-TW/install.md)的開頭。

### 1. Claude Code plugin

skill、MCP server 和進度掛鉤一次裝好：

```text
claude plugin marketplace add tsaiwilly/virtuoso-agent-harness
claude plugin install virtuoso-agent-harness@virtuoso-agent-harness
```

需要工作區規則時，在專案裡執行 `/setup-workspace`（顯示為 `/virtuoso-agent-harness:setup-workspace`）。它會先列出計畫並詢問，同意後才寫入 `AGENTS.md`，以及一份引用它的 `CLAUDE.md`。

### 2. 發布的 zip 加 `install_skills.py`（任何 agent）

從 [Releases 頁面](https://github.com/tsaiwilly/virtuoso-agent-harness/releases)下載 `virtuoso-agent-harness-skills-<version>.zip`，解壓縮（會得到一個資料夾 `virtuoso-agent-harness-skills-<version>/`），進到該資料夾內執行：

```text
python tools/install_skills.py skills --agent claude   --scope user
python tools/install_skills.py skills --agent opencode --scope project --project <你的專案> --with-hook
python tools/install_skills.py skills --agent codex    --scope project --project <你的專案>
python tools/install_skills.py rules  --project <你的專案>
```

Linux 與 macOS 請用 `python3`（RHEL 8 上是 `python3.9`）。Windows 上如果 `python` 會開啟 Microsoft Store，請改用 `py`。安裝工具會先印出計畫，回答 `y` 才寫入（`--dry-run` 只印計畫）。同名的 skill 資料夾只有在你同意後才會被取代，舊的會移到 `<skills 資料夾>.backup/`；已經有 `AGENTS.md` 時絕不覆蓋，規則改存成 `AGENTS.new.md`。

### 3. Windows 控制台（OpenCode，Virtuoso 在 Linux 伺服器）

控制台會設定免密碼 SSH、安裝 bridge 用戶端與 OpenCode 用的 skill，並開啟 noVNC。控制台視窗只有繁體中文；需要英文介面時，請用方式 4（`py installer gui`）。EXE 在 [Releases 頁面](https://github.com/tsaiwilly/virtuoso-agent-harness/releases)（沒有程式碼簽章；Windows SmartScreen 的警告與怎麼核對檔案，見[安裝說明](docs/zh-TW/install.md)），也可以從 `console-src/` 自行建置。

### 4. `python3 installer`（Linux、macOS 或 Windows，Virtuoso 在伺服器）

只需要 Python 3.9 以上和 OpenSSH 用戶端，不需其他套件。在解壓縮後的 release 資料夾或 clone（`git clone https://github.com/tsaiwilly/virtuoso-agent-harness.git`）裡執行：

```text
python3 installer check
python3 installer connect --host eda.example.com --user alice
python3 installer install-bridge --host eda.example.com --user alice
python3 installer install-skills --agent claude --scope user
python3 installer start
```

Windows 上請改打 `py installer <指令>`。已經裝了 Claude Code plugin 時，請略過 `install-skills`。`start` 會印出一行 `load("...")`：把它貼到你的 CIW。

寫入你的 SSH 設定、伺服器的 `authorized_keys`、`.env`、agent 資料夾或 `AGENTS.md` 之前都會先詢問（除非加上 `--yes`），不儲存密碼，也不執行 `sudo`。`python3 installer gui` 會用視窗做同樣的步驟。所有指令與旗標見 [installer/README.zh-TW.md](installer/README.zh-TW.md)。

agent 就在 Virtuoso 主機上執行時，先安裝 skill（方式 1 或 2），再對 `localhost` 執行方式 4。這需要這台機器上有 SSH 伺服器，而且還沒有驗證過（見[驗證狀態](docs/zh-TW/verification.md)）。

### 第一個提示

先從唯讀開始：請 agent 載入 `virtuoso-control`，清點目前的環境：Virtuoso 版本、Spectre 能不能用、你的測試 library 裡有哪些 cell，過程中什麼都不改。二十個現成的提示（第一次連線、新設計、驗證、卡關、建立 gm/ID 查表、拆解網表）在 [`templates/starters.zh-TW.json`](templates/starters.zh-TW.json)；Windows 控制台與安裝工具的視窗都能一鍵複製。

四種方式的細節、各 Linux 發行版需要的套件、怎麼確認可以使用與怎麼還原變更：[安裝說明](docs/zh-TW/install.md) · [架構](docs/zh-TW/architecture.md)（每個步驟會寫入的檔案）· [常見問題](docs/zh-TW/faq.md)（跳板機、指紋、多組連線、移除）。

## 運作方式

- **模型可以跑在你的電腦上。** 知識查詢與所有計算都經過本機的 MCP server，它的 `run_tool` 只開放 13 支離線工具，沒有一支會碰設計資料庫。
- **兩條分開的路徑。** 任何對 Virtuoso 的寫入都必須經過 `vb_helpers` 包裝函式，每次寫入都回讀比對。模型從不直接修改資料庫。
- **計算在本機，電晶體模擬在伺服器。** 計算、預測與判定在本機 Python 幾秒內完成。只有需要 PDK 模型的模擬才送到伺服器的 Spectre，結果再傳回本機分析。
- **為小的 context 設計。** 分四層：規則（`AGENTS.md`，一直載入）、知識（知識卡，按需載入）、工具（腳本）、記憶（磁碟上的檔案）。每回合只載入需要的那張卡，只占全部知識的幾個百分比。
- **只有一種方式說 PASS。** 結果只從一個檢查 `spec_check.py` 輸出，使用固定的狀態詞：PASS、FAIL、INVALID（測試平台或模擬本身有問題：先修好再調電路）、UNCHECKED 與 NOT RUN。裕度太薄或過多會標成 THIN 或 OVER，沒人給過的規格會標成 ASSUMED。

<p align="center"><img src="assets/slide-03-architecture.png" alt="第 3 頁：系統架構，Windows 本機 LLM 與離線 MCP，經 SSH 連到 Linux Cadence 伺服器" width="100%"></p>

<p align="center"><img src="assets/slide-11-local-vs-server.png" alt="第 11 頁：哪些在本機 Python 執行、哪些在伺服器 Spectre 執行，以及一次迭代的資料流" width="100%"></p>

## 六個 skill 資料夾

每個都是 `skills/` 底下的一個資料夾。

| 層 | 技能 | agent 得到什麼 |
|---|---|---|
| ① 連線（Windows ↔ SSH） | `virtuoso-bridge-setup` | 安裝設定 [virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite)（免 root、約 110 KB 的遠端服務），並寫入專案規則（`.env`、`AGENTS.md`） |
| | `virtuoso-control` | 檢查 bridge、library 和 cell（包括綁定的是哪個 CIW），並在伺服器上的 Cadence 文件中查詢官方 SKILL 語法，不憑空編造 API |
| | `vnc-connect` | 輔助腳本，沒有 `SKILL.md`：需要時在瀏覽器開啟 Virtuoso 桌面的即時畫面（noVNC，經 [websockify](https://github.com/novnc/websockify)）。密碼只在瀏覽器輸入，AI 看不到 |
| ② 知識與進度（本機、離線） | `serdes-circuit-anatomy` | 在電晶體層級讀懂 netlist 與 SerDes 的 TX、RX、PLL 區塊：唯讀的網表透視、18 張區塊解剖卡與 22 種常見電路手法 |
| | `analog-design-methodology` | 設計方法與區塊卡片（61 份文件）、離線計算工具（`analog_calc.py`、`serdes_calc.py`、`gmid_lut.py`、`spec_check.py`）、進度工具 `design_flow.py`，以及 MCP server（`skill_mcp_server.py`） |
| ③ 建置與模擬（Linux EDA 主機） | `virtuoso-design-sim` | 查驗真實 PDK CDF，建立電路圖、符號與測試平台，補上 `lvsIgnore=t` 寄生電容，無彈窗寫入 17 個 corner，執行 Maestro 與 Spectre，結果轉成 CSV |

只有 `spec_check.py` 能判定 PASS 或 FAIL。進度工具把狀態記在 `design_state.md`，對話被壓縮或重開之後，工作也能正確接續。

<p align="center"><img src="assets/zh-slide-08-six-skills.png" alt="第 8 頁：六大技能如何分工與交接" width="100%"></p>

## 你現有的 Virtuoso 就能用

不必升級 Virtuoso 也能有 AI agent。本套技能以 **ICADVM18.1 + Spectre 19.1** 開發，這個版本沒有內建 AI 助理。

- **不安裝任何東西進 Cadence。** 全部使用該版本既有的標準 SKILL，由 [virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite) 的 daemon 以你自己的帳號（免 root）送出。
- **伺服器維持原樣。** 模型與計算工具在你的電腦上執行；伺服器只需要原本就有的 Virtuoso、Spectre、授權與 PDK。
- **舊版本的缺口已處理。** 例如 `maeExportOutputView` 不接受 `?testName` 時，改用其他方式讀回 Maestro 結果；產生符號時不依賴 `dbFindOpenCellViewByName`；缺少 `hiExportImage` 時，agent 改提供 [noVNC](https://github.com/novnc/noVNC) 即時畫面。
- **不一定要用雲端 AI。** 使用本機模型時，設計資料不會送到外部 AI 服務。

## 人機分工與安全

<p align="center"><img src="assets/slide-18-human-in-the-loop.png" alt="第 18 頁：AI 負責的迴圈與工程師做的決定、安全規則與提示範本" width="100%"></p>

AI 跑繁瑣的迴圈：查表、首輪手算、靈敏度掃描、corner 與 mismatch 模擬、出圖。你保留決定權：系統規格、電源範圍、最差情況的驗收標準、最終架構、是否修改既有 cell，以及功耗／面積／速度／裕度的取捨。

- PDK 與參考 library 一律唯讀。
- 修改之前，AI 會先問要直接改原 cell 還是改一份複本，不會堆出一堆 `_v2`／`_v3` cell。
- AI 不會盲點不認識的對話框。
- SSH 與 VNC 密碼不會出現在對話或設定檔裡。
- 同一步失敗兩次，AI 就停下來回報原始錯誤。

## 驗證到哪裡

- **800 多個自動測試**，在 CI 的 Windows、Ubuntu 與 macOS 上離線執行：計算工具對照解析解、網表讀取、進度工具與掛鉤、解剖卡的知識覆蓋探針、安裝工具與文件。
- **實機使用：** 本套技能以 ICADVM18.1 與 Spectre 19.1 開發，Windows 控制台也實際連過真實伺服器與執行中的 Virtuoso。
- **尚待完成：** 需要實機 Virtuoso 搭配本版固定版本 bridge 用戶端的檢查（例如把 corner 寫進真實的 Maestro view，或帶 `lvsIgnore` 電容跑真實的 LVS）。

每項功能與它的狀態，列在[驗證狀態](docs/zh-TW/verification.md)。

## 需求

- **agent 執行的機器**（Windows、Linux 或 macOS）：Python 3.9 以上（只用標準函式庫）與 OpenSSH 用戶端。Claude Code plugin 另外需要 PATH 上有 `bash`（Windows 可用 Git Bash）。
- **Virtuoso 伺服器**（Linux）：能用你自己的帳號 SSH 登入（不需要 root）、bridge daemon 需要的 Python 3，以及你自己的 Virtuoso、Spectre 安裝、授權與 PDK。
- **一個你能操作的 Virtuoso 工作階段：** bridge 會接到你貼上 `load("...")` 那一行的 CIW，所以需要你平常用的 VNC 或 X 工作階段，或方式 3、4 開啟的 noVNC 頁面。
- **`virtuoso-bridge-lite`**（MIT，https://github.com/Arcadia-1/virtuoso-bridge-lite ）：方式 3 與 4 會在固定的 commit 下載它並核對 SHA-256，本 repo 不含它。
- Node.js 只在執行 OpenCode plugin 的測試時需要。

## 進度掛鉤

每則訊息送出時，掛鉤會對目前的設計執行 `design_flow.py brief`，把結果加進對話：目前未完成的步驟、怎麼完成，以及停滯或停止的提醒。對設計做了很多次工具呼叫卻沒有執行進度工具時，會加上 `DRIFT` 提醒；到了停止等級，會拒絕在設計資料夾裡新增腳本。沒有 `design_state.md` 的專案不受影響。

- Claude Code：掛鉤隨 plugin 安裝。要關掉時停用 plugin（`/plugin disable virtuoso-agent-harness@virtuoso-agent-harness`），改用 `install_skills.py` 安裝 skill。
- OpenCode：`--with-hook` 會把它複製到 skill 資料夾旁的 `plugins/design-flow/`。刪除該資料夾即可關掉。

## 關於簡介網頁

`index.html` 是單一、可離線開啟的 HTML 檔，沒有任何對外請求，也沒有追蹤。

<p align="center"><a href="https://tsaiwilly.github.io/virtuoso-agent-harness/#zh"><img src="assets/overview-page.png" alt="簡介網頁：桌面版技術報告模式與手機版中文簡報" width="100%"></a></p>

- **兩種模式：** 18 頁簡報，以及可捲動、可用 Ctrl+F 搜尋的 12 章技術報告。
- **兩種語言：** 預設英文。用 **中文／EN** 按鈕或 **L** 鍵切換，目前的頁面或章節會保留。網址加上 `#zh` 直接開中文版。
- **快捷鍵：** ← / → 換頁，**M** 切換簡報與報告，**O** 開目錄，**N** 開講者備註，**F** 切換全螢幕。
- 內含互動計算器（gm/ID 定尺寸、寄生電容），公式與實際工具相同。

## 常見問題

**設計資料會離開我的網路嗎？** 不會因為這套技能而離開：知識卡、計算工具與 MCP server 都在你的電腦上執行，bridge 只經 SSH 連到你自己的伺服器。使用本機模型時，不會有任何東西送到 AI 服務；使用雲端模型時，agent 讀到的內容會送到該服務，這和任何程式助理都一樣。

**一定要用 Claude 嗎？** 不用。任何會讀 `SKILL.md` 資料夾的 agent 都可以：Claude Code、OpenCode、Codex 等。OpenCode 可以接本機模型。

**適用哪個製程或 PDK？** 任何一個。知識卡描述的是元件角色與比例，不是絕對尺寸；尺寸來自你用 `gmid_lut.py` 從自己的 PDK 建立的 gm/ID 查表。本 repo 不含任何 PDK。

**沒有 Virtuoso 能用嗎？** 部分可以。知識卡、計算工具、網表讀取、規格判定與進度工具都是純 Python，可離線執行。建立電路圖與跑模擬需要你的 Virtuoso 與 Spectre。

**會不會弄壞我的 library？** PDK 與參考 library 一律視為唯讀，寫入只經過會回讀比對的包裝函式，修改既有 cell 之前會先問你。即使如此，仍建議先在測試用的 library 開始。

## 參與貢獻

歡迎在 GitHub 開 issue 或寄 email 提問、回報問題、提供想法。想貢獻程式或知識卡，請見 [CONTRIBUTING.zh-TW.md](CONTRIBUTING.zh-TW.md)。資安問題請依 [SECURITY.md](SECURITY.md)（英文）私下回報，不要開公開的 issue。

如果這套技能幫你省下一次除錯，按個 ⭐ 能讓更多類比設計工程師找到它。

## 使用的開源專案

本套技能仰賴以下開源專案，感謝原作者。

| 專案 | 在這裡的用途 | 授權 |
|---|---|---|
| [**virtuoso-bridge-lite**](https://github.com/Arcadia-1/virtuoso-bridge-lite)（[官網](https://virtuoso-bridge.tokenzhang.com/)） | LLM agent 與 Cadence Virtuoso 之間的橋接：用戶端，加上 Linux 伺服器上免 root 的 bridge daemon，經 SSH 傳送受檢驗的 SKILL 指令 | MIT |
| [**noVNC**](https://github.com/novnc/noVNC)（[官網](https://novnc.com)） | 瀏覽器版 VNC 用戶端，用於選用的 Virtuoso 桌面即時畫面（v1.5.0） | MPL-2.0（見其 LICENSE） |
| [**websockify**](https://github.com/novnc/websockify) | 把瀏覽器裡的 noVNC 接到 VNC 伺服器的 WebSocket 轉 TCP 代理 | LGPL-3.0 |

這些專案依其各自的授權使用，不屬於本 repo。本套件會安裝或下載的完整清單見 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 授權與商標

MIT，見 [LICENSE](LICENSE)。

**個人獨立架構研究（Personal / independent open-source research）。** Virtuoso AI Skills 是作者個人的架構研究，以開源形式發布，與任何雇主或商業機構無關，也未受其贊助或背書。

Virtuoso AI Skills（virtuoso-agent-harness）為獨立開發的 AI agent 框架，設計用於與 Cadence® Virtuoso® 及 Spectre® 互通。Cadence、Virtuoso 與 Spectre 為 Cadence Design Systems, Inc. 之註冊商標。本專案與 Cadence Design Systems 無任何隸屬、背書或贊助關係。其他商標均屬其各自所有者。

## 作者

<img src="assets/author.jpg" alt="蔡騰輝 Willy Tsai" width="200">

**蔡騰輝 Willy Tsai**，類比／混合訊號 IC 設計工程師。工作涵蓋高速有線 SerDes（TX 與 RX 前端、等化、時脈電路），以及 LDO、能隙參考電壓（BGR）等類比 IP，經歷從規格定義、設計、模擬到矽後驗證的完整流程。國立中央大學電機工程碩士。

本專案是作者個人獨立的開源研究，與任何雇主或商業機構無關。

- Email：tsaiwilly0911 [at] gmail [dot] com
