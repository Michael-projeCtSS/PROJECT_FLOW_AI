// ProjectFlow AI — installer and maintenance (Sprint 10 / ETAP B, E). Author: Michał Gomółka.
// SETUP build: carries payload.zip as a resource. MAINTENANCE build (no payload, installed as Maintenance.exe):
// /uninstall, /rollback, /cleanup. Per-user installation (no administrator rights), data kept outside the program
// directory and NEVER removed without explicit consent. C# 5 syntax.
//
// Silent use (tests, IT): Setup /S [/D=<dir>] [/DATA=<dir>] [/NODESKTOP] [/NOSTARTMENU] [/LOG=<file>]
//                         Maintenance /uninstall /S [/PURGE-DATA] [/LOG=<file>]  ·  Maintenance /rollback /S [/LOG=<file>]
// Exit codes: 0 ok · 2 error · 3 data from a newer program (refused) · 4 application/launcher running · 5 disk space ·
//             6 package integrity · 7 directory is not a ProjectFlow installation · 8 program path too long (MAX_PATH)
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;
using ProjectFlow.Ui;

namespace ProjectFlow.Setup
{
    public class SetupException : Exception
    {
        public int Code;
        public SetupException(int code, string message) : base(message) { Code = code; }
    }

    public class Options
    {
        public bool Silent, Desktop = true, StartMenu = true, PurgeData, FromTemp, WaitLauncher;
        public string Target, Data, LogFile, Mode = "install";

        public static Options Parse(string[] args)
        {
            Options o = new Options();
            string open = null;  // a path option may continue over unquoted words with spaces (C:\Program Files\...)
            foreach (string a in args)
            {
                string u = a.ToUpperInvariant();
                if (open != null && !a.StartsWith("/"))
                {
                    if (open == "D") o.Target += " " + a; else if (open == "DATA") o.Data += " " + a; else o.LogFile += " " + a;
                    continue;
                }
                open = u.StartsWith("/D=") ? "D" : u.StartsWith("/DATA=") ? "DATA" : u.StartsWith("/LOG=") ? "LOG" : null;
                if (u == "/S") o.Silent = true;
                else if (u == "/NODESKTOP") o.Desktop = false;
                else if (u == "/NOSTARTMENU") o.StartMenu = false;
                else if (u == "/PURGE-DATA") o.PurgeData = true;
                else if (u == "/UNINSTALL") o.Mode = "uninstall";
                else if (u == "/ROLLBACK") o.Mode = "rollback";
                else if (u == "/CLEANUP") o.Mode = "cleanup";
                else if (u == "/WAITLAUNCHER") o.WaitLauncher = true;  // rollback requested from the application: wait for the launcher to close
                else if (u.StartsWith("/D=")) o.Target = a.Substring(3).Trim('"');
                else if (u.StartsWith("/DATA=")) o.Data = a.Substring(6).Trim('"');
                else if (u.StartsWith("/LOG=")) o.LogFile = a.Substring(5).Trim('"');
                else if (u.StartsWith("/RUN-FROM-TEMP=")) { o.Target = a.Substring(15).Trim('"'); o.FromTemp = true; }
            }
            return o;
        }
    }

    public static class Core
    {
        public const string AppName = "ProjectFlow AI", RegKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\ProjectFlowAI";
        public static Action<string> Log = delegate(string s) { };
        // progress of an installation for the wizard (SetupForm.Stages): the stage started, files unpacked and verified
        public static Action<int> Stage = delegate(int s) { };
        public static Action<int, int> Files = delegate(int done, int total) { };

        public static string DefaultTarget
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", AppName); }
        }

