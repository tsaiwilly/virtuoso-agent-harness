param([Parameter(Mandatory = $true)][string]$Candidate)
$ErrorActionPreference = 'Stop'
$exe = (Resolve-Path -LiteralPath $Candidate).Path
$scratch = Join-Path ([IO.Path]::GetTempPath()) ('opencode\vb-safety-' + [guid]::NewGuid().ToString('N').Substring(0,12))
$null = New-Item -ItemType Directory -Path $scratch -Force

Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Linq;

public static class ConsoleSafetyCheck
{
    private static Type form;
    private static object Call(string name, params object[] args)
    {
        try { return form.GetMethod(name, BindingFlags.Static | BindingFlags.NonPublic).Invoke(null, args); }
        catch (TargetInvocationException ex) { throw ex.InnerException; }
    }
    private static void Check(bool ok, string message)
    {
        if (!ok) throw new InvalidOperationException(message);
    }
    private static readonly string[] Ids = {
        "analog-design-methodology", "serdes-circuit-anatomy", "virtuoso-design-sim",
        "virtuoso-control", "virtuoso-bridge-setup", "vnc-connect"
    };
    private static string Seed(string scratch, string name)
    {
        string root = Path.Combine(scratch, name, "skills");
        foreach (string id in Ids)
        {
            string dir = Path.Combine(root, id);
            Directory.CreateDirectory(dir);
            File.WriteAllText(Path.Combine(dir, "legacy.txt"), id);
        }
        return root;
    }
    private static void CheckLegacy(string root)
    {
        foreach (string id in Ids)
            Check(File.ReadAllText(Path.Combine(root, id, "legacy.txt")) == id, "Legacy file not restored: " + id);
    }
    private static void CheckJournal(string root, IOException error)
    {
        string dir = Path.Combine(Path.GetDirectoryName(root), ".skill-backups");
        string journal = Directory.GetFiles(dir, "INSTALL_LOG.txt", SearchOption.AllDirectories).Single();
        Check(error.Message.Contains(Path.GetDirectoryName(journal)) && error.InnerException != null,
            "Backup path, journal or original exception missing");
    }
    public static void Run(string exe, string scratch)
    {
        form = Assembly.LoadFile(exe).GetType("VirtuosoBridgeTool.MainForm", true);
        string original = "# Keep unchanged\r\nVB_REMOTE_HOST=old.example.com\r\nVB_REMOTE_USER=old\r\n" +
            "VB_REMOTE_HOST_B=second.example.com\r\nVB_REMOTE_USER_B=designer\r\nVB_PROFILE=B\r\nVB_LOCAL_PORT=65040\r\n";
        string after = (string)Call("UpdateConnectionEnv", original, "(default)", "new.example.com", "new");
        Check(after == original.Replace("HOST=old.example.com", "HOST=new.example.com").Replace("USER=old", "USER=new"), "A1 changed unrelated lines");
        string path = Path.Combine(scratch, ".env");
        File.WriteAllText(path, original);
        string backup = (string)Call("WriteAtomicTextWithBackup", path, after);
        Check(File.ReadAllText(backup) == original && File.ReadAllText(path) == after, "A1 backup or result mismatch");
        Console.WriteLine("A1_OK only the two default keys changed, backup exact");

        string agents = Path.Combine(scratch, "AGENTS.md");
        File.WriteAllBytes(agents, new byte[] { 0xef, 0xbb, 0xbf, 0x41, 0x0a });
        byte[] agentsBefore = File.ReadAllBytes(agents);
        backup = (string)Call("WriteAgentsTemplate", agents);
        Check(File.ReadAllBytes(backup).SequenceEqual(agentsBefore) && File.ReadAllText(agents).Contains("@analog-design-methodology"),
            "A6 backup or generated template mismatch");
        Console.WriteLine("A6_OK atomically replaced AGENTS.md and saved exact backup");

        string filled = "# Old guide\r\nold rule that is not merged\r\n\r\n## Project Context (old heading)\r\n" +
            "- Target / Writable Library: `my_lib`\r\n- Primary PDK Library: `<ask user or inspect ddGetLibList()>`\r\n" +
            "- Testbench Supply Rails (`Source Name | normal_V | low_V | high_V`; or `Follow Maestro`):\r\n  - `VDD | 1.00V | 0.90V | 1.10V`\r\n";
        File.WriteAllText(agents, filled);
        backup = (string)Call("WriteAgentsTemplate", agents);
        string merged = File.ReadAllText(agents);
        Check(File.ReadAllText(backup) == filled, "A6b backup mismatch");
        Check(merged.Contains("## 1. Every turn") && !merged.Contains("old rule that is not merged") && !merged.Contains("(old heading)"),
            "A6b rules were not replaced by the template");
        Check(merged.Contains("- Target / Writable Library: `my_lib`") && merged.Contains("  - `VDD | 1.00V | 0.90V | 1.10V`"),
            "A6b filled Project Context was lost");
        Check(merged.Contains("- Design state file(s)") && merged.Split(new[] { "## Project Context" }, StringSplitOptions.None).Length == 2
            && merged.Split(new[] { "- Target / Writable Library" }, StringSplitOptions.None).Length == 2,
            "A6b new template field missing or section duplicated");
        Console.WriteLine("A6B_OK filled Project Context carried into the new template, new fields appended");

        string envArg = " --env \"C:\\review fixture\\.env\"";
        string saved = Environment.GetEnvironmentVariable("VB_PROFILE");
        try
        {
            foreach (string ambient in new[] { null, "fixture_B" })
            {
                Environment.SetEnvironmentVariable("VB_PROFILE", ambient);
                foreach (string selected in new[] { "(default)", "fixture_A" })
                {
                    bool isDefault = selected == "(default)";
                    string expected = isDefault ? "status" + envArg : "status -p \"fixture_A\"" + envArg;
                    Check((string)Call("BridgeProfileArguments", "status", selected, envArg) == expected, "Wrong profile arguments");
                    var clear = (Dictionary<string, string>)Call("BridgeChildEnvironment", selected);
                    Check(clear["VB_PROFILE"] == null && clear[isDefault ? "VB_REMOTE_HOST" : "VB_REMOTE_HOST_fixture_A"] == null,
                        "Inherited profile/endpoint was not cleared");
                }
            }
        }
        finally { Environment.SetEnvironmentVariable("VB_PROFILE", saved); }
        Console.WriteLine("A2_ARGS_OK four selected/inherited profile combinations");

        string overlap = "VB_REMOTE_HOST_A_B=one.example.com\r\nVB_REMOTE_USER_A_B=one\r\nVB_REMOTE_PORT_A_B=65020\r\nVB_LOCAL_PORT_A_B=65021\r\n";
        string twoProfiles = overlap + "# profile: B\r\nVB_REMOTE_HOST_B=two.example.com\r\nVB_PROFILE=\"B\" # selected\r\n";
        Check((string)Call("RemoveProfileEnv", twoProfiles, "B") == overlap, "A9 deleted another profile");
        Console.WriteLine("A9_OK suffix overlap and quoted default safely handled");

        Check((string)Call("SshHostCheck", new Version(7, 5)) == "yes" && (string)Call("SshHostCheck", new Version(7, 6)) == "accept-new",
            "Unexpected host-check policy");
        Check((string)Call("SshPubkeyOption", new Version(8, 4)) == "PubkeyAcceptedKeyTypes" &&
            (string)Call("SshPubkeyOption", new Version(8, 5)) == "PubkeyAcceptedAlgorithms", "Unexpected OpenSSH keyword");
        string config = "Host old.example.com\r\n    IdentityFile ~/.ssh/id_rsa\r\nHost *\r\n    ServerAliveInterval 10\r\n";
        string compatible = (string)Call("UpdateSshHostConfig", config, "old.example.com", 2202, "designer", "~/.ssh/id_rsa", new Version(8, 0));
        Check(compatible.Contains("Port 2202") && compatible.Contains("PubkeyAcceptedKeyTypes +ssh-rsa") &&
            compatible.EndsWith("Host *\r\n    ServerAliveInterval 10\r\n") && !compatible.Contains("StrictHostKeyChecking no"), "Host block changed unrelated hosts or weakened verification");
        Console.WriteLine("A4_B1_B2_OK host verification policy, old/new keywords and port scoping");

        string locked = Seed(scratch, "locked");
        int moves = 0;
        Action<string, string> moveLocked = delegate(string from, string to) { moves++; Directory.Move(from, to); };
        using (FileStream handle = File.Open(Path.Combine(locked, Ids[2], "legacy.txt"), FileMode.Open, FileAccess.Read, FileShare.None))
        {
            bool blocked = false;
            try { Call("InstallSkillBundleCore", locked, moveLocked, (Action<string>)delegate { }); }
            catch (IOException ex) { blocked = true; CheckJournal(locked, ex); }
            Check(blocked && moves >= 5, "locked-file case did not exercise rollback");
        }
        CheckLegacy(locked);
        Console.WriteLine("A7_LOCK_OK real exclusive file, prior folders restored");

        string injected = Seed(scratch, "injected");
        int incoming = 0;
        Action<string, string> moveInjected = delegate(string from, string to)
        {
            if (Path.GetFileName(Path.GetDirectoryName(from)).StartsWith(".skill-stage-", StringComparison.Ordinal) && ++incoming == 4)
                throw new IOException("fixture: fourth incoming move");
            Directory.Move(from, to);
        };
        bool injectedFailure = false;
        try { Call("InstallSkillBundleCore", injected, moveInjected, (Action<string>)delegate { }); }
        catch (IOException ex)
        {
            injectedFailure = ex.InnerException != null && ex.InnerException.Message == "fixture: fourth incoming move";
            CheckJournal(injected, ex);
        }
        Check(injectedFailure, "A7 injected failure not preserved");
        CheckLegacy(injected);
        Console.WriteLine("A7_INCOMING_OK fourth incoming move failed, all six previous folders restored");

        string concurrent = Seed(scratch, "concurrent");
        string clean = Path.Combine(scratch, "clean", "skills");
        Call("InstallSkillBundle", clean);
        Exception first = null, second = null;
        var go = new ManualResetEvent(false);
        Thread a = new Thread(delegate() { go.WaitOne(); try { Call("InstallSkillBundle", concurrent); } catch (Exception ex) { first = ex; } });
        Thread b = new Thread(delegate() { go.WaitOne(); try { Call("InstallSkillBundle", concurrent); } catch (Exception ex) { second = ex; } });
        a.Start(); b.Start(); go.Set();
        Check(a.Join(35000) && b.Join(35000) && first == null && second == null, "A7 concurrent installation failed: " + first + " / " + second);
        string[] fromClean = Directory.GetFiles(clean, "*", SearchOption.AllDirectories);
        Check(Directory.GetFiles(concurrent, "*", SearchOption.AllDirectories).Length == fromClean.Length, "Concurrent install inventory mismatch");
        foreach (string file in fromClean)
            Check(File.ReadAllBytes(file).SequenceEqual(File.ReadAllBytes(Path.Combine(concurrent, file.Substring(clean.Length + 1)))),
                "Concurrent install contents mismatch: " + Path.GetFileName(file));
        Console.WriteLine("A7_CONCURRENT_OK two overlapping calls, final bytes equal to clean install");

        string hookSource = Path.Combine(clean, "virtuoso-bridge-setup", "opencode-plugin", "design-flow", "index.ts");
        string hook = Path.Combine(scratch, "clean", "plugins", "design-flow", "index.ts");
        Check((string)Call("InstallTurnHook", clean) == hook && File.ReadAllBytes(hook).SequenceEqual(File.ReadAllBytes(hookSource)),
            "A8 turn hook not installed beside the skills folder");
        File.WriteAllText(hook, "// an older copy");
        Call("InstallTurnHook", clean);
        Check(File.ReadAllBytes(hook).SequenceEqual(File.ReadAllBytes(hookSource)) && Directory.GetFiles(Path.GetDirectoryName(hook)).Length == 1,
            "A8 turn hook not replaced cleanly");
        Console.WriteLine("A8_OK turn hook installed to plugins/design-flow beside skills, older copy replaced, no leftover file");
    }
}
'@
[ConsoleSafetyCheck]::Run($exe, $scratch)
