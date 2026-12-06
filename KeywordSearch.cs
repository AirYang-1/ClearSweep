using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Security;

namespace ClearSweep
{
    internal sealed class KeywordSearch
    {
        const int ResultLimit = 250;
        const int EntryLimit = 100000;
        const int DepthLimit = 64;
        const int RegLink = 6;
        const int OpenLink = 8;
        const int KeyRead = 0x20019;
        const int ErrorNotFound = 2;

        [DllImport("advapi32.dll", CharSet=CharSet.Unicode)]
        static extern int RegOpenKeyEx(SafeRegistryHandle key, string path, int options, int rights,
            out SafeRegistryHandle opened);

        [DllImport("advapi32.dll", CharSet=CharSet.Unicode)]
        static extern int RegQueryValueEx(SafeRegistryHandle key, string name, IntPtr reserved, out int kind,
            IntPtr data, ref int size);

        sealed class Match
        {
            public string kind { get; set; }
            public string name { get; set; }
            public string path { get; set; }
            public string scope { get; set; }
            public string reason { get; set; }
            public string directory { get; set; }
            public string view { get; set; }
            public string key { get; set; }
            public string hive { get; set; }
        }

        readonly ScanControl scan;
        readonly ScanExclusions exclusions;
        readonly Stopwatch clock = Stopwatch.StartNew();
        readonly List<Match> items = new List<Match>();
        readonly string keyword;
        readonly bool matchPath;
        int checkedCount, skipped, excluded;
        string limit = "";

        KeywordSearch(string input, ScanControl scan)
        {
            keyword = (input ?? "").Trim().Replace('/', '\\');
            if (keyword.Length == 0 || keyword.Length > 160) throw new ArgumentException("请输入 1 到 160 个字符。");
            matchPath = keyword.Contains("\\");
            this.scan = scan;
            exclusions = ScanExclusions.Load();
        }

        internal static object Find(string kind, string scope, string query, string view, ScanControl scan)
        {
            var search = new KeywordSearch(query,scan);
            string searchedScope;
            if (kind == "file") searchedScope = search.FindFiles(scope);
            else if (kind == "registry") searchedScope = search.FindRegistry(scope,view);
            else throw new ArgumentException("请选择文件目录或注册表范围。");
            if (scan != null) scan.Finish();
            return new {items=search.items, scope=searchedScope, count=search.checkedCount, skipped=search.skipped,
                excluded=search.excluded, limit=search.limit};
        }

        bool Stopped { get { return limit.Length != 0 || (scan != null && scan.Cancelled); } }

        bool Step()
        {
            if (Stopped) return false;
            if (checkedCount >= EntryLimit || clock.Elapsed >= TimeSpan.FromSeconds(25)) {
                limit = checkedCount >= EntryLimit ? "已达检查项目上限" : "已达搜索时间上限";
                return false;
            }
            if (scan != null && !scan.Step()) return false;
            checkedCount++;
            return true;
        }

        void Add(Match match)
        {
            if (items.Count == ResultLimit) {
                limit = "已达 250 条结果上限，请缩小搜索范围";
                return;
            }
            items.Add(match);
        }

        bool Contains(string text) { return text.IndexOf(keyword,StringComparison.OrdinalIgnoreCase) >= 0; }

        string FindFiles(string scope)
        {
            if (scan != null) scan.Begin("核对目录范围");
            string path = Rescue.RequireDirectory((scope ?? "").Trim());
            string root = Rescue.RequireDirectory(ScanExclusions.NormalizePath(path));
            if (scan != null) scan.Begin("查找文件和目录名称");
            if (exclusions.SkipsSearchPath(root)) excluded++;
            else FindFileChildren(root,root.Length,0);
            return root;
        }

        void FindFileChildren(string directory, int rootLength, int depth)
        {
            if (Stopped) return;
            if (depth >= DepthLimit) { skipped++; return; }
            try {
                if ((File.GetAttributes(directory) & FileAttributes.ReparsePoint) != 0) { skipped++; return; }
                foreach (string path in Directory.EnumerateFileSystemEntries(directory)) {
                    if (!Step()) break;
                    if (exclusions.SkipsSearchPath(path)) { excluded++; continue; }
                    FileAttributes flags;
                    try { flags = File.GetAttributes(path); }
                    catch (IOException) { skipped++; continue; }
                    catch (UnauthorizedAccessException) { skipped++; continue; }
                    if ((flags & FileAttributes.ReparsePoint) != 0) { skipped++; continue; }
                    bool folder = (flags & FileAttributes.Directory) != 0;
                    string name = Path.GetFileName(path);
                    if (matchPath ? Contains(path.Substring(rootLength).TrimStart('\\')) || Contains(path) : Contains(name)) {
                        Add(new Match {kind=folder?"目录":"文件",name=name,path=path,directory=folder?path:directory,
                            scope=matchPath?"路径命中":"名称命中",
                            reason="在指定目录中匹配「"+keyword+"」。进入审阅后会重新核对目录归属。"});
                    }
                    if (folder) FindFileChildren(path,rootLength,depth+1);
                }
            } catch (IOException) { skipped++; }
            catch (UnauthorizedAccessException) { skipped++; }
        }

