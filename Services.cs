using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Xml.Linq;

namespace ClearSweep
{
    internal sealed class ScanControl
    {
        readonly Action<string, int> report;
        readonly Stopwatch clock = Stopwatch.StartNew();
        int state;
        long nextReport;
        public bool Cancelled { get { return Volatile.Read(ref state) == 1; } }
        public string Stage { get; private set; }
        public int Checked { get; private set; }

        public ScanControl(Action<string, int> report) { this.report = report; }
        public void Cancel() { Interlocked.CompareExchange(ref state, 1, 0); }
        public bool Finish() { return Interlocked.CompareExchange(ref state, 2, 0) == 1; }
        public void Begin(string stage)
        {
            Stage = stage;
            Checked = 0;
            nextReport = clock.ElapsedMilliseconds + 150;
            report(Stage, Checked);
        }
        public bool Step()
        {
            if (Cancelled) return false;
            Checked++;
            long elapsed = clock.ElapsedMilliseconds;
            if (elapsed >= nextReport) {
                report(Stage, Checked);
                nextReport = elapsed + 150;
            }
            return true;
        }
        public void Check()
        {
            if (!Step()) throw new OperationCanceledException();
        }
    }

    public sealed class AppEntry
    {
        public ImageSource Icon { get; set; }
        public bool HasOwnIcon { get; set; }
        public string Name { get; set; }
        public string Publisher { get; set; }
        public string Version { get; set; }
        public double SizeMB { get; set; }
        public string Size { get { return SizeMB > 0 ? Util.Size((long)(SizeMB * 1048576)) : "未提供"; } }
        public string Date { get; set; }
        public string DateSource { get; set; }
        public bool DateEstimated { get; set; }
        public string ReportedDate { get; set; }
        public string RegistryUpdated { get; set; }
        public string Website { get; set; }
        public string Location { get; set; }
        public string Command { get; set; }
        public string IconLocation { get; set; }
        public string Category { get; set; }
        public bool ReadOnly { get; set; }
        public string[] PreviousPaths { get; set; }
        internal bool Historical { get; set; }
        internal string RegistryRevision { get; set; }
        internal string MsiProduct { get; set; }
        internal string MsiReceipt { get; set; }
        public bool SharedUserRecord { get; set; }
        public string Details { get { return Name+"\n"+Location+"\n"+NativeKey; } }
        public RegistryHive Hive;
        public RegistryView View;
        public string Key;
        public string Source { get { return Hive.ToString() + " / " + View.ToString(); } }
        public string Id { get { return Source + "/" + Key; } }
        public string NativeKey { get { return (Hive == RegistryHive.LocalMachine ? "HKEY_LOCAL_MACHINE\\" : "HKEY_CURRENT_USER\\") + Key; } }
    }
    public sealed class Candidate
    {
        public bool Selected { get; set; }
        public string Kind { get; set; }
        public string Path { get; set; }
        public string Parent { get; set; }
        public string Evidence { get; set; }
        public string Risk { get; set; }
        public long Bytes { get; set; }
        public bool Measured { get; set; }
        internal string Stamp { get; set; }
        public string Size { get { return Kind == "注册表" ? "—" : Util.Size(Bytes); } }
        public bool CanClean { get; set; }
        internal AppEntry RegistryBackup { get; set; }
        internal bool RelatedRegistry { get; set; }
        public string State { get { return CanClean ? "可审阅清理" : "仅供查看"; } }
        public string Details { get { return Path+"\n"+Evidence; } }
    }
    public sealed class StartupEntry
    {
        public string Name { get; set; }
        public string Command { get; set; }
        public string Source { get; set; }
        public string Scope { get; set; }
        public string State { get; set; }
        public bool Manage { get; set; }
        public bool Disabled { get; set; }
        // Disabled means a ClearSweep backup, never an Explorer approval flag.
        public string Approval, ApprovalSource;
        internal bool CurrentUser;
        public string Kind;
        public string Path;
        public string Record;
        public string Account;
        public string BackupStatus;
        public string Batch="", SavedUtc="";
        public string Revision;
        public RegistryValueKind ValueKind;
        public string Details { get { return Name+"\n"+Command+"\n"+Scope; } }
    }
    internal static class Util
    {
        public static readonly string DataRoot = System.IO.Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ClearSweep");
        public static string Size(long n) { return n >= 1073741824 ? (n / 1073741824d).ToString("N2") + " GB" : n >= 1048576 ? (n / 1048576d).ToString("N1") + " MB" : (n / 1024d).ToString("N1") + " KB"; }
        public static string Text(object value) { return value == null ? "" : Convert.ToString(value, CultureInfo.InvariantCulture); }
        public static string Quote(string value) { if (value.Contains("\"")) throw new InvalidOperationException("路径包含不支持的引号。"); return "\"" + value + "\""; }
        public static bool LocalPath(string p) { return !String.IsNullOrWhiteSpace(p) && p.Length > 2 && Char.IsLetter(p[0]) && p[1] == ':' && (p[2] == '\\' || p[2] == '/'); }
        public static string Full(string p) { return LocalPath(p) ? System.IO.Path.GetFullPath(p).TrimEnd('\\') : ""; }
        internal static FileAttributes? AttributesOrMissing(string path)
        {
            try { return File.GetAttributes(path); }
            catch (FileNotFoundException) { return null; }
            catch (DirectoryNotFoundException) { return null; }
        }
        public static bool Under(string p, string parent) { return !String.IsNullOrEmpty(parent) && (p.Equals(parent, StringComparison.OrdinalIgnoreCase) || p.StartsWith(parent.TrimEnd('\\') + "\\", StringComparison.OrdinalIgnoreCase)); }
        public static string FilePath(string value) { return Environment.ExpandEnvironmentVariables((value ?? "").Trim().Trim('"')); }

        public static void SplitCommand(string command, out string exe, out string arguments)
        {
            exe = ""; arguments = ""; command = Environment.ExpandEnvironmentVariables(command ?? "").Trim();
            if (command.StartsWith("\"")) {
                int end = command.IndexOf('"', 1); if (end < 0) return;
                exe = command.Substring(1, end - 1); arguments = command.Substring(end + 1).TrimStart();
            } else {
                Match m = Regex.Match(command, @"^(.+?\.exe)(?=\s|$)", RegexOptions.IgnoreCase);
                if (!m.Success) return; exe = m.Groups[1].Value; arguments = command.Substring(m.Length).TrimStart();
            }
            if (exe.Equals("msiexec.exe", StringComparison.OrdinalIgnoreCase) || exe.Equals("msiexec", StringComparison.OrdinalIgnoreCase))
                exe = System.IO.Path.Combine(Environment.SystemDirectory, "msiexec.exe");
        }

        public static Process LaunchUninstaller(AppEntry app)
        {
            string exe, args; SplitCommand(app.Command, out exe, out args);
            if (!LocalPath(exe) || !File.Exists(exe)) throw new InvalidOperationException("无法定位卸载程序。请在 Windows“已安装的应用”中处理此项。");
            var start=new ProcessStartInfo(exe, args) { UseShellExecute = true, WorkingDirectory=System.IO.Path.GetDirectoryName(exe) };
            // Capturing pre-uninstall paths and checking the executable can take time.
            if(!Cleanup.RegistrationUnchanged(app))throw new IOException(Cleanup.UnverifiedUninstall);
            DesktopAccount.Require();
            return Process.Start(start);
        }
        public static void ExportCsv(string path, IEnumerable<AppEntry> items)
        {
            Func<string,string> q = s => {
                s = s ?? ""; if (Regex.IsMatch(s, @"^\s*[=+\-@]")) s = "'" + s;
                return "\"" + s.Replace("\"", "\"\"") + "\"";
            };
            var lines = new List<string> { "应用,发布者,版本,估算大小,安装或维护日期,安装位置,卸载命令,注册表来源,日期依据" };
            lines.AddRange(items.Select(a => String.Join(",", new [] { a.Name,a.Publisher,a.Version,a.Size,a.Date,a.Location,a.Command,a.NativeKey + " [" + a.View + "]",a.DateSource }.Select(q))));
            File.WriteAllLines(path, lines, new UTF8Encoding(true));
        }
    }

