using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

namespace VirtuosoBridgeTool
{
    internal static class Program
    {
        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        [STAThread]
        private static int Main(string[] args)
        {
            if (args != null && args.Length > 0 && args[0] == "--askpass")
            {
                string pwd = Environment.GetEnvironmentVariable("VB_TEMP_ASKPASS") ?? "";
                Console.Out.Write(pwd);
                Console.Out.Flush();
                return 0;
            }

            try { SetProcessDPIAware(); } catch { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new MainForm());
            return 0;
        }
    }

    public sealed class MainForm : Form
    {
        private const string BridgeCommit = "672b451416b1ef3cc560db4196365075e94c8d4e";
        private const string RepoZipUrl = "https://codeload.github.com/Arcadia-1/virtuoso-bridge-lite/zip/" + BridgeCommit;
        private const string BridgeZipSha256 = "6BFB75C47BD3398543C92EA11BB5BAA47572944BB7ACE79245A6262723B73550";
        private const string PythonInstallerUrl = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe";
        private const string DefaultProfileKey = "(default)";
        private static readonly string[] ProfileManagedKeys = { "VB_REMOTE_HOST", "VB_REMOTE_USER", "VB_REMOTE_PORT", "VB_LOCAL_PORT" };

        private readonly string baseDir;
        private readonly string bridgeDir;
        private readonly string venvDir;
        private readonly string venvPython;
        private readonly string bridgeExe;

        private TextBox txtIp;
        private TextBox txtPort;
        private TextBox txtUser;
        private TextBox txtPass;
        private CheckBox chkShowPass;

        private Label lblPrereqStatus;
        private Label lblSshStatus;
        private Label lblClientStatus;
        private Label lblBridgeStatus;

        private ComboBox cmbProfile;
        private Button btnAddProfile;
        private Button btnDeleteProfile;
        private Button btnSetDefaultProfile;

        private Button btnCheckInstallPrereq;
        private Button btnTestSsh;
        private Button btnSetupSsh;
        private Button btnInstall;
        private Button btnStart;
        private Button btnStop;
        private Button btnStatus;
        private Button btnDoctor;
        private Button btnEval;
        private Button btnInstallSkills;
        private Button btnCopyLoad;
        private Button btnCopyRbStop;
        private Button btnHelp;
        private Button btnAiPrompts;
        private Button btnCreateAgents;

        private TextBox txtLoadCmd;
        private TextBox txtRbStopCmd;
        private TextBox txtLog;

        private readonly List<Button> actionButtons = new List<Button>();
        private readonly List<string> profileKeys = new List<string>();
        private volatile bool busy;
        private bool updatingProfiles;
        private Form helpForm;
        private Form aiPromptForm;

        public MainForm()
        {
            baseDir = Path.GetDirectoryName(Application.ExecutablePath) ?? Environment.CurrentDirectory;
            bridgeDir = Path.Combine(baseDir, "virtuoso-bridge-lite");
            venvDir = Path.Combine(bridgeDir, ".venv");
            venvPython = Path.Combine(venvDir, "Scripts", "python.exe");
            bridgeExe = Path.Combine(venvDir, "Scripts", "virtuoso-bridge.exe");

            BuildUi();
            DpiScale.Apply(this);
            ReloadProfileDropdown(null);
            RefreshLocalStatus();
            Shown += delegate { CheckPrerequisitesAsync(autoPromptInstall: false); };
        }

        private void BuildUi()
        {
            Text = "Virtuoso Bridge 控制台";
            ClientSize = new Size(760, 940);
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Color.FromArgb(28, 28, 32);
            ForeColor = Color.Gainsboro;
            Font = new Font("Microsoft JhengHei UI", 9.5f);

            // Header
            Label lblTitle = new Label();
            lblTitle.Text = "Virtuoso Bridge Lite (Remote) 控制台";
            lblTitle.Font = new Font("Microsoft JhengHei UI", 14.5f, FontStyle.Bold);
            lblTitle.ForeColor = Color.White;
            lblTitle.SetBounds(20, 11, 460, 28);

            Label lblSub = new Label();
            lblSub.Text = "免伺服器管理員權限 · 必備工具檢查 · 多 Virtuoso 連線管理 · CIW 橋接";
            lblSub.ForeColor = Color.FromArgb(165, 170, 180);
            lblSub.SetBounds(20, 44, 460, 22);

            btnAiPrompts = MakeButton("AI 對話起手式", 494, 12, 132, 28);
            btnAiPrompts.BackColor = Color.FromArgb(44, 72, 98);
            btnAiPrompts.ForeColor = Color.White;
            btnAiPrompts.Click += delegate { ShowAiPrompts(); };

            btnHelp = MakeButton("使用說明", 634, 12, 106, 28);
            btnHelp.ForeColor = Color.FromArgb(170, 200, 235);
            btnHelp.Click += delegate { ShowHelp(); };

            btnCreateAgents = MakeButton("建立專案 AGENTS.md (工作目錄)", 494, 43, 246, 25);
            btnCreateAgents.ForeColor = Color.FromArgb(185, 225, 195);
            btnCreateAgents.Click += delegate { OnCreateAgentsMd(); };

            // Section 0: Prerequisites Check & Auto-Install
            Panel pnlPre = MakeCard(20, 74, 720, 52);
            lblPrereqStatus = new Label();
            lblPrereqStatus.Text = "環境檢查：檢查 OpenSSH 與 Python 中...";
            lblPrereqStatus.ForeColor = Color.FromArgb(185, 200, 215);
            lblPrereqStatus.SetBounds(14, 15, 480, 22);

            btnCheckInstallPrereq = MakeButton("檢查並自動安裝缺漏工具", 502, 10, 206, 32);
            btnCheckInstallPrereq.BackColor = Color.FromArgb(56, 62, 82);
            btnCheckInstallPrereq.ForeColor = Color.White;
            btnCheckInstallPrereq.Click += delegate { CheckPrerequisitesAsync(autoPromptInstall: true); };

            pnlPre.Controls.AddRange(new Control[] { lblPrereqStatus, btnCheckInstallPrereq });

            // Section 1: SSH Settings
            Panel pnlSsh = MakeCard(20, 134, 720, 188);
            Label lblSshCap = MakeCardTitle("1. SSH 連線設定（密碼僅用於一次性上傳公鑰，不會儲存）", 12, 10, 680);

            Label lIp = MakeFieldLabel("遠端 IP / 主機", 14, 42, 105);
            txtIp = MakeTextBox(122, 39, 230);
            Label lPort = MakeFieldLabel("SSH Port", 374, 42, 74);
            txtPort = MakeTextBox(452, 39, 80);
            txtPort.Text = "22";

            Label lUser = MakeFieldLabel("伺服器帳號", 14, 76, 105);
            txtUser = MakeTextBox(122, 73, 230);
            Label lPass = MakeFieldLabel("SSH 密碼", 374, 76, 74);
            txtPass = MakeTextBox(452, 73, 186);
            txtPass.UseSystemPasswordChar = true;

            chkShowPass = new CheckBox();
            chkShowPass.Text = "顯示";
            chkShowPass.ForeColor = Color.FromArgb(185, 190, 200);
            chkShowPass.SetBounds(646, 75, 62, 24);
            chkShowPass.CheckedChanged += delegate
            {
                txtPass.UseSystemPasswordChar = !chkShowPass.Checked;
            };

            btnTestSsh = MakeButton("測試免密碼 SSH", 14, 114, 152, 36);
            btnTestSsh.Click += delegate { OnTestSsh(); };

            btnSetupSsh = MakeButton("設定金鑰並上傳公鑰", 176, 114, 176, 36);
            btnSetupSsh.BackColor = Color.FromArgb(40, 72, 104);
            btnSetupSsh.ForeColor = Color.White;
            btnSetupSsh.Click += delegate { OnSetupSsh(); };

            lblSshStatus = new Label();
            lblSshStatus.Text = "SSH：尚未測試";
            lblSshStatus.ForeColor = Color.FromArgb(170, 195, 225);
            lblSshStatus.SetBounds(366, 121, 340, 24);

            Label lblSshHint = new Label();
            lblSshHint.UseMnemonic = false;
            lblSshHint.Text = "⚠ 首次使用請輸入 SSH 密碼再點「設定金鑰並上傳公鑰」（不儲存密碼）；已開通免密碼者可留白。";
            lblSshHint.ForeColor = Color.FromArgb(245, 195, 120);
            lblSshHint.SetBounds(14, 158, 692, 22);

            pnlSsh.Controls.AddRange(new Control[]
            {
                lblSshCap, lIp, txtIp, lPort, txtPort, lUser, txtUser, lPass, txtPass, chkShowPass,
                btnTestSsh, btnSetupSsh, lblSshStatus, lblSshHint
            });

            // Section 2: Multi-Virtuoso Connection Manager & Control
            Panel pnlBridge = MakeCard(20, 332, 720, 222);
            Label lblBrCap = MakeCardTitle("2. Virtuoso 連線管理與啟用（支援同時管理多支 Virtuoso 連線）", 12, 10, 680);

            Label lProf = MakeFieldLabel("目前管理連線：", 14, 39, 116);
            cmbProfile = new ComboBox();
            cmbProfile.DropDownStyle = ComboBoxStyle.DropDownList;
            cmbProfile.BackColor = Color.FromArgb(46, 46, 52);
            cmbProfile.ForeColor = Color.White;
            cmbProfile.FlatStyle = FlatStyle.Flat;
            cmbProfile.SetBounds(132, 36, 264, 26);
            cmbProfile.SelectedIndexChanged += delegate { OnProfileSelected(); };

            btnAddProfile = MakeButton("＋ 新增連線", 404, 35, 102, 28);
            btnAddProfile.BackColor = Color.FromArgb(44, 72, 98);
            btnAddProfile.ForeColor = Color.White;
            btnAddProfile.Click += delegate { OnAddProfile(); };

            btnDeleteProfile = MakeButton("刪除連線", 514, 35, 88, 28);
            btnDeleteProfile.ForeColor = Color.FromArgb(240, 175, 175);
            btnDeleteProfile.Click += delegate { OnDeleteProfile(); };

            btnSetDefaultProfile = MakeButton("設為預設", 610, 35, 96, 28);
            btnSetDefaultProfile.ForeColor = Color.FromArgb(185, 220, 195);
            btnSetDefaultProfile.Click += delegate { OnSetOpenCodeDefault(); };

            lblClientStatus = new Label();
            lblClientStatus.UseMnemonic = false;
            lblClientStatus.Text = "本機環境：檢查中...";
            lblClientStatus.ForeColor = Color.FromArgb(185, 190, 200);
            lblClientStatus.SetBounds(14, 72, 692, 22);

            lblBridgeStatus = new Label();
            lblBridgeStatus.UseMnemonic = false;
            lblBridgeStatus.Text = "Bridge：尚未檢查";
            lblBridgeStatus.ForeColor = Color.FromArgb(170, 205, 185);
            lblBridgeStatus.SetBounds(14, 96, 692, 22);

            btnInstall = MakeButton("安裝 / 更新客戶端 & .env", 14, 124, 236, 38);
            btnInstall.Click += delegate { OnInstall(); };

            btnStart = MakeButton("▶ 啟動此連線 (start)", 260, 124, 220, 38);
            btnStart.BackColor = Color.FromArgb(36, 92, 68);
            btnStart.ForeColor = Color.White;
            btnStart.Click += delegate { OnStart(); };

            btnStop = MakeButton("■ 中斷此連線 (stop)", 490, 124, 216, 38);
            btnStop.ForeColor = Color.FromArgb(245, 165, 165);
            btnStop.Click += delegate { OnStop(); };

            btnStatus = MakeButton("檢查狀態 (status)", 14, 170, 156, 36);
            btnStatus.Click += delegate { OnStatus(); };

            btnDoctor = MakeButton("完整健檢 (doctor)", 180, 170, 156, 36);
            btnDoctor.Click += delegate { OnDoctor(); };

            btnEval = MakeButton("測試 SKILL (eval 1+2)", 346, 170, 178, 36);
            btnEval.Click += delegate { OnEvalTest(); };

            btnInstallSkills = MakeButton("安裝 OpenCode Skills", 534, 170, 172, 36);
            btnInstallSkills.ForeColor = Color.FromArgb(215, 200, 150);
            btnInstallSkills.Click += delegate { OnInstallSkills(); };

            pnlBridge.Controls.AddRange(new Control[]
            {
                lblBrCap, lProf, cmbProfile, btnAddProfile, btnDeleteProfile, btnSetDefaultProfile,
                lblClientStatus, lblBridgeStatus,
                btnInstall, btnStart, btnStop,
                btnStatus, btnDoctor, btnEval, btnInstallSkills
            });

            // Section 3: CIW Load & RBStop Commands
            Panel pnlCiw = MakeCard(20, 564, 720, 192);
            Label lblCiwCap = MakeCardTitle("3. Virtuoso CIW 指令（請貼入「你自己的」Virtuoso CIW 視窗按 Enter）", 12, 10, 680);

            Label lLoad = MakeFieldLabel("啟動連線：", 14, 41, 94);
            txtLoadCmd = MakeTextBox(110, 38, 446);
            txtLoadCmd.ReadOnly = true;
            txtLoadCmd.Font = new Font("Consolas", 9.5f);

            btnCopyLoad = MakeButton("複製 load(...) 指令", 566, 35, 140, 30);
            btnCopyLoad.BackColor = Color.FromArgb(52, 68, 92);
            btnCopyLoad.ForeColor = Color.White;
            btnCopyLoad.Click += delegate { OnCopyLoad(); };

            Label lStop = MakeFieldLabel("斷開舊連線：", 14, 77, 94);
            txtRbStopCmd = MakeTextBox(110, 74, 446);
            txtRbStopCmd.ReadOnly = true;
            txtRbStopCmd.Text = "RBStop()";
            txtRbStopCmd.Font = new Font("Consolas", 9.5f);

            btnCopyRbStop = MakeButton("複製 RBStop()", 566, 71, 140, 30);
            btnCopyRbStop.BackColor = Color.FromArgb(84, 58, 58);
            btnCopyRbStop.ForeColor = Color.White;
            btnCopyRbStop.Click += delegate { OnCopyRbStop(); };

            Label lblWarn = new Label();
            lblWarn.UseMnemonic = false;
            lblWarn.Text =
                "⚠ 請貼入「你自己的」VNC Virtuoso CIW 視窗（勿貼到他人視窗）：\r\n" +
                "• 啟動：貼上 load(...) 即可連線（同一支 Virtuoso 開著只需貼一次）。\r\n" +
                "• 切換：想改連另一支時，先在「原本那支」Virtuoso CIW 貼 RBStop()，再去新那支貼 load(...)；\r\n" +
                "  若要同時連多支 Virtuoso，請在第 2 區點「＋ 新增連線」各自啟動。";
            lblWarn.ForeColor = Color.FromArgb(245, 195, 120);
            lblWarn.SetBounds(14, 108, 694, 78);

            pnlCiw.Controls.AddRange(new Control[]
            {
                lblCiwCap, lLoad, txtLoadCmd, btnCopyLoad,
                lStop, txtRbStopCmd, btnCopyRbStop, lblWarn
            });

            // Section 4: Log Output
            Label lblLogCap = new Label();
            lblLogCap.Text = "執行紀錄";
            lblLogCap.ForeColor = Color.FromArgb(165, 170, 180);
            lblLogCap.SetBounds(20, 764, 200, 20);

            txtLog = new TextBox();
            txtLog.Multiline = true;
            txtLog.ReadOnly = true;
            txtLog.ScrollBars = ScrollBars.Vertical;
            txtLog.BackColor = Color.FromArgb(20, 20, 22);
            txtLog.ForeColor = Color.FromArgb(216, 216, 222);
            txtLog.BorderStyle = BorderStyle.FixedSingle;
            txtLog.Font = new Font("Consolas", 9.5f);
            txtLog.SetBounds(20, 786, 720, 140);

            Controls.AddRange(new Control[]
            {
                lblTitle, lblSub, btnAiPrompts, btnHelp, btnCreateAgents, pnlPre, pnlSsh, pnlBridge, pnlCiw, lblLogCap, txtLog
            });

            actionButtons.AddRange(new Button[]
            {
                btnCheckInstallPrereq, btnTestSsh, btnSetupSsh,
                btnAddProfile, btnDeleteProfile, btnSetDefaultProfile,
                btnInstall, btnStart, btnStop, btnStatus, btnDoctor, btnEval, btnInstallSkills
            });
        }

        private Panel MakeCard(int x, int y, int w, int h)
        {
            Panel p = new Panel();
            p.SetBounds(x, y, w, h);
            p.BackColor = Color.FromArgb(36, 36, 42);
            p.BorderStyle = BorderStyle.FixedSingle;
            return p;
        }

        private Label MakeCardTitle(string text, int x, int y, int w)
        {
            Label l = new Label();
            l.Text = text;
            l.UseMnemonic = false;
            l.ForeColor = Color.FromArgb(190, 215, 245);
            l.Font = new Font("Microsoft JhengHei UI", 9.5f, FontStyle.Bold);
            l.SetBounds(x, y, w, 22);
            return l;
        }

        private Label MakeFieldLabel(string text, int x, int y, int w)
        {
            Label l = new Label();
            l.Text = text;
            l.UseMnemonic = false;
            l.ForeColor = Color.FromArgb(195, 200, 208);
            l.SetBounds(x, y, w, 22);
            return l;
        }

        private TextBox MakeTextBox(int x, int y, int w)
        {
            TextBox t = new TextBox();
            t.SetBounds(x, y, w, 26);
            t.BackColor = Color.FromArgb(46, 46, 52);
            t.ForeColor = Color.White;
            t.BorderStyle = BorderStyle.FixedSingle;
            return t;
        }

        private Button MakeButton(string text, int x, int y, int w, int h)
        {
            Button b = new Button();
            b.Text = text;
            b.UseMnemonic = false;
            b.SetBounds(x, y, w, h);
            b.FlatStyle = FlatStyle.Flat;
            b.FlatAppearance.BorderColor = Color.FromArgb(78, 82, 92);
            b.BackColor = Color.FromArgb(46, 48, 56);
            b.ForeColor = Color.Gainsboro;
            b.Cursor = Cursors.Hand;
            return b;
        }

        private static string HomeDir()
        {
            return Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        }

        private static string EnvFilePath()
        {
            return Path.Combine(HomeDir(), ".virtuoso-bridge", ".env");
        }