        string FindRegistry(string scope, string viewName)
        {
            if (scan != null) scan.Begin("核对注册表范围和视图");
            RegistryView view;
            if (viewName == "Registry32") view = RegistryView.Registry32;
            else if (viewName == "Registry64") view = RegistryView.Registry64;
            else throw new ArgumentException("请选择 32 位或 64 位注册表视图。");
            string path = ScanExclusions.NormalizeKey(scope);
            int split = path.IndexOf('\\');
            string hiveName = path.Substring(0,split), relative = path.Substring(split+1);
            string requested = scope.Trim();
            string requestedKey = requested.Substring(requested.IndexOf('\\')+1).TrimEnd('\\');
            if (hiveName == "HKEY_LOCAL_MACHINE" && view != RegistryView.Registry32
                && Util.Under(requestedKey,@"SOFTWARE\WOW6432Node"))
                throw new ArgumentException("WOW6432Node 属于 32 位视图，请切换至 32 位。");
            if (exclusions.SkipsSearchKey(path)) { excluded++; return path; }
            var hive = hiveName=="HKEY_CURRENT_USER" ? RegistryHive.CurrentUser : RegistryHive.LocalMachine;
            var opened = new List<RegistryKey>();
            try {
                var current = RegistryKey.OpenBaseKey(hive,view);
                opened.Add(current);
                foreach (string part in relative.Split('\\')) {
                    if (Stopped) return path;
                    current = OpenRegistryChild(current,part,view);
                    opened.Add(current);
                }
                if (scan != null) scan.Begin("查找注册表键和数值名称");
                FindRegistryChildren(current,hive,relative,relative,view,0);
            } finally {
                for (int i=opened.Count-1;i>=0;i--) opened[i].Dispose();
            }
            return path;
        }

        static RegistryKey OpenRegistryChild(RegistryKey parent, string name, RegistryView view)
        {
            SafeRegistryHandle handle;
            int status = RegOpenKeyEx(parent.Handle,name,OpenLink,KeyRead | (int)view,out handle);
            if (status != 0) {
                if (handle != null) handle.Dispose();
                throw new IOException(status==ErrorNotFound ? "注册表键不存在。" : "无法读取注册表键（Windows 错误 "+status+"）。");
            }
            try {
                int kind, size = 0;
                status = RegQueryValueEx(handle,"SymbolicLinkValue",IntPtr.Zero,out kind,IntPtr.Zero,ref size);
                if ((status == 0 && kind == RegLink) || (status != 0 && status != ErrorNotFound))
                    throw new IOException("注册表键是链接或无法确认其链接状态。");
                return RegistryKey.FromHandle(handle,view);
            } catch {
                handle.Dispose();
                throw;
            }
        }

        void FindRegistryChildren(RegistryKey key, RegistryHive hive, string relative, string root, RegistryView view, int depth)
        {
            if (!Step()) return;
            string hiveName = hive==RegistryHive.CurrentUser ? "HKEY_CURRENT_USER" : "HKEY_LOCAL_MACHINE";
            string path = hiveName+"\\"+relative;
            string name = relative.Substring(relative.LastIndexOf('\\')+1);
            string viewLabel = view==RegistryView.Registry32 ? "32 位" : "64 位";
            string relativePath = relative.Substring(root.Length).TrimStart('\\');
            string shortPath = (hive==RegistryHive.CurrentUser ? "HKCU\\" : "HKLM\\")+relative;
            if (matchPath ? Contains(relativePath) || Contains(path) || Contains(shortPath) : Contains(name))
                Add(new Match {kind="注册表键",name=name,path=path,scope=viewLabel+" · "+(matchPath?"键路径命中":"键名称命中"),
                    reason="注册表键匹配「"+keyword+"」。",view=view.ToString(),key=relative,hive=hive.ToString()});
            if (Stopped) return;
            try {
                if (!matchPath) foreach (string value in key.GetValueNames()) {
                    if (!Step()) return;
                    if (Contains(value)) Add(new Match {kind="注册表数值",name=value,path=path,
                        scope=viewLabel+" · 数值名称命中",reason="数值名称匹配「"+keyword+"」。",
                        view=view.ToString(),key=relative,hive=hive.ToString()});
                }
                if (depth >= DepthLimit) { skipped++; return; }
                foreach (string child in key.GetSubKeyNames()) {
                    if (Stopped) break;
                    if (hive==RegistryHive.LocalMachine && relative.Equals("SOFTWARE",StringComparison.OrdinalIgnoreCase)
                        && child.Equals("WOW6432Node",StringComparison.OrdinalIgnoreCase)) continue;
                    if (exclusions.SkipsSearchKey(path+"\\"+child)) {
                        if (!Step()) break;
                        excluded++;
                        continue;
                    }
                    try {
                        using (var branch=OpenRegistryChild(key,child,view))
                            FindRegistryChildren(branch,hive,relative+"\\"+child,root,view,depth+1);
                    } catch (IOException) {
                        if (!Step()) break;
                        skipped++;
                    } catch (UnauthorizedAccessException) {
                        if (!Step()) break;
                        skipped++;
                    }
                }
            } catch (IOException) { skipped++; }
            catch (SecurityException) { skipped++; }
            catch (UnauthorizedAccessException) { skipped++; }
        }
    }
}
