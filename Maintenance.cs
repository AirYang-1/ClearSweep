using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using System.Web.Script.Serialization;

namespace ClearSweep
{
    internal static class Maintenance
    {
        internal const string AppPaths = @"Software\Microsoft\Windows\CurrentVersion\App Paths";
        static readonly JavaScriptSerializer Json = new JavaScriptSerializer { MaxJsonLength = 16000000 };
        static string HistoryFile { get { return Path.Combine(Util.DataRoot, "InstallHistory.json"); } }

        internal sealed class Record
        {
            public string Id, Name, Publisher, Version, Location, Command, Key;
            public RegistryHive Hive;
            public RegistryView View;
            public long Seen;

            public AppEntry ToApp()
            {
                return new AppEntry { Name=Name, Publisher=Publisher, Version=Version, Location=Location,
                    Command=Command, Key=Key, Hive=Hive, View=View, Category="apps",
                    Historical=true, PreviousPaths=new[]{ Location } };
            }
        }

        internal sealed class Reference
        {
            public string Name, Path, Target, Scope, Revision, Reason, OwnerName, OwnerId;
            public bool CanRemove;
            public bool Registered;
        }

        static List<Record> ReadHistory()
        {
            try { return Json.Deserialize<List<Record>>(File.ReadAllText(HistoryFile)) ?? new List<Record>(); }
            catch (FileNotFoundException) { return new List<Record>(); }
            catch (DirectoryNotFoundException) { return new List<Record>(); }
        }

        public static void Remember(IEnumerable<AppEntry> apps)
        {
            using (var gate = new Mutex(false, @"Local\ClearSweep.InstallHistory"))
            {
                try { if (!gate.WaitOne(TimeSpan.FromSeconds(2))) return; }
                catch (AbandonedMutexException) {}
                try
                {
                    long now = DateTime.UtcNow.Ticks;
                    var records = ReadHistory().Where(r => r.Seen >= now-TimeSpan.FromDays(90).Ticks)
                        .ToDictionary(r => r.Id, StringComparer.OrdinalIgnoreCase);
                    foreach (var app in apps)
                    {
                        if (app.ReadOnly || app.Category != "apps" || !Util.LocalPath(app.Location))
                        {
                            records.Remove(app.Id);
                            continue;
                        }
                        try
                        {
                            string exe,args;
                            Util.SplitCommand(app.Command,out exe,out args);
                            string location=Util.Full(app.Location);
                            Record previous;
                            if (records.TryGetValue(app.Id,out previous)
                                && (!String.Equals(previous.Location,location,StringComparison.OrdinalIgnoreCase)
                                    || previous.Command!=app.Command || previous.Name!=app.Name
                                    || previous.Publisher!=app.Publisher)) records.Remove(app.Id);
                            if (!Directory.Exists(location) || !Util.LocalPath(exe) || !File.Exists(exe)
                                || !Util.Under(Util.Full(exe),location) || !AllowedInstallLocation(location)) continue;
                            records[app.Id]=new Record { Id=app.Id, Name=app.Name, Publisher=app.Publisher,
                                Version=app.Version, Location=location, Command=app.Command, Key=app.Key,
                                Hive=app.Hive, View=app.View, Seen=now };
                        }
                        catch (Exception error) { if (!PathError(error)) throw;}
                    }
                    Directory.CreateDirectory(Util.DataRoot);
                    string temporary=HistoryFile+"."+Guid.NewGuid().ToString("N")+".tmp";
                    try
                    {
                        File.WriteAllText(temporary,Json.Serialize(records.Values.OrderByDescending(r => r.Seen).Take(4000).ToArray()));
                        if (File.Exists(HistoryFile)) File.Replace(temporary,HistoryFile,null);
                        else File.Move(temporary,HistoryFile);
                    }
                    finally { if (File.Exists(temporary)) File.Delete(temporary); }
                }
                finally { gate.ReleaseMutex(); }
            }
        }

        static bool PathError(Exception error)
        {
            return error is IOException || error is ArgumentException || error is NotSupportedException
                || error is UnauthorizedAccessException || error is System.Security.SecurityException;
        }