        public static string LauncherSettings
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "ProjectFlowAI", "launcher.ini"); }
        }

        // the program directory recorded in the uninstall entry, if it still holds a ProjectFlow AI installation
        public static string RegisteredTarget()
        {
            try
            {
                using (RegistryKey k = Registry.CurrentUser.OpenSubKey(RegKey))
                {
                    string location = k == null ? null : k.GetValue("InstallLocation") as string;
                    return !string.IsNullOrEmpty(location) && InstalledVersion(location) != null ? location : null;
                }
            }
            catch (Exception) { return null; }
        }

        public static string DefaultData(Options o)
        {
            if (!string.IsNullOrEmpty(o.Data)) return o.Data;
            string ini = LauncherSettings;
            try
            {
                if (File.Exists(ini))
                    foreach (string line in File.ReadAllLines(ini, Encoding.UTF8))
                        if (line.StartsWith("DataDir=")) return line.Substring(8).Trim();
            }
            catch (IOException) { }
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ProjectFlowAI");
        }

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

        public static string Sha256(Stream s)
        {
            using (SHA256 sha = SHA256.Create())
            {
                byte[] h = sha.ComputeHash(s);
                StringBuilder sb = new StringBuilder();
                foreach (byte b in h) sb.Append(b.ToString("x2"));
                return sb.ToString();
            }
        }

        public static string InstalledVersion(string dir)
        {
            string f = Path.Combine(dir, "release.json");
            return File.Exists(f) ? Str(File.ReadAllText(f, Encoding.UTF8), "version") : null;
        }

        // --- the running application (same rules as the launcher: identity first, token to stop, nothing foreign) ---
        public static bool AppRunning(string data, out int port, out string token)
        {
            port = 0; token = null;
            string rtFile = Path.Combine(data, "runtime.json"), cfgFile = Path.Combine(data, "config.json");
            if (!File.Exists(rtFile) || !File.Exists(cfgFile)) return false;
            string rt = File.ReadAllText(rtFile, Encoding.UTF8);
            port = Int(rt, "port"); token = Str(rt, "control_token");
            string health = Get("http://127.0.0.1:" + port + "/healthz");
            if (health == null) return false;
            string instance = Str(File.ReadAllText(cfgFile, Encoding.UTF8), "instance_id") ?? "";
            using (SHA256 sha = SHA256.Create())
            {
                byte[] h = sha.ComputeHash(Encoding.UTF8.GetBytes("projectflow-instance:" + instance));
                StringBuilder sb = new StringBuilder();
                for (int i = 0; i < 8; i++) sb.Append(h[i].ToString("x2"));
                return Str(health, "instance") == sb.ToString();
            }
        }

        public static string Get(string url)
        {
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create(url);
                req.Timeout = 2000; req.Proxy = null;
                using (WebResponse resp = req.GetResponse())
                using (StreamReader r = new StreamReader(resp.GetResponseStream(), Encoding.UTF8)) return r.ReadToEnd();
            }
            catch (WebException) { return null; }
        }

        public static void StopApp(string data)
        {
            int port; string token;
            if (!AppRunning(data, out port, out token)) return;
            Log("Zatrzymywanie działającej aplikacji (port " + port + ")…");
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + port + "/__ops/shutdown");
                req.Method = "POST"; req.ContentLength = 0; req.Timeout = 5000; req.Proxy = null;
                req.Headers["X-PF-Control"] = token;
                using (req.GetResponse()) { }
            }
            catch (WebException ex) { throw new SetupException(4, "Nie udało się zatrzymać aplikacji: " + ex.Message); }
            for (int i = 0; i < 200; i++)
            {
                if (!AppRunning(data, out port, out token) && !File.Exists(Path.Combine(data, "runtime.json"))) return;
                Thread.Sleep(300);
            }
            throw new SetupException(4, "Aplikacja nie zatrzymała się — zamknij ją w launcherze i spróbuj ponownie.");
        }

        public static void RequireLauncherClosed(int waitSeconds = 0)
        {
            bool created;
            using (Mutex m = new Mutex(false, "Local\\ProjectFlowAI.Launcher", out created))
            {
                bool free;
                try { free = m.WaitOne(TimeSpan.FromSeconds(waitSeconds)); } catch (AbandonedMutexException) { free = true; }  // a killed launcher
                if (!free) throw new SetupException(4, "Launcher ProjectFlow AI jest otwarty — zamknij go (ikona w zasobniku → Zakończ launcher).");
                m.ReleaseMutex();
            }
        }

        public static int RunPython(string programDir, string data, params string[] args)
        {
            ProcessStartInfo psi = new ProcessStartInfo(Path.Combine(programDir, "runtime", "python.exe"));
            // -X utf8: UTF-8 output whatever the console code page (PYTHONIOENCODING/PYTHONUTF8 are ignored under -I)
            List<string> all = new List<string>(new[] { "-I", "-X", "utf8", "-m", "project_flow.ops" });
            all.AddRange(args);
            all.Add("--home"); all.Add(data);
            StringBuilder cmd = new StringBuilder();
            foreach (string a in all) cmd.Append(cmd.Length > 0 ? " " : "").Append(a.IndexOf(' ') >= 0 || a.Length == 0 ? "\"" + a.TrimEnd('\\') + "\"" : a);
            psi.Arguments = cmd.ToString();
            psi.UseShellExecute = false; psi.CreateNoWindow = true; psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8; psi.StandardErrorEncoding = Encoding.UTF8;
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8"; psi.EnvironmentVariables["PYTHONUTF8"] = "1";
            using (Process p = Process.Start(psi))
            {
                string output = p.StandardOutput.ReadToEnd() + p.StandardError.ReadToEnd();
                p.WaitForExit();
                Log("ops " + string.Join(" ", args) + " → kod " + p.ExitCode + (output.Trim().Length > 0 ? ": " + output.Trim() : ""));
                return p.ExitCode;
            }
        }

        static bool HasData(string data) { return File.Exists(Path.Combine(data, "data", "control.sqlite")) || File.Exists(Path.Combine(data, "data", "data.sqlite")); }

        // --- installation / upgrade -------------------------------------------------------------------------------------
        public static string Install(Stream payload, Options o)
        {
            Stage(0);
            string target = Path.GetFullPath(o.Target ?? DefaultTarget).TrimEnd('\\'), data = Path.GetFullPath(DefaultData(o)).TrimEnd('\\');
            string parent = Path.GetDirectoryName(target), name = Path.GetFileName(target);
            if (data.Equals(target, StringComparison.OrdinalIgnoreCase) || data.StartsWith(target + "\\", StringComparison.OrdinalIgnoreCase) ||
                target.StartsWith(data + "\\", StringComparison.OrdinalIgnoreCase))
                throw new SetupException(7, "Katalog danych (" + data + ") i katalog programu (" + target + ") muszą być rozdzielne — dane nie mogą leżeć w katalogu programu.");
            Directory.CreateDirectory(parent);
            using (ZipArchive zip = new ZipArchive(payload, ZipArchiveMode.Read))
            {
                ZipArchiveEntry rel = zip.GetEntry("release.json"), sums = zip.GetEntry("files.sha256");
                if (rel == null || sums == null) throw new SetupException(6, "Pakiet instalacyjny jest niekompletny.");
                string release = new StreamReader(rel.Open(), Encoding.UTF8).ReadToEnd(), version = Str(release, "version");
                string old = Directory.Exists(target) ? InstalledVersion(target) : null;
                if (Directory.Exists(target) && old == null && Directory.GetFileSystemEntries(target).Length > 0)
                    throw new SetupException(7, "Katalog " + target + " nie jest pusty i nie zawiera instalacji ProjectFlow AI — wybierz inny katalog.");
                long needed = 0;
                int longest = 0;
                foreach (ZipArchiveEntry e in zip.Entries) { needed += e.Length; longest = Math.Max(longest, e.FullName.Length); }
                int budget = 259 - 1 - longest - 5;  // Windows MAX_PATH; ".prev" while swapping (staging names are shorter)
                if (target.Length > budget)
                    throw new SetupException(8, string.Format("Ścieżka katalogu programu ma {0} znaków, a może mieć najwyżej {1} (limit ścieżek Windows) — wybierz krótszy katalog, np. {2}.",
                        target.Length, budget, DefaultTarget.Length <= budget ? DefaultTarget : @"C:\ProjectFlow AI"));
                DriveInfo drive = new DriveInfo(Path.GetPathRoot(target));
                if (drive.AvailableFreeSpace < needed + 300L * 1024 * 1024)
                    throw new SetupException(5, string.Format("Za mało miejsca na dysku {0}: potrzeba ok. {1} MB.", drive.Name, (needed >> 20) + 300));
                Log("Wersja pakietu: " + version + (old != null ? " (aktualizacja z " + old + ")" : " (nowa instalacja)"));
                RequireLauncherClosed();
                StopApp(data);
                foreach (string stale in Directory.GetDirectories(parent, "~pfnew-*"))  // left by an interrupted installation
                {
                    try { Directory.Delete(stale, true); Log("Usunięto pozostałość przerwanej instalacji: " + stale); } catch (IOException) { }
                }

                if (Directory.Exists(Path.Combine(parent, name + ".prev")))
                    throw new SetupException(4, "Poprzednia aktualizacja czeka na decyzję administratora (katalog " + name + ".prev). Zatwierdź ją albo wycofaj w aplikacji (Administracja → Centrum diagnostyki) albo wycofaj Maintenance.exe /rollback, potem zainstaluj ponownie.");
                string staging = Path.Combine(parent, "~pfnew-" + Guid.NewGuid().ToString("N").Substring(0, 8));
                Stage(1);
                Log("Rozpakowywanie i kontrola sum SHA-256…");
                int files = 0, done = 0;
                foreach (ZipArchiveEntry e in zip.Entries) if (!e.FullName.EndsWith("/")) files++;
                Dictionary<string, string> expected = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                foreach (string line in new StreamReader(sums.Open(), Encoding.UTF8).ReadToEnd().Split('\n'))
                {
                    string l = line.Trim();
                    if (l.Length > 66) expected[l.Substring(66).Replace('/', '\\')] = l.Substring(0, 64);
                }
                try
                {
                    string root = Path.GetFullPath(staging) + "\\";
                    foreach (ZipArchiveEntry e in zip.Entries)
                    {
                        if (e.FullName.EndsWith("/")) continue;
                        string dest = Path.GetFullPath(Path.Combine(staging, e.FullName.Replace('/', '\\')));
                        if (!dest.StartsWith(root, StringComparison.OrdinalIgnoreCase)) throw new SetupException(6, "Nieprawidłowa ścieżka w pakiecie: " + e.FullName);
                        Directory.CreateDirectory(Path.GetDirectoryName(dest));
                        using (Stream src = e.Open()) using (FileStream fs = File.Create(dest)) src.CopyTo(fs);
                        string rel_ = e.FullName.Replace('/', '\\');
                        if (rel_ == "files.sha256") continue;
                        string want;
                        if (!expected.TryGetValue(rel_, out want)) throw new SetupException(6, "Plik spoza manifestu pakietu: " + e.FullName);
                        using (FileStream fs = File.OpenRead(dest))
                            if (Sha256(fs) != want) throw new SetupException(6, "Niezgodna suma kontrolna: " + e.FullName);
                        expected.Remove(rel_);
                        Files(++done, files);
                    }
                    if (expected.Count > 0) throw new SetupException(6, "Brak plików z manifestu pakietu (" + expected.Count + ").");

                    if (HasData(data))
                    {
                        Stage(2);
                        int code = RunPython(staging, data, "check-upgrade");  // the NEW program decides whether it may open the data
                        if (code == 3) throw new SetupException(3, "Dane w " + data + " pochodzą z nowszej wersji programu — instalacja starszej wersji przerwana.");
                        if (code != 0) throw new SetupException(2, "Kontrola zgodności danych nie powiodła się (kod " + code + ").");
                        if (old != null && old != version && RunPython(staging, data, "backup", "--reason", "PRE_UPGRADE") != 0)
                            throw new SetupException(2, "Nie udało się utworzyć kopii PRE_UPGRADE — aktualizacja przerwana, nic nie zmieniono.");
                    }

                    Stage(3);
                    string previous = null;
                    if (Directory.Exists(target))
                    {
                        previous = Path.Combine(parent, name + ".prev");
                        try { Directory.Move(target, previous); }
                        catch (IOException ex) { throw new SetupException(4, "Pliki programu są w użyciu — zamknij ProjectFlow AI (" + ex.Message + ")."); }
                    }
                    try { Directory.Move(staging, target); }
                    catch (Exception)
                    {
                        if (previous != null) Directory.Move(previous, target);  // nothing half-installed: the old version is back
                        throw;
                    }
                    File.WriteAllText(Path.Combine(target, "install-state.json"),
                        "{\"version\": \"" + version + "\", \"previous_version\": " + (old == null ? "null" : "\"" + old + "\"") +
                        ", \"previous_dir\": " + (previous == null ? "null" : "\"" + previous.Replace("\\", "\\\\") + "\"") +
                        ", \"data\": \"" + data.Replace("\\", "\\\\") + "\", \"installed_at\": \"" + DateTime.UtcNow.ToString("s") + "Z\"}", new UTF8Encoding(false));
                }
                finally
                {
                    if (Directory.Exists(staging)) { try { Directory.Delete(staging, true); } catch (IOException) { } }
                }
                Stage(4);
                Shortcuts(target, o);
                Register(target, version);
                Log("Zainstalowano ProjectFlow AI " + version + " w " + target + ". Dane: " + data);
                return target;
            }
        }

        public static void Shortcuts(string target, Options o)
        {
            string exe = Path.Combine(target, "ProjectFlow AI.exe");
            if (o.Desktop) Link(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppName + ".lnk"), exe, "", target);
            if (o.StartMenu)
            {
                string dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppName);
                Directory.CreateDirectory(dir);
                Link(Path.Combine(dir, AppName + ".lnk"), exe, "", target);
                Link(Path.Combine(dir, "Odinstaluj " + AppName + ".lnk"), Path.Combine(target, "Maintenance.exe"), "/uninstall", target);
                Link(Path.Combine(dir, "Dokumentacja.lnk"), Path.Combine(target, "Dokumentacja"), "", target);
            }
        }

        static void Link(string path, string targetPath, string args, string workDir)
        {
            Type t = Type.GetTypeFromProgID("WScript.Shell");
            object shell = Activator.CreateInstance(t);
            object lnk = t.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { path });
            Type lt = lnk.GetType();
            lt.InvokeMember("TargetPath", BindingFlags.SetProperty, null, lnk, new object[] { targetPath });
            lt.InvokeMember("Arguments", BindingFlags.SetProperty, null, lnk, new object[] { args });
            lt.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, lnk, new object[] { workDir });
            lt.InvokeMember("IconLocation", BindingFlags.SetProperty, null, lnk, new object[] { Path.Combine(workDir, "ProjectFlow AI.exe") + ",0" });
            lt.InvokeMember("Save", BindingFlags.InvokeMethod, null, lnk, null);
        }

        static void Register(string target, string version)
        {
            using (RegistryKey k = Registry.CurrentUser.CreateSubKey(RegKey))
            {
                k.SetValue("DisplayName", AppName);
                k.SetValue("DisplayVersion", version);
                k.SetValue("Publisher", "ProjectFlow AI (Michał Gomółka)");
                k.SetValue("InstallLocation", target);
                k.SetValue("DisplayIcon", Path.Combine(target, "ProjectFlow AI.exe") + ",0");
                k.SetValue("UninstallString", "\"" + Path.Combine(target, "Maintenance.exe") + "\" /uninstall");
                k.SetValue("QuietUninstallString", "\"" + Path.Combine(target, "Maintenance.exe") + "\" /uninstall /S");
                k.SetValue("NoModify", 1, RegistryValueKind.DWord); k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
        }

        // --- maintenance: uninstall / rollback / cleanup (run from a temporary copy: the program directory is removed) ---
        public static string Uninstall(string target, Options o)
        {
            if (InstalledVersion(target) == null) throw new SetupException(7, target + " nie jest instalacją ProjectFlow AI.");
            string data = Path.GetFullPath(DefaultData(o)).TrimEnd('\\');
            Stage(0);  // the stages of the uninstall window (UninstallForm)
            RequireLauncherClosed();
            StopApp(data);
            Stage(1);
            foreach (string lnk in new[] { Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppName + ".lnk") })
                if (File.Exists(lnk)) File.Delete(lnk);
            string menu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppName);
            if (Directory.Exists(menu)) Directory.Delete(menu, true);
            string parent = Path.GetDirectoryName(target), name = Path.GetFileName(target);
            foreach (string suffix in new[] { ".prev", ".failed" })
                if (Directory.Exists(Path.Combine(parent, name + suffix))) Directory.Delete(Path.Combine(parent, name + suffix), true);
            MoveAsideRunningImage(target);
            Directory.Delete(target, true);
            Stage(2);
            Registry.CurrentUser.DeleteSubKeyTree(RegKey, false);  // only after the files are gone: a failed removal can be repeated
            Log("Usunięto program z " + target + ".");
            if (o.PurgeData)
            {
                Stage(3);
                if (File.Exists(Path.Combine(data, "config.json")) && !data.StartsWith(target, StringComparison.OrdinalIgnoreCase))
                {
                    Directory.Delete(data, true);
                    Log("Usunięto dane z " + data + " (na wyraźne żądanie).");
                }
                else Log("Pominięto usuwanie danych: " + data + " nie wygląda na katalog danych ProjectFlow AI.");
            }
            else Log("Dane zachowane w " + data + " (bazy, kopie zapasowe, dzienniki).");
            return data;
        }

        // The copy a rollback restores: the requested one, else the one recorded when this version first opened the data, else
        // (not opened yet) the newest — the same order as ops._restore_point; never another copy instead of a named one.
        static string RestorePoint(string data, string request, string current)
        {
            string app = Path.Combine(data, "app_version.json"), dir = Path.Combine(data, "backups"), named = null;
            if (File.Exists(request)) named = Str(File.ReadAllText(request, Encoding.UTF8), "pre_upgrade");
            if (named == null && File.Exists(app))
            {
                string a = File.ReadAllText(app, Encoding.UTF8);
                if (Str(a, "version") == current) named = Str(a, "pre_upgrade");
            }
            if (named != null)
            {
                string path = Path.Combine(dir, named);
                if (!Regex.IsMatch(named, "^pf-backup-[0-9]{8}T[0-9]{6}Z(-[0-9]{1,3})?-pre_upgrade\\.zip$") || !File.Exists(path))
                    throw new SetupException(2, "Brak kopii PRE_UPGRADE tej aktualizacji (" + named + ") — wycofanie przerwane, nic nie zmieniono.");
                return path;
            }
            string[] backups = Directory.Exists(dir) ? Directory.GetFiles(dir, "pf-backup-*-pre_upgrade.zip") : new string[0];
            if (backups.Length == 0) throw new SetupException(2, "Brak kopii PRE_UPGRADE — wycofanie przerwane, nic nie zmieniono.");
            Array.Sort(backups, delegate(string x, string y)
            {   // creation stamp in the name, then the file time (copies made in the same second)
                int c = string.CompareOrdinal(Path.GetFileName(x).Split('-')[2], Path.GetFileName(y).Split('-')[2]);
                return c != 0 ? c : File.GetLastWriteTimeUtc(x).CompareTo(File.GetLastWriteTimeUtc(y));
            });
            return backups[backups.Length - 1];
        }

        // An administrator confirmed exactly this upgrade (upgrade_decision.json, written by the application).
        static bool Confirmed(string data, string current)
        {
            string app = Path.Combine(data, "app_version.json"), decision = Path.Combine(data, "upgrade_decision.json");
            if (!File.Exists(app) || !File.Exists(decision) || current == null) return false;
            string a = File.ReadAllText(app, Encoding.UTF8), d = File.ReadAllText(decision, Encoding.UTF8);
            return Str(a, "version") == current && Str(d, "decision") == "CONFIRMED" && Str(d, "version") == current
                && Str(a, "pre_upgrade") == Str(d, "pre_upgrade");
        }

        public static string Rollback(string target, Options o)
        {
            string parent = Path.GetDirectoryName(target), name = Path.GetFileName(target), data = Path.GetFullPath(DefaultData(o)).TrimEnd('\\');
            string prev = Path.Combine(parent, name + ".prev"), failedVersion = InstalledVersion(target) ?? "unknown";
            string request = Path.Combine(data, "upgrade_rollback.request");
            bool restored = false;
            try
            {
                if (!Directory.Exists(prev)) throw new SetupException(2, "Brak poprzedniej wersji programu do przywrócenia (aktualizacja została zatwierdzona).");
                Stage(0);  // the stages of the rollback window (RollbackForm)
                RequireLauncherClosed(o.WaitLauncher ? 180 : 0);
                StopApp(data);
                if (Confirmed(data, InstalledVersion(target)))  // the previous version may be only partly removed
                    throw new SetupException(2, "Aktualizacja została zatwierdzona — wycofanie przerwane, nic nie zmieniono.");
                if (HasData(data))
                {   // the previous program must accept its PRE_UPGRADE backup BEFORE anything is changed
                    Stage(1);
                    string archive = RestorePoint(data, request, InstalledVersion(target));
                    if (RunPython(prev, data, "verify", archive) != 0)
                        throw new SetupException(2, "Kopia PRE_UPGRADE nie przeszła weryfikacji poprzedniej wersji — wycofanie przerwane, nic nie zmieniono.");
                    // 0.3.0: the CURRENT program checks that the copy has exactly the previous program's schema, saves the current data
                    // (PRE_ROLLBACK) and restores the copy — the previous program never has to open data of a newer schema; it refuses
                    // when the copy verified here is not the restore point of this upgrade
                    Stage(2);
                    if (RunPython(target, data, "rollback-prepare", archive, "--previous-program", prev) != 0)
                        throw new SetupException(2, "Przygotowanie wycofania nie powiodło się (zgodność kopii PRE_UPGRADE lub kopia PRE_ROLLBACK) — nic nie zmieniono; szczegóły powyżej.");
                    restored = true;
                }
                Stage(3);
                string failed = Path.Combine(parent, name + ".failed");
                if (Directory.Exists(failed)) Directory.Delete(failed, true);
                string aside = MoveAsideRunningImage(target);
                try { Directory.Move(target, failed); }
                catch (Exception) { RestoreImage(aside, target); throw; }
                try { Directory.Move(prev, target); }
                catch (Exception) { Directory.Move(failed, target); RestoreImage(aside, target); throw; }
                Stage(4);
                if (HasData(data))
                {
                    int code = RunPython(target, data, "check-upgrade");  // the previous program confirms it may open the restored data
                    if (code != 0) Log("Uwaga: kontrola zgodności przywróconej wersji zakończona kodem " + code + " — szczegóły powyżej.");
                }
                Register(target, InstalledVersion(target) ?? "?");
                Log("Przywrócono wersję " + InstalledVersion(target) + ". Wycofana wersja " + failedVersion + ": " + failed);
                WriteRollbackResult(data, "OK", failedVersion, InstalledVersion(target), "");
                return target;
            }
            catch (Exception ex)
            {
                string detail = ex.Message + (restored ? " Dane przywrócono do stanu sprzed aktualizacji, program bez zmian — przy starcie dane zostaną ponownie zaktualizowane; bieżące dane są w kopii PRE_ROLLBACK." : "");
                WriteRollbackResult(data, "FAILED", failedVersion, null, detail);
                throw;
            }
            finally
            {
                try { if (File.Exists(request)) File.Delete(request); } catch (IOException) { }  // never retried in a loop: the administrator decides again
            }
        }

        private static string Esc(string s) { return (s ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\r", " ").Replace("\n", " "); }

        public static void WriteRollbackResult(string data, string result, string from, string to, string detail)
        {
            if (!Directory.Exists(data)) return;
            try
            {
                File.WriteAllText(Path.Combine(data, "upgrade_rollback.result.json"),
                    "{\"result\": \"" + result + "\", \"from\": \"" + Esc(from) + "\", \"to\": " + (to == null ? "null" : "\"" + Esc(to) + "\"") +
                    ", \"detail\": \"" + Esc(detail) + "\", \"at\": \"" + DateTime.UtcNow.ToString("s") + "Z\"}", new UTF8Encoding(false));
            }
            catch (IOException) { }
        }

        // The maintenance tool started from the program directory waits for its temporary copy (to report the exit code),
        // so its image is still running: it cannot be deleted and pins the directory, but a running image can be renamed.
        // It is moved out of the way (to %TEMP%, or next to the program directory when %TEMP% is on another volume).
        public static string MoveAsideRunningImage(string dir)
        {
            string running = Path.Combine(dir, "Maintenance.exe");
            if (!File.Exists(running)) return null;
            try { File.Delete(running); return null; } catch (IOException) { } catch (UnauthorizedAccessException) { }
            string id = Guid.NewGuid().ToString("N").Substring(0, 8);
            string aside = Path.Combine(Path.GetTempPath(), "ProjectFlowAI-Maintenance-old-" + id + ".exe");
            try { File.Move(running, aside); }
            catch (IOException)
            {
                aside = Path.Combine(Path.GetDirectoryName(dir), "~pf-maintenance-" + id + ".tmp");
                File.Move(running, aside);
            }
            return aside;
        }

        public static void RestoreImage(string aside, string dir)
        {
            if (aside == null) return;
            try { File.Move(aside, Path.Combine(dir, "Maintenance.exe")); }
            catch (Exception ex) { Log("Uwaga: nie przywrócono Maintenance.exe (" + ex.Message + ") — kopia w " + aside); }
        }

        public static void SweepAsideImages(string target)
        {
            List<string> old = new List<string>(Directory.GetFiles(Path.GetTempPath(), "ProjectFlowAI-Maintenance-*.exe"));
            string parent = Path.GetDirectoryName(target);
            if (Directory.Exists(parent)) old.AddRange(Directory.GetFiles(parent, "~pf-maintenance-*.tmp"));
            foreach (string f in old)
                try { File.Delete(f); } catch (IOException) { } catch (UnauthorizedAccessException) { }  // still running: next time
        }

        public static void Cleanup(string target, string data)
        {
            // 0.3.0: the previous version is removed only after an ADMINISTRATOR confirmed the upgrade of exactly this version
            // (upgrade_decision.json, written by the application) and the installed version has opened the data
            if (!Confirmed(data, InstalledVersion(target))) return;
            string parent = Path.GetDirectoryName(target), name = Path.GetFileName(target);
            string prev = Path.Combine(parent, name + ".prev");
            if (Directory.Exists(prev)) { try { Directory.Delete(prev, true); Log("Usunięto potwierdzoną poprzednią wersję: " + prev); } catch (IOException) { } }
        }
    }

    // The installation wizard: Powitanie → Katalog → Instalacja → Zakończenie. The installation itself is Core.Install (the
    // same code as the silent mode) on a worker thread; the wizard shows its real stages and the files actually verified.
    public class SetupForm : ShellForm
    {
        private static readonly string[] Steps = { "Powitanie", "Katalog", "Instalacja", "Zakończenie" };
        public static readonly string[] Stages = {
            "Sprawdzenie pakietu, miejsca na dysku i działającej aplikacji",
            "Rozpakowanie plików i kontrola sum SHA-256",
            "Kontrola zgodności danych i kopia zapasowa",
            "Umieszczenie programu w katalogu docelowym",
            "Skróty i rejestracja w systemie Windows" };

        private readonly string version, logPath;
        private readonly Action<string> fileLog;
        private readonly long needed;
        private readonly int longest;
        private readonly StepBar bar = new StepBar(Steps);
        private readonly Button back = Look.Button("Wstecz", false), next = Look.Button("Dalej", true), cancel = Look.Button("Anuluj", false);
        private readonly System.Windows.Forms.Timer tick = new System.Windows.Forms.Timer();
        private readonly StringBuilder log = new StringBuilder();
        private readonly object logLock = new object();
        private int step;
        private string target, upgradeFrom, installed, failure;
        private int failureCode;
        private bool desktop = true, menu = true, launch = true, details, running;
        private volatile int stage = -1, filesDone, filesTotal;
        private bool[] reached = new bool[Stages.Length];
        private TextBox dirBox, logBox;
        private LinkLabel detailsLink;
        private int baseHeight;  // client height without the technical log
        private int pageBottom;  // bottom of the current page's content, without the technical log
        private Label dirState, progressText, startNote;
        private int firstBelowState;
        private StageList stages;
        private ProgressBar progress;

        public SetupForm(string version, Action<string> fileLog, string logPath)
        {
            this.version = version; this.fileLog = fileLog; this.logPath = logPath;
            using (ZipArchive zip = new ZipArchive(Payload(), ZipArchiveMode.Read))
                foreach (ZipArchiveEntry e in zip.Entries) { needed += e.Length; longest = Math.Max(longest, e.FullName.Length); }
            target = Core.RegisteredTarget() ?? Core.DefaultTarget;
            bar.Height = Look.Px(50);
            Shell("Instalator ProjectFlow AI " + version, "ProjectFlow AI", "Instalator  ·  wersja " + version, bar, 640, 560);
            baseHeight = ClientSize.Height;
            back.Click += delegate { if (step == 1) ShowStep(0); else if (step == 3) ShowStep(1); };
            next.Click += delegate { Next(); };
            cancel.Click += delegate { Close(); };
            tick.Interval = 120;
            tick.Tick += delegate { Progress(); };
            Core.Log = delegate(string line)
            {
                lock (logLock)
                {
                    log.AppendLine(line);
                    if (fileLog != null) fileLog(line);
                }
                try { if (IsHandleCreated) BeginInvoke((MethodInvoker)SyncLog); } catch (InvalidOperationException) { }
            };
            ShowStep(0);
        }

        private static Stream Payload() { return Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"); }
        private static string Mb(long bytes) { return ((bytes >> 20) + 1).ToString("N0"); }
        private static string Data() { return Path.GetFullPath(Core.DefaultData(new Options())).TrimEnd('\\'); }

        private string VersionAt(string dir)
        {
            try { return Directory.Exists(dir) ? Core.InstalledVersion(dir) : null; } catch (Exception) { return null; }
        }

        private void ShowStep(int s)
        {
            step = s; bar.Current = s;
            if (s < 2) { failure = null; failureCode = 0; }
            Column c = NewPage();
            dirBox = null; logBox = null; detailsLink = null; dirState = null; stages = null; startNote = null;
            if (s == 0) WelcomePage(c); else if (s == 1) FolderPage(c); else if (s == 2) InstallPage(c); else FinishPage(c);
            pageBottom = c.Y - (details && logBox != null ? logBox.Height : 0);
            EndPage(c);
            Buttons();
            SizeForDetails();
            if (dirBox != null) { dirBox.Focus(); dirBox.SelectionStart = dirBox.Text.Length; } else if (next.Visible) next.Focus();
        }

        private void Buttons()
        {
            bool failed = step == 3 && failure != null;
            List<Button> list = new List<Button>();
            if (step == 1 || failed) list.Add(back);
            if (step != 2) list.Add(next);
            if (step < 2) list.Add(cancel);
            next.Text = step == 0 ? "Dalej" : step == 1 ? (VersionAt(target) != null ? "Aktualizuj" : "Zainstaluj") : failed ? "Zamknij" : "Zakończ";
            next.Enabled = step != 1 || dirState == null || dirState.ForeColor != Look.Danger;
            SetFooter(detailsLink != null ? new Control[] { detailsLink } : null, list.ToArray());
            AcceptButton = step == 2 ? null : next;
            CancelButton = step < 2 ? cancel : null;
        }

        private void Next()
        {
            if (step == 0) ShowStep(1);
            else if (step == 1) { if (CheckFolder() == null) Install(); }
            else if (step == 3)
            {
                if (running) return;  // the program is being started: a second request never starts it twice
                if (failure != null || !launch || installed == null) { Close(); return; }
                // The first start of a freshly written, unsigned program can wait while Windows (an antivirus) checks the file —
                // seen on a test machine: ~90 s. The window stays responsive and says so; it closes once the program has started.
                string exe = Path.Combine(installed, "ProjectFlow AI.exe");
                next.Enabled = false; next.Text = "Uruchamianie…"; SetFooter(null, next); Cursor = Cursors.AppStarting;
                if (startNote != null) startNote.Text = "Uruchamianie ProjectFlow AI. Przy pierwszym uruchomieniu system Windows może przez chwilę sprawdzać nowy program.";
                running = true; ControlBox = false;
                Thread starter = new Thread(delegate()
                {
                    string error = null;
                    try { Process.Start(exe); } catch (Exception ex) { error = ex.Message; }
                    try
                    {
                        BeginInvoke((MethodInvoker)delegate
                        {
                            running = false;
                            if (error != null) MessageBox.Show(this, "Nie udało się uruchomić ProjectFlow AI: " + error + "\n\nUruchom program skrótem albo z katalogu:\n" + installed,
                                                               "ProjectFlow AI", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                            Close();
                        });
                    }
                    catch (InvalidOperationException) { }
                });
                starter.IsBackground = false;  // the process does not end before the program has been started
                starter.Start();
            }
        }

        // --- 1. Powitanie ---
        private void WelcomePage(Column c)
        {
            string old = VersionAt(target);
            bool upgrade = old != null && old != version, repair = old != null && old == version;
            c.Text(upgrade ? "Aktualizacja ProjectFlow AI" : repair ? "Ponowna instalacja ProjectFlow AI" : "Instalacja ProjectFlow AI", Look.Strong(14f), Look.Text, 6);
            c.Text(upgrade ? "Na tym komputerze jest wersja " + old + ". Instalator zaktualizuje ją do wersji " + version + "."
                   : repair ? "Wersja " + version + " jest już zainstalowana. Instalator zainstaluje ją ponownie w tym samym katalogu."
                   : "ProjectFlow AI zbiera w jednym miejscu informacje o projektach — zadania, harmonogram, dokumentację i materiały. Program działa na tym komputerze i otwiera się w przeglądarce.",
                   Look.Font(10f), Look.Text2, 18);
            c.Bullet("Instalacja tylko dla bieżącego użytkownika Windows — bez uprawnień administratora.", Look.Accent, 8);
            c.Bullet("Dane (bazy, kopie zapasowe, dzienniki) są przechowywane osobno od programu. Aktualizacja ani odinstalowanie programu ich nie usuwa.", Look.Accent, 8);
            if (upgrade)
                c.Bullet("Przed aktualizacją instalator wykona kopię zapasową danych. Poprzednia wersja programu pozostaje na dysku, dopóki administrator nie zatwierdzi aktualizacji w aplikacji — do tego czasu można ją przywrócić.", Look.Accent, 8);
            else
                c.Bullet("Program zajmie ok. " + Mb(needed) + " MB na dysku.", Look.Accent, 8);
            c.Gap(12);
            c.Note("Pakiet nie jest podpisany cyfrowo, więc Windows może pokazać ostrzeżenie „Nieznany wydawca”. Sumę kontrolną SHA-256 tego pliku możesz porównać z manifestem wydania.",
                   Look.Canvas, Look.Border, Look.Text2, 0);
        }

        // --- 2. Katalog ---
        private void FolderPage(Column c)
        {
            c.Text("Gdzie zainstalować program?", Look.Strong(14f), Look.Text, 6);
            c.Text("Zalecamy katalog domyślny — nie wymaga uprawnień administratora.", Look.Font(10f), Look.Text2, 18);
            c.Text("Katalog programu", Look.Strong(9.5f), Look.Text, 6);
            dirBox = new TextBox();
            dirBox.Font = Look.Font(9.5f); dirBox.Text = target;
            Button change = Look.Button("Zmień…", false);
            int bw = Look.ButtonWidth(change, 96), th = dirBox.PreferredHeight;
            dirBox.SetBounds(c.Left, c.Y, c.Width - bw - Look.Px(8), th);
            change.SetBounds(c.Left + c.Width - bw, c.Y - Look.Px(1), bw, th + Look.Px(2));
            Body.Controls.Add(dirBox); Body.Controls.Add(change);
            c.Y += th + Look.Px(8);
            dirState = c.Text(" ", Look.Font(9f), Look.Text2, 20);
            firstBelowState = Body.Controls.Count;
            c.Text("Dane aplikacji", Look.Strong(9.5f), Look.Text, 4);
            c.Text(Data(), Look.Font(9.5f), Look.Text2, 3);
            c.Text(File.Exists(Core.LauncherSettings) ? "Katalog ustawiony wcześniej w launcherze — pozostaje bez zmian."
                                                      : "Przy pierwszym uruchomieniu potwierdzisz ten katalog albo wybierzesz inny.", Look.Font(9f), Look.Text3, 20);
            c.Text("Skróty", Look.Strong(9.5f), Look.Text, 6);
            CheckBox d = Check("Na pulpicie", desktop), m = Check("W menu Start", menu);
            Size ds = d.GetPreferredSize(Size.Empty), ms = m.GetPreferredSize(Size.Empty);
            d.SetBounds(c.Left, c.Y, ds.Width, ds.Height);
            m.SetBounds(c.Left + ds.Width + Look.Px(28), c.Y, ms.Width, ms.Height);
            d.CheckedChanged += delegate { desktop = d.Checked; };
            m.CheckedChanged += delegate { menu = m.Checked; };
            Body.Controls.Add(d); Body.Controls.Add(m);
            c.Y += Math.Max(ds.Height, ms.Height);
            dirBox.TextChanged += delegate { target = dirBox.Text.Trim(); FolderState(); };
            change.Click += delegate
            {
                using (FolderBrowserDialog dlg = new FolderBrowserDialog())
                {
                    dlg.Description = "Wybierz katalog, w którym zostanie utworzony katalog „" + Core.AppName + "”.";
                    if (dlg.ShowDialog(this) != DialogResult.OK) return;
                    string chosen = dlg.SelectedPath;
                    dirBox.Text = VersionAt(chosen) != null || Path.GetFileName(chosen.TrimEnd('\\')) == Core.AppName ? chosen : Path.Combine(chosen, Core.AppName);
                }
            };
            FolderState();
        }

        private CheckBox Check(string text, bool on)
        {
            CheckBox b = new CheckBox();
            b.Text = text; b.Checked = on; b.Font = Look.Font(9.5f); b.AutoSize = false; b.UseMnemonic = false; b.ForeColor = Look.Text; b.BackColor = Color.Transparent;
            return b;
        }

        // The same rules as Core.Install, checked before anything starts (Core.Install still enforces them).
        private string CheckFolder()
        {
            string t = (target ?? "").Trim();
            if (t.Length == 0) return "Podaj katalog programu.";
            string full;
            try
            {
                if (!Path.IsPathRooted(t) || t.StartsWith("\\\\")) return "Podaj pełną ścieżkę na dysku lokalnym, np. " + Core.DefaultTarget + ".";
                full = Path.GetFullPath(t).TrimEnd('\\');
            }
            catch (Exception) { return "To nie jest prawidłowa ścieżka katalogu."; }
            int budget = 259 - 1 - longest - 5;
            if (full.Length > budget)
                return string.Format("Ścieżka ma {0} znaków, a może mieć najwyżej {1} (limit ścieżek Windows). Wybierz krótszy katalog.", full.Length, budget);
            string data = Data();
            if (data.Equals(full, StringComparison.OrdinalIgnoreCase) || data.StartsWith(full + "\\", StringComparison.OrdinalIgnoreCase) ||
                full.StartsWith(data + "\\", StringComparison.OrdinalIgnoreCase))
                return "Katalog programu i katalog danych muszą być rozdzielne — wybierz inny katalog programu.";
            try
            {
                if (Directory.Exists(full) && VersionAt(full) == null && Directory.GetFileSystemEntries(full).Length > 0)
                    return "Ten katalog nie jest pusty i nie zawiera instalacji ProjectFlow AI. Wybierz pusty albo nowy katalog.";
                DriveInfo drive = new DriveInfo(Path.GetPathRoot(full));
                if (!drive.IsReady) return "Dysk " + drive.Name + " jest niedostępny.";
                if (drive.AvailableFreeSpace < needed + 300L * 1024 * 1024)
                    return "Za mało miejsca na dysku " + drive.Name + ": potrzeba ok. " + Mb(needed + 300L * 1024 * 1024) + " MB, wolne " + Mb(drive.AvailableFreeSpace) + " MB.";
            }
            catch (UnauthorizedAccessException) { return "Brak dostępu do tego katalogu. Wybierz katalog w swoim profilu użytkownika."; }
            catch (Exception ex) { return "Nie można sprawdzić katalogu: " + ex.Message; }
            return null;
        }

        private void FolderState()
        {
            if (dirState == null) return;
            string problem = CheckFolder(), text;
            if (problem != null) text = problem;
            else
            {
                string full = Path.GetFullPath(target).TrimEnd('\\'), old = VersionAt(full);
                DriveInfo drive = new DriveInfo(Path.GetPathRoot(full));
                text = (old != null ? "W tym katalogu jest wersja " + old + " — zostanie zaktualizowana.  " : "") +
                       "Potrzeba ok. " + Mb(needed) + " MB, wolne na dysku " + drive.Name.TrimEnd('\\') + " " + (drive.AvailableFreeSpace >> 30).ToString("N0") + " GB.";
            }
            string fitted = Look.Fit(text, dirState.Font, dirState.Width);
            int h = Look.TextHeight(fitted, dirState.Font, dirState.Width) + Look.Px(2), delta = h - dirState.Height;
            dirState.Text = fitted; dirState.ForeColor = problem != null ? Look.Danger : Look.Text2;
            if (delta != 0)
            {
                dirState.Height = h;
                for (int i = firstBelowState; i < Body.Controls.Count; i++) Body.Controls[i].Top += delta;
            }
            if (step == 1) Buttons();
        }

        // --- 3. Instalacja ---
        private void Install()
        {
            Options o = new Options();
            o.Target = target; o.Desktop = desktop; o.StartMenu = menu;
            upgradeFrom = VersionAt(Path.GetFullPath(target));
            reached = new bool[Stages.Length]; stage = -1; filesDone = 0; filesTotal = 0; installed = null; failure = null;
            running = true;
            Core.Stage = delegate(int s) { reached[s] = true; stage = s; };
            Core.Files = delegate(int done, int total) { filesTotal = total; filesDone = done; };
            ShowStep(2);
            ControlBox = false;
            tick.Start();
            Thread worker = new Thread(delegate()
            {
                string result = null, error = null;
                int code = 0;
                try { using (Stream payload = Payload()) result = Core.Install(payload, o); }
                catch (SetupException ex) { error = ex.Message; code = ex.Code; Core.Log("BŁĄD [" + ex.Code + "]: " + ex.Message); }
                catch (Exception ex) { error = ex.Message; code = 2; Core.Log("BŁĄD: " + ex); }
                try { BeginInvoke((MethodInvoker)delegate { Finished(result, error, code); }); } catch (InvalidOperationException) { }
            });
            worker.SetApartmentState(ApartmentState.STA);  // shortcuts are created through a COM object
            worker.IsBackground = true;
            worker.Start();
        }

        private void Finished(string result, string error, int code)
        {
            tick.Stop();
            Progress();
            running = false; ControlBox = true;
            Core.Stage = delegate(int s) { }; Core.Files = delegate(int d, int t) { };
            installed = result; failure = error; failureCode = code;
            ShowStep(3);
        }

        private void InstallPage(Column c)
        {
            c.Text(upgradeFrom != null ? "Aktualizowanie ProjectFlow AI" : "Instalowanie ProjectFlow AI", Look.Strong(14f), Look.Text, 6);
            c.Text("Nie zamykaj tego okna do zakończenia instalacji.", Look.Font(10f), Look.Text2, 18);
            stages = c.Stages(Stages);
            c.Gap(14);
            progress = c.Add(new ProgressBar(), 10, 6);
            progress.Style = ProgressBarStyle.Marquee; progress.MarqueeAnimationSpeed = 30;
            progressText = c.Text("Przygotowanie…", Look.Font(9f), Look.Text3, 14);
            DetailsLink(c);
        }

        private void Progress()
        {
            if (stages == null) return;
            int s = stage;
            for (int i = 0; i < Stages.Length; i++)
                stages.Set(i, i < s ? (reached[i] ? Mark.Done : Mark.Skipped) : i == s ? Mark.Running : Mark.Pending);
            int total = filesTotal, done = filesDone;
            if (s == 1 && total > 0)
            {
                if (progress.Style != ProgressBarStyle.Continuous) { progress.Style = ProgressBarStyle.Continuous; progress.Minimum = 0; }
                progress.Maximum = total; progress.Value = Math.Min(done, total);
                progressText.Text = "Sprawdzone pliki: " + done.ToString("N0") + " z " + total.ToString("N0");
            }
            else if (s >= 0)
            {
                if (progress.Style != ProgressBarStyle.Marquee) progress.Style = ProgressBarStyle.Marquee;
                progressText.Text = Stages[s] + "…";
            }
        }

        // "Pokaż szczegóły" sits in the footer; the technical log is the last element of the page. Shown, it makes the window
        // taller by its own height (within the screen's working area), so the page itself does not scroll. A page taller than
        // the window (e.g. the upgrade summary with large text scaling) makes the window taller in the same way.
        private void DetailsLink(Column c)
        {
            detailsLink = Look.Link(details ? "Ukryj szczegóły" : "Pokaż szczegóły");
            logBox = new TextBox();
            logBox.Multiline = true; logBox.ReadOnly = true; logBox.ScrollBars = ScrollBars.Vertical; logBox.WordWrap = true;
            logBox.Font = Look.Mono(8.5f); logBox.BackColor = Look.Canvas; logBox.ForeColor = Look.Text2; logBox.BorderStyle = BorderStyle.FixedSingle;
            logBox.Visible = details;
            int top = c.Y;
            c.Add(logBox, 140, 0);
            if (!details) c.Y = top;  // a hidden log takes no room
            SyncLog();
            LinkLabel link = detailsLink;
            link.LinkClicked += delegate
            {
                details = !details;
                logBox.Visible = details;
                link.Text = details ? "Ukryj szczegóły" : "Pokaż szczegóły";
                link.Size = link.GetPreferredSize(Size.Empty);
                SizeForDetails();
            };
        }

        private void SizeForDetails()
        {
            bool shown = details && logBox != null && !logBox.IsDisposed;
            int wanted = Math.Max(baseHeight, ChromeHeight + pageBottom + Look.Px(14)) + (shown ? logBox.Height + Look.Px(8) : 0);
            if (ClientSize.Height == wanted) { if (shown) Body.ScrollControlIntoView(logBox); return; }
            FitPx(ClientSize.Width, wanted);
            if (IsHandleCreated)
            {   // a taller window stays on the screen
                Rectangle area = Screen.FromControl(this).WorkingArea;
                if (Bottom > area.Bottom) Top = Math.Max(area.Top, area.Bottom - Height);
            }
            if (shown) Body.ScrollControlIntoView(logBox);
        }

        private void SyncLog()
        {
            if (logBox == null || logBox.IsDisposed) return;
            string all;
            lock (logLock) all = log.ToString();
            if (logBox.TextLength == all.Length) return;
            logBox.Text = all;
            logBox.SelectionStart = all.Length;
            logBox.ScrollToCaret();
        }

        // --- 4. Zakończenie ---
        private void FinishPage(Column c)
        {
            if (failure != null)
            {
                c.Text("Instalacja nie została ukończona", Look.Strong(14f), Look.Text, 10);
                c.Note(failure, Look.DangerBg, Look.Rgb(0xF2C9C5), Look.Text, 12);
                c.Text(Advice(failureCode), Look.Font(9.5f), Look.Text2, 12);
                if (logPath != null) c.Text("Dziennik instalacji: " + logPath, Look.Font(8.5f), Look.Text3, 10);
                DetailsLink(c);
                return;
            }
            bool upgrade = upgradeFrom != null && upgradeFrom != version;
            c.Text(upgrade ? "Aktualizacja zakończona" : "Instalacja zakończona", Look.Strong(14f), Look.Text, 6);
            c.Text("ProjectFlow AI " + version + " jest gotowy do pracy.", Look.Font(10f), Look.Text2, 18);
            c.Text("Co dalej?", Look.Strong(9.5f), Look.Text, 4);
            c.Text("Launcher ProjectFlow AI uruchomi aplikację i otworzy ją w przeglądarce." +
                   (upgradeFrom == null ? " Przy pierwszym uruchomieniu utworzysz konto administratora i organizację." : ""), Look.Font(9.5f), Look.Text2, upgrade ? 6 : 16);
            if (upgrade)
                c.Text("Po uruchomieniu administrator zatwierdza aktualizację w aplikacji (Administracja → Centrum diagnostyki) albo ją wycofuje. Do tego czasu poprzednia wersja programu pozostaje na dysku.",
                       Look.Font(9.5f), Look.Text2, 16);
            c.Text("Program", Look.Strong(9f), Look.Text, 2);
            c.Text(installed, Look.Font(9.5f), Look.Text2, 10);
            c.Text("Dane", Look.Strong(9f), Look.Text, 2);
            c.Text(Data(), Look.Font(9.5f), Look.Text2, 16);
            CheckBox run = Check("Uruchom ProjectFlow AI teraz", launch);
            run.CheckedChanged += delegate { launch = run.Checked; };
            c.AddPx(run, run.GetPreferredSize(Size.Empty).Height, 6);
            startNote = c.Text(Look.Fit("Uruchamianie ProjectFlow AI. Przy pierwszym uruchomieniu system Windows może przez chwilę sprawdzać nowy program.", Look.Font(9f), c.Width),
                               Look.Font(9f), Look.AccentText, 8);
            startNote.Text = "";  // the room is kept, the text appears when the program is being started
            if (logPath != null) c.Text("Dziennik instalacji: " + logPath, Look.Font(8.5f), Look.Text3, 0);
        }

        private static string Advice(int code)
        {
            switch (code)
            {
                case 3: return "Ta wersja jest starsza niż dane na tym komputerze. Zainstaluj wersję, która utworzyła dane, albo nowszą.";
                case 4: return "Zamknij ProjectFlow AI (ikona w zasobniku → Zakończ launcher) i kliknij „Wstecz”, aby spróbować ponownie.";
                case 5: return "Zwolnij miejsce na dysku albo kliknij „Wstecz” i wybierz inny dysk.";
                case 6: return "Plik instalatora jest uszkodzony albo niekompletny. Pobierz go ponownie i porównaj sumę SHA-256 z manifestem wydania.";
                case 7: case 8: return "Kliknij „Wstecz” i wybierz inny katalog programu.";
                default: return "Przebieg instalacji opisuje dziennik poniżej. Możesz kliknąć „Wstecz” i spróbować ponownie.";
            }
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (running && e.CloseReason == CloseReason.UserClosing)
            {
                e.Cancel = true;
                MessageBox.Show("Instalacja jest w toku. Poczekaj na jej zakończenie.", "ProjectFlow AI", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            base.OnFormClosing(e);
        }
    }

#if !SETUP
    // A maintenance operation in one window: a confirmation page → the real stages of the operation (Core.Stage) → the
    // result. The window cannot be closed while the operation runs.
    public abstract class OperationForm : ShellForm
    {
        protected readonly Button Done = Look.Button("Zamknij", true);
        private readonly System.Windows.Forms.Timer tick = new System.Windows.Forms.Timer();
        private readonly bool[] reached = new bool[8];
        private StageList stages;
        private volatile int stage = -1;
        protected bool Running { get; private set; }
        public int ExitCode { get; private set; }

        protected OperationForm()
        {
            Done.Click += delegate { Close(); };
            tick.Interval = 150;
            tick.Tick += delegate { ShowStages(); };
        }

        protected bool Reached(int i) { return reached[i]; }

        private void ShowStages()
        {
            if (stages == null) return;
            int s = stage;
            for (int i = 0; i < stages.Count; i++) stages.Set(i, i < s ? (reached[i] ? Mark.Done : Mark.Skipped) : i == s ? Mark.Running : Mark.Pending);
        }

        // The work runs on a worker thread while the page shows its stages; then result(page, value, error, code) fills the
        // result page (error == null: success).
        protected void Execute(string heading, string[] names, string note, Func<string> work, Action<Column, string, string, int> result)
        {
            Column c = NewPage();
            c.Text(heading, Look.Strong(14f), Look.Text, 6);
            c.Text("Nie zamykaj tego okna do zakończenia.", Look.Font(10f), Look.Text2, 18);
            stages = c.Stages(names);
            c.Gap(14);
            ProgressBar bar = c.Add(new ProgressBar(), 10, 6);
            bar.Style = ProgressBarStyle.Marquee; bar.MarqueeAnimationSpeed = 30;
            c.Text(note, Look.Font(9f), Look.Text3, 0);
            EndPage(c);
            Grow(c);
            SetFooter(null);
            AcceptButton = null; CancelButton = null;
            Running = true; ControlBox = false; Cursor = Cursors.AppStarting;
            Core.Stage = delegate(int s) { if (s >= 0 && s < reached.Length) reached[s] = true; stage = s; };
            tick.Start();
            Thread worker = new Thread(delegate()
            {
                string value = null, error = null;
                int code = 0;
                try { value = work(); }
                catch (SetupException ex) { error = ex.Message; code = ex.Code; Core.Log("BŁĄD [" + ex.Code + "]: " + ex.Message); }
                catch (Exception ex) { error = ex.Message; code = 2; Core.Log("BŁĄD: " + ex); }
                try
                {
                    BeginInvoke((MethodInvoker)delegate
                    {
                        tick.Stop(); ShowStages(); Running = false; ControlBox = true; Cursor = Cursors.Default; ExitCode = code;
                        Column r = NewPage();
                        result(r, value, error, code);
                        EndPage(r);
                        Grow(r);
                        SetFooter(null, Done);
                        AcceptButton = Done; CancelButton = Done;
                        Done.Focus();
                    });
                }
                catch (InvalidOperationException) { }
            });
            worker.IsBackground = false;  // the process does not end in the middle of the operation
            worker.Start();
        }

        // a page taller than the window makes the window taller (never shorter: no jumping), within the screen
        private void Grow(Column c)
        {
            int wanted = ChromeHeight + c.Y + Look.Px(24);
            if (wanted <= ClientSize.Height) return;
            FitPx(ClientSize.Width, wanted);
            Rectangle area = Screen.FromControl(this).WorkingArea;
            if (Bottom > area.Bottom) Top = Math.Max(area.Top, area.Bottom - Height);
        }

        protected static void Failure(Column c, string heading, string error, int code, string advice)
        {
            c.Text(heading, Look.Strong(14f), Look.Text, 10);
            c.Note(error, Look.DangerBg, Look.Rgb(0xF2C9C5), Look.Text, 12);
            c.Text(code == 4 ? "Zamknij ProjectFlow AI (ikona w zasobniku → Zakończ launcher) i spróbuj ponownie." : advice, Look.Font(9.5f), Look.Text2, 0);
        }

        protected static string VersionAt(string dir)
        {
            try { return Directory.Exists(dir) ? Core.InstalledVersion(dir) : null; } catch (Exception) { return null; }
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (Running) { e.Cancel = true; return; }  // never closed in the middle of the operation
            base.OnFormClosing(e);
        }
    }

    // Uninstall: the program is removed; the data stays unless the user explicitly ticks its removal (and confirms again).
    public class UninstallForm : OperationForm
    {
        private readonly CheckBox purge = new CheckBox();

        public UninstallForm(string target, string data, Options o)
        {
            Button go = Look.Button("Odinstaluj", true), cancel = Look.Button("Anuluj", false);
            Shell("Odinstalowanie ProjectFlow AI", "ProjectFlow AI", "Odinstalowanie  ·  wersja " + (VersionAt(target) ?? "?"), null, 560, 400);
            Column c = NewPage();
            c.Text("Odinstalować ProjectFlow AI?", Look.Strong(14f), Look.Text, 12);
            c.Text("Program zostanie usunięty z katalogu", Look.Strong(9f), Look.Text, 2);
            c.Text(target, Look.Font(9.5f), Look.Text2, 12);
            c.Text("Dane aplikacji (bazy, kopie zapasowe, dzienniki) pozostaną w katalogu", Look.Strong(9f), Look.Text, 2);
            c.Text(data, Look.Font(9.5f), Look.Text2, 3);
            c.Text("Po ponownej instalacji aplikacja otworzy je bez zmian.", Look.Font(9f), Look.Text3, 16);
            purge.Text = "Usuń także dane aplikacji — tej operacji nie można cofnąć"; purge.Font = Look.Font(9.5f); purge.UseMnemonic = false; purge.ForeColor = Look.Danger;
            c.AddPx(purge, purge.GetPreferredSize(Size.Empty).Height, 0);
            EndPage(c);
            FitPx(ClientSize.Width, ChromeHeight + c.Y + Look.Px(24));
            SetFooter(null, go, cancel);
            AcceptButton = cancel; CancelButton = cancel;  // Enter does not uninstall by accident
            cancel.Click += delegate { Close(); };
            go.Click += delegate
            {
                if (Running) return;
                if (purge.Checked && MessageBox.Show(this, "Usunąć program ORAZ wszystkie dane, kopie zapasowe i dzienniki z katalogu:\n" + data + "\n\nTej operacji nie można cofnąć.",
                        "Usunięcie danych", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return;
                o.PurgeData = purge.Checked;
                List<string> names = new List<string>(new[] { "Zatrzymanie aplikacji", "Usunięcie skrótów i plików programu", "Wyrejestrowanie z systemu Windows" });
                if (o.PurgeData) names.Add("Usunięcie danych aplikacji");
                Execute("Odinstalowywanie ProjectFlow AI", names.ToArray(), "Usuwanie plików programu może chwilę potrwać.",
                        delegate { return Core.Uninstall(target, o); },
                        delegate(Column r, string kept, string error, int code)
                        {
                            if (error != null) { Failure(r, "Odinstalowanie nie zostało ukończone", error, code, "Spróbuj ponownie. Jeśli błąd się powtórzy, przekaż ten komunikat administratorowi IT."); return; }
                            r.Text("ProjectFlow AI został odinstalowany", Look.Strong(14f), Look.Text, 12);
                            r.Text("Program usunięto z katalogu", Look.Strong(9f), Look.Text, 2);
                            r.Text(target, Look.Font(9.5f), Look.Text2, 12);
                            if (o.PurgeData && !Directory.Exists(kept)) { r.Text("Dane aplikacji zostały usunięte.", Look.Font(9.5f), Look.Text2, 0); return; }
                            // kept — or, on a removal request, refused because the folder does not look like ProjectFlow AI data
                            r.Text(o.PurgeData ? "Danych nie usunięto — katalog nie wygląda na katalog danych ProjectFlow AI:" : "Dane aplikacji pozostały w katalogu",
                                   Look.Strong(9f), Look.Text, 2);
                            r.Text(kept, Look.Font(9.5f), Look.Text2, 3);
                            if (!o.PurgeData) r.Text("Po ponownej instalacji aplikacja otworzy je bez zmian.", Look.Font(9f), Look.Text3, 0);
                        });
            };
        }
    }

    // Rollback of a not yet confirmed upgrade: the previous program and the data from the automatic pre-upgrade backup.
    public class RollbackForm : OperationForm
    {
        public RollbackForm(string target, Options o)
        {
            string current = VersionAt(target) ?? "?", previous = VersionAt(target + ".prev");
            Button go = Look.Button("Przywróć", true), cancel = Look.Button("Anuluj", false);
            Shell("Przywracanie poprzedniej wersji — ProjectFlow AI", "ProjectFlow AI", "Przywracanie poprzedniej wersji  ·  wersja " + current, null, 560, 400);
            Column c = NewPage();
            if (previous == null)
            {
                c.Text("Brak poprzedniej wersji do przywrócenia", Look.Strong(14f), Look.Text, 10);
                c.Text("Aktualizacja do wersji " + current + " została zatwierdzona albo poprzednia wersja programu została już usunięta.", Look.Font(9.5f), Look.Text2, 0);
                EndPage(c);
                FitPx(ClientSize.Width, ChromeHeight + c.Y + Look.Px(24));
                SetFooter(null, Done);
                AcceptButton = Done; CancelButton = Done;
                return;
            }
            c.Text("Przywrócić poprzednią wersję programu?", Look.Strong(14f), Look.Text, 12);
            c.Text("Obecna wersja", Look.Strong(9f), Look.Text, 2);
            c.Text(current, Look.Font(9.5f), Look.Text2, 10);
            c.Text("Wersja po przywróceniu", Look.Strong(9f), Look.Text, 2);
            c.Text(previous, Look.Font(9.5f), Look.Text2, 12);
            c.Text("Dane wrócą do stanu z kopii zapasowej wykonanej automatycznie przed aktualizacją. Obecne dane zostaną najpierw zapisane w osobnej kopii zapasowej.",
                   Look.Font(9.5f), Look.Text2, 0);
            EndPage(c);
            FitPx(ClientSize.Width, ChromeHeight + c.Y + Look.Px(24));
            SetFooter(null, go, cancel);
            AcceptButton = cancel; CancelButton = cancel;  // Enter does not roll back by accident
            cancel.Click += delegate { Close(); };
            go.Click += delegate
            {
                if (Running) return;
                Execute("Przywracanie poprzedniej wersji", new[] { "Zatrzymanie aplikacji", "Weryfikacja kopii zapasowej sprzed aktualizacji",
                                                                   "Kopia obecnych danych i przywrócenie danych", "Przywrócenie poprzedniej wersji programu",
                                                                   "Kontrola zgodności i rejestracja" },
                        "Weryfikacja i przywracanie danych mogą chwilę potrwać.",
                        delegate { return Core.Rollback(target, o); },
                        delegate(Column r, string value, string error, int code)
                        {
                            if (error != null) { Failure(r, "Przywracanie nie zostało ukończone", error, code, "Przekaż ten komunikat administratorowi IT."); return; }
                            r.Text("Przywrócono poprzednią wersję programu", Look.Strong(14f), Look.Text, 12);
                            r.Text("Wersja programu", Look.Strong(9f), Look.Text, 2);
                            r.Text(VersionAt(target) ?? "?", Look.Font(9.5f), Look.Text2, 10);
                            r.Text(Reached(2) ? "Dane przywrócono z kopii sprzed aktualizacji. Dane sprzed przywrócenia są w kopii zapasowej PRE_ROLLBACK."
                                              : "Nie było danych do przywrócenia.", Look.Font(9.5f), Look.Text2, 0);
                        });
            };
        }
    }
#endif

    // Result of the last installation / maintenance operation, for an identical request that waited for it (Program.Main).
    public static class SharedResult
    {
        private static string PathFor(string key)
        {
            byte[] hash;
            using (SHA256 sha = SHA256.Create()) hash = sha.ComputeHash(Encoding.UTF8.GetBytes(key.ToLowerInvariant()));
            return Path.Combine(Path.GetTempPath(), "ProjectFlowAI-op-" + BitConverter.ToString(hash, 0, 6).Replace("-", "").ToLowerInvariant() + ".result");
        }

        public static void Write(string key, int code)
        {
            try { File.WriteAllText(PathFor(key), code + "\n" + DateTime.UtcNow.Ticks, Encoding.ASCII); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        public static bool Read(string key, out int code)
        {
            code = 0;
            try
            {
                string[] parts = File.ReadAllText(PathFor(key), Encoding.ASCII).Split('\n');
                long ticks;
                return parts.Length == 2 && int.TryParse(parts[0], out code) && long.TryParse(parts[1], out ticks) &&
                       DateTime.UtcNow - new DateTime(ticks, DateTimeKind.Utc) < TimeSpan.FromMinutes(3);
            }
            catch (IOException) { return false; }
            catch (UnauthorizedAccessException) { return false; }
        }
    }

    public static class Program
    {
        [STAThread]
        public static int Main(string[] args)
        {
            Options o = Options.Parse(args);
            Look.Init();  // before any window: DPI awareness and text rendering of every dialog
#if !SETUP
            try
            {   // paths become absolute first: the working directory then leaves the program directory (never pinned by us)
                if (o.Target != null) o.Target = Path.GetFullPath(o.Target);
                if (o.Data != null) o.Data = Path.GetFullPath(o.Data);
                if (o.LogFile != null) o.LogFile = Path.GetFullPath(o.LogFile);
            }
            catch (Exception) { }  // invalid paths are reported by the operation itself
            Environment.CurrentDirectory = Path.GetTempPath();
            bool worker = o.FromTemp || o.Mode == "cleanup";  // the maintenance copy in %TEMP% (or cleanup) does the work
            string key = o.Mode + "|" + (o.Target ?? Path.GetDirectoryName(Application.ExecutablePath)) + "|" + (o.Data ?? "");
#else
            bool worker = true;
            string key = "install|" + (o.Target ?? Core.DefaultTarget) + "|" + (o.Data ?? "");
#endif
            if (!worker) return Run(o);
            // One installation or maintenance operation at a time. A second process with the same request (a double click,
            // two IT scripts, or a security product that starts an unsigned program twice — seen on a test machine) waits
            // and then reports the result of the operation that has just finished instead of doing it again.
            using (Mutex one = new Mutex(false, "Local\\ProjectFlowAI.Setup"))
            {
                bool owned, waited = false;
                try
                {
                    owned = one.WaitOne(0);
                    if (!owned && !o.Silent) return 0;  // a window of the same program is already open
                    if (!owned) { waited = true; owned = one.WaitOne(TimeSpan.FromMinutes(30)); }
                }
                catch (AbandonedMutexException) { owned = true; }
                if (!owned) return 4;
                try
                {
                    int shared;
                    if (waited && SharedResult.Read(key, out shared))
                    {
                        if (o.LogFile != null)
                            try { File.AppendAllText(o.LogFile, "Ta sama operacja właśnie zakończyła się w innym procesie (kod " + shared + ")." + Environment.NewLine, new UTF8Encoding(false)); }
                            catch (IOException) { }
                        return shared;
                    }
                    int code = Run(o);
                    SharedResult.Write(key, code);
                    return code;
                }
                finally { one.ReleaseMutex(); }
            }
        }

        private static int Run(Options o)
        {
            StreamWriter file = null;
#if SETUP
            bool writesLog = true;
#else
            // the maintenance tool relaunches itself from %TEMP%: only that copy writes the log (one writer per file)
            // (decided by the relaunch argument, not by the path: a program directory may itself lie under %TEMP%)
            bool writesLog = o.Mode == "cleanup" || o.FromTemp;
#endif
            bool chosenLog = false;
#if SETUP
            if (!o.Silent && o.LogFile == null)
            {   // the wizard always keeps a log in %TEMP% (named on its last page)
                o.LogFile = Path.Combine(Path.GetTempPath(), "ProjectFlowAI-instalacja-" + DateTime.Now.ToString("yyyyMMdd-HHmmss") + ".log");
                chosenLog = true;
            }
#endif
            if (o.LogFile != null && writesLog)
            {
                try
                {
                    string dir = Path.GetDirectoryName(Path.GetFullPath(o.LogFile));
                    if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                    file = new StreamWriter(o.LogFile, true, new UTF8Encoding(false));
                    file.AutoFlush = true;
                }
                catch (Exception ex)
                {   // an unusable /LOG path is an error of the request (exit code 2), never an unhandled exception
                    if (!chosenLog)
                    {
                        if (!o.Silent) MessageBox.Show("Nie można zapisać dziennika " + o.LogFile + ": " + ex.Message, "ProjectFlow AI", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                        return 2;
                    }
                    o.LogFile = null;
                }
            }
            if (o.Silent || file != null) Core.Log = delegate(string s) { if (file != null) file.WriteLine(s); };
            try
            {
#if SETUP
                Stream payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip");
                string release;
                using (ZipArchive zip = new ZipArchive(Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"), ZipArchiveMode.Read))
                    release = new StreamReader(zip.GetEntry("release.json").Open(), Encoding.UTF8).ReadToEnd();
                if (o.Silent) { Core.Install(payload, o); return 0; }
                StreamWriter writer = file;
                Application.Run(new SetupForm(Core.Str(release, "version"), writer == null ? null : (Action<string>)delegate(string s) { writer.WriteLine(s); },
                                              writer == null ? null : o.LogFile));
                return 0;
#else
                string self = Application.ExecutablePath, target = o.Target ?? Path.GetDirectoryName(self);
                if (o.Mode == "cleanup") { Core.Cleanup(target, Path.GetFullPath(Core.DefaultData(o)).TrimEnd('\\')); return 0; }
                if (!o.FromTemp)
                {   // the program directory is moved or removed: continue from a temporary copy
                    Core.SweepAsideImages(target);  // copies of earlier runs
                    string copy = Path.Combine(Path.GetTempPath(), "ProjectFlowAI-Maintenance-" + Guid.NewGuid().ToString("N").Substring(0, 8) + ".exe");
                    File.Copy(self, copy);
                    List<string> pass = new List<string>();  // the same request with absolute paths
                    pass.Add("/" + o.Mode.ToUpperInvariant());
                    if (o.Silent) pass.Add("/S");
                    if (o.PurgeData) pass.Add("/PURGE-DATA");
                    if (o.WaitLauncher) pass.Add("/WAITLAUNCHER");
                    if (o.Data != null) pass.Add("/DATA=" + o.Data);
                    if (o.LogFile != null) pass.Add("/LOG=" + o.LogFile);
                    pass.Add("/RUN-FROM-TEMP=" + target);
                    StringBuilder cmd = new StringBuilder();
                    foreach (string a in pass) cmd.Append(" \"").Append(a.TrimEnd('\\')).Append('"');
                    Process child = Process.Start(new ProcessStartInfo(copy, cmd.ToString()) { UseShellExecute = false });
                    child.WaitForExit();
                    return child.ExitCode;
                }
                if (o.Mode == "uninstall")
                {
                    if (!o.Silent)
                    {   // confirmation, progress and result in one window; the data only on an explicit, separately confirmed choice
                        if (Core.InstalledVersion(target) == null) throw new SetupException(7, target + " nie jest instalacją ProjectFlow AI.");
                        using (UninstallForm form = new UninstallForm(target, Path.GetFullPath(Core.DefaultData(o)).TrimEnd('\\'), o))
                        {
                            form.ShowDialog();
                            return form.ExitCode;  // 0 also when cancelled
                        }
                    }
                    Core.Uninstall(target, o);
                    return 0;
                }
                if (o.Mode == "rollback")
                {
                    if (!o.Silent)
                    {   // confirmation (versions before and after), the stages and the result in one window
                        using (RollbackForm form = new RollbackForm(target, o))
                        {
                            form.ShowDialog();
                            return form.ExitCode;  // 0 also when cancelled
                        }
                    }
                    Core.Rollback(target, o);
                    return 0;
                }
                return 2;
#endif
            }
            catch (SetupException ex)
            {
                Core.Log("BŁĄD [" + ex.Code + "]: " + ex.Message);
                if (!o.Silent) MessageBox.Show(ex.Message, "ProjectFlow AI", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return ex.Code;
            }
            catch (Exception ex)
            {
                Core.Log("BŁĄD: " + ex);
                if (!o.Silent) MessageBox.Show(ex.Message, "ProjectFlow AI", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 2;
            }
            finally { if (file != null) file.Dispose(); }
        }
    }
}
