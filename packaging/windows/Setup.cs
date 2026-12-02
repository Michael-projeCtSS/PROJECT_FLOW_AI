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

        public static string DefaultTarget
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", AppName); }
        }

        public static string DefaultData(Options o)
        {
            if (!string.IsNullOrEmpty(o.Data)) return o.Data;
            string ini = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "ProjectFlowAI", "launcher.ini");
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
                Log("Rozpakowywanie i kontrola sum SHA-256…");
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
                    }
                    if (expected.Count > 0) throw new SetupException(6, "Brak plików z manifestu pakietu (" + expected.Count + ").");

                    if (HasData(data))
                    {
                        int code = RunPython(staging, data, "check-upgrade");  // the NEW program decides whether it may open the data
                        if (code == 3) throw new SetupException(3, "Dane w " + data + " pochodzą z nowszej wersji programu — instalacja starszej wersji przerwana.");
                        if (code != 0) throw new SetupException(2, "Kontrola zgodności danych nie powiodła się (kod " + code + ").");
                        if (old != null && old != version && RunPython(staging, data, "backup", "--reason", "PRE_UPGRADE") != 0)
                            throw new SetupException(2, "Nie udało się utworzyć kopii PRE_UPGRADE — aktualizacja przerwana, nic nie zmieniono.");
                    }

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
            RequireLauncherClosed();
            StopApp(data);
            foreach (string lnk in new[] { Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppName + ".lnk") })
                if (File.Exists(lnk)) File.Delete(lnk);
            string menu = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppName);
            if (Directory.Exists(menu)) Directory.Delete(menu, true);
            string parent = Path.GetDirectoryName(target), name = Path.GetFileName(target);
            foreach (string suffix in new[] { ".prev", ".failed" })
                if (Directory.Exists(Path.Combine(parent, name + suffix))) Directory.Delete(Path.Combine(parent, name + suffix), true);
            MoveAsideRunningImage(target);
            Directory.Delete(target, true);
            Registry.CurrentUser.DeleteSubKeyTree(RegKey, false);  // only after the files are gone: a failed removal can be repeated
            Log("Usunięto program z " + target + ".");
            if (o.PurgeData)
            {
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
                RequireLauncherClosed(o.WaitLauncher ? 180 : 0);
                StopApp(data);
                if (Confirmed(data, InstalledVersion(target)))  // the previous version may be only partly removed
                    throw new SetupException(2, "Aktualizacja została zatwierdzona — wycofanie przerwane, nic nie zmieniono.");
                if (HasData(data))
                {   // the previous program must accept its PRE_UPGRADE backup BEFORE anything is changed
                    string archive = RestorePoint(data, request, InstalledVersion(target));
                    if (RunPython(prev, data, "verify", archive) != 0)
                        throw new SetupException(2, "Kopia PRE_UPGRADE nie przeszła weryfikacji poprzedniej wersji — wycofanie przerwane, nic nie zmieniono.");
                    // 0.3.0: the CURRENT program checks that the copy has exactly the previous program's schema, saves the current data
                    // (PRE_ROLLBACK) and restores the copy — the previous program never has to open data of a newer schema; it refuses
                    // when the copy verified here is not the restore point of this upgrade
                    if (RunPython(target, data, "rollback-prepare", archive, "--previous-program", prev) != 0)
                        throw new SetupException(2, "Przygotowanie wycofania nie powiodło się (zgodność kopii PRE_UPGRADE lub kopia PRE_ROLLBACK) — nic nie zmieniono; szczegóły powyżej.");
                    restored = true;
                }
                string failed = Path.Combine(parent, name + ".failed");
                if (Directory.Exists(failed)) Directory.Delete(failed, true);
                string aside = MoveAsideRunningImage(target);
                try { Directory.Move(target, failed); }
                catch (Exception) { RestoreImage(aside, target); throw; }
                try { Directory.Move(prev, target); }
                catch (Exception) { Directory.Move(failed, target); RestoreImage(aside, target); throw; }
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

    public class SetupForm : Form
    {
        private readonly TextBox dir = new TextBox();
        private readonly CheckBox desktop = new CheckBox(), menu = new CheckBox(), launch = new CheckBox();
        private readonly Button go = new Button(), browse = new Button();
        private readonly TextBox log = new TextBox();
        private readonly string version;
        private string installed;

        public SetupForm(string version)
        {
            this.version = version;
            Text = "Instalator ProjectFlow AI " + version; Font = new Font("Segoe UI", 9.5f); FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false; ClientSize = new Size(600, 470); StartPosition = FormStartPosition.CenterScreen; BackColor = Color.White;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (ArgumentException) { }
            Panel head = new Panel(); head.BackColor = Color.FromArgb(0x18, 0x2B, 0x46); head.Dock = DockStyle.Top; head.Height = 76;
            Label t = new Label(); t.Text = "ProjectFlow AI " + version; t.ForeColor = Color.White; t.Font = new Font("Segoe UI Semibold", 15f); t.SetBounds(20, 12, 540, 30);
            Label s = new Label(); s.Text = "Engineering. Connected.  ·  instalacja dla bieżącego użytkownika, bez uprawnień administratora";
            s.ForeColor = Color.FromArgb(0xBA, 0xC6, 0xD9); s.SetBounds(22, 44, 560, 20);
            head.Controls.Add(t); head.Controls.Add(s);
            Label l1 = new Label(); l1.Text = "Katalog programu"; l1.SetBounds(20, 92, 300, 20);
            dir.Text = Core.DefaultTarget; dir.SetBounds(20, 114, 450, 26);
            browse.Text = "Zmień…"; browse.SetBounds(478, 112, 100, 30);
            browse.Click += delegate { using (FolderBrowserDialog d = new FolderBrowserDialog()) if (d.ShowDialog() == DialogResult.OK) dir.Text = Path.Combine(d.SelectedPath, Core.AppName); };
            desktop.Text = "Skrót na pulpicie"; desktop.Checked = true; desktop.SetBounds(20, 150, 200, 24);
            menu.Text = "Pozycja w menu Start"; menu.Checked = true; menu.SetBounds(230, 150, 220, 24);
            Label info = new Label(); info.SetBounds(20, 182, 560, 76); info.ForeColor = Color.FromArgb(0x4A, 0x55, 0x68);
            info.Text = "Dane (bazy, kopie zapasowe, dzienniki) są przechowywane osobno: " + Core.DefaultData(new Options()) +
                ". Aktualizacja i odinstalowanie programu ich nie usuwają.\nPakiet nie jest podpisany cyfrowo — Windows SmartScreen może pokazać „nieznany wydawca”. Sumę SHA-256 instalatora sprawdzisz w manifeście wydania.";
            log.Multiline = true; log.ReadOnly = true; log.ScrollBars = ScrollBars.Vertical; log.SetBounds(20, 264, 560, 140); log.BackColor = Color.FromArgb(0xF5, 0xF7, 0xFA);
            launch.Text = "Uruchom ProjectFlow AI po zakończeniu"; launch.Checked = true; launch.SetBounds(20, 420, 300, 24);
            go.Text = "Zainstaluj"; go.SetBounds(458, 416, 120, 34); go.BackColor = Color.FromArgb(0x42, 0x63, 0xEB); go.ForeColor = Color.White; go.FlatStyle = FlatStyle.Flat;
            go.Click += delegate { Go(); };
            Controls.AddRange(new Control[] { head, l1, dir, browse, desktop, menu, info, log, launch, go });
            Core.Log = delegate(string line) { log.AppendText(line + Environment.NewLine); Application.DoEvents(); };
        }

        private void Go()
        {
            if (installed != null)
            {
                if (launch.Checked) Process.Start(Path.Combine(installed, "ProjectFlow AI.exe"));
                Close(); return;
            }
            go.Enabled = false; browse.Enabled = false; Cursor = Cursors.WaitCursor;
            try
            {
                Options o = new Options(); o.Target = dir.Text.Trim(); o.Desktop = desktop.Checked; o.StartMenu = menu.Checked;
                using (Stream payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"))
                    installed = Core.Install(payload, o);
                go.Text = "Zakończ"; go.Enabled = true;
            }
            catch (SetupException ex) { Core.Log("BŁĄD: " + ex.Message); MessageBox.Show(ex.Message, "Instalacja przerwana", MessageBoxButtons.OK, MessageBoxIcon.Warning); go.Enabled = true; }
            catch (Exception ex) { Core.Log("BŁĄD: " + ex.Message); MessageBox.Show(ex.Message, "Instalacja przerwana", MessageBoxButtons.OK, MessageBoxIcon.Error); go.Enabled = true; }
            finally { Cursor = Cursors.Default; browse.Enabled = installed == null; }
        }
    }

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
            if (o.LogFile != null && writesLog) { file = new StreamWriter(o.LogFile, true, new UTF8Encoding(false)); file.AutoFlush = true; }
            if (o.Silent || file != null) Core.Log = delegate(string s) { if (file != null) file.WriteLine(s); };
            try
            {
                Application.EnableVisualStyles();
#if SETUP
                Stream payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip");
                string release;
                using (ZipArchive zip = new ZipArchive(Assembly.GetExecutingAssembly().GetManifestResourceStream("payload.zip"), ZipArchiveMode.Read))
                    release = new StreamReader(zip.GetEntry("release.json").Open(), Encoding.UTF8).ReadToEnd();
                if (o.Silent) { Core.Install(payload, o); return 0; }
                Application.Run(new SetupForm(Core.Str(release, "version")));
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
                    {
                        DialogResult r = MessageBox.Show("Odinstalować ProjectFlow AI z " + target + "?\n\nDane (bazy, kopie, dzienniki) zostaną ZACHOWANE w:\n" + Core.DefaultData(o) +
                            "\n\nAby usunąć także dane, wybierz Nie i potwierdź w następnym oknie.", "Odinstalowanie", MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question);
                        if (r == DialogResult.Cancel) return 0;
                        if (r == DialogResult.No)
                        {
                            if (MessageBox.Show("Usunąć program ORAZ wszystkie dane, kopie zapasowe i dzienniki?\nTej operacji nie można cofnąć.", "Usunięcie danych",
                                MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return 0;
                            o.PurgeData = true;
                        }
                    }
                    Core.Uninstall(target, o);
                    if (!o.Silent) MessageBox.Show("ProjectFlow AI odinstalowano." + (o.PurgeData ? "" : " Dane zostały zachowane."), "Odinstalowanie");
                    return 0;
                }
                if (o.Mode == "rollback")
                {
                    if (!o.Silent && MessageBox.Show("Przywrócić poprzednią wersję programu i dane sprzed aktualizacji (kopia PRE_UPGRADE)?", "Przywracanie wersji",
                        MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return 0;
                    Core.Rollback(target, o);
                    if (!o.Silent) MessageBox.Show("Przywrócono poprzednią wersję.", "Przywracanie wersji");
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
