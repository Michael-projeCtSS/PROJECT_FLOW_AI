// ProjectFlow AI — Windows launcher (Sprint 10 / ETAP C). Author: Michał Gomółka.
// Starts the bundled runtime in LOCAL mode, waits for real readiness (/healthz with THIS installation's identity), opens
// the default browser, stops the instance with the control token from runtime.json, never stops a foreign process.
// C# 5 syntax (builds with the .NET Framework compiler shipped with Windows and with Roslyn).
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

namespace ProjectFlow
{
    public static class Paths
    {
        public static string InstallDir { get { return AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\'); } }
        public static string Python { get { return Path.Combine(InstallDir, "runtime", "python.exe"); } }
        public static string SettingsFile
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "ProjectFlowAI", "launcher.ini"); }
        }
        public static string DefaultData
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ProjectFlowAI"); }
        }
        public static string DemoData
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ProjectFlowAI-Demo"); }
        }
    }

    public static class Json
    {
        public static string Str(string json, string key)
        {
            Match m = Regex.Match(json ?? "", "\"" + Regex.Escape(key) + "\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"");
            return m.Success ? Regex.Unescape(m.Groups[1].Value) : null;
        }
        public static int Int(string json, string key)
        {
            Match m = Regex.Match(json ?? "", "\"" + Regex.Escape(key) + "\"\\s*:\\s*(\\d+)");
            return m.Success ? int.Parse(m.Groups[1].Value) : 0;
        }
    }

    // The long-running application server is started with CreateProcess and an EXPLICIT list of inheritable handles: its
    // standard input is NUL and its output goes straight to logs\server-console.log. Found in the installer test: with
    // System.Diagnostics.Process (bInheritHandles=TRUE, every inheritable handle of the launcher) the server kept the pipes
    // of a script that started the launcher with captured output, so the script waited for the application instead of the
    // launcher; clearing the inherit flag of the launcher's standard handles did not prevent it. With the handle list
    // nothing but these two handles reaches the server, and no launcher pipe exists that could break when it exits.
    public sealed class ServerProcess : IDisposable
    {
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        private struct STARTUPINFO
        {
            public int cb; public string lpReserved, lpDesktop, lpTitle;
            public int dwX, dwY, dwXSize, dwYSize, dwXCountChars, dwYCountChars, dwFillAttribute, dwFlags;
            public short wShowWindow, cbReserved2; public IntPtr lpReserved2, hStdInput, hStdOutput, hStdError;
        }
        [StructLayout(LayoutKind.Sequential)] private struct STARTUPINFOEX { public STARTUPINFO StartupInfo; public IntPtr lpAttributeList; }
        [StructLayout(LayoutKind.Sequential)] private struct PROCESS_INFORMATION { public IntPtr hProcess, hThread; public int dwProcessId, dwThreadId; }
        [StructLayout(LayoutKind.Sequential)] private struct SECURITY_ATTRIBUTES { public int nLength; public IntPtr lpSecurityDescriptor; public int bInheritHandle; }

        [DllImport("kernel32.dll", SetLastError = true)] private static extern bool InitializeProcThreadAttributeList(IntPtr list, int count, int flags, ref IntPtr size);
        [DllImport("kernel32.dll", SetLastError = true)] private static extern bool UpdateProcThreadAttribute(IntPtr list, int flags, IntPtr attribute, IntPtr value, IntPtr size, IntPtr previous, IntPtr returnSize);
        [DllImport("kernel32.dll")] private static extern void DeleteProcThreadAttributeList(IntPtr list);
        [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        private static extern bool CreateProcessW(string application, StringBuilder commandLine, IntPtr processAttributes, IntPtr threadAttributes, bool inheritHandles,
                                                  int flags, IntPtr environment, string currentDirectory, ref STARTUPINFOEX startup, out PROCESS_INFORMATION info);
        [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        private static extern IntPtr CreateFileW(string name, int access, int share, ref SECURITY_ATTRIBUTES security, int disposition, int flags, IntPtr template);
        [DllImport("kernel32.dll", SetLastError = true)] private static extern bool CloseHandle(IntPtr handle);
        [DllImport("kernel32.dll", SetLastError = true)] private static extern int WaitForSingleObject(IntPtr handle, int milliseconds);
        [DllImport("kernel32.dll", SetLastError = true)] private static extern bool GetExitCodeProcess(IntPtr handle, out int code);

        private const int GenericRead = unchecked((int)0x80000000), FileAppendData = 0x0004, Synchronize = 0x00100000, ShareAll = 7;
        private const int OpenExisting = 3, OpenAlways = 4, AttributeNormal = 0x80, UseStdHandles = 0x100;
        private const int CreateNoWindow = 0x08000000, ExtendedStartupInfo = 0x00080000, UnicodeEnvironment = 0x00000400;
        private static readonly IntPtr HandleListAttribute = (IntPtr)0x20002, Invalid = new IntPtr(-1);

        private IntPtr process;
        public int Id { get; private set; }
        private ServerProcess(IntPtr process, int id) { this.process = process; Id = id; }

        public static ServerProcess Start(string exe, IEnumerable<string> args, string workingDirectory, IDictionary<string, string> env, string logFile)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(logFile));
            SECURITY_ATTRIBUTES inheritable = new SECURITY_ATTRIBUTES();
            inheritable.nLength = Marshal.SizeOf(typeof(SECURITY_ATTRIBUTES)); inheritable.bInheritHandle = 1;
            IntPtr input = IntPtr.Zero, output = IntPtr.Zero, list = IntPtr.Zero, handles = IntPtr.Zero, environment = IntPtr.Zero;
            bool listReady = false;
            try
            {
                input = CreateFileW("NUL", GenericRead, ShareAll, ref inheritable, OpenExisting, 0, IntPtr.Zero);
                if (input == Invalid) throw new Win32Exception(Marshal.GetLastWin32Error(), "NUL");
                output = CreateFileW(logFile, FileAppendData | Synchronize, ShareAll, ref inheritable, OpenAlways, AttributeNormal, IntPtr.Zero);
                if (output == Invalid) throw new Win32Exception(Marshal.GetLastWin32Error(), logFile);
                IntPtr size = IntPtr.Zero;
                InitializeProcThreadAttributeList(IntPtr.Zero, 1, 0, ref size);  // asks for the size (fails by design)
                list = Marshal.AllocHGlobal(size);
                if (!InitializeProcThreadAttributeList(list, 1, 0, ref size)) throw new Win32Exception(Marshal.GetLastWin32Error());
                listReady = true;
                handles = Marshal.AllocHGlobal(IntPtr.Size * 2);
                Marshal.WriteIntPtr(handles, 0, input); Marshal.WriteIntPtr(handles, IntPtr.Size, output);
                if (!UpdateProcThreadAttribute(list, 0, HandleListAttribute, handles, (IntPtr)(IntPtr.Size * 2), IntPtr.Zero, IntPtr.Zero))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                STARTUPINFOEX startup = new STARTUPINFOEX();
                startup.StartupInfo.cb = Marshal.SizeOf(typeof(STARTUPINFOEX));
                startup.StartupInfo.dwFlags = UseStdHandles;
                startup.StartupInfo.hStdInput = input; startup.StartupInfo.hStdOutput = output; startup.StartupInfo.hStdError = output;
                startup.lpAttributeList = list;
                environment = Marshal.StringToHGlobalUni(EnvironmentBlock(env));
                StringBuilder command = new StringBuilder(Instance.Quote(exe));
                foreach (string a in args) command.Append(' ').Append(Instance.Quote(a));
                PROCESS_INFORMATION info;
                if (!CreateProcessW(exe, command, IntPtr.Zero, IntPtr.Zero, true, CreateNoWindow | ExtendedStartupInfo | UnicodeEnvironment, environment,
                                    workingDirectory, ref startup, out info))
                    throw new Win32Exception(Marshal.GetLastWin32Error());
                CloseHandle(info.hThread);
                return new ServerProcess(info.hProcess, info.dwProcessId);
            }
            finally
            {   // the server has its own copies now: the launcher keeps nothing open
                if (listReady) DeleteProcThreadAttributeList(list);
                if (list != IntPtr.Zero) Marshal.FreeHGlobal(list);
                if (handles != IntPtr.Zero) Marshal.FreeHGlobal(handles);
                if (environment != IntPtr.Zero) Marshal.FreeHGlobal(environment);
                if (input != IntPtr.Zero && input != Invalid) CloseHandle(input);
                if (output != IntPtr.Zero && output != Invalid) CloseHandle(output);
            }
        }

        // the launcher's environment plus the given variables, as a sorted Unicode block ("k=v\0...\0\0")
        private static string EnvironmentBlock(IDictionary<string, string> extra)
        {
            SortedDictionary<string, string> all = new SortedDictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (System.Collections.DictionaryEntry e in Environment.GetEnvironmentVariables()) all[(string)e.Key] = (string)e.Value;
            if (extra != null) foreach (KeyValuePair<string, string> kv in extra) all[kv.Key] = kv.Value;
            StringBuilder sb = new StringBuilder();
            foreach (KeyValuePair<string, string> kv in all) sb.Append(kv.Key).Append('=').Append(kv.Value).Append('\0');
            return sb.Append('\0').ToString();
        }

        public bool HasExited { get { return process == IntPtr.Zero || WaitForSingleObject(process, 0) == 0; } }
        public int ExitCode { get { int code; return process != IntPtr.Zero && GetExitCodeProcess(process, out code) ? code : -1; } }
        public void Dispose() { if (process != IntPtr.Zero) { CloseHandle(process); process = IntPtr.Zero; } }
    }

    public class Instance
    {
        public string DataDir;
        public bool Demo;
        public ServerProcess Child;
        public string LastError = "";
        private readonly object logLock = new object();

        public Instance(string dataDir, bool demo) { DataDir = dataDir; Demo = demo; }

        public string RuntimeFile { get { return Path.Combine(DataDir, "runtime.json"); } }
        // 0.3.0: written by the application when an administrator rolls an upgrade back (Maintenance.exe performs it)
        public string RollbackRequest { get { return Path.Combine(DataDir, "upgrade_rollback.request"); } }

        public static string Fingerprint(string instanceId)
        {
            using (SHA256 sha = SHA256.Create())
            {
                byte[] h = sha.ComputeHash(Encoding.UTF8.GetBytes("projectflow-instance:" + (instanceId ?? "")));
                StringBuilder sb = new StringBuilder();
                for (int i = 0; i < 8; i++) sb.Append(h[i].ToString("x2"));
                return sb.ToString();
            }
        }

        public string ExpectedFingerprint()
        {
            string cfg = Path.Combine(DataDir, "config.json");
            if (!File.Exists(cfg)) return null;
            return Fingerprint(Json.Str(File.ReadAllText(cfg, Encoding.UTF8), "instance_id"));
        }

        public string ReadRuntime()
        {
            try { return File.Exists(RuntimeFile) ? File.ReadAllText(RuntimeFile, Encoding.UTF8) : null; }
            catch (IOException) { return null; }
        }

        public static string Get(string url, int timeoutMs)
        {
            string error;
            return Get(url, timeoutMs, out error);
        }

        public static string Get(string url, int timeoutMs, out string error)
        {
            error = null;
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create(url);
                req.Timeout = timeoutMs; req.Proxy = null;
                req.KeepAlive = false;  // one request per connection: never a pooled connection the server has already closed
                using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                using (StreamReader r = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
                    return r.ReadToEnd();
            }
            catch (WebException ex) { error = ex.Message; return null; }
        }

        // Ready = runtime.json points to a port whose /healthz answers OUR fingerprint. Anything else is not ours.
        public string NotReadyReason = "", Note = "";

        public string ReadyUrl()
        {
            string rt = ReadRuntime();
            if (rt == null) { NotReadyReason = "brak runtime.json"; return null; }
            int port = Json.Int(rt, "port");
            if (port <= 0) { NotReadyReason = "runtime.json bez portu"; return null; }
            string error;
            string health = Get("http://127.0.0.1:" + port + "/healthz", 2000, out error);
            if (health == null || Json.Str(health, "status") != "ok") { NotReadyReason = "port " + port + ": " + (error ?? "brak gotowości"); return null; }
            string expected = ExpectedFingerprint();
            if (expected == null || Json.Str(health, "instance") != expected)
            {
                NotReadyReason = "port " + port + ": inna instalacja (tożsamość " + Json.Str(health, "instance") + ")";
                return null;
            }
            NotReadyReason = "";
            return "http://127.0.0.1:" + port + "/";
        }

        public string ServerVersion()
        {
            string rt = ReadRuntime();
            return rt == null ? null : Json.Str(rt, "version");
        }

        private void Log(string line)
        {
            if (line == null) return;
            lock (logLock)
            {
                try
                {
                    string dir = Path.Combine(DataDir, "logs");
                    Directory.CreateDirectory(dir);
                    File.AppendAllText(Path.Combine(dir, Demo ? "launcher-demo.log" : "launcher-server.log"), line + Environment.NewLine, Encoding.UTF8);
                }
                catch (IOException) { }
            }
        }

        public static string Quote(string arg)
        {
            if (arg.Length > 0 && arg.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) return arg;
            StringBuilder sb = new StringBuilder("\"");
            int slashes = 0;
            foreach (char c in arg)
            {
                if (c == '\\') { slashes++; continue; }
                if (c == '"') { sb.Append('\\', slashes * 2 + 1); sb.Append('"'); }
                else { sb.Append('\\', slashes); sb.Append(c); }
                slashes = 0;
            }
            sb.Append('\\', slashes * 2);
            sb.Append('"');
            return sb.ToString();
        }

        public Process RunPython(IEnumerable<string> args, IDictionary<string, string> env)
        {
            ProcessStartInfo psi = new ProcessStartInfo(Paths.Python);
            psi.Arguments = string.Join(" ", PythonArgs(args).ConvertAll(Quote).ToArray());
            psi.UseShellExecute = false; psi.CreateNoWindow = true;
            // Short commands (demo reset, second administrator) that the launcher waits for: output relayed to the log.
            psi.RedirectStandardInput = true; psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8; psi.StandardErrorEncoding = Encoding.UTF8;
            psi.WorkingDirectory = Paths.InstallDir;
            if (env != null) foreach (KeyValuePair<string, string> kv in env) psi.EnvironmentVariables[kv.Key] = kv.Value;
            Process p = new Process();
            p.StartInfo = psi;
            p.OutputDataReceived += delegate(object s, DataReceivedEventArgs e) { Log(e.Data); };
            p.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { Log(e.Data); };
            p.Start();
            p.StandardInput.Close();  // nothing is ever typed in: end of input
            p.BeginOutputReadLine(); p.BeginErrorReadLine();
            return p;
        }

        // -I: isolated from any other Python installation and from PYTHON* variables; -X utf8: UTF-8 console output
        // (PYTHONUTF8/PYTHONIOENCODING would be ignored under -I)
        private static List<string> PythonArgs(IEnumerable<string> args)
        {
            List<string> all = new List<string>(new[] { "-I", "-X", "utf8" });
            all.AddRange(args);
            return all;
        }

        public string ConsoleLog { get { return Path.Combine(DataDir, "logs", "server-console.log"); } }

        private string LastConsoleLine()
        {
            try
            {
                if (!File.Exists(ConsoleLog)) return null;
                string last = null;
                using (FileStream fs = new FileStream(ConsoleLog, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                using (StreamReader r = new StreamReader(fs, Encoding.UTF8))
                {
                    string line;
                    while ((line = r.ReadLine()) != null) if (line.Trim().Length > 0) last = line.Trim();
                }
                return last;
            }
            catch (IOException) { return null; }
        }

        public string Start(string setupCode, int timeoutSeconds)
        {
            string url = ReadyUrl();
            if (url != null) return url;  // already running: never a second process on the same data
            if (!Demo && File.Exists(RollbackRequest))
            {
                LastError = "Wycofanie aktualizacji zostało zlecone i jeszcze się nie zakończyło — uruchom launcher z menu Start (dokończy wycofanie) " +
                            "albo Maintenance.exe /rollback. Dziennik: " + Path.Combine(DataDir, "logs");
                return null;
            }
            Directory.CreateDirectory(DataDir);
            Dictionary<string, string> env = new Dictionary<string, string>();
            if (!string.IsNullOrEmpty(setupCode)) env["PROJECTFLOW_SETUP_TOKEN"] = setupCode;
            List<string> args = new List<string>(new[] { "-m", "project_flow.web" });
            args.Add(Demo ? "--demo-management" : "--local");
            args.Add("--home"); args.Add(DataDir);
            args.Add("--stdio-log"); args.Add(ConsoleLog);
            if (Child != null) Child.Dispose();
            try { Child = ServerProcess.Start(Paths.Python, PythonArgs(args), Paths.InstallDir, env, ConsoleLog); }
            catch (Exception ex) { LastError = "Nie można uruchomić aplikacji: " + ex.Message; return null; }
            DateTime end = DateTime.UtcNow.AddSeconds(timeoutSeconds);
            while (DateTime.UtcNow < end)
            {
                if (Child.HasExited)
                {
                    string reason = LastConsoleLine();
                    LastError = "Proces aplikacji zakończył się (kod " + Child.ExitCode + ")." + (reason != null ? " " + reason : "") +
                                " Szczegóły: " + ConsoleLog;
                    return null;
                }
                url = ReadyUrl();
                if (url != null) { if (!Demo) CleanupPrevious(); return url; }
                Thread.Sleep(300);
            }
            LastError = "Aplikacja nie zgłosiła gotowości w " + timeoutSeconds + " s. Szczegóły: " + Path.Combine(DataDir, "logs");
            return null;
        }

        // After an upgrade the previous program version is kept until the new one has opened the data successfully;
        // Maintenance.exe /cleanup removes it only when app_version.json confirms exactly that.
        private void CleanupPrevious()
        {
            string tool = Path.Combine(Paths.InstallDir, "Maintenance.exe");
            if (!File.Exists(tool)) return;
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(tool, "/cleanup " + Quote("/DATA=" + DataDir));
                psi.UseShellExecute = false; psi.CreateNoWindow = true;
                using (Process p = Process.Start(psi)) p.WaitForExit(30000);
            }
            catch (Exception ex) { Log("Sprzątanie poprzedniej wersji pominięte: " + ex.Message); }
        }

        public bool Stop(int timeoutSeconds)
        {
            string rt = ReadRuntime();
            if (rt == null) { Note = "Aplikacja nie działała."; return true; }  // idempotent: already stopped
            if (ReadyUrl() == null)
            {
                string error;
                if (Get("http://127.0.0.1:" + Json.Int(rt, "port") + "/healthz", 2000, out error) == null)
                {   // nothing answers: runtime.json left by an application that is no longer running
                    Note = "Aplikacja nie działała (nieaktualny runtime.json).";
                    return true;
                }
                LastError = "Nie zatrzymano: " + NotReadyReason + ". Launcher nie zatrzymuje programu, który nie jest tą instalacją.";
                return false;
            }
            int port = Json.Int(rt, "port");
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + port + "/__ops/shutdown");
                req.Method = "POST"; req.ContentLength = 0; req.Timeout = 5000; req.Proxy = null; req.KeepAlive = false;
                req.Headers["X-PF-Control"] = Json.Str(rt, "control_token");
                using (req.GetResponse()) { }
            }
            catch (WebException ex) { LastError = "Zatrzymanie odrzucone: " + ex.Message; return false; }
            DateTime end = DateTime.UtcNow.AddSeconds(timeoutSeconds);
            while (DateTime.UtcNow < end)
            {
                if (!File.Exists(RuntimeFile) && Get("http://127.0.0.1:" + port + "/healthz", 1000) == null) return true;
                Thread.Sleep(300);
            }
            LastError = "Aplikacja nie zatrzymała się w " + timeoutSeconds + " s.";
            return false;
        }
    }

    public static class Settings
    {
        public static string DataDir()
        {
            try
            {
                if (File.Exists(Paths.SettingsFile))
                    foreach (string line in File.ReadAllLines(Paths.SettingsFile, Encoding.UTF8))
                        if (line.StartsWith("DataDir=")) return line.Substring(8).Trim();
            }
            catch (IOException) { }
            return null;
        }
        public static void SaveDataDir(string dir)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(Paths.SettingsFile));
            File.WriteAllText(Paths.SettingsFile, "DataDir=" + dir + Environment.NewLine, Encoding.UTF8);
        }
        public static string Version()
        {
            string f = Path.Combine(Paths.InstallDir, "release.json");
            return File.Exists(f) ? (Json.Str(File.ReadAllText(f, Encoding.UTF8), "version") ?? "?") : "wersja deweloperska";
        }
    }

    public class MainForm : Form
    {
        private static readonly Color Navy = Color.FromArgb(0x18, 0x2B, 0x46), Accent = Color.FromArgb(0x42, 0x63, 0xEB);
        private readonly Label status = new Label(), detail = new Label();
        private readonly Button start = new Button(), open = new Button(), stop = new Button(), diag = new Button(), folder = new Button(),
                                demo = new Button(), more = new Button();
        private readonly NotifyIcon tray = new NotifyIcon();
        private Instance local, demoInstance;
        private string url, setupCode;
        private bool exiting;
        private readonly System.Windows.Forms.Timer rollbackWatch = new System.Windows.Forms.Timer();

        public MainForm()
        {
            Text = "ProjectFlow AI";
            Font = new Font("Segoe UI", 9.5f);
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            FormBorderStyle = FormBorderStyle.FixedSingle; MaximizeBox = false;
            ClientSize = new Size(560, 400); StartPosition = FormStartPosition.CenterScreen; BackColor = Color.White;

            Panel head = new Panel(); head.BackColor = Navy; head.Dock = DockStyle.Top; head.Height = 84;
            PictureBox logo = new PictureBox(); logo.Image = new Icon(Icon, 48, 48).ToBitmap(); logo.SizeMode = PictureBoxSizeMode.CenterImage;
            logo.SetBounds(18, 18, 48, 48);
            Label title = new Label(); title.Text = "ProjectFlow AI"; title.ForeColor = Color.White; title.Font = new Font("Segoe UI Semibold", 16f);
            title.SetBounds(78, 14, 300, 32);
            Label tag = new Label(); tag.Text = "Engineering. Connected.  ·  wersja " + Settings.Version(); tag.ForeColor = Color.FromArgb(0xBA, 0xC6, 0xD9);
            tag.SetBounds(80, 48, 440, 22);
            head.Controls.AddRange(new Control[] { logo, title, tag });

            status.Font = new Font("Segoe UI Semibold", 11f); status.SetBounds(24, 100, 512, 26);
            detail.SetBounds(24, 128, 512, 66); detail.ForeColor = Color.FromArgb(0x4A, 0x55, 0x68);
            Style(start, "Uruchom", 24, 204, true); Style(open, "Otwórz w przeglądarce", 196, 204, false); Style(stop, "Zatrzymaj", 368, 204, false);
            Style(diag, "Diagnostyka", 24, 252, false); Style(folder, "Folder danych", 196, 252, false); Style(more, "Więcej…", 368, 252, false);
            Style(demo, "Demonstracja dla kierownictwa", 24, 300, false); demo.Width = 340;
            Label foot = new Label(); foot.Text = "Autor: Michał Gomółka  ·  aplikacja działa lokalnie (127.0.0.1), nie wysyła wiadomości";
            foot.ForeColor = Color.FromArgb(0x7A, 0x86, 0x99); foot.SetBounds(24, 360, 520, 22);
            Controls.AddRange(new Control[] { head, status, detail, start, open, stop, diag, folder, more, demo, foot });

            start.Click += delegate { StartLocal(); };
            open.Click += delegate { if (url != null) Process.Start(url); };
            stop.Click += delegate { StopLocal(); };
            diag.Click += delegate { if (url != null) Process.Start(url + "admin/diagnostics"); else Process.Start("explorer.exe", Instance.Quote(Path.Combine(local.DataDir, "logs"))); };
            folder.Click += delegate { Directory.CreateDirectory(local.DataDir); Process.Start("explorer.exe", Instance.Quote(local.DataDir)); };
            demo.Click += delegate { StartDemo(); };
            more.Click += delegate { MoreMenu().Show(more, new Point(0, more.Height)); };

            tray.Icon = Icon; tray.Text = "ProjectFlow AI"; tray.Visible = true;
            ContextMenu menu = new ContextMenu();
            menu.MenuItems.Add("Otwórz ProjectFlow AI", delegate { if (url != null) Process.Start(url); else StartLocal(); });
            menu.MenuItems.Add("Pokaż okno launchera", delegate { Show(); WindowState = FormWindowState.Normal; Activate(); });
            menu.MenuItems.Add("Zatrzymaj aplikację", delegate { StopLocal(); });
            menu.MenuItems.Add("-");
            menu.MenuItems.Add("Zakończ launcher", delegate { exiting = true; Close(); });
            tray.ContextMenu = menu;
            tray.DoubleClick += delegate { Show(); WindowState = FormWindowState.Normal; Activate(); };

            local = new Instance(ChooseDataDir(), false);
            demoInstance = new Instance(Paths.DemoData, true);
            Refresh_();
            // 0.3.0: an administrator rolled the upgrade back in the application — close so Maintenance.exe can swap the program;
            // at start-up an interrupted rollback (crash, restart) is resumed instead of starting the application
            rollbackWatch.Interval = 2000;
            rollbackWatch.Tick += delegate { if (File.Exists(local.RollbackRequest)) LeaveForRollback(false); };
            rollbackWatch.Start();
            Load += delegate { if (File.Exists(local.RollbackRequest)) BeginInvoke((MethodInvoker)delegate { LeaveForRollback(true); }); };
        }

        private void LeaveForRollback(bool atStartup)
        {
            rollbackWatch.Stop();
            if (!Directory.Exists(Paths.InstallDir + ".prev"))
            {   // nothing left to restore (already finished, or confirmed meanwhile): keep the record, never loop
                try { File.Move(local.RollbackRequest, local.RollbackRequest + ".stale-" + DateTime.UtcNow.ToString("yyyyMMddHHmmss")); } catch (IOException) { }
                return;
            }
            if (atStartup)
            {
                string tool = Path.Combine(Paths.InstallDir, "Maintenance.exe");
                string log = Path.Combine(local.DataDir, "logs", "rollback-resume-" + DateTime.UtcNow.ToString("yyyyMMddTHHmmss") + "Z.log");
                try
                {
                    ProcessStartInfo psi = new ProcessStartInfo(tool, "/rollback /S /WAITLAUNCHER " + Instance.Quote("/DATA=" + local.DataDir) + " " + Instance.Quote("/LOG=" + log));
                    psi.UseShellExecute = false; psi.CreateNoWindow = true;
                    Process.Start(psi);
                }
                catch (Exception ex) { MessageBox.Show("Nie udało się dokończyć wycofania aktualizacji: " + ex.Message, "ProjectFlow AI"); return; }
            }
            tray.BalloonTipTitle = "ProjectFlow AI";
            tray.BalloonTipText = "Wycofywanie aktualizacji — launcher zamyka się. Uruchom ProjectFlow AI ponownie za 1–2 minuty.";
            tray.ShowBalloonTip(5000);
            exiting = true;
            Close();
        }

        private void Style(Button b, string text, int x, int y, bool primary)
        {
            b.Text = text; b.SetBounds(x, y, 164, 38); b.FlatStyle = FlatStyle.Flat;
            b.FlatAppearance.BorderColor = primary ? Accent : Color.FromArgb(0xC9, 0xD1, 0xDE);
            b.BackColor = primary ? Accent : Color.White; b.ForeColor = primary ? Color.White : Navy;
        }

        private string ChooseDataDir()
        {
            string saved = Settings.DataDir();
            if (saved != null) return saved;
            string chosen = Paths.DefaultData;
            DialogResult r = MessageBox.Show("Dane aplikacji (bazy, kopie zapasowe, dzienniki) będą przechowywane osobno od programu:\n\n" + chosen +
                "\n\nTak — użyj tego katalogu.\nNie — wybierz inny katalog.", "ProjectFlow AI — katalog danych", MessageBoxButtons.YesNo, MessageBoxIcon.Information);
            if (r == DialogResult.No)
            {
                using (FolderBrowserDialog dlg = new FolderBrowserDialog())
                {
                    dlg.Description = "Wybierz katalog danych ProjectFlow AI (lokalny dysk, nie udział sieciowy)";
                    if (dlg.ShowDialog() == DialogResult.OK) chosen = Path.Combine(dlg.SelectedPath, "ProjectFlowAI");
                }
            }
            Settings.SaveDataDir(chosen);
            return chosen;
        }

        private ContextMenuStrip MoreMenu()
        {
            ContextMenuStrip m = new ContextMenuStrip();
            m.Items.Add("Dodaj drugiego administratora…", null, delegate { AddAdministrator(); });
            m.Items.Add("Otwórz dzienniki", null, delegate { Process.Start("explorer.exe", Instance.Quote(Path.Combine(local.DataDir, "logs"))); });
            m.Items.Add("Resetuj demonstrację", null, delegate { ResetDemo(); });
            m.Items.Add("Informacje o wersji", null, delegate {
                MessageBox.Show("ProjectFlow AI " + Settings.Version() + "\nProgram: " + Paths.InstallDir + "\nDane: " + local.DataDir +
                    "\nWersja działającej aplikacji: " + (local.ServerVersion() ?? "—"), "ProjectFlow AI", MessageBoxButtons.OK, MessageBoxIcon.Information); });
            return m;
        }

        private void Refresh_()
        {
            url = local.ReadyUrl();
            bool running = url != null;
            status.Text = running ? "Aplikacja działa" : "Aplikacja zatrzymana";
            status.ForeColor = running ? Color.FromArgb(0x19, 0xA8, 0x8A) : Navy;
            detail.Text = running ? ("Adres: " + url + "\nDane: " + local.DataDir + (setupCode != null ? "\n\nKod pierwszego uruchomienia: " + setupCode : ""))
                                  : ("Dane: " + local.DataDir + "\nUruchom aplikację — przeglądarka otworzy się automatycznie.");
            start.Enabled = !running; open.Enabled = running; stop.Enabled = running;
        }

        private void Busy(string text) { status.Text = text; status.ForeColor = Accent; Cursor = Cursors.WaitCursor; Application.DoEvents(); }

        private void StartLocal()
        {
            bool firstRun = !File.Exists(Path.Combine(local.DataDir, "data", "control.sqlite"));
            setupCode = firstRun ? Code() : null;
            Busy("Uruchamianie…");
            string u = local.Start(setupCode, 120);
            Cursor = Cursors.Default;
            if (u == null) { MessageBox.Show(local.LastError, "ProjectFlow AI", MessageBoxButtons.OK, MessageBoxIcon.Warning); Refresh_(); return; }
            Refresh_();
            if (firstRun) MessageBox.Show("Pierwsze uruchomienie. W przeglądarce podaj kod:\n\n" + setupCode +
                "\n\nKod jest widoczny także w tym oknie. Utworzysz konto administratora i organizację.", "ProjectFlow AI", MessageBoxButtons.OK, MessageBoxIcon.Information);
            Process.Start(u);
        }

        private void StopLocal()
        {
            Busy("Zatrzymywanie…");
            bool ok = local.Stop(60);
            Cursor = Cursors.Default;
            if (!ok) MessageBox.Show(local.LastError, "ProjectFlow AI", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            setupCode = null;
            Refresh_();
        }

        private void StartDemo()
        {
            Busy("Przygotowanie demonstracji (dane syntetyczne)…");
            string u = demoInstance.Start(null, 240);
            Cursor = Cursors.Default;
            Refresh_();
            if (u == null) { MessageBox.Show(demoInstance.LastError, "ProjectFlow AI — demonstracja", MessageBoxButtons.OK, MessageBoxIcon.Warning); return; }
            Process.Start(u);
        }

        private void ResetDemo()
        {
            if (MessageBox.Show("Usunąć dane demonstracyjne i przygotować je od nowa?\nDane lokalne (" + local.DataDir + ") nie zostaną zmienione.",
                "Reset demonstracji", MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return;
            if (demoInstance.ReadyUrl() != null) demoInstance.Stop(60);
            Process p = demoInstance.RunPython(new[] { "-m", "project_flow.demo_f", "--reset-home", Paths.DemoData }, null);
            p.WaitForExit(120000);
            MessageBox.Show(p.ExitCode == 0 ? "Demonstracja przygotowana od nowa." : "Reset odrzucony (katalog nie jest katalogiem demonstracji) — szczegóły w dzienniku.",
                "Reset demonstracji", MessageBoxButtons.OK, p.ExitCode == 0 ? MessageBoxIcon.Information : MessageBoxIcon.Warning);
        }

        private void AddAdministrator()
        {
            using (AdminDialog dlg = new AdminDialog())
            {
                if (dlg.ShowDialog(this) != DialogResult.OK) return;
                Dictionary<string, string> env = new Dictionary<string, string>();
                env["PROJECTFLOW_NEW_PASSWORD"] = dlg.Password;
                Process p = local.RunPython(new[] { "-m", "project_flow.web", "--home", local.DataDir, "--add-user", dlg.Username, "--admin",
                                                    "--display-name", dlg.DisplayName }, env);
                p.WaitForExit(60000);
                MessageBox.Show(p.ExitCode == 0
                    ? "Utworzono administratora " + dlg.Username + " (konsola systemu — niezależny od administratorów aplikacji). Rozdział obowiązków przejdzie w tryb ENFORCED."
                    : "Nie utworzono konta — szczegóły w dzienniku (" + Path.Combine(local.DataDir, "logs") + ").",
                    "ProjectFlow AI", MessageBoxButtons.OK, p.ExitCode == 0 ? MessageBoxIcon.Information : MessageBoxIcon.Warning);
            }
        }

        private static string Code()
        {
            const string alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
            byte[] bytes = new byte[10];
            using (RandomNumberGenerator rng = RandomNumberGenerator.Create()) rng.GetBytes(bytes);
            StringBuilder sb = new StringBuilder();
            foreach (byte b in bytes) sb.Append(alphabet[b % alphabet.Length]);
            return sb.ToString();
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (!exiting && e.CloseReason == CloseReason.UserClosing && local.ReadyUrl() != null)
            {
                DialogResult r = MessageBox.Show("Aplikacja nadal działa.\n\nTak — zatrzymaj aplikację i zamknij launcher.\nNie — zostaw aplikację działającą (ikona w zasobniku).",
                    "ProjectFlow AI", MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question);
                if (r == DialogResult.Cancel) { e.Cancel = true; return; }
                if (r == DialogResult.No) { e.Cancel = true; Hide(); return; }
                local.Stop(60);
            }
            tray.Visible = false;
            base.OnFormClosing(e);
        }
    }

    public class AdminDialog : Form
    {
        private readonly TextBox user = new TextBox(), display = new TextBox(), pass = new TextBox(), confirm = new TextBox();
        public string Username { get { return user.Text.Trim(); } }
        public string DisplayName { get { return display.Text.Trim(); } }
        public string Password { get { return pass.Text; } }

        public AdminDialog()
        {
            Text = "Drugi administrator (konsola systemu)"; Font = new Font("Segoe UI", 9.5f); FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = false; MinimizeBox = false; ClientSize = new Size(440, 300); StartPosition = FormStartPosition.CenterParent;
            Label info = new Label(); info.SetBounds(16, 12, 410, 64);
            info.Text = "Konto tworzone tutaj pochodzi z konsoli systemu (osoba pracująca przy tym komputerze), więc jest niezależne od administratorów aplikacji. Z dwoma niezależnymi administratorami zmiany uprawnień wymagają zatwierdzenia przez drugą osobę.";
            Controls.Add(info);
            int y = 84;
            foreach (KeyValuePair<string, TextBox> f in new[] { new KeyValuePair<string, TextBox>("Login", user), new KeyValuePair<string, TextBox>("Imię i nazwisko", display),
                                                                 new KeyValuePair<string, TextBox>("Hasło (min. 10 znaków)", pass), new KeyValuePair<string, TextBox>("Powtórz hasło", confirm) })
            {
                Label l = new Label(); l.Text = f.Key; l.SetBounds(16, y + 3, 150, 22);
                f.Value.SetBounds(170, y, 250, 24);
                Controls.Add(l); Controls.Add(f.Value); y += 36;
            }
            pass.UseSystemPasswordChar = true; confirm.UseSystemPasswordChar = true;
            Button ok = new Button(); ok.Text = "Utwórz"; ok.SetBounds(240, 250, 86, 32);
            Button cancel = new Button(); cancel.Text = "Anuluj"; cancel.SetBounds(334, 250, 86, 32); cancel.DialogResult = DialogResult.Cancel;
            ok.Click += delegate {
                if (Username.Length < 3 || DisplayName.Length < 2) { MessageBox.Show("Podaj login (min. 3 znaki) i imię i nazwisko."); return; }
                if (pass.Text.Length < 10 || pass.Text != confirm.Text) { MessageBox.Show("Hasła muszą być takie same i mieć co najmniej 10 znaków."); return; }
                DialogResult = DialogResult.OK;
            };
            Controls.Add(ok); Controls.Add(cancel); AcceptButton = ok; CancelButton = cancel;
        }
    }

    public static class Program
    {
        [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
        private static extern IntPtr GetStdHandle(int which);
        [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool SetHandleInformation(IntPtr handle, int mask, int flags);

        // Standard handles received from a caller (a script capturing output) are not inheritable by the short commands the
        // launcher runs. (Not sufficient for the long-running server on its own — see ServerProcess.)
        private static void DetachStandardHandles()
        {
            const int HandleFlagInherit = 1;
            foreach (int which in new[] { -10, -11, -12 })
            {
                IntPtr h = GetStdHandle(which);
                if (h != IntPtr.Zero && h != new IntPtr(-1)) SetHandleInformation(h, HandleFlagInherit, 0);
            }
        }

        // every headless request leaves one line in <data>\logs\launcher.log (what was asked, by which process, outcome)
        private static void LauncherLog(string data, string line)
        {
            try
            {
                string dir = Path.Combine(data, "logs");
                if (!Directory.Exists(data)) return;
                Directory.CreateDirectory(dir);
                File.AppendAllText(Path.Combine(dir, "launcher.log"), DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " pid " +
                                   Process.GetCurrentProcess().Id + " " + line + Environment.NewLine, new UTF8Encoding(false));
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        // Headless modes (used by installer tests and IT scripts): --start / --stop / --status --data DIR --result FILE
        private static int Headless(string[] args)
        {
            string mode = args[0], data = Settings.DataDir() ?? Paths.DefaultData, result = null, code = null;
            for (int i = 1; i < args.Length - 1; i++)
            {
                if (args[i] == "--data") data = args[i + 1];
                if (args[i] == "--result") result = args[i + 1];
                if (args[i] == "--setup-code") code = args[i + 1];
            }
            Instance inst = new Instance(data, args.Length > 0 && Array.IndexOf(args, "--demo") >= 0);
            string url = null; bool ok;
            // One operation per data directory at a time: a second launcher started with the same request (a double click,
            // two IT scripts, or a security product that starts an unsigned program twice — seen on a test machine)
            // waits and then finds the application already started or stopped.
            using (Mutex one = new Mutex(false, "Local\\ProjectFlowAI.Headless." + Instance.Fingerprint(Path.GetFullPath(data).ToLowerInvariant())))
            {
                bool owned;
                try { owned = one.WaitOne(TimeSpan.FromMinutes(5)); } catch (AbandonedMutexException) { owned = true; }
                try
                {
                    if (mode == "--start") { url = inst.Start(code, 180); ok = url != null; }
                    else if (mode == "--stop") { ok = inst.Stop(60); }
                    else { url = inst.ReadyUrl(); ok = url != null; if (!ok) inst.LastError = inst.NotReadyReason; }
                    LauncherLog(data, mode + " → " + (ok ? "OK" : "błąd") + (inst.Note.Length > 0 ? " (" + inst.Note + ")" : "") +
                                (inst.LastError.Length > 0 ? ": " + inst.LastError : ""));
                }
                finally { if (owned) one.ReleaseMutex(); }
            }
            string json = "{\"ok\": " + (ok ? "true" : "false") + ", \"url\": " + (url == null ? "null" : "\"" + url + "\"") +
                          ", \"launcher_version\": \"" + Settings.Version() + "\", \"server_version\": \"" + (inst.ServerVersion() ?? "") +
                          "\", \"note\": \"" + inst.Note.Replace("\"", "'") + "\", \"error\": \"" + inst.LastError.Replace("\\", "\\\\").Replace("\"", "'") + "\"}";
            if (result != null) File.WriteAllText(result, json, new UTF8Encoding(false));
            return ok ? 0 : 1;
        }

        private const string ShowEventName = "Local\\ProjectFlowAI.Launcher.Show";

        [STAThread]
        public static int Main(string[] args)
        {
            DetachStandardHandles();
            if (args.Length > 0 && (args[0] == "--start" || args[0] == "--stop" || args[0] == "--status")) return Headless(args);
            bool created;
            using (Mutex single = new Mutex(true, "Local\\ProjectFlowAI.Launcher", out created))
            {
                if (!created)
                {   // already open (a second click, or the program started twice): show that window, nothing else
                    try { using (EventWaitHandle show = EventWaitHandle.OpenExisting(ShowEventName)) show.Set(); }
                    catch (WaitHandleCannotBeOpenedException) { }
                    return 0;
                }
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                using (EventWaitHandle show = new EventWaitHandle(false, EventResetMode.AutoReset, ShowEventName))
                {
                    MainForm form = new MainForm();
                    Thread listener = new Thread(delegate()
                    {
                        while (show.WaitOne())
                            try { form.BeginInvoke((MethodInvoker)delegate { form.Show(); form.WindowState = FormWindowState.Normal; form.Activate(); }); }
                            catch (InvalidOperationException) { return; }  // the window is gone
                    });
                    listener.IsBackground = true;
                    listener.Start();
                    Application.Run(form);
                }
            }
            return 0;
        }
    }
}