        private static void RefreshProcessPathFromRegistry()
        {
            try
            {
                string machine = Environment.GetEnvironmentVariable("Path", EnvironmentVariableTarget.Machine) ?? "";
                string user = Environment.GetEnvironmentVariable("Path", EnvironmentVariableTarget.User) ?? "";
                string combined = machine + ";" + user;
                if (!string.IsNullOrWhiteSpace(combined))
                {
                    Environment.SetEnvironmentVariable("PATH", combined);
                }
            }
            catch { }
        }

        private static Dictionary<string, string> ReadExistingEnv()
        {
            Dictionary<string, string> map = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            string envFile = EnvFilePath();
            if (!File.Exists(envFile)) return map;
            foreach (string raw in File.ReadAllLines(envFile, Encoding.UTF8))
            {
                string line = raw.Trim();
                if (line.Length == 0 || line.StartsWith("#")) continue;
                int idx = line.IndexOf('=');
                if (idx <= 0) continue;
                map[line.Substring(0, idx).Trim()] = line.Substring(idx + 1).Trim();
            }
            return map;
        }

        private static List<string> DiscoverProfiles(Dictionary<string, string> env)
        {
            List<string> list = new List<string>();
            list.Add(DefaultProfileKey);
            HashSet<string> named = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (KeyValuePair<string, string> kv in env)
            {
                if (string.IsNullOrWhiteSpace(kv.Value)) continue;
                foreach (string prefix in ProfileManagedKeys)
                {
                    string b = prefix + "_";
                    if (kv.Key.StartsWith(b, StringComparison.OrdinalIgnoreCase))
                    {
                        string pname = kv.Key.Substring(b.Length).Trim();
                        if (Regex.IsMatch(pname, @"\A[A-Za-z0-9_]{1,24}\z") && !string.Equals(pname, "default", StringComparison.OrdinalIgnoreCase))
                            named.Add(pname);
                        break;
                    }
                }
            }
            List<string> sorted = new List<string>(named);
            sorted.Sort(StringComparer.OrdinalIgnoreCase);
            list.AddRange(sorted);
            return list;
        }

        private string SelectedProfileKey()
        {
            int idx = cmbProfile.SelectedIndex;
            if (idx >= 0 && idx < profileKeys.Count) return profileKeys[idx];
            return DefaultProfileKey;
        }

        private static bool IsDefaultProfile(string profileKey)
        {
            return string.IsNullOrEmpty(profileKey) || profileKey == DefaultProfileKey;
        }

        private static string ProfileEnvSuffix(string profileKey)
        {
            return IsDefaultProfile(profileKey) ? "" : ("_" + profileKey);
        }

        private void ReloadProfileDropdown(string selectProfileKey)
        {
            updatingProfiles = true;
            try
            {
                Dictionary<string, string> env = ReadExistingEnv();
                List<string> keys = DiscoverProfiles(env);
                string activeOpenCode = env.ContainsKey("VB_PROFILE") ? env["VB_PROFILE"].Trim() : "";

                profileKeys.Clear();
                cmbProfile.Items.Clear();

                foreach (string pk in keys)
                {
                    profileKeys.Add(pk);
                    string suf = ProfileEnvSuffix(pk);
                    string h = env.ContainsKey("VB_REMOTE_HOST" + suf) ? env["VB_REMOTE_HOST" + suf] : "";
                    string u = env.ContainsKey("VB_REMOTE_USER" + suf) ? env["VB_REMOTE_USER" + suf] : "";
                    string lp = env.ContainsKey("VB_LOCAL_PORT" + suf) ? env["VB_LOCAL_PORT" + suf] : "";
                    bool isDefOc = IsDefaultProfile(pk) ? string.IsNullOrEmpty(activeOpenCode) : string.Equals(activeOpenCode, pk, StringComparison.OrdinalIgnoreCase);

                    string label = IsDefaultProfile(pk) ? "default" : pk;
                    if (!string.IsNullOrEmpty(h))
                        label += " (" + h + (string.IsNullOrEmpty(lp) ? "" : ":" + lp) + ")";
                    if (isDefOc)
                        label += " [.env 預設]";
                    cmbProfile.Items.Add(label);
                }

                string target = selectProfileKey;
                if (string.IsNullOrEmpty(target))
                    target = string.IsNullOrEmpty(activeOpenCode) ? DefaultProfileKey : activeOpenCode;

                int pick = profileKeys.FindIndex(delegate(string name) { return string.Equals(name, target, StringComparison.OrdinalIgnoreCase); });
                if (pick < 0) pick = 0;
                if (cmbProfile.Items.Count > 0) cmbProfile.SelectedIndex = pick;
            }
            finally
            {
                updatingProfiles = false;
            }
            SyncFieldsFromSelectedProfile();
        }

        private void SyncFieldsFromSelectedProfile()
        {
            string pk = SelectedProfileKey();
            Dictionary<string, string> env = ReadExistingEnv();
            string suf = ProfileEnvSuffix(pk);
            string value;
            txtIp.Text = env.TryGetValue("VB_REMOTE_HOST" + suf, out value) ? value : "";
            txtUser.Text = env.TryGetValue("VB_REMOTE_USER" + suf, out value) ? value : "";
            txtPass.Clear();
            btnDeleteProfile.Enabled = !busy && !IsDefaultProfile(pk);
        }

        private void OnProfileSelected()
        {
            if (updatingProfiles) return;
            SyncFieldsFromSelectedProfile();
            RefreshLocalStatus();
            txtLoadCmd.Text = "";
            lblBridgeStatus.Text = "Bridge：已切換檢視（點檢查狀態）";
            lblBridgeStatus.ForeColor = Color.FromArgb(170, 205, 185);
        }

        private void RefreshLocalStatus()
        {
            Dictionary<string, string> env = ReadExistingEnv();
            string pk = SelectedProfileKey();
            string suf = ProfileEnvSuffix(pk);
            string host = env.ContainsKey("VB_REMOTE_HOST" + suf) ? env["VB_REMOTE_HOST" + suf] : "";
            string user = env.ContainsKey("VB_REMOTE_USER" + suf) ? env["VB_REMOTE_USER" + suf] : "";
            string lp = env.ContainsKey("VB_LOCAL_PORT" + suf) ? env["VB_LOCAL_PORT" + suf] : "";
            string rp = env.ContainsKey("VB_REMOTE_PORT" + suf) ? env["VB_REMOTE_PORT" + suf] : "";

            string envText;
            if (!string.IsNullOrEmpty(host) && !string.IsNullOrEmpty(user))
            {
                string ports = "";
                if (!string.IsNullOrEmpty(rp) || !string.IsNullOrEmpty(lp))
                    ports = " (遠端:" + (string.IsNullOrEmpty(rp) ? "預設" : rp) + " ↔ 本機:" + (string.IsNullOrEmpty(lp) ? "預設" : lp) + ")";
                envText = user + "@" + host + ports;
            }
            else
            {
                envText = "尚未設定 .env";
            }

            string clientTxt = File.Exists(bridgeExe) ? "已安裝" : "未安裝";
            lblClientStatus.Text = "客戶端：" + clientTxt + "｜" + (IsDefaultProfile(pk) ? "default" : pk) + "：" + envText;
            btnDeleteProfile.Enabled = !busy && !IsDefaultProfile(pk);
        }

        private void Ui(Action act)
        {
            if (IsDisposed) return;
            if (InvokeRequired) BeginInvoke(act);
            else act();
        }

        private void Log(string msg)
        {
            Ui(delegate
            {
                if (txtLog.TextLength > 0) txtLog.AppendText("\r\n");
                txtLog.AppendText(msg);
                txtLog.SelectionStart = txtLog.TextLength;
                txtLog.ScrollToCaret();
            });
        }

        private void SetBusy(bool state)
        {
            busy = state;
            Ui(delegate
            {
                foreach (Button b in actionButtons) b.Enabled = !state;
                cmbProfile.Enabled = !state;
                if (!state) btnDeleteProfile.Enabled = !IsDefaultProfile(SelectedProfileKey());
            });
        }