    internal static class Icons
    {
        [DllImport("shell32.dll", CharSet=CharSet.Unicode)] static extern uint ExtractIconEx(string file, int index, IntPtr[] large, IntPtr[] small, uint count);
        [DllImport("user32.dll")] static extern bool DestroyIcon(IntPtr handle);
        public static ImageSource Default
        {
            get {
                using (System.Drawing.Icon icon = (System.Drawing.Icon)System.Drawing.SystemIcons.Application.Clone()) {
                    var result = Imaging.CreateBitmapSourceFromHIcon(icon.Handle, Int32Rect.Empty, BitmapSizeOptions.FromEmptyOptions()); result.Freeze(); return result;
                }
            }
        }
        public static bool Parse(string source, out string path, out int index, bool requireExisting = true)
        {
            index = 0; source = Environment.ExpandEnvironmentVariables(source ?? "").Trim();
            var match = Regex.Match(source, @"^(.*),\s*(-?\d+)\s*$");
            if (match.Success) { source = match.Groups[1].Value; Int32.TryParse(match.Groups[2].Value, out index); }
            path = source.Trim().Trim('"');
            return Util.LocalPath(path) && (!requireExisting || File.Exists(path));
        }
        public static ImageSource Extract(string source)
        {
            string path; int index;
            if (!Parse(source, out path, out index)) return null;
            IntPtr[] large = new IntPtr[1], small = new IntPtr[1];
            try {
                if (ExtractIconEx(path,index,large,small,1) == 0) return null;
                IntPtr handle = large[0] != IntPtr.Zero ? large[0] : small[0];
                if (handle == IntPtr.Zero) return null;
                var result = Imaging.CreateBitmapSourceFromHIcon(handle,Int32Rect.Empty,BitmapSizeOptions.FromEmptyOptions()); result.Freeze(); return result;
            } catch { return null; }
            finally { if(large[0]!=IntPtr.Zero)DestroyIcon(large[0]); if(small[0]!=IntPtr.Zero)DestroyIcon(small[0]); }
        }
        public static void Load(AppEntry app)
        {
            string exe,args; Util.SplitCommand(app.Command,out exe,out args);
            ImageSource icon = Extract(app.IconLocation);
            if(icon == null && Directory.Exists(app.Location) && Util.LocalPath(app.Location)) {
                try {
                    // Only top-level application executables; never recurse through an installation.
                    var candidates = Directory.GetFiles(app.Location,"*.exe").Take(50).OrderBy(p => System.IO.Path.GetFileName(p).StartsWith("unins",StringComparison.OrdinalIgnoreCase));
                    foreach(var p in candidates) { icon=Extract(p); if(icon!=null)break; }
                } catch {}
            }
            if(icon==null && !String.Equals(System.IO.Path.GetFileName(exe),"msiexec.exe",StringComparison.OrdinalIgnoreCase)) icon=Extract(exe);
            app.HasOwnIcon=icon!=null; app.Icon=icon??Default;
        }
    }

    internal static class Inventory
    {
        public const string UninstallKey=@"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall";
        internal static string MsiProductCode(RegistryKey key, string child)
        {
            Guid product;
            return key!=null && Util.Text(key.GetValue("WindowsInstaller"))=="1" &&
                Guid.TryParseExact(child,"B",out product) && product!=Guid.Empty ? product.ToString("B").ToUpperInvariant() : "";
        }
        [DllImport("advapi32.dll",EntryPoint="RegQueryInfoKeyW")]
        static extern int RegQueryInfoKey(Microsoft.Win32.SafeHandles.SafeRegistryHandle key,
            IntPtr className,IntPtr classLength,IntPtr reserved,IntPtr subkeys,IntPtr maxSubkey,
            IntPtr maxClass,IntPtr values,IntPtr maxValueName,IntPtr maxValueData,IntPtr security,out long lastWrite);