        static bool AllowedInstallLocation(string location)
        {
            if (!Cleanup.AllowedPath(location)) return false;
            var libraries=new[]{Environment.SpecialFolder.DesktopDirectory,Environment.SpecialFolder.MyDocuments,
                Environment.SpecialFolder.MyPictures,Environment.SpecialFolder.MyMusic,Environment.SpecialFolder.MyVideos};
            return libraries.All(folder => !location.Equals(Environment.GetFolderPath(folder),StringComparison.OrdinalIgnoreCase))
                && !location.Equals(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),"Downloads"),StringComparison.OrdinalIgnoreCase);
        }

        public static object MeasureScope(string id, string originalLocation, string version)
        {
            var warnings = new List<string>();
            var installed = Inventory.Scan(warnings, true, false);
            if (warnings.Count != 0)
                throw new IOException("应用清单读取不完整，暂时无法核对目录归属。");
            var target = installed.FirstOrDefault(app => app.Id.Equals(id, StringComparison.OrdinalIgnoreCase));
            if (target == null || target.Version != version ||
                !String.Equals(target.Location, originalLocation, StringComparison.OrdinalIgnoreCase))
                throw new IOException("应用登记或安装目录已改变。刷新清单后重试。");
            string location = Util.Full(target.Location);
            if (!AllowedInstallLocation(location) || !Directory.Exists(location))
                throw new IOException("应用未提供可测量的专用本机目录。");
            bool shared = installed.Any(app => app != target && Cleanup.ReferencesPath(app, location));
            return new { path = location, shared };
        }

        internal static bool IsMissingExecutable(string file)
        {
            try
            {
                if (!Util.LocalPath(file) || !file.EndsWith(".exe",StringComparison.OrdinalIgnoreCase)
                    || file.IndexOf(':',2)>=0 || !Cleanup.AllowedPath(file)) return false;
                var drive=new DriveInfo(Path.GetPathRoot(file));
                if (drive.DriveType!=DriveType.Fixed || !drive.IsReady) return false;
                for(string folder=Path.GetDirectoryName(file);folder!=null;folder=Path.GetDirectoryName(folder)) {
                    try {
                        var attributes=File.GetAttributes(folder);
                        if((attributes&FileAttributes.ReparsePoint)!=0 || (attributes&FileAttributes.Directory)==0)return false;
                    }
                    catch(FileNotFoundException) {}
                    catch(DirectoryNotFoundException) {}
                }
                try { File.GetAttributes(file); return false; }
                catch (FileNotFoundException) { return true; }
                catch (DirectoryNotFoundException) { return true; }
            }
            catch (Exception error) { if (!PathError(error)) throw; return false; }
        }

        static bool StillRegistered(Record record, List<AppEntry> installed)
        {
            if (installed.Any(a => String.Equals(a.Id,record.Id,StringComparison.OrdinalIgnoreCase)
                || (String.Equals(a.Name,record.Name,StringComparison.OrdinalIgnoreCase)
                    && String.Equals(a.Publisher,record.Publisher,StringComparison.OrdinalIgnoreCase)))) return true;
            using (var root=RegistryKey.OpenBaseKey(record.Hive,record.View))
            using (var key=root.OpenSubKey(record.Key))
                return key!=null;
        }

        static bool IsMissingApp(Record record, List<AppEntry> installed)
        {
            string prefix=Inventory.UninstallKey+"\\";
            if (record.Key==null || !record.Key.StartsWith(prefix,StringComparison.OrdinalIgnoreCase)
                || record.Key.Length==prefix.Length || record.Key.IndexOf('\\',prefix.Length)>=0
                || (record.Hive!=RegistryHive.CurrentUser && record.Hive!=RegistryHive.LocalMachine)
                || (record.View!=RegistryView.Registry64 && record.View!=RegistryView.Registry32)
                || !Util.LocalPath(record.Location)) return false;
            if (!String.Equals(record.Id, record.ToApp().Id, StringComparison.OrdinalIgnoreCase)) return false;
            string exe,args; Util.SplitCommand(record.Command,out exe,out args);
            return Util.LocalPath(exe) && Util.Under(Util.Full(exe),record.Location)
                && Directory.Exists(record.Location) && AllowedInstallLocation(record.Location) && IsMissingExecutable(exe)
                && !StillRegistered(record,installed);
        }

        static IEnumerable<Record> RecentHistory()
        {
            long cutoff=DateTime.UtcNow.AddDays(-90).Ticks;
            return ReadHistory().Where(record => record != null && record.Seen >= cutoff);
        }

        public static IEnumerable<Record> MissingApps(List<AppEntry> installed, ScanControl scan=null)
        {
            foreach (var record in RecentHistory()) {
                if (scan!=null&&!scan.Step())yield break;
                if (IsMissingApp(record, installed))yield return record;
            }
        }

        public static AppEntry Resolve(string id, List<AppEntry> installed, ScanControl scan=null)
        {
            var match=MissingApps(installed,scan).FirstOrDefault(r => r.Id.Equals(id,StringComparison.OrdinalIgnoreCase));
            if (scan!=null&&scan.Cancelled)return null;
            if (match==null) throw new InvalidOperationException("安装记录或目录已变化，请重新执行专项扫描。");
            return match.ToApp();
        }

        static Record DirectoryHistory(string path, List<AppEntry> installed, bool inventoryComplete, out string reason)
        {
            if (!inventoryComplete)
            {
                reason = "软件清单读取不完整，无法核对目录归属。";
                return null;
            }
            var owner = installed.FirstOrDefault(app => Cleanup.ReferencesPath(app, path));
            if (owner != null)
            {
                reason = "此目录与已安装软件「" + owner.Name + "」的路径重叠。";
                return null;
            }
            try
            {
                var matches = RecentHistory().Where(record => String.Equals(record.Location, path,
                    StringComparison.OrdinalIgnoreCase)).Take(2).ToArray();
                if (matches.Length == 0) reason = "过去 90 天的本机历史清单没有该目录的精确记录，归属待确认。";
                else if (matches.Length > 1) reason = "多个历史安装记录指向同一目录，无法确认唯一归属。";
                else if (IsMissingApp(matches[0], installed))
                {
                    reason = "";
                    return matches[0];
                }
                else reason = "历史记录仍有关联登记或卸载程序，或无法确认两者均已不存在。";
            }
            catch (Exception error)
            {
                if (!PathError(error) && !(error is InvalidOperationException)) throw;
                reason = "无法完整核验本机历史安装记录。";
            }
            return null;
        }

        internal static List<Candidate> ReviewDirectory(string path, List<AppEntry> installed,
            bool inventoryComplete, out Record history, out bool previewPartial, ScanControl scan=null, ScanExclusions exclusions=null)
        {
            exclusions = exclusions ?? ScanExclusions.Load();
            history = null;
            previewPartial = false;
            var folder = new Candidate {Kind="文件夹", Path=path, Evidence="手动指定的本机目录"};
            var rows = new List<Candidate> {folder};
            if (!AllowedInstallLocation(path))
            {
                folder.Risk = "受保护或共享的目录入口，仅供核对路径。";
                return rows;
            }
            if (exclusions.BlocksPath(path))
            {
                folder.Risk = "命中路径排除规则或包含已排除的子项";
                return rows;
            }
            string reason;
            history = DirectoryHistory(path, installed, inventoryComplete, out reason);
            if (history != null)
            {
                rows = Cleanup.Scan(history.ToApp(), installed, true, scan, exclusions);
                if (scan!=null&&scan.Cancelled) return rows;
                if (rows.Count == 0) throw new IOException("目录已变化，请重新选择。");
                if (scan!=null)scan.Begin("预览第一层文件");
                previewPartial = Cleanup.AddFilePreviews(rows, path, scan, exclusions);
                return rows;
            }
            folder.Risk = reason;
            try
            {
                folder.Bytes = Cleanup.Measure(path,scan);
                folder.Measured = true;
                folder.Evidence += "；只统计普通文件，跳过重解析点";
            }
            catch (OperationCanceledException) { return new List<Candidate>(); }
            catch (Exception error)
            {
                if (!PathError(error)) throw;
                folder.Risk += " 无法完整统计目录：" + error.Message;
            }
            if (scan!=null&&!scan.Cancelled)scan.Begin("预览第一层文件");
            previewPartial = Cleanup.AddFilePreviews(rows, path, scan, exclusions);
            return rows;
        }

        internal static AppEntry ResolveDirectory(string path, string id, List<AppEntry> installed)
        {
            path = Rescue.RequireDirectory(path);
            if (!AllowedInstallLocation(path)) throw new IOException("该目录受保护，请重新扫描。");
            string reason;
            var history = DirectoryHistory(path, installed, true, out reason);
            if (history == null) throw new IOException(reason + " 请重新扫描。");
            if (!String.Equals(history.Id, id, StringComparison.OrdinalIgnoreCase))
                throw new IOException("历史安装记录已变化，请重新扫描。");
            return history.ToApp();
        }

        static Reference Broken(RegistryKey key, string name, RegistryHive hive, RegistryView view, List<AppEntry> installed)
        {
            if (key==null || key.GetValue("",null,RegistryValueOptions.DoNotExpandEnvironmentNames)==null) return null;
            var kind=key.GetValueKind("");
            if (kind!=RegistryValueKind.String && kind!=RegistryValueKind.ExpandString) return null;
            string raw=Util.Text(key.GetValue("",null,RegistryValueOptions.DoNotExpandEnvironmentNames));
            string target=raw.Trim().Trim('"');
            if (kind==RegistryValueKind.ExpandString) target=Environment.ExpandEnvironmentVariables(target);
            if (!Util.LocalPath(target) || target.IndexOfAny(Path.GetInvalidPathChars())>=0) return null;
            try { target=Path.GetFullPath(target); }
            catch (Exception error) { if (!PathError(error)) throw; return null; }
            if (!String.Equals(Path.GetFileName(target),name,StringComparison.OrdinalIgnoreCase)
                || !IsMissingExecutable(target)) return null;
            var searchPath=key.GetValue("Path",null,RegistryValueOptions.DoNotExpandEnvironmentNames);
            string searchPathKind=searchPath==null?"":key.GetValueKind("Path").ToString();
            var owner=installed.FirstOrDefault(a => Cleanup.ReferencesPath(a,target));
            bool simple=key.SubKeyCount==0
                && key.GetValueNames().All(n => n.Length==0 || n.Equals("Path",StringComparison.OrdinalIgnoreCase))
                && (searchPath==null || searchPathKind=="String" || searchPathKind=="ExpandString");
            bool writable=hive==RegistryHive.CurrentUser && view==RegistryView.Registry64;
            bool safe=writable && simple && owner==null;
            var facts=new List<string>{"登记指向的 EXE 不存在"};
            if(owner!=null)facts.Add("路径仍在「"+owner.Name+"」的登记目录内");
            if(!writable)facts.Add("此登记为系统范围，改动会影响所有用户");
            if(!simple)facts.Add("登记还包含额外字段或子项");
            return new Reference { Name=name, Path=key.Name, Target=target,
                Scope=(hive==RegistryHive.CurrentUser?"当前用户":"系统")+" / "+(view==RegistryView.Registry64?"64 位":"32 位"),
                CanRemove=safe, Reason=String.Join("。",facts),
                OwnerName=owner==null?"":owner.Name,OwnerId=owner==null?"":owner.Id,
                Revision=Json.Serialize(new[]{kind.ToString(),raw,searchPathKind,Util.Text(searchPath)}) };
        }

        public static IEnumerable<Reference> ScanReferences(List<AppEntry> installed, List<string> warnings,
            ScanControl scan=null, ScanExclusions exclusions=null)
        {
            exclusions = exclusions ?? ScanExclusions.Load();
            var result=new List<Reference>();
            foreach (var hive in new[]{RegistryHive.CurrentUser,RegistryHive.LocalMachine})
            foreach (var view in new[]{RegistryView.Registry64,RegistryView.Registry32})
            {
                if (hive==RegistryHive.CurrentUser && view==RegistryView.Registry32) continue;
                try
                {
                    using (var root=RegistryKey.OpenBaseKey(hive,view))
                    using (var parent=root.OpenSubKey(AppPaths))
                    {
                        if (parent==null) continue;
                        foreach (string name in parent.GetSubKeyNames())
                        {
                            if (scan!=null&&!scan.Step())break;
                            using (var entry=parent.OpenSubKey(name))
                            {
                                var row=Broken(entry,name,hive,view,installed);
                                if (row!=null) {
                                    if (exclusions.BlocksKey(row.Path)) {
                                        row.CanRemove=false;
                                        row.Reason+="。命中注册表排除规则或包含已排除的子项";
                                    }
                                    result.Add(row);
                                }
                            }
                        }
                    }
                }
                catch (Exception error) { if (!PathError(error)) throw; warnings.Add("App Paths："+error.Message); }
            }
            return result.OrderByDescending(r => r.CanRemove).ThenBy(r => r.Name,StringComparer.CurrentCultureIgnoreCase);
        }

        public static string RemoveReference(string name, string revision, List<AppEntry> installed)
        {
            if (String.IsNullOrEmpty(name) || name.IndexOfAny(Path.GetInvalidFileNameChars())>=0
                || !name.EndsWith(".exe",StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("仅支持单条当前用户 App Paths 登记。");
            ScanExclusions.Load().RequireKey("HKEY_CURRENT_USER\\"+AppPaths+"\\"+name);
            using (var root=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry64))
            using (var parent=root.OpenSubKey(AppPaths,true))
            {
                if (parent==null) throw new InvalidOperationException("登记已变化，请重新扫描。");
                Reference current;
                using (var key=parent.OpenSubKey(name))
                    current=Broken(key,name,RegistryHive.CurrentUser,RegistryView.Registry64,installed);
                if (current==null || !current.CanRemove || current.Revision!=revision)
                    throw new InvalidOperationException("登记或目标文件已变化，请重新扫描。");
                string file=Cleanup.ExportRegistry(current.Path,RegistryView.Registry64);
                return ScanExclusions.ProtectKey(current.Path, () => {
                    using (var key=parent.OpenSubKey(name))
                        current=Broken(key,name,RegistryHive.CurrentUser,RegistryView.Registry64,installed);
                    if (current==null || !current.CanRemove || current.Revision!=revision)
                        throw new InvalidOperationException("备份后登记已变化，已保留备份并取消移除。");
                    parent.DeleteSubKey(name);
                    return file;
                });
            }
        }
    }
}
