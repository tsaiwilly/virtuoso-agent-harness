# 參與貢獻

[English](CONTRIBUTING.md) | 繁體中文

謝謝你願意幫忙。這一頁說明開發環境、送出變更前要跑的檢查、每個變更都要遵守的規則、怎麼新增一種語言，以及 pull request 的流程。skill 的維護細節（卡片、章節搜尋、MCP server）見 [dev/README.md](https://github.com/tsaiwilly/virtuoso-agent-harness/blob/main/dev/README.md)。資安問題請依 [SECURITY.md](SECURITY.md) 私下回報，不要開 issue 或 pull request。

## 開發環境

- **clone 下來的 repo。** 請在 clone 下來的 repo 裡工作；發布的 zip 沒有 `dev/` 資料夾。
- **Python 3.9 以上。** 全部只用標準函式庫，不需要安裝任何套件。每個指令都在 repo 根目錄執行。
- **Git。** 發布 zip 的測試會用到；沒有 Git 時這些測試會略過。
- PATH 上要有 **bash**，給掛鉤的測試用（Windows 可用 Git Bash 等）；沒有時其中幾個測試會略過。
- **Node.js 22（22.6 以上）**，只有修改 OpenCode plugin（`integrations/opencode/design-flow/index.ts`）時才需要。有它時，`test_design_flow.py` 會實際執行 plugin；沒有時只跑 plugin 的靜態檢查。
- **Windows 與內建的 .NET Framework 4 `csc.exe`**，只有建置 Windows 控制台時才需要。步驟見 [console-src/README.md](https://github.com/tsaiwilly/virtuoso-agent-harness/blob/main/console-src/README.md)。

下面的檢查都不需要 Virtuoso、授權、PDK、伺服器或網路。

## 送出變更前的檢查

四項都要跑，並修好它們回報的問題：

```text
python -X utf8 dev/check_skill.py
python -X utf8 -m unittest discover -s dev/tests
python -X utf8 dev/check_public.py
python -X utf8 dev/check_starters.py
```

沒有 `python`，或它比 3.9 舊時（Linux 與 macOS 上常見），請改用 `python3`。

| 檢查 | 必須看到 |
|---|---|
| `check_skill.py` | 0 errors |
| `unittest discover -s dev/tests` | 所有測試通過；只允許訊息寫明缺少某個平台功能或工具的略過（例如在 Windows 上的 POSIX 專用測試、沒有顯示器、沒有 `git` 或 `bash`，或某個符號測試需要的 `virtuoso_bridge` 套件） |
| `check_public.py` | 0 findings |
| `check_starters.py` | 0 mismatches |

改過 skill 的 `references/` 或 `templates/` 裡的連結後，先執行 `python dev/normalize_links.py`。`check_public.py` 只套用通用的規則：私人 IP 位址、家目錄路徑、私密金鑰、email 位址與引用標記。它只找得到已知的樣式，無法證明沒有遺漏任何私人資訊。若也要掃描你自己的私人用語，請在 repo 以外準備兩個檔案並傳入：`--names <檔案>` 每行一個名稱，`--patterns <檔案>` 每行一個正規表示式。`check_skill.py` 也接受 `--patterns <檔案>`。

每次推送到 `main` 以及每個 pull request，CI 都會在 Ubuntu 與 Windows 上以 Python 3.9 和 3.12、在 macOS 上以 Python 3.12 執行 skill 檢查、測試、隱私掃描與起手式檢查，在 Ubuntu 與 Rocky Linux 8 容器上檢查安裝工具（系統的 Python 3.6 必須得到 Python 3.9 的提示），並建置、驗證 Windows 控制台。推送 `v*` 標籤會觸發另一個發布 workflow：重跑發布前檢查、建置 zip 與控制台 EXE、寫出 `SHA256SUMS.txt`、從 `CHANGELOG.md` 取出 release 說明，並只建立草稿 release（標籤含 `-` 時標成 pre-release），由維護者審閱後手動發布。手動執行發布 workflow 是演練：只檢查並建置檔案，不建立 release。發布步驟見 [dev/README.md](https://github.com/tsaiwilly/virtuoso-agent-harness/blob/main/dev/README.md#releasing)。

## 規則

- **skill 只用英文。** `skills/` 底下的檔案都用英文，只有以下功能性的中文例外：路由觸發詞、`skill_search.py` 的同義詞表、`design_flow.py` 的正規表示式，以及 Windows 控制台的 EXE 名稱。工作區規則範本 `templates/AGENTS.template.md` 只有英文。
- **大小上限。** 小上下文視窗的 agent 也必須放得下這些檔案：`SKILL.md` 12,000 位元組；`analog-design-methodology` 的 `references/blocks/` 或 `references/serdes/` 裡的設計卡 17,000 位元組；其他文件 14,000 位元組；`AGENTS.template.md` 12,000 位元組。超過上限時，`check_skill.py` 在 `analog-design-methodology`、`virtuoso-design-sim` 與 `serdes-circuit-anatomy` 裡回報為警告，對 `virtuoso-bridge-setup` 與 `virtuoso-control` 的 `SKILL.md` 以及 `AGENTS.template.md` 則回報為錯誤。不論哪一種，都請守住上限。
- **不寫站點、晶圓廠或公司名稱。** 不寫公司、實驗室、晶圓廠、參考設計或私人主機的名稱，也不寫使用者路徑、私人位址、金鑰或 email 位址。不加引用、論文出處或來源致謝。
- **使用佔位名稱。** 範例主機是 `eda.example.com`，範例帳號是 `alice`（`/home/alice`），其他值寫成 `<user>` 或 `<your project>`。測試與卡片裡的元件名稱用通用的名稱，例如 `nmos_core`。
- **安裝工具的句子放在訊息檔。** `vbsetup` 顯示的每一句話都放在 `installer/vbsetup/i18n/en.json` 與 `zh-TW.json`；程式裡只用訊息代碼。兩個檔案的鍵必須完全一致。
- **起手式要和控制台一致。** `templates/starters.zh-TW.json` 必須和 Windows 控制台的起手式標題一致，兩個起手式檔案的 id 與分組也必須相同。`dev/check_starters.py` 兩者都會檢查；它只讀取控制台的原始碼。
- **測試不連網路。** 測試絕不使用網路、絕不執行真的 ssh，也絕不碰真的家目錄（把 `HOME` 與 `USERPROFILE` 設成暫存資料夾）。測試資料是合成的，絕不取自 PDK。新測試放在 `dev/tests/`。
- **Python 程式。** 只用標準函式庫、Python 3.9 以上，每個新模組開頭都加 `from __future__ import annotations`。有四個檔案必須在 Python 3.6 上仍能解析，而且不加這行：`installer/__main__.py`、`installer/_pycheck.py`、`installer/vbsetup/__init__.py` 與 `installer/vbsetup/__main__.py`。
- **安裝工具的安全規則。** 安裝工具每次寫入前都先列出計畫並詢問，每個詢問的預設答案都是「否」，絕不儲存密碼，也絕不執行 `sudo`。變更必須維持這些規則。
- **文件成對。** README、CONTRIBUTING 與 `docs/` 裡的每個檔案都有英文與繁體中文（台灣用語）兩份。每一對的 `##` 章節相同，並在前四行內連到對方；兩份要在同一個 pull request 裡一起改。`SECURITY.md` 與 `CHANGELOG.md` 只有英文。功能的驗證狀態改變時，更新 `docs/en/verification.md` 與 `docs/zh-TW/verification.md`。

## 新增一種語言

安裝工具、起手式與文件都可以加入其他語言；skill 維持英文，模型本來就會用使用者的語言回答。語言代碼為 `<lang>` 時：

1. **安裝工具的訊息。** 新增 `installer/vbsetup/i18n/<lang>.json`，鍵和 `en.json` 完全相同。把代碼加進 `installer/vbsetup/core/messages.py` 的 `LANGS`，並讓同一個檔案裡的 `_normalize` 與 `detect_lang` 能從環境變數認出它。`installer/_pycheck.py` 的 `_lang` 也要做同樣的事，而且必須維持 Python 3.6 語法。把語言加進 `installer/vbsetup/gui.py` 的 `LANG_CHOICES`，並在每個訊息檔加上對應的 `gui.lang_*` 標籤。
2. **起手式。** 新增 `templates/starters.<lang>.json`，id 與分組和另外兩個檔案相同，並擴充 `dev/check_starters.py` 一併比對。如果這個語言標示選填段落的方式不同，把那個標記加進 `installer/vbsetup/core/starters.py`。
3. **文件。** 新增 `README.<lang>.md`、`CONTRIBUTING.<lang>.md` 與 `docs/<lang>/`，大綱相同，每一對在開頭互相連結，並擴充 `dev/tests/test_readme.py` 與 `dev/tests/test_docs.py` 涵蓋新的檔案。
4. 跑完四項檢查。

## Pull request

1. Fork 這個 repo，從預設分支建立新的分支。
2. 一個 pull request 只處理一個主題，說明改了什麼、為什麼改。
3. 跑完四項檢查，把它們的摘要行貼進說明。
4. 寫出你無法驗證的部分（例如需要實際執行或實機 Virtuoso 的行為），狀態改變時更新驗證狀態頁面。
5. 不要提交建置出來的檔案：不放控制台 EXE、不放 `dist/`、不放發布的 zip。
6. 等 CI 通過，並等維護者審查。

貢獻的內容依本 repo 的 [MIT 授權](LICENSE)接受。