        public static void SetDate(AppEntry app,string reported,DateTime? registered)
        {
            DateTime date;
            app.RegistryUpdated = registered.HasValue && registered.Value.Date >= new DateTime(1970, 1, 1)
                && registered.Value.Date <= DateTime.Today
                ? registered.Value.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture) : "";
            app.ReportedDate = DateTime.TryParseExact((reported ?? "").Trim(),
                new[] {"yyyyMMdd", "yyyy-MM-dd", "yyyy/MM/dd"}, CultureInfo.InvariantCulture,
                DateTimeStyles.None, out date) && date.Date >= new DateTime(1970, 1, 1) && date.Date <= DateTime.Today
                ? date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture) : "";
            if (app.ReportedDate.Length != 0) {
                app.Date=app.ReportedDate;
                app.DateSource="安装器登记 InstallDate";app.DateEstimated=false;
            } else if (app.RegistryUpdated.Length != 0) {
                app.Date=app.RegistryUpdated;
                app.DateSource="卸载登记更新时间（参考）";app.DateEstimated=true;
            } else {
                app.Date="未提供";app.DateSource="未提供可用日期";app.DateEstimated=false;
            }
        }
        internal static long RegistrationStamp(RegistryKey key)
        {
            long fileTime;
            return RegQueryInfoKey(key.Handle,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero,
                IntPtr.Zero,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero,out fileTime)==0 ? fileTime : 0;
        }

        static void LoadDate(AppEntry app,RegistryKey key)
        {
            string reported=Util.Text(key.GetValue("InstallDate"));
            SetDate(app,reported,null);
            try {
                long fileTime=RegistrationStamp(key);
                if(fileTime>0) {
                    app.RegistryRevision=fileTime.ToString(CultureInfo.InvariantCulture);
                    SetDate(app,reported,DateTime.FromFileTimeUtc(fileTime).ToLocalTime());
                }
            }catch(ArgumentException){}catch(System.Security.SecurityException){}catch(IOException){}
        }
        public static string Classify(string name,string publisher,bool hidden,bool system)
        {
            if(hidden)return "hidden";
            if(system)return "system";
            name=name??"";publisher=publisher??"";
            Func<string,bool> vendor=s=>publisher.IndexOf(s,StringComparison.OrdinalIgnoreCase)>=0;
            Func<string,bool> match=pattern=>Regex.IsMatch(name,pattern,RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
            bool component=
                (vendor("Microsoft")&&match(@"^Microsoft (?:\.NET(?: Core)? .*\b(?:Runtime|Host|Host FX Resolver)\b|\.NET Framework\s+\d|Windows Desktop Runtime\b|ASP\.NET Core\b|Visual C\+\+ .*\b(?:Redistributable|Runtime)\b|XNA Framework Redistributable\b|Games for Windows - LIVE Redistributable\b|DirectX\b|Edge WebView2 Runtime\b)"))||
                (vendor("Intel")&&match(@"^Intel.*(?:Chipset Device Software|Management Engine Components|Serial IO|Rapid Storage|Wireless Bluetooth|PROSet/Wireless|Thunderbolt.*Driver)"))||
                (vendor("Creative")&&match(@"^Creative .*\b(?:Drivers?|ASIO)\b"))||
                (vendor("NVIDIA")&&match(@"^NVIDIA (?:.*(?:驱动|\bDriver\b)|PhysX\b|FrameView SDK\b)"))||
                (vendor("Realtek")&&match(@"^Realtek .*Audio(?:\s+Driver)?$") )||
                (vendor("AMD")&&match(@"^AMD (?:Chipset Software|.*\bDriver\b)"))||
                (vendor("Epic")&&match(@"^UE Prerequisites\b"))||
                (vendor("Sony")&&match(@"^PlayStation.*PC SDK Runtime$"))||
                (vendor("LunarG")&&match(@"^Vulkan Run ?Time Libraries\b"))||
                String.Equals(name,"OpenAL",StringComparison.OrdinalIgnoreCase);
            return component?"components":"apps";
        }
        // HKCU uninstall keys can be shared by both WOW64 views. Keep one stable
        // registry identity only when every relevant value agrees; distinct installs
        // and conflicting records must remain individually addressable.
        public static List<AppEntry> ConsolidateSharedViews(IEnumerable<AppEntry> records)
        {
            var result=new List<AppEntry>();
            var users=new Dictionary<string,List<AppEntry>>(StringComparer.OrdinalIgnoreCase);
            foreach(var app in records) {
                if(app.Hive==RegistryHive.CurrentUser) {
                    List<AppEntry> siblings;
                    if(!users.TryGetValue(app.Key,out siblings))users[app.Key]=siblings=new List<AppEntry>();
                    var shared=siblings.FirstOrDefault(a=>a.View!=app.View &&
                        a.Name==app.Name && a.Publisher==app.Publisher && a.Version==app.Version &&
                        a.Location==app.Location && a.Command==app.Command && a.Category==app.Category &&
                        a.ReadOnly==app.ReadOnly && a.SizeMB==app.SizeMB && a.Date==app.Date &&
                        a.DateSource==app.DateSource && a.DateEstimated==app.DateEstimated && a.IconLocation==app.IconLocation &&
                        a.ReportedDate==app.ReportedDate && a.RegistryUpdated==app.RegistryUpdated && a.Website==app.Website &&
                        a.RegistryRevision==app.RegistryRevision && a.MsiProduct==app.MsiProduct);
                    if(shared!=null){shared.SharedUserRecord=true;continue;}
                    siblings.Add(app);
                }
                result.Add(app);
            }
            return result;
        }
        public static List<AppEntry> Scan(List<string> warnings,bool includeHidden=false,bool loadIcons=true,ScanControl scan=null)
        {
            var result=new List<AppEntry>(); var seen=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach(var hive in new[]{RegistryHive.LocalMachine,RegistryHive.CurrentUser})
            foreach(var view in new[]{RegistryView.Registry64,RegistryView.Registry32}) {
                try {
                    using(var root=RegistryKey.OpenBaseKey(hive,view))
                    using(var parent=root.OpenSubKey(UninstallKey)) {
                        if(parent==null)continue;
                        foreach(string child in parent.GetSubKeyNames()) {
                            if(scan!=null&&!scan.Step())break;
                            try {
                                using(var key=parent.OpenSubKey(child)) {
                                    if(key==null)continue; var name=Util.Text(key.GetValue("DisplayName"));
                                    bool hidden=Util.Text(key.GetValue("SystemComponent"))=="1";
                                    bool system=key.GetValue("ParentKeyName")!=null||!String.IsNullOrWhiteSpace(Util.Text(key.GetValue("ReleaseType")));
                                    if(String.IsNullOrWhiteSpace(name)||(!includeHidden&&(hidden||system)))continue;
                                    double kb; Double.TryParse(Util.Text(key.GetValue("EstimatedSize")),out kb);
                                    var app=new AppEntry{Name=name,Publisher=Util.Text(key.GetValue("Publisher")),Version=Util.Text(key.GetValue("DisplayVersion")),SizeMB=Math.Max(0,kb/1024d),Location=Util.FilePath(Util.Text(key.GetValue("InstallLocation"))),Command=Util.Text(key.GetValue("UninstallString")),IconLocation=Util.Text(key.GetValue("DisplayIcon")),Hive=hive,View=view,Key=UninstallKey+"\\"+child};
                                    LoadDate(app,key);
                                    app.MsiProduct=MsiProductCode(key,child);
                                    app.Website = Util.Text(key.GetValue("URLInfoAbout"));
                                    app.Category=Classify(name,app.Publisher,hidden,system);
                                    app.ReadOnly=hidden||system||Util.Text(key.GetValue("NoRemove"))=="1";
                                    if(String.IsNullOrWhiteSpace(app.Publisher))app.Publisher="未知发布者"; if(String.IsNullOrWhiteSpace(app.Version))app.Version="—";
                                    if(!seen.Add(app.Id))continue;
                                    if(loadIcons)Icons.Load(app);
                                    result.Add(app);
                                }
                            } catch(Exception e) {warnings.Add(child+": "+e.Message);}
                        }
                    }
                } catch(Exception e) {warnings.Add(hive+"/"+view+": "+e.Message);}
            }
            return ConsolidateSharedViews(result).OrderBy(a=>a.Name,StringComparer.CurrentCultureIgnoreCase).ToList();
        }
    }

    // The engine handles one request per process. Resolve Windows folders once per
    // scan, and resolve them again at the Shell boundary before a move.
    internal sealed class CleanupPaths
    {
        readonly HashSet<string> roots = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        readonly HashSet<string> libraries = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        readonly HashSet<string> trees = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        static readonly HashSet<string> SystemTrees = new HashSet<string>(new[]{
            "$Recycle.Bin", "System Volume Information", "Windows", "Windows.old",
            "Recovery", "WindowsApps", "WpSystem"
        }, StringComparer.OrdinalIgnoreCase);

        [DllImport("shell32.dll", ExactSpelling=true)]
        static extern int SHGetKnownFolderPath(ref Guid id, uint flags, IntPtr token, out IntPtr result);

        static string Downloads()
        {
            Guid id = new Guid("374DE290-123F-4565-9164-39C4925E467B");
            IntPtr value;
            int hr = SHGetKnownFolderPath(ref id, 0x4000 /* KF_FLAG_DONT_VERIFY */, IntPtr.Zero, out value);
            try {
                if (hr < 0 || value == IntPtr.Zero) throw new IOException("无法核对 Windows 下载目录。");
                return Marshal.PtrToStringUni(value);
            } finally { Marshal.FreeCoTaskMem(value); }
        }

        static string Known(Environment.SpecialFolder folder)
        {
            return Environment.GetFolderPath(folder, Environment.SpecialFolderOption.DoNotVerify);
        }

        static void Add(HashSet<string> set, string path)
        {
            if (Util.LocalPath(path)) set.Add(ScanExclusions.NormalizePath(path));
        }

        internal CleanupPaths(string downloads)
        {
            foreach (var folder in new[]{Environment.SpecialFolder.UserProfile, Environment.SpecialFolder.ApplicationData,
                Environment.SpecialFolder.LocalApplicationData, Environment.SpecialFolder.CommonApplicationData,
                Environment.SpecialFolder.ProgramFiles, Environment.SpecialFolder.ProgramFilesX86})
                Add(roots, Known(folder));
            Add(roots, AppDomain.CurrentDomain.BaseDirectory);
            foreach (var folder in new[]{Environment.SpecialFolder.DesktopDirectory, Environment.SpecialFolder.MyDocuments,
                Environment.SpecialFolder.MyPictures, Environment.SpecialFolder.MyMusic, Environment.SpecialFolder.MyVideos,
                Environment.SpecialFolder.CommonDesktopDirectory, Environment.SpecialFolder.CommonDocuments,
                Environment.SpecialFolder.CommonPictures, Environment.SpecialFolder.CommonMusic, Environment.SpecialFolder.CommonVideos})
                Add(libraries, Known(folder));
            Add(libraries, downloads);
            Add(libraries, Path.Combine(Known(Environment.SpecialFolder.UserProfile), "Downloads"));
            foreach (var folder in new[]{Environment.SpecialFolder.Windows, Environment.SpecialFolder.CommonProgramFiles,
                Environment.SpecialFolder.CommonProgramFilesX86, Environment.SpecialFolder.Startup, Environment.SpecialFolder.CommonStartup})
                Add(trees, Known(folder));
            Add(trees, Util.DataRoot);
        }

        internal static CleanupPaths Current() { return new CleanupPaths(Downloads()); }
        internal const string PortableDirectory = "ClearSweep.Profile";

        internal bool Allows(string input, bool browseLibrary)
        {
            if (!Util.LocalPath(input) || input.IndexOf(':',2)>=0) return false;
            string path = ScanExclusions.NormalizePath(input);
            int start = Path.GetPathRoot(path).Length;
            if (path.Length <= start) return false;
            var parts=path.Substring(start).Split('\\');
            if (SystemTrees.Contains(parts[0]) || parts.Contains(PortableDirectory,StringComparer.OrdinalIgnoreCase))
                return false;
            if (roots.Any(root=>Util.Under(root,path)) ||
                trees.Any(root=>Util.Under(path,root)||Util.Under(root,path))) return false;
            // File review may enumerate an explicitly selected library. It must
            // never offer the library itself (or its parents) as a cleanup item.
            if (!(browseLibrary && libraries.Contains(path)) &&
                libraries.Any(root=>Util.Under(root,path))) return false;
            for (string p=path; p!=null; p=Path.GetDirectoryName(p)) {
                var attrs=Util.AttributesOrMissing(p);
                if (attrs.HasValue && (attrs.Value & FileAttributes.ReparsePoint)!=0) return false;
            }
            return true;
        }
    }

    internal static class Cleanup
    {
        public static bool IsOrphan(AppEntry app)
        {
            string exe,args; Util.SplitCommand(app.Command,out exe,out args);
            if(app.ReadOnly||!IsUninstallRecord(app)||MsiDiagnostics.IsMsi(app))return false;
            try {
                if(!Util.LocalPath(exe)||!Path.GetExtension(exe).Equals(".exe",StringComparison.OrdinalIgnoreCase)
                    ||String.Equals(Path.GetFileName(exe),"msiexec.exe",StringComparison.OrdinalIgnoreCase)
                    ||!MissingLocalPath(app.Location)||!MissingLocalPath(exe))return false;
                using(var root=RegistryKey.OpenBaseKey(app.Hive,app.View))
                using(var key=root.OpenSubKey(app.Key))return MatchesRegistration(key,app)&&MatchesDisplayIdentity(key,app);
            } catch(IOException) {return false;}
            catch(UnauthorizedAccessException) {return false;}
            catch(ArgumentException) {return false;}
            catch(NotSupportedException) {return false;}
        }

        static bool IsUninstallRecord(AppEntry app)
        {
            string prefix=Inventory.UninstallKey+"\\";
            return !String.IsNullOrEmpty(app.Key)&&app.Key.StartsWith(prefix,StringComparison.OrdinalIgnoreCase)
                &&app.Key.Length>prefix.Length&&app.Key.IndexOf('\\',prefix.Length)<0
                &&(app.Hive==RegistryHive.CurrentUser||app.Hive==RegistryHive.LocalMachine)
                &&(app.View==RegistryView.Registry32||app.View==RegistryView.Registry64);
        }

        internal static bool SameRegistration(AppEntry first,AppEntry second)
        {
            return String.Equals(first.Id,second.Id,StringComparison.OrdinalIgnoreCase)
                &&first.Name==second.Name&&first.Publisher==second.Publisher&&first.Version==second.Version
                &&String.Equals(first.Location,second.Location,StringComparison.OrdinalIgnoreCase)
                &&first.Command==second.Command&&first.ReadOnly==second.ReadOnly&&first.Category==second.Category;
        }

        internal const string UnverifiedUninstall = "卸载登记已变化或无法核对，请刷新后重新选择软件。";

        internal static AppEntry ResolveUninstallTarget(AppEntry confirmed,bool appsOnly)
        {
            if(!IsUninstallRecord(confirmed)||confirmed.ReadOnly||String.IsNullOrWhiteSpace(confirmed.Command)
                ||String.IsNullOrEmpty(confirmed.RegistryRevision)
                ||(confirmed.Category!="apps"&&(appsOnly||confirmed.Category!="components")))
                throw new IOException(UnverifiedUninstall);

            // Use the same view consolidation and protection flags as the list, without
            // loading icons or changing the installation history.
            var warnings=new List<string>();
            var matches=Inventory.Scan(warnings,true,false)
                .Where(item=>String.Equals(item.Id,confirmed.Id,StringComparison.OrdinalIgnoreCase)).Take(2).ToList();
            if(warnings.Count!=0)throw new IOException("软件清单读取不完整，请刷新后再试。");
            if(matches.Count!=1||!SameRegistration(matches[0],confirmed)
                ||matches[0].RegistryRevision!=confirmed.RegistryRevision)
                throw new IOException(UnverifiedUninstall);
            return matches[0];
        }

        static bool CanBackUpRegistration(AppEntry app)
        {
            return IsUninstallRecord(app)&&!app.ReadOnly&&app.Category=="apps"
                &&!String.IsNullOrEmpty(app.RegistryRevision);
        }

        static string LocalUninstaller(AppEntry app)
        {
            try {
                string exe,args; Util.SplitCommand(app.Command,out exe,out args);
                exe=Util.Full(exe);
                string directory=Util.Full(app.Location);
                if(String.IsNullOrEmpty(directory)||directory.IndexOf(':',2)>=0||exe.IndexOf(':',2)>=0
                    ||!Path.GetExtension(exe).Equals(".exe",StringComparison.OrdinalIgnoreCase)
                    ||!exe.StartsWith(directory+"\\",StringComparison.OrdinalIgnoreCase)
                    ||String.Equals(Path.GetFileName(exe),"msiexec.exe",StringComparison.OrdinalIgnoreCase)
                    ||!AllowedPath(directory)||!AllowedPath(exe))return "";
                return exe;
            } catch(ArgumentException) {return "";}
            catch(IOException) {return "";}
            catch(NotSupportedException) {return "";}
            catch(UnauthorizedAccessException) {return "";}
        }

        static bool RelatedRegistration(AppEntry anchor,AppEntry item)
        {
            if(String.IsNullOrWhiteSpace(anchor.Publisher)||anchor.Publisher=="未知发布者"
                ||!String.Equals(anchor.Name.Trim(),item.Name.Trim(),StringComparison.OrdinalIgnoreCase)
                ||!String.Equals(anchor.Publisher.Trim(),item.Publisher.Trim(),StringComparison.OrdinalIgnoreCase))return false;
            string exe=LocalUninstaller(anchor);
            return exe.Length>0&&String.Equals(exe,LocalUninstaller(item),StringComparison.OrdinalIgnoreCase)
                &&String.Equals(Util.Full(anchor.Location),Util.Full(item.Location),StringComparison.OrdinalIgnoreCase);
        }

        internal static AppEntry AddRegistryGroup(List<Candidate> rows,AppEntry target,List<AppEntry> all,ScanExclusions exclusions)
        {
            var anchor=all.FirstOrDefault(app=>SameRegistration(target,app));
            if(anchor==null||!CanBackUpRegistration(anchor))return null;
            var primary=rows.FirstOrDefault(row=>row.Kind=="注册表");
            if(primary==null)return null;
            var related=all.Where(app=>!String.Equals(app.Id,anchor.Id,StringComparison.OrdinalIgnoreCase)
                &&RelatedRegistration(anchor,app)).ToList();
            if(related.Count==0)return null;
            if(!exclusions.BlocksKey(anchor.NativeKey))primary.RegistryBackup=anchor;
            foreach(var app in related) {
                bool excluded=exclusions.BlocksKey(app.NativeKey);
                bool eligible=CanBackUpRegistration(app)&&!excluded;
                rows.Add(new Candidate {Kind="注册表",Path=app.NativeKey+" ["+app.View+"]",
                    RelatedRegistry=true,RegistryBackup=eligible?app:null,
                    Evidence="应用名称、发布者、安装目录及目录内的卸载程序均与所选登记一致。",
                    Risk=excluded?"命中注册表排除规则":eligible?"可随关联登记组导出备份":"系统、组件、隐藏登记或登记状态无法核验"});
            }
            return anchor;
        }

        internal static void RequireCurrentRegistrationSnapshot(AppEntry app)
        {
            if(!CanBackUpRegistration(app))throw new IOException("登记受保护或缺少可核验的快照。");
            if(!RegistrationUnchanged(app))throw new IOException("登记已变化或不存在，请重新扫描。");
        }

        internal static bool RegistrationUnchanged(AppEntry app)
        {
            using(var root=RegistryKey.OpenBaseKey(app.Hive,app.View))
            using(var key=root.OpenSubKey(app.Key)) {
                if(!MatchesRegistration(key,app)||!MatchesDisplayIdentity(key,app))return false;
                long stamp=Inventory.RegistrationStamp(key);
                return stamp>0&&stamp.ToString(CultureInfo.InvariantCulture)==app.RegistryRevision;
            }
        }

        internal static void RequireRegistryGroupItem(AppEntry anchor,AppEntry item)
        {
            if(!CanBackUpRegistration(anchor)||!CanBackUpRegistration(item)
                ||!(SameRegistration(anchor,item)||RelatedRegistration(anchor,item)))
                throw new IOException("无法核对该登记与所选软件的关联。");
            RequireCurrentRegistrationSnapshot(anchor);
            if(!SameRegistration(anchor,item)||anchor.RegistryRevision!=item.RegistryRevision)
                RequireCurrentRegistrationSnapshot(item);
        }

        static bool MissingLocalPath(string value)
        {
            string path=Util.Full(value);
            if(!Util.LocalPath(path)||path.IndexOf(':',2)>=0)return false;
            var drive=new DriveInfo(Path.GetPathRoot(path));
            if((drive.DriveType!=DriveType.Fixed&&drive.DriveType!=DriveType.Removable)||!drive.IsReady)return false;
            var chain=new Stack<string>();
            for(string current=path;current!=null;current=Path.GetDirectoryName(current))chain.Push(current);
            foreach(string current in chain) {
                var attributes=Util.AttributesOrMissing(current);
                if(!attributes.HasValue)return drive.IsReady;
                if((attributes.Value&FileAttributes.ReparsePoint)!=0)return false;
            }
            return false;
        }

        internal static bool MatchesRegistration(RegistryKey key,AppEntry app)
        {
            return key!=null&&Util.Text(key.GetValue("DisplayName"))==app.Name
                &&String.Equals(Util.FilePath(Util.Text(key.GetValue("InstallLocation"))),app.Location,StringComparison.OrdinalIgnoreCase)
                &&String.Equals(Util.Text(key.GetValue("UninstallString")),app.Command,StringComparison.Ordinal)
                &&Util.Text(key.GetValue("SystemComponent"))!="1"&&Util.Text(key.GetValue("NoRemove"))!="1"
                &&key.GetValue("ParentKeyName")==null&&String.IsNullOrWhiteSpace(Util.Text(key.GetValue("ReleaseType")));
        }

        internal static bool MatchesDisplayIdentity(RegistryKey key,AppEntry app)
        {
            string version=Util.Text(key.GetValue("DisplayVersion")), publisher=Util.Text(key.GetValue("Publisher"));
            return (String.IsNullOrWhiteSpace(version)?"—":version)==app.Version
                &&(String.IsNullOrWhiteSpace(publisher)?"未知发布者":publisher)==app.Publisher;
        }
        static readonly Lazy<CleanupPaths> Paths = new Lazy<CleanupPaths>(CleanupPaths.Current);
        public static bool AllowedPath(string path) { return Paths.Value.Allows(path,false); }
        internal static bool CanBrowseFolder(string path) { return Paths.Value.Allows(path,true); }
        public static bool HasLinks(string path, ScanControl scan=null)
        {
            var queue=new Stack<string>(); queue.Push(path); int visited=0;
            while(queue.Count>0) {
                string current=queue.Pop();
                foreach(string p in Directory.EnumerateFileSystemEntries(current)) {
                    if(scan!=null)scan.Check();
                    if(++visited>25000)throw new IOException("目录项目超过 25000 个，请通过资源管理器审阅。");
                    var attrs=File.GetAttributes(p); if((attrs&FileAttributes.ReparsePoint)!=0)return true;
                    if((attrs&FileAttributes.Directory)!=0)queue.Push(p);
                }
            }return false;
        }
        public static long Measure(string path, ScanControl scan=null, ISet<string> separateDirectories=null)
        {
            long bytes=0;int count=0;var queue=new Stack<string>();queue.Push(path);
            while(queue.Count>0)foreach(string p in Directory.EnumerateFileSystemEntries(queue.Pop())) {
                if(scan!=null)scan.Check();
                if(++count>25000)throw new IOException("目录过大，需要人工审阅。");
                var attrs=File.GetAttributes(p);if((attrs&FileAttributes.ReparsePoint)!=0)continue;
                if((attrs&FileAttributes.Directory)!=0) {
                    if(separateDirectories==null||!separateDirectories.Contains(p))queue.Push(p);
                } else bytes+=new FileInfo(p).Length;
            }return bytes;
        }
        internal static bool Shared(string path, AppEntry app, IEnumerable<AppEntry> all)
        {
            return all.Any(other=>!String.Equals(other.Id,app.Id,StringComparison.OrdinalIgnoreCase)
                && ReferencesPath(other,path));
        }

        internal static bool ReferencesPath(AppEntry app,string path)
        {
            return Overlaps(path,app.Location)||Overlaps(path,CommandDirectory(app.Command));
        }

        static bool Overlaps(string path,string other)
        {
            if(!Util.LocalPath(other))return false;
            try {
                other=Util.Full(other);
                return Util.Under(other,path)||Util.Under(path,other);
            } catch(ArgumentException) {return false;}
            catch(NotSupportedException) {return false;}
            catch(IOException) {return false;}
        }

        static string CommandDirectory(string command)
        {
            if(MsiDiagnostics.InstallerCommand(command))return "";
            string exe,args;
            Util.SplitCommand(command,out exe,out args);
            if(!Util.LocalPath(exe))return "";
            try {return System.IO.Path.GetDirectoryName(exe);}
            catch(ArgumentException) {return "";}
            catch(NotSupportedException) {return "";}
            catch(IOException) {return "";}
        }

        static bool ProductName(string name)
        {
            return !String.IsNullOrWhiteSpace(name)&&name.Trim()==name&&name!="."&&name!=".."
                &&!name.EndsWith(".")&&name.IndexOfAny(System.IO.Path.GetInvalidFileNameChars())<0
                &&!new[]{"app","bin","cache","data","logs","temp","tmp","update","updater","uninstall","setup",
                    "Microsoft","Windows","Packages","Programs","Common Files","未知发布者"}
                    .Contains(name,StringComparer.OrdinalIgnoreCase);
        }

        sealed class LocationHint
        {
            public string Path, Source;
            public bool Direct;
        }

        static IEnumerable<LocationHint> Locations(AppEntry app)
        {
            yield return new LocationHint{Path=app.Location,Source="卸载登记的安装目录",Direct=true};
            yield return new LocationHint{Path=CommandDirectory(app.Command),Source="卸载程序所在目录",Direct=true};
            if(!ProductName(app.Name))yield break;
            string installName=Util.LocalPath(app.Location)?app.Location.TrimEnd('\\','/').Split('\\','/').Last():"";
            foreach(var scope in new[]{Environment.SpecialFolder.ApplicationData,Environment.SpecialFolder.LocalApplicationData,
                Environment.SpecialFolder.CommonApplicationData}) {
                string root=Environment.GetFolderPath(scope);
                if(!Util.LocalPath(root))continue;
                bool userScope=scope!=Environment.SpecialFolder.CommonApplicationData;
                string label=userScope?"当前用户 AppData":"共享 ProgramData";
                yield return new LocationHint{Path=System.IO.Path.Combine(root,app.Name),Source=label+"中的应用全名",Direct=userScope};
                if(ProductName(app.Publisher)&&!String.Equals(app.Publisher,app.Name,StringComparison.OrdinalIgnoreCase))
                    yield return new LocationHint{Path=System.IO.Path.Combine(root,app.Publisher,app.Name),Source=label+"中的发布者 / 应用名"};
                if(ProductName(installName)&&!String.Equals(installName,app.Name,StringComparison.OrdinalIgnoreCase)
                    &&!String.Equals(installName,app.Publisher,StringComparison.OrdinalIgnoreCase))
                    yield return new LocationHint{Path=System.IO.Path.Combine(root,installName),Source=label+"中的安装目录名称"};
            }
        }

        public static string[] CapturePaths(AppEntry app)
        {
            var paths=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach(var hint in Locations(app))
                try {
                    if(Directory.Exists(hint.Path)&&AllowedPath(hint.Path))paths.Add(Util.Full(hint.Path));
                } catch(ArgumentException) {}
                catch(NotSupportedException) {}
                catch(IOException) {}
                catch(UnauthorizedAccessException) {}
            return paths.ToArray();
        }

        static string ReviewScope(AppEntry app)
        {
            if(!String.IsNullOrEmpty(app.MsiReceipt))return "msi\0"+app.Id+"\0"+app.MsiReceipt;
            return (app.Historical?"history\0":"residual\0")+app.Id;
        }

        internal static void RequireReviewedFolder(AppEntry app,string path,string expected)
        {
            long bytes;
            string current=ReviewSnapshot.Capture(path,true,ReviewScope(app),ScanExclusions.Load(),null,out bytes);
            ReviewSnapshot.Require(path,expected,current);
            if(MsiDiagnostics.IsMsi(app)) {
                var warnings=new List<string>();
                var installed=Inventory.Scan(warnings,true,false);
                if(warnings.Count!=0 || Shared(path,app,installed) || MsiDiagnostics.ReviewBlock(app,path).Length!=0)
                    throw ReviewSnapshot.Changed(path);
            }
        }

        public static List<Candidate> Scan(AppEntry app,IEnumerable<AppEntry> all,bool inventoryComplete=true,ScanControl scan=null,ScanExclusions exclusions=null)
        {
            exclusions = exclusions ?? ScanExclusions.Load();
            var result=new List<Candidate>();
            var history=new Lazy<Maintenance.HistoryIndex>(()=>new Maintenance.HistoryIndex(scan));
            var previous=new HashSet<string>(app.PreviousPaths??new string[0],StringComparer.OrdinalIgnoreCase);
            string exe,args;Util.SplitCommand(app.Command,out exe,out args);
            bool executableExists=Util.LocalPath(exe)&&File.Exists(exe);
            bool msi=MsiDiagnostics.IsMsi(app);
            bool orphan=IsOrphan(app);
            var current=all.FirstOrDefault(other=>String.Equals(other.Id,app.Id,StringComparison.OrdinalIgnoreCase));
            bool confirmedGone=current==null || (orphan&&!current.ReadOnly
                &&String.Equals(current.Command,app.Command,StringComparison.Ordinal)
                &&String.Equals(current.Location,app.Location,StringComparison.OrdinalIgnoreCase));
            foreach(var group in Locations(app).Where(x=>Util.LocalPath(x.Path)&&Directory.Exists(x.Path))
                .GroupBy(x=>Util.Full(x.Path),StringComparer.OrdinalIgnoreCase)) {
                if(scan!=null&&!scan.Step())break;
                string path=group.Key;
                if(app.Historical&&!path.Equals(app.Location,StringComparison.OrdinalIgnoreCase))continue;
                string evidence=String.Join("、",group.Select(x=>x.Source).Distinct());
                if(app.Historical)evidence+="；来自本机历史清单，原卸载登记及卸载程序已不存在";
                else if(previous.Contains(path))evidence+="；卸载前已记录该目录";
                bool knownPath=group.Any(x=>x.Direct);
                bool allowed=false, measured=false;
                long bytes=0;
                string stamp="";
                string reason;
                try {
                    if(!AllowedPath(path))reason="受保护路径，或路径经过链接";
                    else if(exclusions.BlocksPath(path))reason="命中路径排除规则或包含已排除的子项";
                    else {
                        if(!inventoryComplete)reason="软件清单读取不完整";
                        else if(app.ReadOnly)reason="系统或隐藏条目";
                        else if(msi && !confirmedGone)reason=MsiDiagnostics.Unverified;
                        else if(!msi && (executableExists||!confirmedGone))reason="应用可能仍在使用，或卸载登记已变化";
                        else if(Shared(path,app,all))reason="与其他已安装软件的安装或卸载路径重叠";
                        else if(!knownPath)reason="仅按目录名称发现，归属待确认";
                        else {
                            // Manual/history targets already required a unique owner.
                            // Ordinary and queued reviews must respect the same conflicts.
                            reason=msi ? MsiDiagnostics.ReviewBlock(app,path) : "";
                            if(reason.Length==0 && !app.Historical)reason=history.Value.OwnershipConflict(path,app.Id);
                            if(scan!=null&&scan.Cancelled)break;
                            if(reason.Length==0) {
                                stamp=ReviewSnapshot.Capture(path,true,ReviewScope(app),exclusions,scan,out bytes);
                                measured=allowed=true;
                                if(msi)evidence+="；已核实 MSI 产品移除和原安装目录";
                                reason="可由你审阅后移入回收站";
                            }
                        }
                        if(!allowed) {
                            if(HasLinks(path,scan))reason="目录内包含链接";
                            else { bytes=Measure(path,scan); measured=true; }
                        }
                    }
                } catch(OperationCanceledException) {break;}
                catch(Exception e) {reason="无法完整核验目录："+e.Message;}
                result.Add(new Candidate{Kind="文件夹",Path=path,Evidence=evidence,Risk=reason,Bytes=measured?bytes:0,CanClean=allowed,Measured=measured,Stamp=stamp});
            }
            if(current!=null&&!app.Historical&&(scan==null||!scan.Cancelled)) {
                bool excluded=exclusions.BlocksKey(current.NativeKey);
                bool canRemove=orphan&&inventoryComplete&&!current.ReadOnly&&!excluded;
                string reason=app.ReadOnly||current.ReadOnly?"系统或隐藏登记受保护":!inventoryComplete?"软件清单读取不完整":
                    excluded?"命中注册表排除规则或包含已排除的子项":
                    canRemove?"需要单独确认并先备份 .reg":"安装目录或原卸载器仍在，或未能核实两处均已缺失";
                result.Add(new Candidate {Kind="注册表",Path=current.NativeKey+" ["+current.View+"]",
                    Evidence=orphan?"已验证登记的安装目录和原卸载程序均已缺失":"来自当前 Windows 卸载登记",
                    Risk=reason,CanClean=canRemove});
            }
            return result.OrderByDescending(c=>c.CanClean).ThenByDescending(c=>c.Bytes).ToList();
        }

        internal static bool AddFilePreviews(List<Candidate> candidates, string reviewPath = null, ScanControl scan=null, ScanExclusions exclusions=null)
        {
            exclusions = exclusions ?? ScanExclusions.Load();
            const int limit=100;
            var seen=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            bool partial=false;
            foreach(var folder in candidates.Where(item=>item.Kind=="文件夹" &&
                (item.CanClean || String.Equals(item.Path,reviewPath,StringComparison.OrdinalIgnoreCase))).ToArray()) {
                if(scan!=null&&scan.Cancelled)return true;
                try {
                    if(!AllowedPath(folder.Path)) {partial=true;continue;}
                    if(exclusions.BlocksPath(folder.Path)) continue;
                    foreach(string file in Directory.EnumerateFiles(folder.Path)) {
                        if(scan!=null&&!scan.Step())return true;
                        if(!seen.Add(file))continue;
                        if(seen.Count>limit)return true;
                        var attributes=File.GetAttributes(file);
                        if((attributes&FileAttributes.ReparsePoint)!=0) {partial=true;continue;}
                        bool shortcut=Path.GetExtension(file).Equals(".lnk",StringComparison.OrdinalIgnoreCase);
                        candidates.Add(new Candidate {Kind=shortcut?"快捷方式":"文件",Path=file,Parent=folder.Path,
                            Evidence=folder.CanClean?"位于已核验残留目录的第一层":"位于指定目录的第一层",
                            Risk=folder.CanClean?"通过所在目录审阅和回收":"仅支持定位和复制路径",
                            Bytes=new FileInfo(file).Length,Measured=true});
                    }
                } catch(IOException) {partial=true;}
                catch(UnauthorizedAccessException) {partial=true;}
            }
            return partial;
        }
        internal static string[] ConfirmRecyclePaths(AppEntry app,IEnumerable<AppEntry> all,IEnumerable<Candidate> chosen)
        {
            chosen=chosen.Where(c=>c.Selected&&c.CanClean&&c.Kind=="文件夹").ToArray();
            if(!chosen.Any())return new string[0];
            if(app.Historical)app=Maintenance.ResolveDirectory(app.Location,app.Id,all.ToList());
            var fresh=Scan(app,all);
            foreach(var c in chosen) {
                var current=fresh.SingleOrDefault(x=>x.CanClean && x.Kind=="文件夹" &&
                    String.Equals(x.Path,c.Path,StringComparison.Ordinal));
                ReviewSnapshot.Require(c.Path,c.Stamp,current==null?null:current.Stamp);
            }
            // Process parents once when two candidates overlap.
            var paths=chosen.Select(c=>c.Path).Distinct(StringComparer.OrdinalIgnoreCase).ToArray();
            return paths.Where(path=>!paths.Any(other=>other!=path&&Util.Under(path,other))).ToArray();
        }

        public static void Recycle(AppEntry app,IEnumerable<AppEntry> all,IEnumerable<Candidate> chosen,
            Action<string,string> onRecycled = null, Action<string> beforeMove = null)
        {
            chosen=chosen.Where(c=>c.Selected&&c.CanClean&&c.Kind=="文件夹").ToArray();
            var paths=ConfirmRecyclePaths(app,all,chosen);
            int completed=0;
            foreach(var path in paths) {
                try {
                    string expected=chosen.Single(c=>c.Path==path).Stamp;
                    if (beforeMove != null) beforeMove(path);
                    string recycled = ShellRecycle.MoveChecked(path, () => {
                        if (!app.Historical) {
                            string conflict=new Maintenance.HistoryIndex().OwnershipConflict(path,app.Id);
                            if(conflict.Length!=0)throw new IOException(conflict);
                        } else {
                            var warnings=new List<string>();
                            var current=Inventory.Scan(warnings,true,false);
                            if (warnings.Count!=0) throw new IOException("软件清单读取不完整，无法核对目录归属。");
                            Maintenance.ResolveDirectory(path,app.Id,current);
                        }
                        RequireReviewedFolder(app,path,expected);
                    });
                    completed++;
                    if (onRecycled != null) onRecycled(path, recycled);
                }
                catch(Exception e){throw new IOException("移入回收站未完成。\n路径："+path+"\n"+e.Message+"\n本次已完成 "+completed+" 个目录，已完成项可从回收站恢复。",e);}
            }
        }
        public static string RemoveOrphan(AppEntry app, Action<string> verifyBackup = null, Action commitMachine = null)
        {
            if((app.Hive==RegistryHive.LocalMachine)!=(commitMachine!=null))
                throw new IOException("此项需要单独确认管理员权限。");
            ScanExclusions.Load().RequireKey(app.NativeKey);
            if(!IsOrphan(app)||!app.Key.StartsWith(Inventory.UninstallKey+"\\",StringComparison.OrdinalIgnoreCase))throw new InvalidOperationException("当前状态不符合孤立卸载记录条件。");
            using(var root=RegistryKey.OpenBaseKey(app.Hive,app.View))
            using(var current=root.OpenSubKey(app.Key)) {
                if(!MatchesRegistration(current,app))throw new InvalidOperationException("注册表项已改变。");
            }
            string file=ExportRegistry(app.NativeKey, app.View);
            // Keep the exact export readable and immutable until the receipt arrives.
            using(var locked=File.Open(file,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                if(locked.Length==0||(File.GetAttributes(file)&FileAttributes.ReparsePoint)!=0)
                    throw new IOException("Windows 未能导出注册表备份。");
                if (verifyBackup != null) verifyBackup(file);
                return ScanExclusions.ProtectKey(app.NativeKey, () => {
                    if(!IsOrphan(app))throw new InvalidOperationException("备份后登记已变化，已保留备份并取消移除。");
                    DesktopAccount.Require();
                    if(commitMachine!=null)commitMachine();
                    else using(var root=RegistryKey.OpenBaseKey(app.Hive,app.View))root.DeleteSubKeyTree(app.Key);
                    return file;
                });
            }
        }
        internal static string ExportRegistry(string key,RegistryView view)
        {
            DesktopAccount.Require();
            var dir=System.IO.Path.Combine(Util.DataRoot,"Backups");
            foreach(var folder in new[]{Util.DataRoot,dir}) {
                var attributes=Util.AttributesOrMissing(folder);
                if(attributes.HasValue&&(attributes.Value&(FileAttributes.Directory|FileAttributes.ReparsePoint))!=FileAttributes.Directory)
                    throw new IOException("备份位置必须是普通目录："+folder);
                Directory.CreateDirectory(folder);
            }
            string file=System.IO.Path.Combine(dir,DateTime.Now.ToString("yyyyMMdd-HHmmss")+"-"+Guid.NewGuid().ToString("N")+".reg");
            var args="export "+Util.Quote(key)+" "+Util.Quote(file)+" /y /reg:"+(view==RegistryView.Registry64?"64":"32");
            using(var process=Process.Start(new ProcessStartInfo(System.IO.Path.Combine(Environment.SystemDirectory,"reg.exe"),args)
                {UseShellExecute=false,CreateNoWindow=true})) {
                process.WaitForExit();
                if(process.ExitCode!=0||!File.Exists(file)||new FileInfo(file).Length==0)
                    throw new IOException("Windows 未能导出注册表备份。");
            }
            return file;
        }
    }

    internal static class StartupStore
    {
#if INVENTORY_FIXTURE
        internal static readonly string Run=@"Software\ClearSweep.Test."+Guid.NewGuid().ToString("N");
        internal static readonly string Approved=Run+@"\Approval";
#else
        const string Run=@"Software\Microsoft\Windows\CurrentVersion\Run";
        const string Approved=@"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved";
#endif
        internal static string TestFolder;
        internal static string TestStartup;
        static string UserStartup {get{return TestStartup??Environment.GetFolderPath(Environment.SpecialFolder.Startup);}}
        static string Folder {get{return TestFolder??System.IO.Path.Combine(Util.DataRoot,"DisabledStartupV2");}}

        static string BackupRecordPath(string path)
        {
            string record = Util.Full(path);
            Guid identity;
            if (String.IsNullOrEmpty(record) ||
                !String.Equals(System.IO.Path.GetDirectoryName(record),Util.Full(Folder),StringComparison.OrdinalIgnoreCase) ||
                !record.EndsWith(".xml",StringComparison.OrdinalIgnoreCase) ||
                !Guid.TryParseExact(System.IO.Path.GetFileNameWithoutExtension(record),"N",out identity))
                throw new InvalidOperationException("无效的启动项备份位置。");
            var folderAttributes = Util.AttributesOrMissing(Folder);
            if (folderAttributes.HasValue && (folderAttributes.Value & FileAttributes.ReparsePoint)!=0)
                throw new InvalidOperationException("启动项备份目录包含链接。");
            return record;
        }

        static bool OwnedRecord(XElement data,string path,string account)
        {
            if(data.Name!="Startup"||String.IsNullOrEmpty(account))return false;
            var saved=data.Elements("Account").ToArray();
            if(saved.Length!=0)return saved.Length==1&&saved[0].Value==account;
            // Earlier releases wrote no SID. Only accept a legacy file whose
            // Windows owner is the signed-in user, never a group or unknown SID.
            var owner=File.GetAccessControl(path,System.Security.AccessControl.AccessControlSections.Owner)
                .GetOwner(typeof(System.Security.Principal.SecurityIdentifier));
            return owner!=null&&owner.Value==account;
        }

        // Bind the reviewed fields and the shortcut bytes, not just the XML's existence.
        static string Revision(XElement x,string shortcut)
        {
            using(var hash=System.Security.Cryptography.SHA256.Create())
            using(var stream=new MemoryStream())
            using(var writer=new BinaryWriter(stream)) {
                foreach(string field in new[]{"Kind","Name","Command","Path","ValueKind","DisabledPath"})
                    writer.Write((string)x.Element(field)??"");
                if(shortcut!=null)using(var input=File.OpenRead(shortcut)) {
                    if(input.Length==0)throw new IOException("启动快捷方式为空。");
                    writer.Write(hash.ComputeHash(input));
                }
                writer.Flush();
                return BitConverter.ToString(hash.ComputeHash(stream.ToArray())).Replace("-","");
            }
        }

        static string Inspect(XElement x,StartupEntry entry)
        {
            if(new[]{"Name","Kind","Path","Command"}.Any(k=>x.Elements(k).Count()!=1) ||
               (x.Attribute("Format")!=null && ((string)x.Attribute("Format")!="2" || x.Element("Digest")==null)) ||
               x.Elements("Digest").Count()>1 || String.IsNullOrEmpty(entry.Name) ||
               String.IsNullOrWhiteSpace(entry.Command))return "backup-incomplete";
            string shortcut=null;
            if(entry.Kind=="Registry") {
                if(entry.Path!=Run || x.Elements("ValueKind").Count()!=1 ||
                   !Enum.TryParse((string)x.Element("ValueKind"),out entry.ValueKind) ||
                   (entry.ValueKind!=RegistryValueKind.String && entry.ValueKind!=RegistryValueKind.ExpandString))
                    return "backup-incomplete";
            } else if(entry.Kind=="File") {
                string original=Util.Full(entry.Path);
                shortcut=Path.ChangeExtension(entry.Record,".lnk");
                if(!original.EndsWith(".lnk",StringComparison.OrdinalIgnoreCase) || original.IndexOf(':',2)>=0 ||
                   !String.Equals(original,entry.Command,StringComparison.OrdinalIgnoreCase) ||
                   !String.Equals(Path.GetFileName(original),entry.Name,StringComparison.OrdinalIgnoreCase) ||
                   !String.Equals(Path.GetDirectoryName(original),Util.Full(UserStartup),StringComparison.OrdinalIgnoreCase) ||
                   x.Elements("DisabledPath").Count()!=1 ||
                   !String.Equals(shortcut,Util.Full((string)x.Element("DisabledPath")),StringComparison.OrdinalIgnoreCase))
                    return "backup-incomplete";
                var attributes=Util.AttributesOrMissing(shortcut);
                if(!attributes.HasValue)return "shortcut-missing";
                if((attributes.Value&(FileAttributes.Directory|FileAttributes.ReparsePoint))!=0)return "restricted";
            } else return "backup-incomplete";
            entry.Revision=Revision(x,shortcut);
            string expected=(string)x.Element("Digest");
            if(expected!=null && expected!=entry.Revision)return "modified";
            if(entry.Kind=="Registry") {
                using(var root=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry64))
                using(var key=root.OpenSubKey(Run))
                    if(key!=null && key.GetValueNames().Contains(entry.Name,StringComparer.OrdinalIgnoreCase))return "conflict";
            } else {
                var folder=Util.AttributesOrMissing(UserStartup);
                if(!folder.HasValue || (folder.Value&(FileAttributes.Directory|FileAttributes.ReparsePoint))!=FileAttributes.Directory)
                    return "blocked";
                if(Util.AttributesOrMissing(entry.Path).HasValue)return "conflict";
            }
            return expected==null?"startup-legacy":"present";
        }

        // Batch labels are optional presentation metadata. The format-2 restore
        // digest stays unchanged so earlier builds can still use these backups.
        static string BatchStamp(string batch,string utc,string record,string digest)
        {
            string text=String.Join("\n",batch,utc,Path.GetFileName(record),digest);
            using(var sha=System.Security.Cryptography.SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(text))).Replace("-","");
        }
        static void ReadBatch(XElement data, StartupEntry entry)
        {
            if(data.Elements("Batch").Count()!=1||data.Elements("Digest").Count()!=1)return;
            var label=data.Element("Batch");
            string key=(string)label.Attribute("Id"),saved=(string)label.Attribute("Utc");
            Guid id;DateTime utc;
            if(!Guid.TryParseExact(key,"N",out id)||id==Guid.Empty||
                !DateTime.TryParseExact(saved,"o",CultureInfo.InvariantCulture,DateTimeStyles.RoundtripKind,out utc)||
                utc.Kind!=DateTimeKind.Utc||label.Value!=BatchStamp(key,saved,entry.Record,(string)data.Element("Digest")))return;
            entry.Batch=id.ToString("N");entry.SavedUtc=saved;
        }

        static string Review(string path,string account,out StartupEntry entry)
        {
            entry=null;
            if(String.IsNullOrEmpty(path))return "startup-unlinked";
            try {
                string record=BackupRecordPath(path);
                var attributes=Util.AttributesOrMissing(record);
                if(!attributes.HasValue)return "missing";
                if((attributes.Value&(FileAttributes.Directory|FileAttributes.ReparsePoint))!=0)return "restricted";
                var x=XElement.Load(record);
                if(!OwnedRecord(x,record,account))return "other-account";
                entry=new StartupEntry{Name=(string)x.Element("Name")??Path.GetFileName(record),
                    Command=(string)x.Element("Command")??"",Path=(string)x.Element("Path"),Kind=(string)x.Element("Kind"),
                    Source="ClearSweep 备份",Scope="当前用户",Disabled=true,Record=record,Account=account};
                ReadBatch(x,entry);
                return Inspect(x,entry);
            } catch(System.Xml.XmlException) {return "backup-incomplete";}
            catch(UnauthorizedAccessException) {return "restricted";}
            catch(IOException) {return "unknown";}
            catch(ArgumentException) {return "unknown";}
            catch(InvalidOperationException) {return "unknown";}
            catch(NotSupportedException) {return "unknown";}
        }

        internal static string RecoveryStatus(string path)
        {
            StartupEntry entry;
            return Review(path,DesktopAccount.Require(),out entry);
        }
        internal static string ApprovalState(byte[] data)
        {
            // Treat this Windows implementation detail as a hint, not proof
            // that a process ran. Future or malformed records stay unknown.
            if(data==null || data.Length!=12)return "unknown";
            uint flag=BitConverter.ToUInt32(data,0);
            long stamp=BitConverter.ToInt64(data,4);
            if((flag==2 || flag==6) && stamp==0)return "enabled";
            if(flag==3 || flag==7) {
                try {DateTime.FromFileTimeUtc(stamp);return "disabled";}
                catch(ArgumentOutOfRangeException){return "unknown";}
            }
            return "unknown";
        }

        static string ReadApproval(RegistryHive hive,string group,string name)
        {
            if(String.IsNullOrEmpty(name))return "unknown";
            try {
                using(var root=RegistryKey.OpenBaseKey(hive,RegistryView.Registry64))
                using(var key=root.OpenSubKey(Approved+"\\"+group)) {
                    if(key==null || !key.GetValueNames().Contains(name,StringComparer.OrdinalIgnoreCase))
                        return "registered";
                    if(key.GetValueKind(name)!=RegistryValueKind.Binary)return "unknown";
                    return ApprovalState(key.GetValue(name,null,RegistryValueOptions.DoNotExpandEnvironmentNames) as byte[]);
                }
            }catch(UnauthorizedAccessException){return "unknown";}
            catch(System.Security.SecurityException){return "unknown";}
            catch(IOException){return "unknown";}
        }

        static void ApplyApproval(StartupEntry item,RegistryHive hive,string group)
        {
            string status=ReadApproval(hive,group,item.Name);
            item.Approval=status;
            item.ApprovalSource=(hive==RegistryHive.CurrentUser?"HKCU":"HKLM")+"\\"+Approved+"\\"+group;
            item.State=status=="enabled"?"已启用":status=="disabled"?"已禁用":status=="registered"?"已注册":"无法确认";
            if(status=="disabled"||status=="unknown")item.Manage=false;
        }

        static void CheckApproval(StartupEntry item)
        {
            string group=item.Kind=="File"?"StartupFolder":"Run";
            string current=ReadApproval(RegistryHive.CurrentUser,group,item.Name);
            if(current=="disabled" || current=="unknown" ||
                    current!=(String.IsNullOrEmpty(item.Approval)?"registered":item.Approval))
                throw new InvalidOperationException("Windows 启动状态已变化或无法核对，请刷新。");
        }

        internal static List<StartupEntry> ReadEntries(List<string> warnings, ScanControl scan=null, bool includeOnce=false)
        {
            var list=new List<StartupEntry>();
            foreach(var path in includeOnce?new[]{Run,Run+"Once"}:new[]{Run})
            foreach(var hive in new[]{RegistryHive.CurrentUser,RegistryHive.LocalMachine})
            foreach(var view in new[]{RegistryView.Registry64,RegistryView.Registry32}) {
                if(hive==RegistryHive.CurrentUser && view==RegistryView.Registry32)continue;
                try {
                    using(var root=RegistryKey.OpenBaseKey(hive,view))
                    using(var key=root.OpenSubKey(path)) {
                        if(key==null)continue;
                        foreach(var name in key.GetValueNames()) {
                            if(scan!=null&&!scan.Step())return list;
                            var kind=key.GetValueKind(name); if(kind!=RegistryValueKind.String&&kind!=RegistryValueKind.ExpandString)continue;
                            var item=new StartupEntry{Name=name,Command=key.GetValue(name,"",RegistryValueOptions.DoNotExpandEnvironmentNames) as string??"",
                                Source=(path==Run?"Run / ":"RunOnce / ")+view,Scope=hive==RegistryHive.CurrentUser?"当前用户":"所有用户（只读）",
                                CurrentUser=hive==RegistryHive.CurrentUser,Manage=path==Run&&hive==RegistryHive.CurrentUser,
                                Kind=path==Run?"Registry":"RunOnce",Path=path,ValueKind=kind};
                            if(path==Run)ApplyApproval(item,hive,view==RegistryView.Registry32?"Run32":"Run");
                            list.Add(item);
                        }
                    }
                }catch(Exception e){warnings.Add("启动项 "+hive+"/"+view+"："+e.Message);}
            }
            foreach(var folder in new[]{Environment.SpecialFolder.Startup,Environment.SpecialFolder.CommonStartup}) {
                try{
                    string path=folder==Environment.SpecialFolder.Startup?UserStartup:Environment.GetFolderPath(folder);
                    if(!Directory.Exists(path))continue;
                    foreach(string p in Directory.GetFiles(path)) {
                        if(scan!=null&&!scan.Step())return list;
                        if(!p.EndsWith(".lnk",StringComparison.OrdinalIgnoreCase))continue;
                        bool user=folder==Environment.SpecialFolder.Startup;
                        var item=new StartupEntry{Name=System.IO.Path.GetFileName(p),Command=p,Path=p,Kind="File",
                            Scope=user?"当前用户":"所有用户（只读）",Source="启动文件夹",Manage=user,CurrentUser=user};
                        ApplyApproval(item,user?RegistryHive.CurrentUser:RegistryHive.LocalMachine,"StartupFolder");
                        list.Add(item);
                    }
                }catch(Exception e){warnings.Add(e.Message);}
            }
            return list;
        }

        public static List<StartupEntry> Scan(List<string> warnings)
        {
            string account=DesktopAccount.Require();
            var list=ReadEntries(warnings);
            if(Directory.Exists(Folder))foreach(string file in Directory.GetFiles(Folder,"*.xml")) {
                try {
                    StartupEntry entry;
                    string status=Review(file,account,out entry);
                    if(entry==null) {
                        warnings.Add("启动项备份的账户无法核对，已跳过。");
                        continue;
                    }
                    entry.BackupStatus=status;
                    entry.Manage=status=="present"||status=="startup-legacy";
                    entry.State=status=="present"?"可恢复":status=="startup-legacy"?"旧备份":
                        status=="conflict"?"同名冲突":status=="modified"?"内容已变化":
                        status=="shortcut-missing"||status=="backup-incomplete"?"备份不完整":"无法核验";
                    list.Add(entry);
                }catch(Exception e){warnings.Add("备份不可读："+e.Message);}
            }
            DesktopAccount.Require(account);
            foreach(var item in list)if(item.Manage)item.Account=account;
            return list.OrderBy(i=>i.Name).ToList();
        }
        public static string Disable(StartupEntry item,string batch="")
        {
            if(!item.Manage||item.Disabled)throw new InvalidOperationException("仅能禁用当前用户已注册项目。");
            DesktopAccount.Require(item.Account);
            CheckApproval(item);
            Guid session;
            if(String.IsNullOrEmpty(batch))session=Guid.NewGuid();
            else if(!Guid.TryParseExact(batch,"N",out session)||session==Guid.Empty)
                throw new InvalidOperationException("启动项备份批次无效。");
            Directory.CreateDirectory(Folder);
            string record=System.IO.Path.Combine(Folder,Guid.NewGuid().ToString("N")+".xml");
            BackupRecordPath(record);
            var x=new XElement("Startup",new XElement("Account",item.Account),new XElement("Name",item.Name),new XElement("Command",item.Command),new XElement("Path",item.Path),new XElement("Kind",item.Kind),new XElement("ValueKind",item.ValueKind.ToString()));
            if(item.Kind=="Registry") {
                if(item.Path!=Run)throw new InvalidOperationException("启动项来源不匹配。");
                using(var root=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry64))
                using(var key=root.OpenSubKey(Run,true)) {
                    if(key==null||key.GetValue(item.Name,null,RegistryValueOptions.DoNotExpandEnvironmentNames) as string!=item.Command
                        ||key.GetValueKind(item.Name)!=item.ValueKind)
                        throw new InvalidOperationException("启动项已改变，请刷新。");
                    x.Add(new XElement("Digest",Revision(x,null)));
                    SaveRecord(x,record,session);
                    try {DesktopAccount.Require(item.Account);CheckApproval(item);key.DeleteValue(item.Name);}
                    catch {
                        if(key.GetValue(item.Name,null,RegistryValueOptions.DoNotExpandEnvironmentNames)!=null)
                            File.Delete(record);
                        throw;
                    }
                }
            } else if(item.Kind=="File") {
                string original=Util.Full(item.Path),startup=Util.Full(UserStartup);
                if(System.IO.Path.GetDirectoryName(original)!=startup||!original.EndsWith(".lnk",StringComparison.OrdinalIgnoreCase)
                    ||System.IO.Path.GetFileName(original)!=item.Name||item.Command!=item.Path)
                    throw new InvalidOperationException("启动文件夹来源不匹配。");
                if(!File.Exists(original)||(File.GetAttributes(original)&FileAttributes.ReparsePoint)!=0)
                    throw new InvalidOperationException("启动快捷方式已改变，请刷新。");
                string target=System.IO.Path.ChangeExtension(record,".lnk");
                x.Add(new XElement("DisabledPath",target));
                x.Add(new XElement("Digest",Revision(x,original)));
                SaveRecord(x,record,session);
                try {DesktopAccount.Require(item.Account);CheckApproval(item);File.Move(original,target);}
                catch {
                    if(!File.Exists(target))File.Delete(record);
                    throw;
                }
            }else throw new InvalidOperationException("不支持的启动项来源。");
            return record;
        }

        static void SaveRecord(XElement data,string record,Guid session)
        {
            data.SetAttributeValue("Format","2");
            string key=session.ToString("N"),utc=DateTime.UtcNow.ToString("o",CultureInfo.InvariantCulture);
            data.Add(new XElement("Batch",new XAttribute("Id",key),new XAttribute("Utc",utc),
                BatchStamp(key,utc,record,(string)data.Element("Digest"))));
            string temporary=System.IO.Path.ChangeExtension(record,".tmp");
            try {data.Save(temporary);File.Move(temporary,record);}
            finally {if(File.Exists(temporary))File.Delete(temporary);}
        }
        public static void Restore(StartupEntry item)
        {
            DesktopAccount.Require(item.Account);
            StartupEntry current;
            string status=Review(item.Record,item.Account,out current);
            if(status=="conflict")throw new InvalidOperationException("原位置已有同名启动项，恢复已停止；备份保留。");
            if(!item.Manage||!item.Disabled||(status!="present"&&status!="startup-legacy"))
                throw new InvalidOperationException("启动项备份不可用或账户无法核验。请刷新启动项。");
            string record=current.Record,kind=current.Kind,path=current.Path,name=current.Name,command=current.Command;
            if(kind!=item.Kind||path!=item.Path||name!=item.Name||command!=item.Command||
               status!=item.BackupStatus||current.Revision!=item.Revision||current.Batch!=item.Batch||current.SavedUtc!=item.SavedUtc)
                throw new IOException("启动项备份已改变，请刷新。");
            if(kind=="Registry") {
                DesktopAccount.Require(item.Account);
                using(var root=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry64))
                using(var key=root.CreateSubKey(Run)) {
                    if(key.GetValueNames().Contains(name,StringComparer.OrdinalIgnoreCase))throw new InvalidOperationException("原位置已有同名启动项，恢复已停止；备份保留。");
                    key.SetValue(name,command,current.ValueKind);
                }
            }else if(kind=="File") {
                string original=Util.Full(path),disabled=Path.ChangeExtension(record,".lnk");
                var attributes=Util.AttributesOrMissing(disabled);
                if(!attributes.HasValue||(attributes.Value&(FileAttributes.Directory|FileAttributes.ReparsePoint))!=0)
                    throw new IOException("备份的快捷方式已丢失或无效。");
                if(Util.AttributesOrMissing(original).HasValue)throw new IOException("原位置已有同名文件或目录，恢复已停止；备份保留。");
                DesktopAccount.Require(item.Account);
                File.Move(disabled,original);
            }else throw new InvalidOperationException("无效备份。");
            File.Delete(record);
        }
    }
}