        private void RunBg(string title, Action work)
        {
            if (busy) return;
            SetBusy(true);
            Log("\r\n=== " + title + " ===");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    work();
                }
                catch (Exception ex)
                {
                    Log("[ERROR] " + ex.Message);
                }
                finally
                {
                    SetBusy(false);
                    Ui(RefreshLocalStatus);
                }
            });
        }

        private bool ValidateSshInputs(out string ip, out int port, out string user, out string pwd)
        {
            ip = txtIp.Text.Trim();
            user = txtUser.Text.Trim();
            pwd = txtPass.Text;
            string portRaw = string.IsNullOrEmpty(txtPort.Text.Trim()) ? "22" : txtPort.Text.Trim();

            if (string.IsNullOrEmpty(ip))
            {
                port = 22;
                MessageBox.Show("請輸入遠端 IP 或主機名稱（例如 eda.example.com）。", "缺少資訊", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return false;
            }
            if (!int.TryParse(portRaw, out port) || port <= 0 || port > 65535)
            {
                MessageBox.Show("SSH Port 必須為 1~65535 的整數。", "格式錯誤", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return false;
            }
            if (string.IsNullOrEmpty(user))
            {
                MessageBox.Show("請輸入伺服器帳號名稱。", "缺少資訊", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return false;
            }
            if (!Regex.IsMatch(ip, @"\A[A-Za-z0-9][A-Za-z0-9.:-]*\z") && !Regex.IsMatch(ip, @"\A:[0-9A-Fa-f:]+\z") ||
                !Regex.IsMatch(user, @"\A[A-Za-z0-9_][A-Za-z0-9_.-]*\z"))
            {
                MessageBox.Show("主機或帳號不是可用的 SSH 目標。請勿輸入空格、路徑或引號。", "格式錯誤", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return false;
            }
            return true;
        }

        private static string FindToolOnSystem(string name)
        {
            string sysOpenSsh = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "OpenSSH", name);
            if (File.Exists(sysOpenSsh)) return sysOpenSsh;
            string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
            foreach (string dir in pathEnv.Split(';'))
            {
                if (string.IsNullOrWhiteSpace(dir)) continue;
                try
                {
                    string cand = Path.Combine(dir.Trim(), name);
                    if (File.Exists(cand)) return cand;
                }
                catch { }
            }
            return null;
        }

        private static string FindSystemPython(out string extraArg, out string versionText)
        {
            extraArg = "";
            versionText = "";
            List<string[]> candidates = new List<string[]>();

            string localPy = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Python");
            if (Directory.Exists(localPy))
            {
                string[] dirs = Directory.GetDirectories(localPy, "Python3*");
                Array.Sort(dirs);
                Array.Reverse(dirs);
                foreach (string d in dirs)
                {
                    string exe = Path.Combine(d, "python.exe");
                    if (File.Exists(exe)) candidates.Add(new[] { exe, "" });
                }
            }

            string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
            foreach (string dir in pathEnv.Split(';'))
            {
                if (string.IsNullOrWhiteSpace(dir)) continue;
                try
                {
                    string cand = Path.Combine(dir.Trim(), "python.exe");
                    if (File.Exists(cand)) candidates.Add(new[] { cand, "" });
                    string pyLauncher = Path.Combine(dir.Trim(), "py.exe");
                    if (File.Exists(pyLauncher)) candidates.Add(new[] { pyLauncher, "-3 " });
                }
                catch { }
            }

            foreach (string[] c in candidates)
            {
                try
                {
                    CmdResult r = RunProc(c[0], c[1] + "-c \"import sys; print(str(sys.version_info[:2] >= (3, 9)) + '|' + sys.version.split()[0])\"", 10000);
                    if (r.ExitCode == 0 && r.Stdout.StartsWith("True|"))
                    {
                        extraArg = c[1];
                        versionText = r.Stdout.Substring(5).Trim();
                        return c[0];
                    }
                }
                catch { }
            }
            return null;
        }

        private bool EnsureOpenSshInstalled()
        {
            if (FindToolOnSystem("ssh.exe") != null && FindToolOnSystem("ssh-keygen.exe") != null)
            {
                return true;
            }

            Log("偵測到缺少 Windows OpenSSH 用戶端 (ssh.exe / ssh-keygen.exe)，準備自動安裝...");
            DialogResult confirm = DialogResult.No;
            Invoke((Action)delegate
            {
                confirm = MessageBox.Show(
                    "找不到 Windows OpenSSH 用戶端（ssh.exe / ssh-keygen.exe）。\n\n" +
                    "是否立即透過 Windows 內建功能自動安裝 OpenSSH.Client？（會跳出系統管理員權限視窗確認）",
                    "自動安裝 OpenSSH",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Question);
            });
            if (confirm != DialogResult.Yes) return false;

            try
            {
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = "powershell.exe";
                psi.Arguments = "-NoProfile -ExecutionPolicy Bypass -Command \"Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0\"";
                psi.Verb = "runas";
                psi.UseShellExecute = true;
                using (Process p = Process.Start(psi))
                {
                    if (p != null) p.WaitForExit(180000);
                }
            }
            catch (Exception ex)
            {
                Log("[WARN] Add-WindowsCapability 失敗：" + ex.Message);
            }

            RefreshProcessPathFromRegistry();
            if (FindToolOnSystem("ssh.exe") != null && FindToolOnSystem("ssh-keygen.exe") != null)
            {
                Log("[OK] Windows OpenSSH 安裝完成！");
                return true;
            }

            string winget = FindToolOnSystem("winget.exe");
            if (winget != null)
            {
                Log("嘗試透過 winget 安裝 Microsoft.OpenSSH.Beta ...");
                CmdResult wr = RunProc(winget, "install -e --id Microsoft.OpenSSH.Beta --accept-package-agreements --accept-source-agreements", 180000);
                if (!string.IsNullOrEmpty(wr.Stdout)) Log(wr.Stdout);
                RefreshProcessPathFromRegistry();
            }

            return FindToolOnSystem("ssh.exe") != null && FindToolOnSystem("ssh-keygen.exe") != null;
        }

        private bool EnsurePythonInstalled(out string pyExe, out string pyExtra, out string pyVer)
        {
            pyExe = FindSystemPython(out pyExtra, out pyVer);
            if (pyExe != null) return true;

            Log("偵測到缺少 Python 3.9+，準備自動安裝 Python 3.12（個人帳號安裝，不需管理員權限）...");
            DialogResult confirm = DialogResult.No;
            Invoke((Action)delegate
            {
                confirm = MessageBox.Show(
                    "找不到 Python 3.9 以上版本。\n\n" +
                    "是否立即自動下載並安裝 Python 3.12（僅安裝於個人帳號、自動加入 PATH，不需管理員權限）？",
                    "自動安裝 Python 3.12",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Question);
            });
            if (confirm != DialogResult.Yes) return false;

            string winget = FindToolOnSystem("winget.exe");
            if (winget != null)
            {
                Log("正在透過 winget 安裝 Python 3.12（約 30～60 秒）...");
                CmdResult wr = RunProc(
                    winget,
                    "install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements",
                    300000);
                if (!string.IsNullOrEmpty(wr.Stdout)) Log(wr.Stdout);
                RefreshProcessPathFromRegistry();
                pyExe = FindSystemPython(out pyExtra, out pyVer);
                if (pyExe != null)
                {
                    Log("[OK] Python " + pyVer + " 安裝完成：" + pyExe);
                    return true;
                }
            }

            Log("改用 python.org 官方安裝檔進行靜默安裝（不依賴 Microsoft Store / winget）...");
            ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;
            string tmpInst = Path.Combine(Path.GetTempPath(), "vb-python-" + Guid.NewGuid().ToString("N") + ".exe");
            try
            {
                using (WebClient wc = new WebClient())
                {
                    wc.Headers.Add("User-Agent", "VirtuosoBridgeInstaller");
                    wc.DownloadFile(PythonInstallerUrl, tmpInst);
                }
                string powershell = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "WindowsPowerShell", "v1.0", "powershell.exe");
                CmdResult signature = RunProc(powershell,
                    "-NoProfile -NonInteractive -Command \"$s = Get-AuthenticodeSignature -LiteralPath $env:VB_SIGNATURE_FILE; " +
                    "if (($s.Status -eq 'Valid') -and ($s.SignerCertificate.Subject -match '(^|,\\s*)CN=Python Software Foundation(,|$)')) { exit 0 }; exit 1\"",
                    30000, new Dictionary<string, string> { { "VB_SIGNATURE_FILE", tmpInst } });
                if (signature.ExitCode != 0)
                    throw new IOException("Python 安裝檔的 Authenticode 簽章或發行者未通過驗證；沒有執行。");
                Log("下載完成，正在靜默安裝 Python 3.12.10（請稍候約 30 秒）...");
                CmdResult ir = RunProc(tmpInst, "/quiet InstallAllUsers=0 PrependPath=1 Include_pip=1 Include_test=0", 300000);
                if (ir.ExitCode != 0 && !string.IsNullOrEmpty(ir.Stderr))
                    Log("[WARN] Python 安裝回傳訊息：" + ir.Stderr);
            }
            finally
            {
                try { if (File.Exists(tmpInst)) File.Delete(tmpInst); } catch { }
            }

            RefreshProcessPathFromRegistry();
            pyExe = FindSystemPython(out pyExtra, out pyVer);
            if (pyExe != null)
            {
                Log("[OK] Python " + pyVer + " 安裝完成：" + pyExe);
                return true;
            }
            return false;
        }

        private void CheckPrerequisitesAsync(bool autoPromptInstall)
        {
            RunBg(autoPromptInstall ? "檢查並自動安裝缺漏工具" : "檢查本機必備工具", delegate
            {
                RefreshProcessPathFromRegistry();
                bool hasSsh = FindToolOnSystem("ssh.exe") != null && FindToolOnSystem("ssh-keygen.exe") != null;
                string pyExtra, pyVer;
                string pyExe = FindSystemPython(out pyExtra, out pyVer);
                bool hasPy = (pyExe != null);

                if (autoPromptInstall)
                {
                    if (!hasSsh) hasSsh = EnsureOpenSshInstalled();
                    if (!hasPy) hasPy = EnsurePythonInstalled(out pyExe, out pyExtra, out pyVer);
                }

                string sshTag = hasSsh ? "✅ OpenSSH" : "❌ 缺 OpenSSH";
                string pyTag = hasPy ? ("✅ Python " + pyVer) : "❌ 缺 Python 3.9+";
                bool allOk = hasSsh && hasPy;

                Ui(delegate
                {
                    lblPrereqStatus.Text = "環境檢查：" + sshTag + "   |   " + pyTag;
                    lblPrereqStatus.ForeColor = allOk
                        ? Color.FromArgb(135, 225, 165)
                        : Color.FromArgb(245, 195, 120);
                });

                if (allOk)
                    Log("[OK] 必備工具皆已就緒（OpenSSH + Python " + pyVer + "）。");
                else
                {
                    Log("[WARN] 尚有缺漏工具：" + (hasSsh ? "" : "OpenSSH ") + (hasPy ? "" : "Python 3.9+"));
                    if (!autoPromptInstall) Log("可點擊右上角「檢查並自動安裝缺漏工具」一鍵補齊。");
                }
            });
        }

        private sealed class CmdResult
        {
            public int ExitCode;
            public string Stdout = "";
            public string Stderr = "";
        }

        private static CmdResult RunProc(string fileName, string args, int timeoutMs = 30000, Dictionary<string, string> extraEnv = null)
        {
            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = fileName;
            psi.Arguments = args;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardInput = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8;
            psi.StandardErrorEncoding = Encoding.UTF8;
            if (extraEnv != null)
            {
                foreach (KeyValuePair<string, string> kv in extraEnv)
                    if (kv.Value == null) psi.EnvironmentVariables.Remove(kv.Key);
                    else psi.EnvironmentVariables[kv.Key] = kv.Value;
            }

            using (Process p = new Process())
            {
                p.StartInfo = psi;
                StringBuilder sbOut = new StringBuilder();
                StringBuilder sbErr = new StringBuilder();
                p.OutputDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null) sbOut.AppendLine(e.Data); };
                p.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { if (e.Data != null) sbErr.AppendLine(e.Data); };
                p.Start();
                p.StandardInput.Close();
                p.BeginOutputReadLine();
                p.BeginErrorReadLine();
                if (!p.WaitForExit(timeoutMs))
                {
                    StopLocalProcessTree(p);
                    throw new TimeoutException("指令執行逾時 (" + (timeoutMs / 1000) + "s): " + Path.GetFileName(fileName) +
                        "；遠端工作是否已執行未知，不要直接重試。");
                }
                p.WaitForExit();
                return new CmdResult { ExitCode = p.ExitCode, Stdout = sbOut.ToString().Trim(), Stderr = sbErr.ToString().Trim() };
            }
        }

        private static void StopLocalProcessTree(Process process)
        {
            try
            {
                if (process.HasExited) return;
                var kill = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "taskkill.exe"), "/PID " + process.Id + " /T /F");
                kill.UseShellExecute = false;
                kill.CreateNoWindow = true;
                using (Process command = Process.Start(kill))
                    if (command.WaitForExit(5000) && command.ExitCode == 0) return;
            }
            catch { }
            try { if (!process.HasExited) process.Kill(); } catch { }
        }

        private CmdResult RunBridgeForProfile(string subCmdAndArgs, string profileKey, int timeoutMs = 60000)
        {
            string envFile = EnvFilePath();
            Dictionary<string, string> childEnv = BridgeChildEnvironment(profileKey);
            // Hold the user .env read-only across preflight + command. Do not use a temporary
            // env path: the upstream resolver still falls back here, and tracks state by env path.
            using (FileStream guard = File.Open(envFile, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                string envArg = " --env \"" + envFile + "\"";
                if (IsDefaultProfile(profileKey))
                {
                    CmdResult pre = RunProc(bridgeExe, "profile show" + envArg, 15000, childEnv);
                    if (pre.ExitCode != 0 || !Regex.IsMatch(pre.Stdout, @"(?m)^resolved profile[ \t]*:[ \t]*\(default\)[ \t\r]*$"))
                        throw new InvalidOperationException("未能確認 default 指向無後綴設定；沒有執行操作。請選定具名連線，或清除 .env／venv 的預設綁定。舊版 CLI 若不支援 profile show，請更新後再用控制台操作 default。");
                }
                return RunProc(bridgeExe, BridgeProfileArguments(subCmdAndArgs, profileKey, envArg), timeoutMs, childEnv);
            }
        }

        private static string BridgeProfileArguments(string command, string profileKey, string envArg)
        {
            if (IsDefaultProfile(profileKey)) return command + envArg;
            if (!Regex.IsMatch(profileKey, @"\A[A-Za-z0-9_]{1,24}\z") || string.Equals(profileKey, "default", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("無效的具名連線代號");
            return command + " -p \"" + profileKey + "\"" + envArg;
        }

        private static Dictionary<string, string> BridgeChildEnvironment(string profileKey)
        {
            var remove = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase) { { "VB_PROFILE", null } };
            string suffix = ProfileEnvSuffix(profileKey);
            foreach (string key in new[] { "VB_REMOTE_HOST", "VB_GUI_HOST", "VB_DEPLOY_HOST", "VB_DAEMON_HOST", "VB_SPECTRE_HOST",
                "VB_REMOTE_USER", "VB_JUMP_HOST", "VB_JUMP_USER", "VB_REMOTE_PORT", "VB_LOCAL_PORT", "VB_CLIENT_ID" })
                remove[key + suffix] = null;
            return remove;
        }

        private Version OpenSshVersion(string sshExe)
        {
            CmdResult result = RunProc(sshExe, "-V", 5000);
            Match match = Regex.Match(result.Stdout + " " + result.Stderr, @"OpenSSH(?:_for_Windows)?_(\d+)\.(\d+)");
            Version version = match.Success ? new Version(int.Parse(match.Groups[1].Value), int.Parse(match.Groups[2].Value)) : new Version(0, 0);
            Log(version >= new Version(7, 6)
                ? "[SSH] 預設 accept-new：允許新主機，拒絕金鑰變更。"
                : "[SSH] 舊版或版本不明，改用 StrictHostKeyChecking=yes；首次使用請在終端比對指紋並建立 known_hosts。");
            return version;
        }

        private static string SshHostCheck(Version version)
        {
            return version >= new Version(7, 6) ? "accept-new" : "yes";
        }

        private static string SshPubkeyOption(Version version)
        {
            return version >= new Version(8, 5) ? "PubkeyAcceptedAlgorithms" : "PubkeyAcceptedKeyTypes";
        }

        private static string SshLegacyOptions(Version version)
        {
            return "-o HostKeyAlgorithms=+ssh-rsa -o " + SshPubkeyOption(version) + "=+ssh-rsa " +
                "-o KexAlgorithms=+diffie-hellman-group1-sha1 -o Ciphers=+aes128-cbc ";
        }

        private bool CheckBatchSsh(string sshExe, Version version, string ip, int port, string user, out string info)
        {
            string args = string.Format(
                "-p {0} -o BatchMode=yes -o ForwardAgent=no -o StrictHostKeyChecking=" + SshHostCheck(version) + " -o ConnectTimeout=10 " +
                SshLegacyOptions(version) +
                "\"{1}@{2}\" hostname",
                port, user, ip);
            CmdResult r = RunProc(sshExe, args, 20000);
            if (r.ExitCode == 0)
            {
                string[] lines = r.Stdout.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
                info = lines.Length > 0 ? lines[lines.Length - 1].Trim() : ip;
                return true;
            }
            info = string.IsNullOrEmpty(r.Stderr) ? r.Stdout : r.Stderr;
            return false;
        }

        private bool CheckPlainConfigSsh(string sshExe, Version version, string ip, int port, string user, out string err)
        {
            string target = "\"" + user + "@" + ip + "\"";
            CmdResult effective = RunProc(sshExe, "-G " + target, 10000);
            if (effective.ExitCode != 0 || !Regex.IsMatch(effective.Stdout, @"(?m)^port[ \t]+" + port + @"[ \t\r]*$"))
            {
                err = "SSH 設定的有效連接埠與畫面不符，或 ssh -G 無法解析。請檢查 Host/Port。\r\n" + effective.Stderr;
                return false;
            }
            string args = "-o BatchMode=yes -o ForwardAgent=no -o StrictHostKeyChecking=" + SshHostCheck(version) + " -o ConnectTimeout=10 " + target + " hostname";
            CmdResult r = RunProc(sshExe, args, 20000);
            err = string.IsNullOrEmpty(r.Stderr) ? r.Stdout : r.Stderr;
            return r.ExitCode == 0;
        }

        private static string UpdateSshHostConfig(string original, string ip, int port, string user, string identityRef, Version version)
        {
            string newline = original.Contains("\r\n") ? "\r\n" : "\n";
            var lines = new List<string>(Regex.Split(original, @"\r?\n"));
            Regex hostLineRe = new Regex(@"^\s*Host\s+(.+)$", RegexOptions.IgnoreCase);
            Regex sectionEndRe = new Regex(@"^\s*(Host|Match)\s+", RegexOptions.IgnoreCase);

            int blockStart = -1;
            int blockEnd = lines.Count;
            for (int i = 0; i < lines.Count; i++)
            {
                string trimmed = lines[i].Trim();
                if (trimmed.StartsWith("#") || trimmed.Length == 0) continue;
                Match m = hostLineRe.Match(lines[i]);
                if (m.Success && string.Equals(m.Groups[1].Value.Trim(), ip, StringComparison.OrdinalIgnoreCase))
                {
                    blockStart = i;
                    for (int j = i + 1; j < lines.Count; j++)
                    {
                        string t2 = lines[j].Trim();
                        if (t2.StartsWith("#") || t2.Length == 0) continue;
                        if (sectionEndRe.IsMatch(lines[j]))
                        {
                            blockEnd = j;
                            break;
                        }
                    }
                    break;
                }
            }

            string pubkey = SshPubkeyOption(version);
            if (blockStart < 0)
                return string.Join(newline, new[] { "Host " + ip, "    HostName " + ip, "    Port " + port,
                    "    User " + user, "    IdentityFile " + identityRef, "    IdentitiesOnly yes",
                    "    StrictHostKeyChecking " + SshHostCheck(version), "    HostKeyAlgorithms +ssh-rsa",
                    "    " + pubkey + " +ssh-rsa", "    KexAlgorithms +diffie-hellman-group1-sha1",
                    "    Ciphers +aes128-cbc", "", original });

            bool hasHostKey = false;
            bool hasPubkey = false;
            bool hasKex = false;
            bool hasCiphers = false;
            bool hasIdentity = false;
            bool hasPort = false;
            bool hasHostCheck = false;
            for (int k = blockStart + 1; k < blockEnd; k++)
            {
                string t = lines[k].Trim();
                if (t.StartsWith("#") || t.Length == 0) continue;
                if (Regex.IsMatch(t, @"^HostKeyAlgorithms\b", RegexOptions.IgnoreCase)) hasHostKey = true;
                if (Regex.IsMatch(t, @"^PubkeyAccepted(Algorithms|KeyTypes)\b", RegexOptions.IgnoreCase))
                {
                    hasPubkey = true;
                    if (version < new Version(8, 5))
                        lines[k] = Regex.Replace(lines[k], @"\bPubkeyAcceptedAlgorithms\b", pubkey, RegexOptions.IgnoreCase);
                }
                if (Regex.IsMatch(t, @"^KexAlgorithms\b", RegexOptions.IgnoreCase)) hasKex = true;
                if (Regex.IsMatch(t, @"^Ciphers\b", RegexOptions.IgnoreCase)) hasCiphers = true;
                if (Regex.IsMatch(t, @"^IdentityFile\b", RegexOptions.IgnoreCase)) hasIdentity = true;
                if (Regex.IsMatch(t, @"^Port\b", RegexOptions.IgnoreCase)) hasPort = true;
                if (Regex.IsMatch(t, @"^StrictHostKeyChecking\b", RegexOptions.IgnoreCase))
                {
                    hasHostCheck = true;
                    if (Regex.IsMatch(t, @"^StrictHostKeyChecking[\s=]+(?:no|off)\b", RegexOptions.IgnoreCase))
                        lines[k] = "    StrictHostKeyChecking " + SshHostCheck(version);
                }
            }

            List<string> toInsert = new List<string>();
            if (!hasIdentity && !string.IsNullOrEmpty(identityRef))
                toInsert.Add("    IdentityFile " + identityRef);
            if (!hasHostKey) toInsert.Add("    HostKeyAlgorithms +ssh-rsa");
            if (!hasPubkey) toInsert.Add("    " + pubkey + " +ssh-rsa");
            if (!hasKex) toInsert.Add("    KexAlgorithms +diffie-hellman-group1-sha1");
            if (!hasCiphers) toInsert.Add("    Ciphers +aes128-cbc");

            if (!hasPort) toInsert.Add("    Port " + port);
            if (!hasHostCheck) toInsert.Add("    StrictHostKeyChecking " + SshHostCheck(version));
            lines.InsertRange(blockStart + 1, toInsert);
            return string.Join(newline, lines.ToArray());
        }

        private void OnTestSsh()
        {
            string ip, user, pwd;
            int port;
            if (!ValidateSshInputs(out ip, out port, out user, out pwd)) return;

            RunBg("測試免密碼 SSH", delegate
            {
                if (!EnsureOpenSshInstalled())
                    throw new Exception("缺少 OpenSSH 用戶端，請先完成安裝。");
                string sshExe = FindToolOnSystem("ssh.exe");
                Version version = OpenSshVersion(sshExe);
                string info;
                if (CheckBatchSsh(sshExe, version, ip, port, user, out info))
                {
                    string cfgErr;
                    if (!CheckPlainConfigSsh(sshExe, version, ip, port, user, out cfgErr))
                    {
                        Log("[WARN] 免密碼金鑰可用，但 ~/.ssh/config 缺少 '" + ip + "' 的舊演算法相容設定：\r\n" + cfgErr);
                        Log("請點一次「設定金鑰並上傳公鑰」，系統會自動補齊 ~/.ssh/config。");
                        Ui(delegate { lblSshStatus.Text = "SSH：⚠ config 缺相容設定"; lblSshStatus.ForeColor = Color.FromArgb(245, 195, 120); });
                        return;
                    }
                    Log("[OK] 免密碼 SSH 測試成功！遠端主機：" + info);
                    Ui(delegate { lblSshStatus.Text = "SSH：✅ 已通 (" + info + ")"; lblSshStatus.ForeColor = Color.FromArgb(135, 225, 165); });
                }
                else
                {
                    Log("[WARN] 尚無法免密碼登入：\r\n" + info);
                    Log("請在上方輸入 SSH 密碼後，點擊「設定金鑰並上傳公鑰」。");
                    Ui(delegate { lblSshStatus.Text = "SSH：⚠ 尚未開通免密碼"; lblSshStatus.ForeColor = Color.FromArgb(245, 195, 120); });
                }
            });
        }

        private void OnSetupSsh()
        {
            string ip, user, pwd;
            int port;
            if (!ValidateSshInputs(out ip, out port, out user, out pwd)) return;

            DialogResult okDlg = MessageBox.Show(
                "此步驟會在本機建立 SSH 金鑰與 ~/.ssh/config，\n" +
                "若尚未開通免密碼登入，會將你的公鑰寫入 " + user + "@" + ip + " 的 ~/.ssh/authorized_keys。\n\n" +
                "（完全不需伺服器管理員權限，也不會儲存密碼）\n\n是否繼續？",
                "確認寫入家目錄",
                MessageBoxButtons.YesNo,
                MessageBoxIcon.Question);
            if (okDlg != DialogResult.Yes) return;

            RunBg("設定 SSH 金鑰並上傳公鑰", delegate
            {
                if (!EnsureOpenSshInstalled())
                    throw new Exception("缺少 Windows OpenSSH (ssh.exe / ssh-keygen.exe)。");

                string sshExe = FindToolOnSystem("ssh.exe");
                string keygenExe = FindToolOnSystem("ssh-keygen.exe");
                Version version = OpenSshVersion(sshExe);

                string sshDir = Path.Combine(HomeDir(), ".ssh");
                Directory.CreateDirectory(sshDir);
                string privKey = Path.Combine(sshDir, "id_rsa");
                string pubKey = Path.Combine(sshDir, "id_rsa.pub");
                string cfgIdentityRef = "~/.ssh/id_rsa";

                if (File.Exists(privKey) && File.Exists(pubKey))
                {
                    CmdResult vOld = RunProc(keygenExe, string.Format("-y -P \"\" -f \"{0}\"", privKey), 15000);
                    if (vOld.ExitCode == 0)
                    {
                        Log("[OK] 找到既有免密碼金鑰：" + privKey);
                    }
                    else
                    {
                        Log("[INFO] 既有 id_rsa 設有密碼保護，改用獨立的免密碼金鑰 id_rsa_vb（不影響原有金鑰）");
                        privKey = Path.Combine(sshDir, "id_rsa_vb");
                        pubKey = Path.Combine(sshDir, "id_rsa_vb.pub");
                        cfgIdentityRef = "~/.ssh/id_rsa_vb";
                    }
                }

                if (!File.Exists(privKey) || !File.Exists(pubKey))
                {
                    Log("正在建立無密碼 SSH 金鑰：" + privKey);
                    string genArgs = string.Format("-t rsa -b 3072 -f \"{0}\" -N \"\" -C \"{1}@{2}\"", privKey, user, ip);
                    CmdResult g = RunProc(keygenExe, genArgs, 30000);
                    if (g.ExitCode != 0) throw new Exception("ssh-keygen 失敗：" + g.Stderr);

                    string verArgs = string.Format("-y -P \"\" -f \"{0}\"", privKey);
                    CmdResult v = RunProc(keygenExe, verArgs, 15000);
                    if (v.ExitCode != 0) throw new Exception("金鑰驗證失敗：" + v.Stderr);
                    Log("[OK] 已建立並驗證本機 SSH 金鑰");
                }

                string cfgPath = Path.Combine(sshDir, "config");
                string cfgBefore = File.Exists(cfgPath) ? File.ReadAllText(cfgPath, Encoding.UTF8) : "";
                string cfgAfter = UpdateSshHostConfig(cfgBefore, ip, port, user, cfgIdentityRef, version);
                if (cfgBefore != cfgAfter)
                {
                    string backup = WriteAtomicTextWithBackup(cfgPath, cfgAfter);
                    Log("[OK] 已更新主機專用 SSH 設定。" + (backup == null ? "" : " 備份：" + backup));
                }

                string info;
                if (CheckBatchSsh(sshExe, version, ip, port, user, out info))
                {
                    string effectiveError;
                    if (!CheckPlainConfigSsh(sshExe, version, ip, port, user, out effectiveError))
                        throw new IOException("免密碼金鑰可用，但 Bridge 的有效 SSH 設定未驗證：\r\n" + effectiveError);
                    Log("[OK] 免密碼 SSH 已可用（" + info + "），無需重複上傳公鑰。");
                    Ui(delegate { txtPass.Clear(); });
                    Ui(delegate { lblSshStatus.Text = "SSH：✅ 已通 (" + info + ")"; lblSshStatus.ForeColor = Color.FromArgb(135, 225, 165); });
                    return;
                }

                if (string.IsNullOrEmpty(pwd))
                {
                    Log("[WARN] 尚無法免密碼登入，請在上方輸入 SSH 密碼後再點一次「設定金鑰並上傳公鑰」。");
                    Ui(delegate
                    {
                        lblSshStatus.Text = "SSH：⚠ 需要密碼上傳公鑰";
                        lblSshStatus.ForeColor = Color.FromArgb(245, 195, 120);
                        MessageBox.Show(
                            "本機金鑰已檢查完成，但伺服器尚未開通免密碼登入。\n\n" +
                            "請在第 1 區「SSH 密碼」欄位輸入你的伺服器密碼，再點一次「設定金鑰並上傳公鑰」。\n" +
                            "（密碼只用來一次性寫入公鑰，不會儲存）",
                            "首次設定需要輸入 SSH 密碼",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Information);
                    });
                    return;
                }

                if (version < new Version(8, 4))
                {
                    Ui(delegate { txtPass.Clear(); });
                    throw new InvalidOperationException("此 OpenSSH 不支援安全的非互動密碼交付。請在自己的終端核對主機指紋後，手動登記公鑰；舊版免密碼連線仍可使用。");
                }
                string hostKeys = ConfirmPasswordHost(keygenExe, sshDir, ip, port);
                if (hostKeys == null)
                {
                    Ui(delegate { txtPass.Clear(); });
                    Log("未確認主機指紋，沒有送出密碼。");
                    return;
                }
                Log("正在上傳公鑰到 " + user + "@" + ip + ":~/.ssh/authorized_keys ...");
                try { UploadKeyViaAskpass(sshExe, version, ip, port, user, pwd, pubKey, hostKeys); }
                finally { Ui(delegate { txtPass.Clear(); }); }

                string info2;
                if (!CheckBatchSsh(sshExe, version, ip, port, user, out info2))
                    throw new Exception("公鑰已寫入，但免密碼測試仍未通過：\r\n" + info2);

                // Also verify plain ssh (relying on ~/.ssh/config without extra -o algorithm flags) works for virtuoso-bridge
                string checkError;
                if (!CheckPlainConfigSsh(sshExe, version, ip, port, user, out checkError))
                {
                    throw new IOException("公鑰已寫入，但 Bridge 使用的 ~/.ssh/config 驗證未通過：\r\n" + checkError);
                }

                Log("[OK] 免密碼 SSH 設定完成！遠端主機：" + info2);
                Ui(delegate { lblSshStatus.Text = "SSH：✅ 已通 (" + info2 + ")"; lblSshStatus.ForeColor = Color.FromArgb(135, 225, 165); });
            });
        }

        private string ConfirmPasswordHost(string keygenExe, string sshDir, string host, int port)
        {
            string lookup = port == 22 ? host : "[" + host + "]:" + port;
            string knownHosts = Path.Combine(sshDir, "known_hosts");
            CmdResult found = RunProc(keygenExe, "-F \"" + lookup + "\" -f \"" + knownHosts + "\"", 10000);
            var records = new List<string>();
            var fingerprints = new List<string>();
            foreach (string line in found.Stdout.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries))
            {
                if (line.StartsWith("@", StringComparison.Ordinal))
                    throw new IOException("known_hosts 含有憑證或撤銷標記，請在自己的終端驗證並登記公鑰。");
                string[] fields = Regex.Split(line.Trim(), @"\s+");
                if (fields.Length < 3 || line.StartsWith("#", StringComparison.Ordinal)) continue;
                try
                {
                    byte[] key = Convert.FromBase64String(fields[2]);
                    using (SHA256 sha = SHA256.Create())
                        fingerprints.Add(fields[1] + " SHA256:" + Convert.ToBase64String(sha.ComputeHash(key)).TrimEnd('='));
                    records.Add(lookup + " " + fields[1] + " " + fields[2]);
                }
                catch (FormatException) { }
            }
            if (found.ExitCode != 0 || records.Count == 0)
                throw new IOException("沒有可釘住的主機金鑰；請先在自己的 SSH 終端以管理員提供的指紋比對後建立 known_hosts。沒有送出密碼。");
            bool confirmed = false;
            Invoke(new Action(delegate
            {
                confirmed = MessageBox.Show("請與管理員提供的指紋比對 " + lookup + "：\n\n" + string.Join("\n", fingerprints.ToArray())
                    + "\n\n只有確認這些指紋後，才可用密碼上傳公鑰。", "確認 SSH 主機指紋", MessageBoxButtons.YesNo,
                    MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) == DialogResult.Yes;
            }));
            return confirmed ? string.Join("\n", records.ToArray()) + "\n" : null;
        }

        private static void UploadKeyViaAskpass(string sshExe, Version version, string ip, int port, string user, string pwd, string pubKeyPath, string hostKeys)
        {
            string pubText = File.ReadAllText(pubKeyPath, Encoding.UTF8).Trim();
            string b64Key = Convert.ToBase64String(Encoding.UTF8.GetBytes(pubText + "\n"));
            string remoteCmd =
                "sh -c 'mkdir -p \"$HOME/.ssh\" && chmod 700 \"$HOME/.ssh\" && " +
                "K=$(printf \"%s\" \"" + b64Key + "\" | base64 -d) && " +
                "touch \"$HOME/.ssh/authorized_keys\" && chmod 600 \"$HOME/.ssh/authorized_keys\" && " +
                "(grep -qxF \"$K\" \"$HOME/.ssh/authorized_keys\" || printf \"%s\\n\" \"$K\" >> \"$HOME/.ssh/authorized_keys\")'";

            string askpassBat = Path.Combine(Path.GetTempPath(), "vb_askpass_" + Guid.NewGuid().ToString("N") + ".bat");
            string pins = askpassBat + ".known_hosts";
            try
            {
                string psExe = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "WindowsPowerShell", "v1.0", "powershell.exe");
                if (!File.Exists(psExe)) psExe = "powershell.exe";
                File.WriteAllText(
                    askpassBat,
                    "@echo off\r\n\"" + psExe + "\" -NoProfile -Command \"[Console]::Out.Write($env:VB_TEMP_ASKPASS)\"\r\n",
                    new UTF8Encoding(false));
                File.WriteAllText(pins, hostKeys, new UTF8Encoding(false));
                Dictionary<string, string> env = new Dictionary<string, string>();
                env["VB_TEMP_ASKPASS"] = pwd;
                env["SSH_ASKPASS"] = askpassBat;
                env["SSH_ASKPASS_REQUIRE"] = "force";

                string args = string.Format(
                    "-p {0} -o StrictHostKeyChecking=yes -o UpdateHostKeys=no -o ForwardAgent=no -o ConnectTimeout=15 -o NumberOfPasswordPrompts=1 " +
                    "-o \"UserKnownHostsFile=\\\"{4}\\\"\" -o GlobalKnownHostsFile=none " +
                    SshLegacyOptions(version) +
                    "\"{1}@{2}\" \"{3}\"",
                    port, user, ip, remoteCmd.Replace("\"", "\\\""), pins.Replace("\\", "/"));

                CmdResult r = RunProc(sshExe, args, 30000, env);
                if (r.ExitCode != 0)
                {
                    string err = string.IsNullOrEmpty(r.Stderr) ? r.Stdout : r.Stderr;
                    throw new Exception("公鑰上傳失敗（請確認帳號密碼是否正確）：\r\n" + err);
                }
            }
            finally
            {
                try { if (File.Exists(askpassBat)) File.Delete(askpassBat); } catch { }
                try { if (File.Exists(pins)) File.Delete(pins); } catch { }
            }
        }

        private static bool IsLocalPortFree(int port)
        {
            try
            {
                TcpListener l = new TcpListener(IPAddress.Loopback, port);
                l.Start();
                l.Stop();
                return true;
            }
            catch
            {
                return false;
            }
        }

        private static uint FirstHashWord(byte[] hash)
        {
            return ((uint)hash[0] << 24) | ((uint)hash[1] << 16) | ((uint)hash[2] << 8) | hash[3];
        }

        private static int BridgeDefaultPort(string user)
        {
            using (SHA1 sha = SHA1.Create())
                return 65000 + (int)(FirstHashWord(sha.ComputeHash(Encoding.UTF8.GetBytes(user ?? ""))) % 500);
        }

        private static void PickFreePortPair(Dictionary<string, string> env, string user, string name, out int remotePort, out int localPort)
        {
            HashSet<int> used = new HashSet<int>();
            string defaultUser;
            if (!env.TryGetValue("VB_REMOTE_USER", out defaultUser) || string.IsNullOrEmpty(defaultUser)) defaultUser = user;
            foreach (string account in new[] { user, defaultUser })
            {
                int reserved = BridgeDefaultPort(account);
                used.Add(reserved);
                used.Add(reserved + 1);
            }
            foreach (KeyValuePair<string, string> kv in env)
            {
                if (kv.Key.StartsWith("VB_REMOTE_PORT", StringComparison.OrdinalIgnoreCase) ||
                    kv.Key.StartsWith("VB_LOCAL_PORT", StringComparison.OrdinalIgnoreCase))
                {
                    int p;
                    if (int.TryParse(kv.Value.Trim(), out p)) used.Add(p);
                }
            }

            int start;
            using (SHA256 sha = SHA256.Create())
                start = (int)(FirstHashWord(sha.ComputeHash(Encoding.UTF8.GetBytes(user + "\0" + name.ToUpperInvariant()))) % 250);
            for (int i = 0; i < 250; i++)
            {
                int candidate = 65000 + 2 * ((start + i) % 250);
                if (!used.Contains(candidate) && !used.Contains(candidate + 1) && IsLocalPortFree(candidate + 1))
                {
                    remotePort = candidate;
                    localPort = candidate + 1;
                    return;
                }
            }
            throw new Exception("找不到可用的本機與遠端 Port");
        }

        private void OnAddProfile()
        {
            string ip, user, pwd;
            int port;
            if (!ValidateSshInputs(out ip, out port, out user, out pwd)) return;

            string envFile = EnvFilePath();
            if (!File.Exists(envFile))
            {
                MessageBox.Show("請先點「安裝 / 更新客戶端 & .env」建立主設定檔，再新增第二支以上的 Virtuoso 連線。", "尚未初始化 .env", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }

            Dictionary<string, string> env = ReadExistingEnv();
            string defaultSuggestion = "v2";
            for (int n = 2; n < 99; n++)
            {
                string cand = "v" + n;
                if (!DiscoverProfiles(env).Contains(cand))
                {
                    defaultSuggestion = cand;
                    break;
                }
            }

            string name = PromptInputDialog(
                "新增 Virtuoso 連線",
                "請輸入新連線代號（僅限英文字母、數字與底線，例如 v2、ctle、pll）：",
                defaultSuggestion);
            if (name == null) return;
            name = name.Trim();
            if (!Regex.IsMatch(name, @"^[A-Za-z0-9_]{1,24}$") || string.Equals(name, "default", StringComparison.OrdinalIgnoreCase))
            {
                MessageBox.Show("連線代號只能包含英數字與底線（1~24 字元），且不能叫 default。", "格式錯誤", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            if (DiscoverProfiles(env).Exists(delegate(string pk) { return string.Equals(pk, name, StringComparison.OrdinalIgnoreCase); }))
            {
                MessageBox.Show("連線代號 '" + name + "' 已存在，請換一個名稱。", "名稱重複", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            int rPort, lPort;
            PickFreePortPair(env, user, name, out rPort, out lPort);

            StringBuilder sb = new StringBuilder();
            sb.Append("\n# profile: ").Append(name).Append("\n");
            sb.Append("VB_REMOTE_HOST_").Append(name).Append("=").Append(ip).Append("\n");
            sb.Append("VB_REMOTE_USER_").Append(name).Append("=").Append(user).Append("\n");
            sb.Append("VB_REMOTE_PORT_").Append(name).Append("=").Append(rPort).Append("\n");
            sb.Append("VB_LOCAL_PORT_").Append(name).Append("=").Append(lPort).Append("\n");

            try
            {
                string backup = WriteAtomicTextWithBackup(envFile, File.ReadAllText(envFile, Encoding.UTF8) + sb.ToString());
                Log("舊設定備份：" + backup);
            }
            catch (Exception ex) { MessageBox.Show("沒有新增連線：" + ex.Message); return; }
            ReloadProfileDropdown(name);
            RefreshLocalStatus();
            Log("\r\n=== 新增 Virtuoso 連線 [" + name + "] ===");
            Log("[OK] 已新增至 " + envFile + "（" + user + "@" + ip + "，遠端:" + rPort + " ↔ 本機:" + lPort + "）");
            Log("接下來請直接點「▶ 啟動此連線 (start)」，再把新產生的 load(...) 貼到第 2 支 Virtuoso CIW！");
        }

        private void OnDeleteProfile()
        {
            string pk = SelectedProfileKey();
            if (IsDefaultProfile(pk))
            {
                MessageBox.Show("預設連線 (default) 不能刪除。", "無法刪除", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }

            DialogResult ans = MessageBox.Show(
                "確定要刪除連線 '" + pk + "' 嗎？\n（會先嘗試停止此連線的 SSH 通道，並從 .env 移除該連線設定）",
                "刪除連線",
                MessageBoxButtons.YesNo,
                MessageBoxIcon.Question);
            if (ans != DialogResult.Yes) return;

            RunBg("刪除連線 [" + pk + "]", delegate
            {
                if (File.Exists(bridgeExe))
                {
                    CmdResult result = RunBridgeForProfile("stop", pk, 15000);
                    if (result.ExitCode != 0) throw new IOException("未確認此通道已停止，沒有刪除設定。");
                }

                string envFile = EnvFilePath();
                if (File.Exists(envFile))
                {
                    string before = File.ReadAllText(envFile, Encoding.UTF8);
                    string after = RemoveProfileEnv(before, pk);
                    if (before != after) Log("舊設定備份：" + WriteAtomicTextWithBackup(envFile, after));
                }

                Log("[OK] 已刪除連線 [" + pk + "]");
                Ui(delegate { ReloadProfileDropdown(DefaultProfileKey); });
            });
        }

        private static string RemoveProfileEnv(string text, string profileKey)
        {
            foreach (string key in ProfileManagedKeys)
                text = UpdateEnvKey(text, key + "_" + profileKey, null);
            string suffix = Regex.Escape(profileKey);
            text = Regex.Replace(text, @"(?im)^[ \t]*#[ \t]*profile:[ \t]*" + suffix + @"[ \t]*(?:\r?\n|$)", "");
            return Regex.Replace(text, @"(?im)^[ \t]*(?:export[ \t]+)?VB_PROFILE[ \t]*=[ \t]*(['""]?)" +
                suffix + @"\1[ \t]*(?:#[^\r\n]*)?(?:\r?\n|$)", "");
        }

        private void OnSetOpenCodeDefault()
        {
            string pk = SelectedProfileKey();
            string envFile = EnvFilePath();
            if (!File.Exists(envFile))
            {
                MessageBox.Show("請先安裝並建立 .env。", "尚未初始化", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            if (MessageBox.Show("將修改使用者 .env 的預設連線為 [" + (IsDefaultProfile(pk) ? "default" : pk) +
                "]。\n沒有明確指定 profile 的 AI 工作，下一個步驟可能改連另一支 Virtuoso。請先讓目前工作結束；環境變數或 venv 綁定仍可能優先。\n\n確定繼續？",
                "確認變更預設連線", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
            try
            {
                string before = File.ReadAllText(envFile, Encoding.UTF8);
                string after = UpdateEnvKey(before, "VB_PROFILE", IsDefaultProfile(pk) ? null : pk);
                if (after != before) Log("舊設定備份：" + WriteAtomicTextWithBackup(envFile, after));
            }
            catch (Exception ex)
            {
                MessageBox.Show("未能切換預設連線：" + ex.Message, "變更失敗", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }
            ReloadProfileDropdown(pk);
            RefreshLocalStatus();
            Log("\r\n=== 更新 OpenCode / CLI 預設連線 ===");
            Log("[OK] .env 的 VB_PROFILE 已更新；使用明確 -p 的工作不受影響。有效預設仍須用 profile show 確認。");
        }

        private string PromptInputDialog(string title, string prompt, string defaultVal)
        {
            Form f = new Form();
            f.Text = title;
            f.ClientSize = new Size(430, 145);
            f.FormBorderStyle = FormBorderStyle.FixedDialog;
            f.MaximizeBox = false;
            f.MinimizeBox = false;
            f.StartPosition = FormStartPosition.CenterParent;
            f.BackColor = Color.FromArgb(28, 28, 32);
            f.ForeColor = Color.Gainsboro;
            f.Font = new Font("Microsoft JhengHei UI", 9.5f);

            Label lbl = new Label();
            lbl.Text = prompt;
            lbl.SetBounds(16, 14, 398, 26);

            TextBox tb = MakeTextBox(16, 46, 398);
            tb.Text = defaultVal;

            Button bOk = MakeButton("確定", 224, 92, 90, 32);
            bOk.BackColor = Color.FromArgb(40, 82, 108);
            bOk.ForeColor = Color.White;
            bOk.DialogResult = DialogResult.OK;

            Button bCancel = MakeButton("取消", 324, 92, 90, 32);
            bCancel.DialogResult = DialogResult.Cancel;

            f.Controls.AddRange(new Control[] { lbl, tb, bOk, bCancel });
            f.AcceptButton = bOk;
            f.CancelButton = bCancel;
            DpiScale.Apply(f);

            return (f.ShowDialog(this) == DialogResult.OK) ? tb.Text : null;
        }

        private void OnInstall()
        {
            string ip, user, pwd;
            int port;
            if (!ValidateSshInputs(out ip, out port, out user, out pwd)) return;

            string pk = SelectedProfileKey();
            string envFile = EnvFilePath();
            bool updateEnv = true;
            string localZip = null;
            string expectedZipHash = BridgeZipSha256;
            bool installSource = !File.Exists(Path.Combine(bridgeDir, "pyproject.toml"));
            if (installSource)
            {
                DialogResult source = MessageBox.Show("沒有可用的本機 Bridge 原始碼。\n「是」：下載固定版本 " + BridgeCommit.Substring(0, 8) +
                    " 並驗證 SHA-256。\n「否」：使用你已核對來源與 SHA-256 的本機 ZIP（可選其他版本）。\n「取消」：不安裝。",
                    "選擇 Bridge 來源", MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question, MessageBoxDefaultButton.Button3);
                if (source == DialogResult.Cancel) return;
                if (source == DialogResult.No)
                {
                    using (var picker = new OpenFileDialog { Filter = "Bridge ZIP (*.zip)|*.zip", CheckFileExists = true })
                    {
                        if (picker.ShowDialog(this) != DialogResult.OK) return;
                        localZip = picker.FileName;
                    }
                    expectedZipHash = PromptInputDialog("核對來源", "輸入由可信來源取得的 SHA-256（64 個十六進位字元）：", "");
                    if (expectedZipHash == null) return;
                    expectedZipHash = expectedZipHash.Trim();
                    if (!Regex.IsMatch(expectedZipHash, @"\A[0-9A-Fa-f]{64}\z"))
                    {
                        MessageBox.Show("需要可信來源的 SHA-256，沒有執行安裝。");
                        return;
                    }
                }
            }
            if (IsDefaultProfile(pk) && File.Exists(envFile))
            {
                Dictionary<string, string> cur = ReadExistingEnv();
                string curHost = cur.ContainsKey("VB_REMOTE_HOST") ? cur["VB_REMOTE_HOST"] : "";
                string curUser = cur.ContainsKey("VB_REMOTE_USER") ? cur["VB_REMOTE_USER"] : "";
                if (curHost == ip && curUser == user)
                {
                    updateEnv = false;
                }
                else
                {
                    DialogResult ans = MessageBox.Show(
                        "偵測到既有的 " + envFile + "（" + curUser + "@" + curHost + "）。\n是否只更新 default 的主機與帳號？其他連線和連接埠會保留。",
                        "更新 .env",
                        MessageBoxButtons.YesNo,
                        MessageBoxIcon.Question);
                    updateEnv = (ans == DialogResult.Yes);
                }
            }

            RunBg("安裝 / 更新客戶端 & .env", delegate
            {
                string pyExtra, pyVer;
                string sysPy;
                if (!EnsurePythonInstalled(out sysPy, out pyExtra, out pyVer))
                {
                    throw new Exception("需要 Python 3.9+ 才能安裝 virtuoso-bridge-lite 客戶端。");
                }
                Log("[OK] 使用 Python " + pyVer + "：" + sysPy);
                Ui(delegate
                {
                    bool hasSsh = FindToolOnSystem("ssh.exe") != null && FindToolOnSystem("ssh-keygen.exe") != null;
                    lblPrereqStatus.Text = "環境檢查：" + (hasSsh ? "✅ OpenSSH" : "❌ 缺 OpenSSH") + "   |   ✅ Python " + pyVer;
                });

                if (!File.Exists(Path.Combine(bridgeDir, "pyproject.toml")))
                {
                    if (!installSource) throw new IOException("原有 Bridge 原始碼已變更；未下載或替換。");
                    InstallVerifiedBridgeSource(localZip, expectedZipHash);
                }
                else
                {
                    Log("[OK] 找到既有程式碼：" + bridgeDir);
                }

                if (File.Exists(venvPython))
                {
                    CmdResult chk = RunProc(venvPython, "--version", 10000);
                    if (chk.ExitCode != 0)
                    {
                        Log("偵測到既有 .venv 指向別台電腦的 Python 路徑，正在重建 .venv ...");
                        string backup = UniqueBackupPath(venvDir);
                        Directory.Move(venvDir, backup);
                        Log("舊 .venv 已保留：" + backup);
                    }
                }

                if (!File.Exists(venvPython))
                {
                    Log("正在建立虛擬環境：" + venvDir + " ...");
                    CmdResult vr = RunProc(sysPy, pyExtra + "-m venv \"" + venvDir + "\"", 120000);
                    if (vr.ExitCode != 0) throw new Exception("建立 .venv 失敗：\r\n" + vr.Stderr);
                }

                bool needPip = !File.Exists(bridgeExe);
                if (!needPip)
                {
                    CmdResult imp = RunProc(venvPython, "-c \"import virtuoso_bridge\"", 15000);
                    needPip = (imp.ExitCode != 0);
                }

                if (needPip)
                {
                    Log("正在安裝 virtuoso-bridge（約 20～40 秒，請稍候）...");
                    CmdResult p1 = RunProc(venvPython, "-m pip install --upgrade pip", 120000);
                    if (p1.ExitCode != 0) throw new Exception("pip 升級失敗：\r\n" + p1.Stdout + "\r\n" + p1.Stderr);
                    CmdResult p2 = RunProc(venvPython, "-m pip install -e \"" + bridgeDir + "\"", 180000);
                    if (p2.ExitCode != 0) throw new Exception("virtuoso-bridge 安裝失敗：\r\n" + p2.Stdout + "\r\n" + p2.Stderr);
                    Log("[OK] virtuoso-bridge 安裝完成");
                }
                else
                {
                    Log("[OK] virtuoso-bridge 已安裝於 .venv");
                }

                if (!File.Exists(envFile))
                {
                    if (!IsDefaultProfile(pk)) throw new IOException("設定檔已不存在；未更新具名連線。");
                    CmdResult ir = RunProc(bridgeExe, "init \"" + user + "@" + ip + "\"", 30000);
                    if (!string.IsNullOrEmpty(ir.Stdout)) Log(ir.Stdout);
                    if (ir.ExitCode != 0 || !File.Exists(envFile)) throw new Exception("init 未建立設定檔：\r\n" + ir.Stderr);
                }
                else if (updateEnv)
                {
                    string before = File.ReadAllText(envFile, Encoding.UTF8);
                    string after = UpdateConnectionEnv(before, pk, ip, user);
                    if (after != before) Log("舊設定備份：" + WriteAtomicTextWithBackup(envFile, after));
                    Log("[OK] 已更新連線 [" + pk + "] 為 " + user + "@" + ip);
                }
                else Log("[OK] 沿用既有設定：" + envFile);

                Ui(delegate { ReloadProfileDropdown(pk); });
                SaveToolkitDirRecord();
                Log("[完成] 客戶端安裝與設定就緒！接著請點「▶ 啟動此連線 (start)」。");
            });
        }

        private void InstallVerifiedBridgeSource(string localZip, string expectedHash)
        {
            RejectLinkedAncestors(bridgeDir);
            string staging = Path.Combine(baseDir, ".vb-client-" + Guid.NewGuid().ToString("N").Substring(0, 12));
            Directory.CreateDirectory(staging);
            string archive = Path.Combine(staging, "bridge.zip");
            string extracted = Path.Combine(staging, "source");
            string backup = null;
            try
            {
                if (localZip == null)
                {
                    ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;
                    using (WebClient wc = new WebClient())
                    {
                        wc.Headers.Add("User-Agent", "VirtuosoBridgeInstaller");
                        wc.DownloadFile(RepoZipUrl, archive);
                    }
                }
                else File.Copy(localZip, archive);
                if (!string.Equals(Sha256Hex(File.ReadAllBytes(archive)), expectedHash, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("Bridge ZIP 的 SHA-256 不符；未執行或取代任何客戶端。");
                Log(localZip == null ? "[OK] 固定版本 " + BridgeCommit.Substring(0, 8) + " 的 ZIP 雜湊通過。" : "[OK] 本機 ZIP 雜湊通過。");
                ZipFile.ExtractToDirectory(archive, extracted);
                string inner = extracted;
                if (!File.Exists(Path.Combine(inner, "pyproject.toml")))
                {
                    string[] subs = Directory.GetDirectories(extracted);
                    if (subs.Length == 1) inner = subs[0];
                }
                if (!File.Exists(Path.Combine(inner, "pyproject.toml")) ||
                    !Directory.Exists(Path.Combine(inner, "src", "virtuoso_bridge")))
                    throw new InvalidDataException("ZIP 不是預期的 Bridge 原始碼目錄。");

                if (Directory.Exists(bridgeDir))
                {
                    backup = UniqueBackupPath(bridgeDir);
                    Directory.Move(bridgeDir, backup);
                    Log("舊客戶端已保留：" + backup);
                }
                try { Directory.Move(inner, bridgeDir); }
                catch
                {
                    if (backup != null && !Directory.Exists(bridgeDir)) Directory.Move(backup, bridgeDir);
                    throw;
                }
            }
            finally
            {
                try { if (Directory.Exists(staging)) Directory.Delete(staging, true); }
                catch (Exception ex) { Log("[WARN] 無法清理客戶端暫存：" + ex.Message); }
            }
        }

        private static string UpdateConnectionEnv(string text, string profileKey, string host, string user)
        {
            string suffix = ProfileEnvSuffix(profileKey);
            return UpdateEnvKey(UpdateEnvKey(text, "VB_REMOTE_HOST" + suffix, host), "VB_REMOTE_USER" + suffix, user);
        }

        private static string UpdateEnvKey(string text, string key, string value)
        {
            string prefix = @"(?im)^[ \t]*(?:export[ \t]+)?" + Regex.Escape(key) + @"[ \t]*=";
            if (value == null) return Regex.Replace(text, prefix + @"[^\r\n]*(?:\r?\n|$)", "");
            Regex re = new Regex(prefix + @"[^\r\n]*");
            if (re.IsMatch(text)) return re.Replace(text, delegate { return key + "=" + value; });
            string newline = text.Contains("\r\n") ? "\r\n" : "\n";
            return text + (text.Length == 0 || text.EndsWith("\n", StringComparison.Ordinal) ? "" : newline) + key + "=" + value + newline;
        }

        private static string WriteAtomicTextWithBackup(string path, string text)
        {
            return WriteAtomicWithBackup(path, delegate(string tmp) { File.WriteAllText(tmp, text, new UTF8Encoding(false)); });
        }

        private static string WriteAtomicWithBackup(string path, Action<string> write)
        {
            string temp = Path.Combine(Path.GetDirectoryName(Path.GetFullPath(path)), ".vb-" + Guid.NewGuid().ToString("N") + ".tmp");
            try
            {
                write(temp);
                if (!File.Exists(path))
                {
                    File.Move(temp, path);
                    return null;
                }
                if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("拒絕覆寫連結：" + path);
                string backup = UniqueBackupPath(path);
                File.Replace(temp, path, backup);
                return backup;
            }
            finally { try { if (File.Exists(temp)) File.Delete(temp); } catch (IOException) { } catch (UnauthorizedAccessException) { } }
        }

        private static string UniqueBackupPath(string path)
        {
            return path + ".bak-" + DateTime.UtcNow.ToString("yyyyMMdd-HHmmss") + "-" + Guid.NewGuid().ToString("N").Substring(0, 8);
        }

        private bool RequireBridgeExe()
        {
            if (File.Exists(bridgeExe)) return true;
            MessageBox.Show("尚未安裝本機客戶端，請先點「安裝 / 更新客戶端 & .env」。", "尚未安裝", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return false;
        }

        private void OnStart()
        {
            if (!RequireBridgeExe()) return;
            string pk = SelectedProfileKey();
            RunBg("啟動 Virtuoso Bridge [" + (IsDefaultProfile(pk) ? "default" : pk) + "]", delegate
            {
                Log("正在部署遠端輔助檔至 /tmp 並啟動 SSH 通道...");
                SaveToolkitDirRecord();
                CmdResult r = RunBridgeForProfile("start", pk, 90000);
                if (!string.IsNullOrEmpty(r.Stdout)) Log(r.Stdout);
                if (!string.IsNullOrEmpty(r.Stderr)) Log(r.Stderr);
                if (r.ExitCode != 0) throw new Exception("start 失敗，請確認「測試免密碼 SSH」是否已通過。");

                Match m = Regex.Match(r.Stdout, @"load\(""([^""]+)""\)");
                if (m.Success)
                {
                    string loadLine = "load(\"" + m.Groups[1].Value + "\")";
                    Ui(delegate
                    {
                        txtLoadCmd.Text = loadLine;
                        lblBridgeStatus.Text = "Bridge：⏳ 通道已開，請貼進 CIW";
                        lblBridgeStatus.ForeColor = Color.FromArgb(245, 195, 120);
                    });
                    Log("\r\n[下一步] 請點上方「複製 load(...) 指令」，貼進目標 Virtuoso CIW 按 Enter！");
                }
            });
        }

        private void OnStop()
        {
            if (!RequireBridgeExe()) return;
            string pk = SelectedProfileKey();
            RunBg("中斷 SSH 通道 [" + (IsDefaultProfile(pk) ? "default" : pk) + "]", delegate
            {
                CmdResult r = RunBridgeForProfile("stop", pk, 30000);
                if (!string.IsNullOrEmpty(r.Stdout)) Log(r.Stdout);
                if (!string.IsNullOrEmpty(r.Stderr)) Log(r.Stderr);
                if (r.ExitCode != 0) throw new InvalidOperationException("stop 未成功，未更新狀態。");
                Ui(delegate
                {
                    lblBridgeStatus.Text = "Bridge：已中斷通道";
                    lblBridgeStatus.ForeColor = Color.FromArgb(185, 190, 200);
                });
            });
        }

        private void OnStatus()
        {
            if (!RequireBridgeExe()) return;
            string pk = SelectedProfileKey();
            RunBg("檢查狀態 [" + (IsDefaultProfile(pk) ? "default" : pk) + "]", delegate
            {
                CmdResult r = RunBridgeForProfile("status", pk, 30000);
                if (!string.IsNullOrEmpty(r.Stdout)) Log(r.Stdout);
                if (!string.IsNullOrEmpty(r.Stderr)) Log(r.Stderr);
                if (r.ExitCode != 0 && r.Stdout.Contains("[daemon] OK"))
                    throw new InvalidOperationException("status 回傳錯誤；未將此狀態標記為已連線。");

                Match m = Regex.Match(r.Stdout, @"load\(""([^""]+)""\)");
                if (m.Success)
                {
                    string loadLine = "load(\"" + m.Groups[1].Value + "\")";
                    Ui(delegate { txtLoadCmd.Text = loadLine; });
                }

                if (r.Stdout.Contains("[daemon] OK"))
                {
                    Ui(delegate
                    {
                        lblBridgeStatus.Text = "Bridge：✅ 已連線並可執行 SKILL";
                        lblBridgeStatus.ForeColor = Color.FromArgb(135, 225, 165);
                    });
                }
                else
                {
                    Ui(delegate
                    {
                        lblBridgeStatus.Text = "Bridge：⚠ 尚未連上 CIW daemon";
                        lblBridgeStatus.ForeColor = Color.FromArgb(245, 195, 120);
                    });
                }
            });
        }

        private void OnDoctor()
        {
            if (!RequireBridgeExe()) return;
            string pk = SelectedProfileKey();
            RunBg("完整唯讀健檢 [" + (IsDefaultProfile(pk) ? "default" : pk) + "]", delegate
            {
                CmdResult r = RunBridgeForProfile("doctor", pk, 45000);
                if (!string.IsNullOrEmpty(r.Stdout)) Log(r.Stdout);
                if (!string.IsNullOrEmpty(r.Stderr)) Log(r.Stderr);
            });
        }

        private void OnEvalTest()
        {
            if (!RequireBridgeExe()) return;
            string pk = SelectedProfileKey();
            RunBg("測試 SKILL 執行 [" + (IsDefaultProfile(pk) ? "default" : pk) + "]", delegate
            {
                CmdResult r1 = RunBridgeForProfile("eval \"1+2\"", pk, 20000);
                Log("eval '1+2':\r\n" + (string.IsNullOrEmpty(r1.Stdout) ? r1.Stderr : r1.Stdout));
                CmdResult r2 = RunBridgeForProfile("eval \"getWorkingDir()\"", pk, 20000);
                Log("eval 'getWorkingDir()':\r\n" + (string.IsNullOrEmpty(r2.Stdout) ? r2.Stderr : r2.Stdout));
                if (r1.ExitCode == 0)
                {
                    Ui(delegate
                    {
                        lblBridgeStatus.Text = "Bridge：✅ 已連線並可執行 SKILL";
                        lblBridgeStatus.ForeColor = Color.FromArgb(135, 225, 165);
                    });
                }
            });
        }

        private void OnCopyLoad()
        {
            string cmd = txtLoadCmd.Text.Trim();
            if (string.IsNullOrEmpty(cmd))
            {
                MessageBox.Show("請先點「▶ 啟動此連線 (start)」產生 load(...) 指令。", "尚未產生", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            Clipboard.SetText(cmd);
            Log("[已複製到剪貼簿] " + cmd);
        }

        private void OnCopyRbStop()
        {
            Clipboard.SetText("RBStop()");
            Log("[已複製到剪貼簿] RBStop()  （請貼到「原本那支」想斷開的 Virtuoso CIW 按 Enter）");
        }

        private void OnInstallSkills()
        {
            string project = Path.Combine(baseDir, ".opencode", "skills");
            string global = Path.Combine(HomeDir(), ".config", "opencode", "skills");
            DialogResult choice;
            bool installHook = true;
            using (var picker = new Form { Text = "選擇 OpenCode Skills 安裝範圍", ClientSize = new Size(580, 280),
                FormBorderStyle = FormBorderStyle.FixedDialog, StartPosition = FormStartPosition.CenterParent,
                MaximizeBox = false, MinimizeBox = false, Font = new Font("Microsoft JhengHei UI", 9.5f) })
            {
                var label = new Label { Text = "安裝五個 Skills 與一組 VNC 工具，只更新你選的範圍。\r\n同名目錄先備份，不改 OpenCode 設定或 AGENTS.md。\r\n\r\n" +
                    "此專案：" + project + "\r\n\r\n所有專案：" + global, UseMnemonic = false };
                label.SetBounds(14, 14, 550, 142);
                var chkHook = new CheckBox
                {
                    Text = "同時安裝設計流程掛鉤 plugins\\design-flow\\（建議勾選：每則訊息自動帶入目前關卡與停滯提醒，STOP 時擋下新腳本；之後要停用直接刪除該資料夾即可）",
                    Checked = true,
                    UseMnemonic = false,
                };
                chkHook.SetBounds(14, 162, 550, 52);
                var projectButton = new Button { Text = "安裝到此專案", DialogResult = DialogResult.OK };
                var globalButton = new Button { Text = "安裝到使用者全域", DialogResult = DialogResult.Yes };
                var cancel = new Button { Text = "取消", DialogResult = DialogResult.Cancel };
                projectButton.SetBounds(14, 228, 150, 34);
                globalButton.SetBounds(172, 228, 180, 34);
                cancel.SetBounds(360, 228, 105, 34);
                picker.CancelButton = cancel;
                picker.Controls.AddRange(new Control[] { label, chkHook, projectButton, globalButton, cancel });
                picker.ActiveControl = cancel;
                DpiScale.Apply(picker);
                choice = picker.ShowDialog(this);
                installHook = chkHook.Checked;
            }

            if (choice != DialogResult.OK && choice != DialogResult.Yes) return;
            bool isGlobal = choice == DialogResult.Yes;
            string targetRoot = isGlobal ? global : project;
            string other = isGlobal ? project : global;

            RunBg("安裝 OpenCode Skills", delegate
            {
                string backup = InstallSkillBundleCore(targetRoot, Directory.Move, Log);
                if (backup != null) Log("舊版 Skills／輔助工具備份：" + backup);
                if (installHook)
                {
                    string hook = InstallTurnHook(targetRoot);
                    if (hook != null) Log("[OK] 設計流程回合掛鉤（每次發話自動帶入目前關卡與停滯提醒）：" + hook);
                }
                else
                {
                    string existingHook = Path.Combine(Path.GetDirectoryName(targetRoot), "plugins", "design-flow");
                    if (Directory.Exists(existingHook))
                        Log("[INFO] 未勾選設計流程掛鉤；既有的 " + existingHook + " 未變動（若要停用請刪除該資料夾）。");
                }
                foreach (string id in new HashSet<string>(ReadSkillManifest().ConvertAll(delegate(SkillAsset asset) { return asset.Folder; })))
                    if (Directory.Exists(Path.Combine(other, id)))
                        Log("[WARN] 另一範圍也有 " + id + "，未更新該副本：" + other);
                SaveToolkitDirRecord();

                Log("[OK] 已安裝通用版 OpenCode Skills（不含個人路徑）到：" + targetRoot);
                Log("選用離線 MCP：先以 Python 執行 skill_mcp_server.py --selftest，再用 --opencode-config 產生設定。");
                if (isGlobal)
                {
                    Log("在任何資料夾開啟全新 OpenCode 對話框後，輸入 /reload（或直接開新對話）即可使用！");
                    Log("提醒：@ 選單只顯示檔案/代理，若顯示「沒有符合的項目」屬正常；直接輸入 @virtuoso-control 或用中文下指令即可觸發。");
                }
                else
                {
                    Log("用 OpenCode 開啟此資料夾並執行 /reload 後即可使用（可安全分享給同事）。");
                }
            });
        }

        private const string AgentsTemplateResource = "OpenCodeSkill/virtuoso-bridge-setup/AGENTS.template.md";
        private const string SkillManifestResource = "OpenCodeSkillManifest.tsv";

        private sealed class SkillAsset
        {
            public string Relative, Folder, Hash;
        }

        private static List<SkillAsset> ReadSkillManifest()
        {
            Assembly asm = Assembly.GetExecutingAssembly();
            var inventory = new HashSet<string>(asm.GetManifestResourceNames(), StringComparer.Ordinal);
            if (!inventory.Remove(SkillManifestResource)) throw new InvalidDataException("缺少 Skill 清單。");
            var paths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var list = new List<SkillAsset>();
            using (var reader = new StreamReader(asm.GetManifestResourceStream(SkillManifestResource), new UTF8Encoding(false, true)))
            {
                string line;
                while ((line = reader.ReadLine()) != null)
                {
                    Match row = Regex.Match(line, @"\A([A-F0-9]{64})\t(([a-z][a-z0-9-]*)/([A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*\.(md|py|json|csh|ts))\z");
                    if (!row.Success) throw new InvalidDataException("無效的 Skill 清單列。");
                    string path = row.Groups[2].Value;
                    if (!paths.Add(path) || !inventory.Remove("OpenCodeSkill/" + path))
                        throw new InvalidDataException("Skill 清單資源重複或不存在：" + path);
                    list.Add(new SkillAsset { Relative = path, Hash = row.Groups[1].Value, Folder = row.Groups[3].Value });
                }
            }
            if (list.Count == 0 || inventory.Count != 0) throw new InvalidDataException("Skill 清單與資源集合不符。");
            return list;
        }

        private static string WriteAgentsTemplate(string path)
        {
            SkillAsset template = ReadSkillManifest().Find(delegate(SkillAsset asset) { return "OpenCodeSkill/" + asset.Relative == AgentsTemplateResource; });
            if (template == null) throw new InvalidDataException("找不到 AGENTS.md 範本清單列。");
            string kept = File.Exists(path) ? FilledProjectContext(File.ReadAllText(path, Encoding.UTF8)) : null;
            return WriteAtomicWithBackup(path, delegate(string tmp)
            {
                ExtractVerifiedAsset(template, tmp);
                if (kept == null) return;
                var utf8 = new UTF8Encoding(false);
                string fresh = File.ReadAllText(tmp, utf8);
                File.WriteAllText(tmp, MergeProjectContext(fresh, kept), utf8);
            });
        }

        private static int ProjectContextStart(string text)
        {
            Match m = Regex.Match(text, @"^## Project Context\b", RegexOptions.Multiline);
            return m.Success ? m.Index : -1;
        }

        // The "## Project Context" section (it runs to the end of the file) of an existing AGENTS.md, when someone
        // filled it in: at least one list line holds a value instead of a `<placeholder>`. Otherwise null.
        private static string FilledProjectContext(string text)
        {
            int at = ProjectContextStart(text);
            if (at < 0) return null;
            string section = text.Substring(at);
            string[] lines = section.Replace("\r\n", "\n").Split('\n');
            for (int i = 1; i < lines.Length; i++)
            {
                string t = lines[i].Trim();
                if (t.StartsWith("- ", StringComparison.Ordinal) && !t.Contains("`<") && !t.EndsWith(":", StringComparison.Ordinal))
                    return section;
            }
            return null;
        }

        // New template text with the user's Project Context body. Fields that only the new template has are appended.
        private static string MergeProjectContext(string fresh, string kept)
        {
            int at = ProjectContextStart(fresh);
            if (at < 0) return fresh;
            string[] freshLines = fresh.Substring(at).Replace("\r\n", "\n").Split('\n');
            string[] keptLines = kept.Replace("\r\n", "\n").TrimEnd('\n').Split('\n');
            var body = new StringBuilder();
            body.Append(freshLines[0]).Append('\n');
            for (int i = 1; i < keptLines.Length; i++) body.Append(keptLines[i]).Append('\n');
            for (int i = 1; i < freshLines.Length; i++)
            {
                string line = freshLines[i];
                if (!line.StartsWith("- ", StringComparison.Ordinal)) continue;
                int cut = line.IndexOfAny(new[] { ':', '(' });
                string label = (cut > 0 ? line.Substring(0, cut) : line).Trim();
                if (kept.IndexOf(label, StringComparison.OrdinalIgnoreCase) < 0) body.Append(line).Append('\n');
            }
            return fresh.Substring(0, at) + body;
        }

        private static string InstallSkillBundle(string targetRoot)
        {
            return InstallSkillBundleCore(targetRoot, Directory.Move, delegate { });
        }

        // The OpenCode plugin that runs the design tracker at every user message. Its source ships inside the setup skill;
        // OpenCode loads plugins from the "plugins" folder beside "skills" (project .opencode, or the global config folder).
        private static string InstallTurnHook(string skillsRoot)
        {
            skillsRoot = Path.GetFullPath(skillsRoot).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            string source = Path.Combine(skillsRoot, "virtuoso-bridge-setup", "opencode-plugin", "design-flow", "index.ts");
            if (!File.Exists(source)) return null;
            string folder = Path.Combine(Path.GetDirectoryName(skillsRoot), "plugins", "design-flow");
            RejectLinkedAncestors(folder);
            Directory.CreateDirectory(folder);
            string dest = Path.Combine(folder, "index.ts");
            byte[] fresh = File.ReadAllBytes(source);
            if (File.Exists(dest) && Sha256Hex(File.ReadAllBytes(dest)) == Sha256Hex(fresh)) return dest;
            string staged = dest + ".new";
            File.WriteAllBytes(staged, fresh);
            if (File.Exists(dest)) File.Replace(staged, dest, null);
            else File.Move(staged, dest);
            return dest;
        }

        private static string Sha256Hex(byte[] bytes)
        {
            using (SHA256 sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "");
        }

        private static void RejectLinkedAncestors(string path)
        {
            for (DirectoryInfo dir = new DirectoryInfo(path); dir != null; dir = dir.Parent)
            {
                FileAttributes attributes;
                try { attributes = File.GetAttributes(dir.FullName); }
                catch (FileNotFoundException) { continue; }
                catch (DirectoryNotFoundException) { continue; }
                if ((attributes & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("拒絕使用連結或重新解析點：" + dir.FullName);
            }
        }

        private static string InstallSkillBundleCore(string targetRoot, Action<string, string> move, Action<string> notify)
        {
            targetRoot = Path.GetFullPath(targetRoot).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (targetRoot.Length <= Path.GetPathRoot(targetRoot).TrimEnd('\\', '/').Length)
                throw new IOException("不可在磁碟根目錄安裝 Skills。");
            string lockName = "Local\\VirtuosoBridgeSkills-" + Sha256Hex(Encoding.UTF8.GetBytes(targetRoot.ToUpperInvariant()));
            using (Mutex mutex = new Mutex(false, lockName))
            {
                bool held = false;
                try
                {
                    try { held = mutex.WaitOne(TimeSpan.FromSeconds(30)); }
                    catch (AbandonedMutexException) { held = true; notify("[WARN] 上次安裝異常結束，請檢查舊備份和暫存目錄。"); }
                    if (!held) throw new IOException("另一個控制台正在更新此 Skills 目錄。");
                    return InstallSkillBundleLocked(targetRoot, move, notify);
                }
                finally { if (held) mutex.ReleaseMutex(); }
            }
        }

        private static string InstallSkillBundleLocked(string targetRoot, Action<string, string> move, Action<string> notify)
        {
            RejectLinkedAncestors(targetRoot);
            string parent = Path.GetDirectoryName(targetRoot);
            string nonce = Guid.NewGuid().ToString("N");
            string staging = Path.Combine(parent, ".skill-stage-" + nonce.Substring(0, 12));
            string backup = Path.Combine(parent, ".skill-backups", nonce);
            RejectLinkedAncestors(Path.GetDirectoryName(backup));
            List<SkillAsset> assets = ReadSkillManifest();
            var ids = new List<string>();
            foreach (SkillAsset asset in assets)
                if (!ids.Contains(asset.Folder)) ids.Add(asset.Folder);
            var prior = new List<string>();
            var installed = new List<string>();
            bool keepStage = false;
            if (Directory.Exists(parent))
                foreach (string leftover in Directory.GetDirectories(parent, ".skill-stage-*"))
                    notify("[WARN] 發現先前安裝的暫存目錄（保留不刪）：" + leftover);
            Directory.CreateDirectory(staging);
            try
            {
                ExtractSkillBundle(staging, assets);
                Directory.CreateDirectory(targetRoot);
                foreach (string id in ids)
                {
                    string dest = Path.Combine(targetRoot, id);
                    RejectLinkedAncestors(dest);
                    if (File.Exists(dest)) throw new IOException("拒絕取代檔案：" + dest);
                }
                if (ids.Exists(delegate(string id) { return Directory.Exists(Path.Combine(targetRoot, id)); }))
                {
                    Directory.CreateDirectory(backup);
                    File.WriteAllText(Path.Combine(backup, "INSTALL_LOG.txt"), "UTC: " + DateTime.UtcNow.ToString("o") +
                        "\r\nTarget: " + targetRoot + "\r\nStaging: " + staging + "\r\nFolders: " + string.Join(", ", ids.ToArray()) + "\r\n",
                        new UTF8Encoding(false));
                }
                foreach (string id in ids)
                {
                    string dest = Path.Combine(targetRoot, id);
                    if (!Directory.Exists(dest)) continue;
                    move(dest, Path.Combine(backup, id));
                    prior.Add(id);
                }
                foreach (string id in ids)
                {
                    move(Path.Combine(staging, id), Path.Combine(targetRoot, id));
                    installed.Add(id);
                }
                return prior.Count == 0 ? null : backup;
            }
            catch (Exception original)
            {
                var errors = new List<string>();
                for (int i = installed.Count - 1; i >= 0; i--)
                {
                    string id = installed[i];
                    try { move(Path.Combine(targetRoot, id), Path.Combine(staging, id)); }
                    catch (Exception ex) { errors.Add("移回新檔 " + id + ": " + ex.Message); }
                }
                for (int i = prior.Count - 1; i >= 0; i--)
                {
                    string id = prior[i];
                    try { move(Path.Combine(backup, id), Path.Combine(targetRoot, id)); }
                    catch (Exception ex) { errors.Add("復原舊檔 " + id + ": " + ex.Message); }
                }
                keepStage = errors.Count != 0;
                string details = keepStage ? "\r\n未完成回滾：" + string.Join("; ", errors.ToArray()) + "\r\n暫存：" + staging : "";
                if (Directory.Exists(backup)) details += "\r\n備份及紀錄：" + backup;
                throw new IOException("Skills 安裝失敗：" + original.Message + details, original);
            }
            finally
            {
                try { if (!keepStage && Directory.Exists(staging)) Directory.Delete(staging, true); }
                catch (IOException ex) { notify("[WARN] 無法清理暫存：" + staging + " — " + ex.Message); }
                catch (UnauthorizedAccessException ex) { notify("[WARN] 無法清理暫存：" + staging + " — " + ex.Message); }
            }
        }

        private static void ExtractSkillBundle(string targetRoot, List<SkillAsset> assets)
        {
            foreach (SkillAsset asset in assets)
            {
                string dest = Path.Combine(targetRoot, asset.Relative.Replace('/', Path.DirectorySeparatorChar));
                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                ExtractVerifiedAsset(asset, dest);
            }
        }

        private static void ExtractVerifiedAsset(SkillAsset asset, string dest)
        {
            ExtractResource("OpenCodeSkill/" + asset.Relative, dest);
            if (Sha256Hex(File.ReadAllBytes(dest)) != asset.Hash)
                throw new InvalidDataException("Skill SHA-256 不符：" + asset.Relative);
        }

        private void SaveToolkitDirRecord()
        {
            try
            {
                if (!File.Exists(bridgeExe)) return;
                string vbDir = Path.Combine(HomeDir(), ".virtuoso-bridge");
                Directory.CreateDirectory(vbDir);
                File.WriteAllText(Path.Combine(vbDir, "toolkit_dir.txt"), baseDir, new UTF8Encoding(false));
            }
            catch { }
        }

        private static void ExtractResource(string resourceName, string destPath)
        {
            Assembly asm = Assembly.GetExecutingAssembly();
            using (Stream s = asm.GetManifestResourceStream(resourceName))
            {
                if (s == null) throw new Exception("找不到內嵌資源：" + resourceName);
                using (FileStream fs = new FileStream(destPath, FileMode.CreateNew, FileAccess.Write))
                {
                    s.CopyTo(fs);
                }
            }
        }

        private void OnCreateAgentsMd()
        {
            string agentsPath = Path.Combine(baseDir, "AGENTS.md");
            if (File.Exists(agentsPath))
            {
                DialogResult ans = MessageBox.Show(
                    "偵測到工作目錄已有 AGENTS.md：\n" + agentsPath + "\n\n是否替換為泛用範本？舊檔會自動備份；已填寫的「Project Context」區段（Library、電源軌、design_state 路徑等）會自動帶入新檔，其餘自訂規則不會合併。要保留目前規則請選「否」。",
                    "確認覆寫 AGENTS.md",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Question);
                if (ans != DialogResult.Yes) return;
            }

            try
            {
                string backup = WriteAgentsTemplate(agentsPath);
                if (backup != null) Log("AGENTS.md 舊檔備份：" + backup);
                SaveToolkitDirRecord();
                Log("\r\n=== 建立專案 AGENTS.md ===");
                Log("[OK] 已在工作目錄建立泛用 AGENTS.md：" + agentsPath);
                Log("提示：OpenCode 開啟此資料夾時會自動載入（若已在對話中請輸入 /reload）。");
                Log("進階建議：可讓 AI 詢問並自動寫入 Target Library、各電源軌三電壓，以及選填 VNC 位址（僅需互動帶看時填寫，嚴禁存密碼）！");

                MessageBox.Show(
                    "已在工作目錄建立泛用 AGENTS.md：\n" + agentsPath + "\n\n" +
                    "• OpenCode 開啟此資料夾時會自動載入（已開啟對話請輸入 /reload）。\n" +
                    "• 預設採「零視窗干擾」原生高解析 PNG 出圖（hiExportImage ＋ wave_plot.py 波型／眼圖），不搶奪你的 VNC 桌面。\n" +
                    "• 檔尾提供 Target Library、各電源軌三電壓與選填 VNC 通道（僅互動帶看時使用，不含密碼）欄位！",
                    "已建立 AGENTS.md",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Information);
            }
            catch (Exception ex)
            {
                Log("[ERROR] 建立 AGENTS.md 失敗：" + ex.Message);
                MessageBox.Show("建立 AGENTS.md 失敗：\n" + ex.Message, "錯誤", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }

        private void ShowAiPrompts()
        {
            if (aiPromptForm != null && !aiPromptForm.IsDisposed)
            {
                if (aiPromptForm.WindowState == FormWindowState.Minimized)
                    aiPromptForm.WindowState = FormWindowState.Normal;
                aiPromptForm.Activate();
                return;
            }

            Form dlg = new Form();
            dlg.Text = "AI 對話起手式 — 類比設計與 Virtuoso";
            dlg.ClientSize = new Size(700, 690);
            dlg.FormBorderStyle = FormBorderStyle.Sizable;
            dlg.MinimumSize = new Size(520, 500);
            dlg.MaximizeBox = false;
            dlg.MinimizeBox = true;
            dlg.StartPosition = FormStartPosition.Manual;
            dlg.BackColor = Color.FromArgb(28, 28, 32);
            dlg.ForeColor = Color.Gainsboro;
            dlg.Font = new Font("Microsoft JhengHei UI", 9.5f);

            Label lblIntro = new Label();
            lblIntro.UseMnemonic = false;
            lblIntro.Text =
                "先按主視窗「安裝 OpenCode Skills」與「建立 AGENTS.md」：流程規則在 AGENTS.md，進度由掛鉤自動帶入；起手式只負責把「只有你知道的事」和「做到哪裡停」一次交代清楚。\r\n" +
                "選一則情境，把 <...> 換成你的內容；［選填：…］可以原樣留著，AI 會自己提案並標成 ASSUMED 等你確認。";

            lblIntro.ForeColor = Color.FromArgb(195, 215, 240);
            lblIntro.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
            lblIntro.SetBounds(16, 12, 668, 38);

            Label lblCopyFeedback = new Label();
            lblCopyFeedback.UseMnemonic = false;
            lblCopyFeedback.Text = "";
            lblCopyFeedback.ForeColor = Color.FromArgb(135, 225, 165);
            lblCopyFeedback.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            lblCopyFeedback.SetBounds(274, 650, 298, 24);

            // One selector + one editable box: adding a starter is one entry in each array.
            // <...> = the user must fill it in; ［選填：...］ = may stay as it is (the AI proposes a value and marks it ASSUMED).
            // The rules live in AGENTS.md; a starter only hands over what the user alone knows and says where to stop.
            string[] titles =
            {
                "【開始】1. 第一次連線：唯讀盤點環境（建議第一句）",
                "【開始】2. 繼續上次的工作（隔天回來、換新對話、換模型；可直接複製）",
                "【開始】3. 接手做到一半的設計或有舊檔的資料夾（補建進度檔，舊檔不沿用）",
                "【設計】4. 做一顆新電路：我只有大概需求（AI 先查、再問一輪、其餘自己決定）",
                "【設計】5. 修改既有電路的規格或重新優化",
                "【設計】6. 確認規格：把 AI 標成 ASSUMED 的限值一次定下來（可直接複製）",
                "【驗證】7. 既有電路唯讀健檢（不改任何東西）",
                "【驗證】8. 完整驗收：至少 17 Corners、Maestro、Mismatch",
                "【驗證】9. 現況稽核：實際做到哪、有沒有照規範、有沒有 Maestro（可直接複製）",
                "【驗證】10. 交付報告：最終尺寸、最差條件與餘量、沒驗證的項目",
                "【卡住】11. 某個指標不過：先證明量測可信，再一次改一項",
                "【卡住】12. AI 一直繞圈或腳本越寫越多：用現有結果往下走，或給我選項（可直接複製）",
                "【卡住】13. AI 說做不到：列假設、算極限、給我選項",
                "【卡住】14. 回覆 AI 提出的選項：記錄決定、解除 STOP，繼續往下做",
                "【工具】15. 第一次用這個 PDK：建立 gm/ID 查表",
                "【工具】16. Verilog-A 行為模型 ＋ Symbol ＋ 獨立 Testbench",
                "【工具】17. 高速連結與時脈量測：通道、眼圖、相位雜訊、抖動、迴路穩定度",
                "【工具】18. 唯讀拆解參考電路或 Netlist 的架構",
                "【工具】19. 查 SKILL 函式、PDK 元件 Pin／CDF，或匯出圖檔與 Netlist",
                "【工具】20. 開 noVNC 讓 AI 帶看或協助處理 Virtuoso 畫面",
            };
            string[] prompts =
            {
                "請載入 @virtuoso-control，全程唯讀、不開任何視窗，盤點目前的環境（{連線}）。這一則不需要建立進度檔：\r\n" +
                "1. 回報 Virtuoso 版本、工作目錄、Spectre 是否可用，並列出 <目標 Library> 內的 cell。\r\n" +
                "2. 唯一可寫入的 library 是 <可寫 Library>，其餘一律唯讀；請把它和 PDK library 的名稱寫進 AGENTS.md 的 Project Context。\r\n" +
                "3. ［選填：各電壓源的 normal／low／high，例如 VDD 1.00／0.90／1.10 V；有填就一併寫進 Project Context］\r\n" +
                "4. 用五行以內告訴我：環境是否就緒、你還需要我提供什麼。",

                "繼續上次的工作，不要從頭來，也不要重問已經記錄的事（{連線}）。\r\n" +
                "照指示裡 design-flow 區塊的 NEXT 做那一步；沒有這個區塊就執行 design_flow.py next（進度檔位置見 AGENTS.md 的 Project Context）。做完用 design_flow.py gate 記下證據。\r\n" +
                "設計上的取捨（尺寸、偏壓、選哪個通過點）請自己決定並寫下理由；只有動到既有 cell 或真的卡住要我選方案時才問我。\r\n" +
                "［選填：若有多顆設計，這次做哪個資料夾；或這次做到哪個階段就停］\r\n" +
                "最後用五行以內回報：目前階段、這次量到的數字、哪些還是 NOT RUN 或 ASSUMED、下一步、需要我決定的事（沒有就寫「無」）。",

                "這個資料夾有先前留下的腳本與結果，設計做到一半，請接手而不是重做（{連線}）。目標是 <Library>／<cell>。\r\n" +
                "1. 在 <工作資料夾，例如 work/cell名> 執行 design_flow.py init --cell <cell> 建立 design_state.md。\r\n" +
                "2. 重新唯讀檢查「現在實際存在」的 cell、測試平台、Maestro view 與結果檔，依序只關閉拿得出證據的 gate；第一個拿不出證據的 gate 就是下一步。\r\n" +
                "3. 比 design_state.md 舊的腳本與數字一律當舊資料：只查事實（cell 名稱、模型路徑），不沿用寫法與結論，也不要刪除。仍在使用的檔案請列進 design_state.md 的 Active files。\r\n" +
                "4. 規格：我給過的限值標 user，其餘標 ASSUMED 並列給我確認；不要自己訂了限值就回報 PASS。\r\n" +
                "5. 用五行以內回報現況、下一步，以及需要我決定的事。",

                "請幫我做一顆 <電路類型與用途>（{連線}）。可寫入的 Library：<可寫 Library>；cell 名稱：<cell>。\r\n" +
                "一定要達到的規格（硬限，含數字與單位）：<知道幾項寫幾項，例如頻寬、增益、功耗上限>。\r\n" +
                "越小或越大越好、但沒有硬限的：［選填：例如功耗越低越好］。衝突時可以先讓的：［選填］。\r\n" +
                "［選填：電源電壓、負載、偏好的元件類型］\r\n" +
                "照 AGENTS.md 的流程做，進度檔與腳本放在獨立子資料夾 work/<cell>（不要直接放在專案根目錄）：\r\n" +
                "1. 先唯讀盤點 library 與 PDK，再一次問完只有我能回答的事（最多 3 題，附選項與你的建議）；我沒給的限值由你提案並標 ASSUMED（沒有完全對應的電路卡片時，取最接近的方法並依這顆電路本身估算）。\r\n" +
                "2. 拓撲、元件、尺寸、偏壓由你決定並寫下理由，不必問我。每一關用第一個符合所有硬限的結果關閉；「越小越好」的指標留到最後的 S8 再改善，不要為它停在同一關。\r\n" +
                "3. 做到 ［選填：手算完成／基準模擬完成／全部 corners 驗收完成；不填就做到需要我決定為止］ 停下來，用五行以內回報。",

                "請修改既有的 <Library>／<cell>（測試平台 tb_<cell>；{連線}）。\r\n" +
                "要達成的改變：<例如把某個頻率改到多少、把功耗降到多少>。不能變差的規格：［選填］。可以放寬的規格：［選填：哪一項放寬到多少］。\r\n" +
                "修改方式：<原地修改，或另存成指定名稱>（不要自動長出 _v2、_v3）。\r\n" +
                "1. 先唯讀確認目前的電路與現有量測，更新 spec.json（我給的限值標 user），用 design_flow.py reopen 從受影響的第一關往下做。\r\n" +
                "2. 探索可以用 netlist 快掃，但回報的數字必須來自「寫回 cell 後重新匯出」的 netlist。\r\n" +
                "3. 第一個符合所有硬限的結果就關閉該關。連三次調整無效就照 AGENTS.md 的停止規則處理，不要繼續掃同一組參數。",

                "請把目前這顆設計的規格列給我確認，不要跑模擬、不要改電路（{連線}）：\r\n" +
                "1. 用一張表列出 spec.json 的每個限值：指標、限值與單位、條件、來源（user 或 ASSUMED）、目前量到的最差值（沒量過寫 NOT RUN）。\r\n" +
                "2. ASSUMED 的每一項給 2–3 個選項，你的建議放第一個並說明代價；限值取決於用途的，先問我用途。一次問完。\r\n" +
                "3. 我回答後：確認的列改成 user、更新 spec.json，用 design_flow.py gate S1.4 記錄；限值有變動就 reopen 受影響的第一關。\r\n" +
                "［選填：若有多顆設計，指定資料夾；或直接填：全部照你的建議／我要改某幾項限值／先不確認、繼續做（請 skip S1.4，之後不再問，回報註明「限值未經確認」）］",

                "請對 <Library>／<cell 或 tb_cell> 做唯讀健檢，不要改動任何東西（{連線}）。請載入 @virtuoso-design-sim 與 @virtuoso-control：\r\n" +
                "1. 盤點階層、PDK 元件類型與 bulk 接法、symbol 與 schematic 的 pin 是否一致；有 Maestro view 就用 maestro_corners.py --show 讀出 test、變數與 corners。\r\n" +
                "2. 用 export_view_image.py 匯出 schematic、symbol、測試平台的 PNG 並自己看過（重疊、壓字、標示不清）；有既有波形就用 wave_plot.py 出圖。\r\n" +
                "3. 依嚴重度條列發現的問題與建議修改，由我決定要不要改。",

                "請對 <Library>／<cell>（測試平台 tb_<cell>）做完整驗收（{連線}）。請載入 @analog-design-methodology 與 @virtuoso-design-sim：\r\n" +
                "1. Corners：先用 maestro_corners.py --show 看 Maestro 是否已有設定，有就照用；沒有就問我每個電壓源的 normal／low／high，用 netlist_tool.py pvt17 產生至少 17 個 corners，再用 maestro_corners.py 寫入 Maestro。\r\n" +
                "2. 每個 corner 的 log 都讀過才算數；結果用 results_to_csv.py 匯出成本機 CSV 交給 spec_check.py check，貼出最差條件的餘量表，並在關閉 S7.2 時把該 CSV 寫進 --evidence。\r\n" +
                "3. Mismatch／Monte Carlo：［選填：需要或不需要；不填由你依規格判斷並說明理由］，只用 classic spectre。\r\n" +
                "4. 回報結論與最差的 corner，並列出仍是 NOT RUN 的項目（例如 PEX、EM／IR）；對 ASSUMED 限值的 PASS 請另外標明。\r\n" +
                "5. 有 corner 不過：先回報是哪個指標、哪個 corner、差多少，不要直接動手改電路。",

                "請先停下手邊的工作，重新檢查實際狀態後再回答，不要憑記憶（{連線}）：\r\n" +
                "1. 你改的是哪一個 library／cell／測試平台？cell 裡現在的尺寸，和你回報的結果是不是同一版（結果是否來自該 cell 匯出的 netlist）？\r\n" +
                "2. DUT 有沒有照規範：只用 PDK 元件；電源、地、偏壓是 pin；訊號源與負載只在測試平台；動態節點有 lvsIgnore 寄生電容；symbol 與電路圖的 PNG 看過？\r\n" +
                "3. 有沒有 Maestro view？裡面的 test、輸出、規格、corners 是否齊全（maestro_corners.py --show）？\r\n" +
                "4. spec.json 的每個限值是誰訂的（user 或 ASSUMED）？有沒有對自己訂的限值回報 PASS？進度檔裡的規則例外（5e）與使用者決定（5f）是不是每一筆都經過我同意？\r\n" +
                "5. 執行 design_flow.py status，把查到的落差對應到 gate（需要就 reopen），列出補救的順序。先回報，等我說好再動手補。［選填：若有多顆設計，指定資料夾］",

                "請整理 <Library>／<cell> 的交付報告，不要再調整電路、不要補跑模擬（{連線}）：\r\n" +
                "1. 執行 design_flow.py status，列出每一關的證據；仍開著或 NOT RUN 的關卡照實列出。\r\n" +
                "2. 內容：DUT 與測試平台名稱、最終關鍵尺寸與偏壓、各指標的最差條件與餘量（來自 spec_check.py check）、基準版到定案版的變化、結果檔位置（history、CSV）。\r\n" +
                "3. 分開列出四類：我做過的取捨決定（5f）、對 ASSUMED 限值的 PASS、規則例外（5e）、沒有驗證的項目（例如 PEX、EM／IR、mismatch）。\r\n" +
                "4. 最後列出需要我決定的事。部分通過就寫部分通過，不要寫成 signoff。［選填：報告另外存成哪個檔案］",

                "<Library>／<cell> 的 <指標> 不過，現象是 <例如相位裕度不足、偏壓進線性區、振鈴、眼圖閉合>（{連線}）。請載入 @analog-design-methodology 與 @virtuoso-design-sim：\r\n" +
                "1. 先證明量測可信：激勵有到 DUT 腳位、回流與負載正確、各點 log 無誤、op_table.py 的工作點合理；用 wave_plot.py 出圖並自己看過。\r\n" +
                "2. 依電路卡片的 debug table 找出控制該指標的元件（沒有對應的卡片就從這顆電路的 netlist 與工作點判斷），寫明「物理原因 → 改哪個量 → 預期方向 → 代價」，一次只改一項，每次嘗試用 design_flow.py log 記錄。\r\n" +
                "3. 一通過所有硬限就停手並關閉該關。連三次無效就停止微調，改列固定假設與選項後回報。",

                "請先停下來。這一回合不要寫新腳本，不要開新的掃描或模擬（{連線}）：\r\n" +
                "1. 執行 design_flow.py next，告訴我現在卡在哪一關、停了多久、這一關的關閉條件是什麼。\r\n" +
                "2. 手上已有的結果裡，有沒有符合這一關所有硬限的？有就用其中最好的一筆執行 design_flow.py gate 直接關閉該關。沒有硬限的指標（例如越省電越好）不是不關的理由，改善留到 S8。\r\n" +
                "3. 沒有任何結果通過：不要再試，給我 2–3 個選項，各附已經量到的代價（放寬哪個規格到多少／多花多少電流或面積／換成哪個拓撲）。\r\n" +
                "4. 用五行以內回報你做了上面哪一件。［選填：若有多顆設計，指定資料夾］",

                "目前卡在 <指標，或你回報的「做不到」結論>。請不要再掃同一組參數，照 AGENTS.md 的停止規則處理（{連線}）：\r\n" +
                "1. 在 design_state.md 列出你一直固定不動的假設：元件類型與 L、finger 尺寸、偏壓方式（電流定義或電壓定義）、負載的定義、電源與 headroom、拓撲、該指標的量測定義、寄生估計。\r\n" +
                "2. 用計算器估這個指標在此製程的上限（例如 analog_calc.py ftlimit、dcpath），判斷是「製程的極限」還是「某個假設的極限」；先動代價最小的假設，只跑一次模擬確認。\r\n" +
                "3. 重讀電路卡片的 debug table 與「何時該換拓撲」。\r\n" +
                "4. 還是不行，才給我 2–3 個選項，各附實測代價：放寬哪個規格到多少、多花多少電流或面積、換成哪個拓撲。［選填：我可以接受的讓步，例如電流最高可到多少］",

                "針對目前卡住的關卡，我的決定是：<選哪個方案、哪個規格改到多少、多給多少電流／面積，或直接接受目前結果往下走>（{連線}）。\r\n" +
                "1. 依我的決定對應處理：在這一關換方向再試 → 執行 design_flow.py decide --user 記進 5f 解鎖（每關最多 2 次）；改了規格限值或要改拓撲 → 更新 spec.json（標 user）並 reopen 受影響的第一關；接受目前未達標的實測值直接往下走 → 更新限值後 gate，或在 skip 理由寫明失敗數值並報「FAIL（使用者接受）」，不要寫成沒跑過的 NOT RUN。\r\n" +
                "2. 照這個決定往下做；一通過所有硬限就關閉該關，用五行以內回報結果。［選填：若有多顆設計，指定資料夾］",

                "請替這個 PDK 建立 gm/ID 查表，全程背景執行，不寫入 PDK library（{連線}）。請載入 @analog-design-methodology 與 @virtuoso-design-sim：\r\n" +
                "1. 元件：<NMOS 與 PMOS 的實際元件名；不確定就寫「不確定」，由你先唯讀列出讓我選>；供電 <VDD>；溫度 27 °C。\r\n" +
                "2. 模型檔與 section 從 <可寫 Library> 內任一測試平台匯出的 netlist 取得，取不到再問我。\r\n" +
                "3. L 取最小 L 的 1、2、3、4、6、10 倍（製程限制 L 格點就加 --allow-partial）；用 gmid_lut.py 產生 netlist、以 classic spectre 跑完並建表，把表的位置與條件記進 design_state.md。",

                "請在 <可寫 Library> 建立 Verilog-A 行為模型 <cell>、它的 symbol，以及獨立測試平台 tb_<cell>（{連線}）。請載入 @virtuoso-design-sim。\r\n" +
                "功能與參數：<例如幾階幾零點的濾波器、相位域模型、控制邏輯>。\r\n" +
                "完成條件：語法與 Check & Save 零錯誤；用 export_view_image.py 匯出 symbol 與測試平台的 PNG 並自己看過；跑一次模擬，用 wave_plot.py 出圖，證明行為符合上面的描述。",

                "請對 <目標：cell、區塊名稱或 .s4p 路徑> 做 <通道分析／眼圖／相位雜訊與抖動／迴路穩定度> 量測（{連線}）。請載入 @analog-design-methodology（先讀 link architecture 與對應的卡片）與 @virtuoso-design-sim：\r\n" +
                "1. 沒給的條件（資料率、負載、參考時脈、遮罩）先提案並標 ASSUMED 讓我確認。\r\n" +
                "2. 預算與估算用 serdes_calc.py、analog_calc.py；波形、眼圖、頻譜用 wave_plot.py 直接由結果檔出圖並自己看過。\r\n" +
                "3. 回報時把通道、單一區塊、整體連結分開講；眼圖張開不等於 BER 達標，迴路增益不等於閉迴路增益；沒量的項目標 NOT RUN。",

                "請載入 @serdes-circuit-anatomy，唯讀拆解 <參考 Library／cell 或 netlist 路徑> 的電晶體級架構，不修改任何檔案（{連線}）：\r\n" +
                "1. 用 netlist_anatomy.py 的 tree、show、roles、constraints、count 找出輸入對、電流鏡、cascode、開關與 bulk 接法（由 cell 組成的方塊加 --flatten）。\r\n" +
                "2. 工具列為沒有標示或沒有配對的元件，請自己依連線判斷並說明；追訊號與電流的路徑，不要只看網名猜極性。需要看圖就用 export_view_image.py 匯出 PNG。\r\n" +
                "3. 整理每顆關鍵元件的角色、關鍵節點、控制碼的作用，並分清楚「實際看到的連線」與「待模擬驗證的推論」。",

                "請載入 @virtuoso-control，唯讀查詢，不修改任何 cell（{連線}）。只留下需要的那一行：\r\n" +
                "• SKILL 函式：用 skill-find／skill-info 查 <函式或功能關鍵字> 的正確語法與回傳值。\r\n" +
                "• PDK 元件：用 inspect_cell_info.py --sizing 查 <PDK Library>／<元件名> 的實際 pin 與可編輯的 CDF 參數。\r\n" +
                "• 匯出：把 <Library>／<cell> 用 export_view_image.py 匯出 PNG，或匯出 Spectre netlist 到工作資料夾。",

                "請載入 @virtuoso-control 與 @virtuoso-design-sim，開 noVNC 讓我看 Virtuoso 的畫面：\r\n" +
                "1. VNC 位址看 AGENTS.md 的 Project Context；沒有就問我「主機:通道」並記下來。不要問、也不要記密碼，我自己在畫面上輸入。\r\n" +
                "2. 用 setup_vnc.py --ensure 啟動，在內建瀏覽器開啟連線畫面。\r\n" +
                "3. 登入後一律以唯讀方式幫我 <展示、尋找或排查：例如 Maestro Results 分頁、某個功能、不明的彈窗>；遇到來源不明的對話框先告訴我，不要自己關。",
            };

            // The connection chosen in the main window is filled in dynamically; the unsuffixed one must not become "-p default".
            string[] templates = (string[])prompts.Clone();
            Func<string> connLabel = delegate
            {
                string pk = SelectedProfileKey();
                return IsDefaultProfile(pk) ? "預設連線（指令不帶 -p）" : "具名連線 " + pk + "（每個指令都帶 -p " + pk + "）";
            };
            string lastConn = connLabel();
            for (int i = 0; i < prompts.Length; i++) prompts[i] = prompts[i].Replace("{連線}", lastConn);

            Label lblPick = MakeCardTitle("選擇情境，修改 <...> 後複製貼到 OpenCode", 16, 56, 430);
            Button btnReset = MakeButton("還原預設", 460, 52, 86, 28);
            btnReset.Anchor = AnchorStyles.Top | AnchorStyles.Right;
            Button btnCopy = MakeButton("複製這則起手式", 554, 52, 130, 28);
            btnCopy.BackColor = Color.FromArgb(36, 92, 68);
            btnCopy.ForeColor = Color.White;
            btnCopy.Anchor = AnchorStyles.Top | AnchorStyles.Right;

            ComboBox cmbPrompt = new ComboBox();
            cmbPrompt.DropDownStyle = ComboBoxStyle.DropDownList;
            cmbPrompt.BackColor = Color.FromArgb(46, 46, 52);
            cmbPrompt.ForeColor = Color.White;
            cmbPrompt.FlatStyle = FlatStyle.Flat;
            cmbPrompt.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
            cmbPrompt.SetBounds(16, 84, 668, 26);
            cmbPrompt.Items.AddRange(titles);
            cmbPrompt.MaxDropDownItems = titles.Length;

            TextBox txtPrompt = new TextBox();
            txtPrompt.Multiline = true;
            txtPrompt.WordWrap = true;
            txtPrompt.AcceptsReturn = true;
            txtPrompt.ScrollBars = ScrollBars.Vertical;
            txtPrompt.BackColor = Color.FromArgb(22, 22, 26);
            txtPrompt.ForeColor = Color.FromArgb(228, 232, 238);
            txtPrompt.BorderStyle = BorderStyle.FixedSingle;
            txtPrompt.Font = new Font("Microsoft JhengHei UI", 9.5f);
            txtPrompt.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
            txtPrompt.SetBounds(16, 116, 668, 232);

            int shown = -1;
            Action syncConn = delegate
            {
                string nowConn = connLabel();
                if (nowConn == lastConn) return;
                for (int i = 0; i < prompts.Length; i++) prompts[i] = prompts[i].Replace(lastConn, nowConn);
                txtPrompt.Text = txtPrompt.Text.Replace(lastConn, nowConn);
                lastConn = nowConn;
            };
            dlg.Activated += delegate { syncConn(); };
            cmbPrompt.SelectedIndexChanged += delegate
            {
                syncConn();
                if (shown >= 0) prompts[shown] = txtPrompt.Text;      // keep what the user already filled in
                shown = cmbPrompt.SelectedIndex;
                txtPrompt.Text = shown >= 0 ? prompts[shown] : "";
                lblCopyFeedback.Text = "";
            };
            cmbPrompt.SelectedIndex = 0;
            btnReset.Click += delegate
            {
                if (shown < 0) return;
                lastConn = connLabel();
                prompts[shown] = templates[shown].Replace("{連線}", lastConn);
                txtPrompt.Text = prompts[shown];
                lblCopyFeedback.Text = "已還原這則範本";
            };
            btnCopy.Click += delegate
            {
                syncConn();
                if (string.IsNullOrWhiteSpace(txtPrompt.Text)) return;
                try { Clipboard.SetText(txtPrompt.Text); }
                catch (ExternalException)
                {
                    lblCopyFeedback.Text = "剪貼簿被其他程式佔用，請再按一次";
                    return;
                }
                string outsideOptional = Regex.Replace(txtPrompt.Text, "［選填[^］]*］", "");
                bool unfilled = Regex.IsMatch(outsideOptional, "<[^<>\r\n]+>");
                lblCopyFeedback.Text = unfilled ? "已複製；還有 <...> 沒填" : "✅ 已複製到剪貼簿";
                Log("[已複製 AI 起手式：" + titles[cmbPrompt.SelectedIndex] + "]");
            };

            Label lblTips = MakeCardTitle("怎麼選、怎麼填，以及平常可以怎麼跟 AI 說", 16, 360, 668);
            TextBox txtTips = new TextBox();
            txtTips.Multiline = true;
            txtTips.ReadOnly = true;
            txtTips.WordWrap = true;
            txtTips.ScrollBars = ScrollBars.Vertical;
            txtTips.BackColor = Color.FromArgb(22, 22, 26);
            txtTips.ForeColor = Color.FromArgb(216, 220, 228);
            txtTips.BorderStyle = BorderStyle.FixedSingle;
            txtTips.Font = new Font("Microsoft JhengHei UI", 9.5f);
            txtTips.Anchor = AnchorStyles.Top | AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            txtTips.SetBounds(16, 386, 668, 246);
            txtTips.Text =
                "• 怎麼選：第一次用 → 1；隔天回來、換新對話或換模型 → 2；資料夾裡已有舊東西 → 3；做新電路 → 4；改既有電路 → 5；AI 問你規格，或回報裡出現 ASSUMED → 6；只想檢查 → 7；要驗收 → 8；想確認 AI 到底做了什麼 → 9；要收尾 → 10；指標不過 → 11；AI 一直繞圈 → 12；AI 說做不到 → 13；AI 給了選項、你要做決定解鎖 → 14。\r\n\r\n" +
                "• 怎麼填：<...> 一定要換成你的內容（標題寫「可直接複製」的 2、6、9、12 不用填）；不確定就直接寫「不確定」，AI 會先自己查，查不到才問你。［選填：…］可以原樣留著，AI 會提案並標成 ASSUMED 等你確認。\r\n\r\n" +
                "• 平常只要說短句，AGENTS.md 已經寫好每一句對應的動作：「繼續」「現在狀況」「夠了，往下走」「規格照你的建議」「選方案 2，繼續」「電流可以提高到 5 mA，繼續」「停」。起手式只用在需要一次交代清楚的時刻。\r\n\r\n" +
                "• 規格是你的：你給的限值標 user，AI 提案的標 ASSUMED。一定要達到的寫成有數字的硬限；只是「越小越好」的不要寫成硬限，AI 會用第一個通過的點往下做，到最後階段（S8）才回頭改善。不想逐項確認也可以直接說「先不確認，繼續做」，AI 不會再問，但回報會註明限值未經確認。\r\n\r\n" +
                "• 進度不靠 AI 的記憶：每顆設計記在自己子資料夾的 design_state.md（同工作區有多顆設計時，預設顯示最近修改的那顆；訊息裡點名資料夾後，該段對話就會鎖定它）。「安裝 OpenCode Skills」可勾選一併裝上設計流程掛鉤（要停用刪掉 plugins\\design-flow\\ 即可）。\r\n\r\n" +
                "• AI 繞圈時：同一關停太久，掛鉤會先要求 AI 照清單決定（STALLED），再久就只准它關閉、跳過或問你（STOP），並擋下新腳本。它還是停不下來 → 用 12；AI 說「做不到」→ 用 13；你選好方案要解鎖繼續做 → 用 14（每關最多 decide 2 次，紀錄留在進度檔 5f，用 9 可稽核）。\r\n\r\n" +
                "• 看懂 AI 的回報：PASS／FAIL 只來自 spec_check；NOT RUN 是沒跑；INVALID 是量測不可信；只跑 nominal 不算驗收（至少 17 個 corners）；對 ASSUMED 限值的 PASS 還不算通過。\r\n\r\n" +
                "• 預設全程背景執行、不搶你的 Virtuoso 視窗：電路圖與波形都以 PNG 檢查；要 AI 現場帶看畫面才用 20（它不會問、也不會記密碼）。\r\n\r\n" +
                "• 更新 Skills 或 AGENTS.md 後，在 OpenCode 輸入 /reload。下方按鈕可在工作目錄建立 AGENTS.md；已填寫的 Project Context 會自動保留。";
            txtTips.SelectionStart = 0;
            txtTips.SelectionLength = 0;

            Button btnMakeAgentsHere = MakeButton("順便在工作目錄建立 AGENTS.md", 16, 644, 246, 32);
            btnMakeAgentsHere.ForeColor = Color.FromArgb(185, 225, 195);
            btnMakeAgentsHere.Anchor = AnchorStyles.Bottom | AnchorStyles.Left;
            btnMakeAgentsHere.Click += delegate { OnCreateAgentsMd(); };

            Button btnClose = MakeButton("關閉", 584, 644, 100, 32);
            btnClose.Anchor = AnchorStyles.Bottom | AnchorStyles.Right;
            btnClose.Click += delegate { dlg.Close(); };

            dlg.Controls.AddRange(new Control[]
            {
                lblIntro,
                lblPick, btnReset, btnCopy, cmbPrompt, txtPrompt,

                lblTips, txtTips,
                btnMakeAgentsHere, lblCopyFeedback, btnClose
            });
            dlg.CancelButton = btnClose;
            DpiScale.Apply(dlg);

            try
            {
                Rectangle work = Screen.FromControl(this).WorkingArea;
                int x = (Right + 10 + dlg.Width <= work.Right) ? (Right + 10) : Math.Max(work.Left, Left + 24);
                int y = Math.Min(Math.Max(work.Top, Top), Math.Max(work.Top, work.Bottom - dlg.Height));
                dlg.Location = new Point(x, y);
            }
            catch { }

            dlg.FormClosed += delegate { aiPromptForm = null; };
            aiPromptForm = dlg;
            dlg.Show(this);
        }

        private void ShowHelp()
        {
            if (helpForm != null && !helpForm.IsDisposed)
            {
                if (helpForm.WindowState == FormWindowState.Minimized)
                    helpForm.WindowState = FormWindowState.Normal;
                helpForm.Activate();
                return;
            }

            Form dlg = new Form();
            dlg.Text = "Virtuoso Bridge 控制台 — 詳細使用說明";
            dlg.ClientSize = new Size(660, 580);
            dlg.FormBorderStyle = FormBorderStyle.Sizable;
            dlg.MinimumSize = new Size(460, 380);
            dlg.MaximizeBox = false;
            dlg.MinimizeBox = true;
            dlg.StartPosition = FormStartPosition.Manual;
            dlg.BackColor = Color.FromArgb(28, 28, 32);
            dlg.ForeColor = Color.Gainsboro;
            dlg.Font = new Font("Microsoft JhengHei UI", 9.5f);

            TextBox box = new TextBox();
            box.Multiline = true;
            box.ReadOnly = true;
            box.ScrollBars = ScrollBars.Vertical;
            box.BackColor = Color.FromArgb(22, 22, 26);
            box.ForeColor = Color.FromArgb(228, 230, 236);
            box.BorderStyle = BorderStyle.FixedSingle;
            box.Font = new Font("Microsoft JhengHei UI", 9.5f);
            box.Anchor = AnchorStyles.Top | AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            box.SetBounds(16, 16, 628, 508);
            string sep = "==============================================";
            box.Text =
                "【首次安裝四步驟（只要做一次）】\r\n" +
                "  0. 開啟控制台時會自動檢查 OpenSSH 與 Python 3.9+；如有缺少請點右上角「檢查並自動安裝缺漏工具」。\r\n" +
                "  1. 在第 1 區填入遠端 IP 或主機名稱、SSH Port、帳號；首次使用才輸入 SSH 密碼（只用於一次性上傳公鑰，不儲存）。\r\n" +
                "  2. 點「設定金鑰並上傳公鑰」（已有免密碼者點「測試免密碼 SSH」確認即可）。\r\n" +
                "  3. 在第 2 區點「安裝 / 更新客戶端 & .env」→「▶ 啟動此連線 (start)」。\r\n" +
                "  4. 在第 3 區點「複製 load(...) 指令」，貼到「你自己的」VNC Virtuoso CIW 按 Enter，再回來點「測試 SKILL (eval 1+2)」看到回傳 \"3\" 與你的專案目錄即完成！\r\n\r\n" +
                sep + "\r\n" +
                "【同時連線多支 Virtuoso 的完整操作流程】\r\n" +
                sep + "\r\n\r\n" +
                "▶ 場景 A：同時開 2 支以上的 Virtuoso，各自保持連線、互不搶占（推薦）\r\n" +
                "  1. 先用 default 連好第 1 支 Virtuoso（貼入 .../virtuoso_bridge/virtuoso_setup.il）。\r\n" +
                "  2. 點第 2 區「＋ 新增連線」，輸入代號（如 v2、ctle，限英數字與底線），控制台會自動避開已用 Port，分配一組獨立 Port（例如 遠端:65250 ↔ 本機:65251）。\r\n" +
                "     （若第 2 支 Virtuoso 在不同伺服器或不同帳號，先改第 1 區 IP/帳號再按新增即可）\r\n" +
                "  3. 下拉選單切到 v2 → 點「▶ 啟動此連線 (start)」，第 3 區會產生專屬的 load(\".../virtuoso_bridge_v2/virtuoso_setup.il\")。\r\n" +
                "  4. 複製並貼進「第 2 支」Virtuoso CIW 按 Enter，兩支就同時在線了！\r\n" +
                "  5. 切換下拉選單即可各自「檢查狀態」、「測試 SKILL」或「■ 中斷此連線」。\r\n" +
                "  6. 想讓 OpenCode 改控哪一支：選好後按「設為預設」（出現 [預設] 標記），OpenCode 下一條指令就會自動切換到該支 Virtuoso！\r\n" +
                "  7. 用不到時可選中該連線點「刪除連線」清掉通道與設定（default 不可刪除）。\r\n\r\n" +
                "▶ 場景 B：只用同一條連線（例如 default）想從 A 視窗改連 B 視窗\r\n" +
                "  1. 點第 3 區「複製 RBStop()」，貼到「原本那支 A 視窗」的 Virtuoso CIW 按 Enter。\r\n" +
                "  2. 再把 load(...) 貼到「新那支 B 視窗」的 Virtuoso CIW 按 Enter 即可。\r\n\r\n" +
                sep + "\r\n" +
                "【第 2 區：各按鈕功能一覽】\r\n" +
                sep + "\r\n\r\n" +
                "1. 安裝 / 更新客戶端 & .env   [首次必按]\r\n" +
                "   • 自動下載 virtuoso-bridge-lite（若無）、建立本機 .venv 虛擬環境、安裝所需套件，並更新目前選中連線在 %USERPROFILE%\\.virtuoso-bridge\\.env 的主機/帳號。\r\n\r\n" +
                "2. ▶ 啟動此連線 (start)   [日常連線按這個]\r\n" +
                "   • 將約 110 KB 橋接程式送到伺服器 /tmp，在背景開啟該連線專屬的 SSH 通道，並把產生的 load(...) 指令填入第 3 區。\r\n\r\n" +
                "3. ■ 中斷此連線 (stop)\r\n" +
                "   • 關閉目前選中這條連線的本機背景 SSH 通道（不影響其他連線，也不會關掉遠端 Virtuoso）。\r\n\r\n" +
                "4. 安裝 OpenCode Skills   [有使用 OpenCode 才需要]\r\n" +
                "   • 按「是」：裝到控制台所在資料夾 (.opencode\\skills\\)，僅限 OpenCode 開啟「這個相同資料夾」時生效。\r\n" +
                "   • 按「否」（推薦）：裝到 OpenCode 全域目錄 (~\\.config\\opencode\\skills\\)，開任何資料夾都能吃到。\r\n\r\n" +
                "5. 檢查狀態 (status) / 6. 完整健檢 (doctor) / 7. 測試 SKILL (eval 1+2)\r\n" +
                "   • 全都針對下拉選單「目前選中的那條連線」執行檢查與測試。\r\n\r\n" +
                sep + "\r\n" +
                "【第 3 區：load(...) 每次都要貼嗎？】\r\n" +
                sep + "\r\n\r\n" +
                "• 不用！只要那支 Virtuoso 還開著，貼過一次就一直有效；本機重開機或按「▶ 啟動此連線」即可接回，不用重貼。只有「關掉重開 Virtuoso」或「伺服器重開清空 /tmp」時才要重貼。\r\n\r\n" +
                sep + "\r\n" +
                "【如何讓「全新的 OpenCode 對話框」吃到 Skill？】\r\n" +
                sep + "\r\n\r\n" +
                "1. 點「安裝 OpenCode Skills」→ 明確選「安裝到此專案」或「安裝到使用者全域」。\r\n" +
                "2. 若控制台放在特定專案資料夾，可點右上角「建立 AGENTS.md」產生專案級規範範本。\r\n" +
                "3. 在 OpenCode 對話框輸入 /reload（或開新對話），並可點右上角「AI 對話起手式」複製推薦的第一句話。\r\n" +
                "4. 註：@ 下拉選單主要是選檔案/子代理，若顯示「沒有符合的項目」屬正常，直接送出「@virtuoso-control 幫我操作 Virtuoso」或直接用中文說就會自動觸發！";
            box.SelectionStart = 0;
            box.SelectionLength = 0;

            Button btnClose = MakeButton("關閉", 544, 534, 100, 32);
            btnClose.Anchor = AnchorStyles.Bottom | AnchorStyles.Right;
            btnClose.Click += delegate { dlg.Close(); };

            dlg.Controls.AddRange(new Control[] { box, btnClose });
            dlg.CancelButton = btnClose;
            DpiScale.Apply(dlg);

            try
            {
                Rectangle work = Screen.FromControl(this).WorkingArea;
                int x = (Right + 10 + dlg.Width <= work.Right) ? (Right + 10) : Math.Max(work.Left, Left + 36);
                int y = Math.Min(Math.Max(work.Top, Top), Math.Max(work.Top, work.Bottom - dlg.Height));
                dlg.Location = new Point(x, y);
            }
            catch { }

            dlg.FormClosed += delegate { helpForm = null; };
            helpForm = dlg;
            dlg.Show(this);
        }
    }
}
