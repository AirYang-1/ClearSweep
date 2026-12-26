using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;

namespace ClearSweep
{
    internal static class CacheReview
    {
        internal sealed class Entry
        {
            public string App, Type, Path, BrowsePath, Reason, Size;
            public string Version="", Modified="", Stamp="", Target="";
            public string Group="", GroupTitle="", Rule="";
            public string Source="", Risk="";
            public long Bytes;
            public bool CanClean, CanBrowse;
        }

        sealed class Location
        {
            public string App, Path, Process, Note, Rule, Type, Source, Risk;
            public ISet<string> SeparateRows;
            public bool ReadOnly, File, Aged;
        }

        static readonly string[] CacheNames = { "Cache", "Code Cache", "GPUCache" };
        static readonly string[] ProtectedExtensions = {".exe",".dll",".sys",".ocx",".msi",".msp",".lnk",".bat",".cmd",".ps1"};
        static readonly Regex BrowserProfile = new Regex("^Profile [0-9]+$", RegexOptions.CultureInvariant);
        static readonly string[] SocialRoots = {"xwechat_files","WeChat Files","Tencent Files"};
        static readonly string[] SocialCaches = {"GPUCache","Code Cache"};
        static readonly string[] AppRules = {"browser","editors","ai","social"};
        static readonly string[] SystemRules = {"temp","shader","thumbnails","windows"};
        static readonly string[] AiClients = {"Cursor","Windsurf","Trae","Claude","Codex"};

        static IEnumerable<Location> Browser(string root, string app, string process)
        {
            if (!Directory.Exists(root) || !Cleanup.AllowedPath(root)) yield break;
            string[] profiles;
            try {
                profiles = Directory.EnumerateDirectories(root).Take(256)
                    .Where(path => Path.GetFileName(path) == "Default" || BrowserProfile.IsMatch(Path.GetFileName(path)))
                    .Take(32).ToArray();
            }
            catch (IOException) { yield break; }
            catch (UnauthorizedAccessException) { yield break; }
            foreach (var profile in profiles)
                foreach (var name in CacheNames)
                    yield return new Location { App=app+" · "+Path.GetFileName(profile), Path=Path.Combine(profile,name), Process=process, Rule="browser" };
        }

        static IEnumerable<Location> Files(string root, string pattern, string app, bool aged, string process="", string rule="")
        {
            if (!Directory.Exists(root)) yield break;
            string[] paths;
            try { paths=Directory.EnumerateFiles(root,pattern).Take(1500).ToArray(); }
            catch (IOException) { yield break; }
            catch (UnauthorizedAccessException) { yield break; }
            foreach (string path in paths) yield return new Location { App=app, Path=path, File=true, Aged=aged, Process=process, Rule=rule };
        }

        static bool IsSocialRoot(string name)
        {
            return SocialRoots.Contains(name,StringComparer.OrdinalIgnoreCase);
        }

        static bool IsSocialDataFile(string path)
        {
            for(string parent=Path.GetDirectoryName(path);!String.IsNullOrEmpty(parent);parent=Path.GetDirectoryName(parent))
                if(IsSocialRoot(Path.GetFileName(parent)))return true;
            return false;
        }

        static bool TrySocialRoot(string input,out string path)
        {
            path="";
            if(!Util.LocalPath(input))return false;
            try {
                var drive=new DriveInfo(Path.GetPathRoot(input));
                if(drive.DriveType!=DriveType.Fixed && drive.DriveType!=DriveType.Removable)return false;
                string normalized=ScanExclusions.NormalizePath(input);
                if(!IsSocialRoot(Path.GetFileName(normalized)) || !Directory.Exists(normalized))return false;
                path=normalized;
                return true;
            } catch(ArgumentException) {return false;}
            catch(IOException) {return false;}
            catch(UnauthorizedAccessException) {return false;}
        }

        static IEnumerable<Location> Social(string root,string source,bool measure)
        {
            bool qq=Path.GetFileName(root).Equals("Tencent Files",StringComparison.OrdinalIgnoreCase);
            string app=qq?"QQ":"微信";
            string[] accounts=null;
            try {
                if(Cleanup.AllowedPath(root))
                    accounts=Directory.EnumerateDirectories(root).Take(96)
                        .Where(path=>Regex.IsMatch(Path.GetFileName(path),qq?@"^[0-9]{5,16}$":@"^wxid_[a-zA-Z0-9_]{3,64}$"))
                        .ToArray();
            } catch(IOException) {}
            catch(UnauthorizedAccessException) {}
            if(measure) {
                yield return new Location { App=app, Path=root, ReadOnly=true, Rule="social", Source=source, Risk="personal",
                    Type="根目录其他内容", Note=accounts==null?"无法核对账户目录，仅供查看":"账户目录另列，此项统计其余文件",
                    SeparateRows=accounts==null?null:new HashSet<string>(accounts,StringComparer.OrdinalIgnoreCase) };
            }
            if(accounts==null)yield break;
            foreach(var account in accounts) {
                string cache=qq?Path.Combine(account,"nt_qq","nt_data"):Path.Combine(account,"cache");
                string label=app+" · "+Path.GetFileName(account);
                var caches=SocialCaches.Select(name=>Path.Combine(cache,name)).ToArray();
                if(measure)
                    yield return new Location { App=label, Path=account, ReadOnly=true, Rule="social", Source=source, Risk="personal",
                        Type="账户数据", Note="聊天记录、附件及其他账户文件，仅供查看。渲染缓存另列",
                        SeparateRows=new HashSet<string>(caches,StringComparer.OrdinalIgnoreCase) };
                if(!Cleanup.AllowedPath(cache))continue;
                foreach(var path in caches)
                    yield return new Location { App=label, Path=path, Process=qq?"QQ;QQNT":"WeChat;Weixin",
                        Rule="social", Source=source, Risk="cache" };
            }
        }

        static HashSet<string> ResolveRules(string section, IEnumerable<string> requested)
        {
            var allowed=new HashSet<string>(section=="system"?SystemRules:section=="models"?new string[0]:AppRules,StringComparer.Ordinal);
            if(requested==null)return allowed;
            var chosen=new HashSet<string>(requested,StringComparer.Ordinal);
            if(!chosen.IsSubsetOf(allowed))throw new IOException("扫描类别不属于当前页面，请重新选择清理规则。");
            return chosen;
        }

        static Location DiagnosticLog(string app, string path)
        {
            return new Location { App=app, Path=path, ReadOnly=true, Rule="ai", Type="诊断日志",
                Note="可能包含账户、会话或项目路径，仅统计目录占用" };
        }

        static Version ComparableVersion(string text)
        {
            Version version;
            return Version.TryParse(text,out version)
                ?new Version(version.Major,version.Minor,Math.Max(0,version.Build),Math.Max(0,version.Revision)):null;
        }

        static Version VerifyRuntime(string directory, string product)
        {
            try {
                string name=Path.GetFileName(directory);
                if(!name.StartsWith("app-",StringComparison.OrdinalIgnoreCase))return null;
                var version=ComparableVersion(name.Substring(4));
                string exe=Path.Combine(directory,product+".exe");
                if(version==null || !Cleanup.AllowedPath(directory) || !System.IO.File.Exists(exe)
                    || !FolderReview.Ordinary(System.IO.File.GetAttributes(exe)))return null;
                var metadata=FileVersionInfo.GetVersionInfo(exe);
                return String.Equals(metadata.ProductName,product,StringComparison.OrdinalIgnoreCase)
                    && ComparableVersion(metadata.ProductVersion)==version ? version : null;
            } catch(IOException) {return null;}
            catch(UnauthorizedAccessException) {return null;}
            catch(System.ComponentModel.Win32Exception) {return null;}
        }

        static IEnumerable<Location> OlderRuntimes(ScanControl scan)
        {
            var warnings=new List<string>();
            if(scan!=null)scan.Begin("核对 AI 工具登记与应用版本");
            var apps=Inventory.Scan(warnings,true,false,scan);
            if(warnings.Count>0 || (scan!=null&&scan.Cancelled))yield break;
            foreach(var app in apps) {
                if(scan!=null&&scan.Cancelled)yield break;
                string product=AiClients.FirstOrDefault(name=>String.Equals(name,app.Name,StringComparison.OrdinalIgnoreCase));
                var registered=ComparableVersion(app.Version);
                if(product==null || registered==null || !Util.LocalPath(app.Location))continue;
                string root;
                try {
                    if(new DriveInfo(Path.GetPathRoot(app.Location)).DriveType!=DriveType.Fixed)continue;
                    root=Rescue.RequireDirectory(app.Location);
                    if(!Cleanup.AllowedPath(root))continue;
                } catch(IOException) {continue;}
                catch(ArgumentException) {continue;}
                catch(UnauthorizedAccessException) {continue;}
                if(Path.GetFileName(root).StartsWith("app-",StringComparison.OrdinalIgnoreCase)) {
                    if(VerifyRuntime(root,product)!=registered)continue;
                    root=Path.GetDirectoryName(root);
                }
                if(!Cleanup.AllowedPath(root))continue;
                string[] versions;
                try {versions=Directory.EnumerateDirectories(root,"app-*").Take(48).ToArray();}
                catch(IOException) {continue;}
                catch(UnauthorizedAccessException) {continue;}
                var identified=new Dictionary<string,Version>(StringComparer.OrdinalIgnoreCase);
                foreach(string directory in versions) {
                    if(scan!=null&&!scan.Step())yield break;
                    var version=VerifyRuntime(directory,product);
                    if(version!=null)identified[directory]=version;
                }
                if(!identified.Values.Contains(registered))continue;
                foreach(var candidate in identified.Where(pair=>pair.Value<registered)) {
                    if(apps.Any(other=>other!=app && (Util.Under(other.Location,candidate.Key) ||
                        (String.Equals(other.Location,root,StringComparison.OrdinalIgnoreCase) && ComparableVersion(other.Version)==candidate.Value))))continue;
                    yield return new Location { App=product, Path=candidate.Key, Rule="ai", Type="较早版本目录", ReadOnly=true,
                        Note="文件版本 "+candidate.Value+" · 登记版本 "+app.Version+" · 可能用于回退，仅供查看" };
                }
            }
        }

        static IEnumerable<Location> Catalog(string section,string custom,HashSet<string> rules,bool measure=false)
        {
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string roaming = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
            string docs = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
            string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            if (section=="system") {
                if (Util.LocalPath(local)) {
                    if(rules.Contains("temp"))
                        foreach(var file in Files(Path.Combine(local,"Temp"),"*","用户临时文件",true,rule:"temp")) yield return file;
                    if(rules.Contains("shader"))
                        yield return new Location { App="DirectX 着色器", Path=Path.Combine(local,"D3DSCache"), Rule="shader" };
                    if(rules.Contains("thumbnails"))
                        foreach(var file in Files(Path.Combine(local,"Microsoft","Windows","Explorer"),"thumbcache_*.db","缩略图",false,"explorer","thumbnails")) yield return file;
                }
                string windows=Environment.GetFolderPath(Environment.SpecialFolder.Windows);
                if (rules.Contains("windows") && Util.LocalPath(windows)) {
                    yield return new Location { App="Windows 更新缓存",Path=Path.Combine(windows,"SoftwareDistribution","Download"),
                        ReadOnly=true,Note="系统管理更新状态，可在 Windows 存储设置中处理",Rule="windows" };
                    yield return new Location { App="Windows 临时目录",Path=Path.Combine(windows,"Temp"),
                        ReadOnly=true,Note="系统范围临时目录，可在 Windows 存储设置中处理",Rule="windows" };
                }
                yield break;
            }
            if (section=="models") {
                if (!Util.LocalPath(home)) yield break;
                string ollama=Environment.GetEnvironmentVariable("OLLAMA_MODELS");
                if (!Util.LocalPath(ollama)) ollama=Path.Combine(home,".ollama","models");
                yield return new Location { App="Ollama 模型库",Path=ollama,ReadOnly=true,Note="模型层可能被共享，请使用 Ollama 管理模型" };
                string hf=Environment.GetEnvironmentVariable("HF_HUB_CACHE");
                if (!Util.LocalPath(hf)) {
                    string hfHome=Environment.GetEnvironmentVariable("HF_HOME");
                    hf=Path.Combine(Util.LocalPath(hfHome)?hfHome:Path.Combine(home,".cache","huggingface"),"hub");
                }
                yield return new Location { App="Hugging Face 模型库",Path=hf,ReadOnly=true,Note="模型快照和数据块可能共享，仅供分析" };
                string checkpoints=Util.LocalPath(custom) && Path.GetFileName(custom).Equals("models",StringComparison.OrdinalIgnoreCase)
                    ?custom:Path.Combine(home,"ComfyUI","models");
                foreach(string kind in new[]{"checkpoints","loras","embeddings","vae"})
                    foreach(var file in Files(Path.Combine(checkpoints,kind),"*.safetensors","ComfyUI · "+kind,false,"python;pythonw;ComfyUI"))
                        yield return file;
                yield break;
            }
            if (rules.Contains("browser") && Util.LocalPath(local)) {
                foreach (var location in Browser(Path.Combine(local,"Google","Chrome","User Data"),"Chrome","chrome")) yield return location;
                foreach (var location in Browser(Path.Combine(local,"Microsoft","Edge","User Data"),"Edge","msedge")) yield return location;
                foreach (var location in Browser(Path.Combine(local,"BraveSoftware","Brave-Browser","User Data"),"Brave","brave")) yield return location;
            }
            if (Util.LocalPath(roaming)) {
                if (rules.Contains("editors"))
                    foreach (var name in CacheNames)
                        yield return new Location { App="VS Code", Path=Path.Combine(roaming,"Code",name), Process="Code", Rule="editors" };
                if (rules.Contains("ai"))
                    foreach (var app in AiClients)
                        foreach (var name in CacheNames)
                            yield return new Location { App=app, Path=Path.Combine(roaming,app,name), Process=app, Rule="ai" };
                if (rules.Contains("social"))
                    foreach (var app in new[]{"DingTalk","Feishu"})
                        foreach (var name in CacheNames)
                            yield return new Location { App=app, Path=Path.Combine(roaming,app,name), Process=app, Rule="social" };
            }
            if (!rules.Contains("social")) yield break;
            string chosen;
            if(TrySocialRoot(custom,out chosen)) {
                foreach(var location in Social(chosen,"手选位置",measure))yield return location;
            }
            if (!Util.LocalPath(docs))yield break;
            foreach(var name in SocialRoots) {
                string root;
                if(!TrySocialRoot(Path.Combine(docs,name),out root) || Util.Under(root,chosen) || Util.Under(chosen,root))continue;
                foreach(var location in Social(root,"默认位置",measure))yield return location;
            }
        }

        static bool Running(string process)
        {
            if (String.IsNullOrEmpty(process)) return false;
            foreach(var name in process.Split(';')) {
                var processes = Process.GetProcessesByName(name);
                try { if(processes.Length!=0)return true; }
                finally { foreach (var item in processes) item.Dispose(); }
            }
            return false;
        }

        static string ReviewScope(string section,string custom,HashSet<string> rules)
        {
            return "cache\0"+section+"\0"+custom+"\0"+String.Join(",",rules.OrderBy(r=>r,StringComparer.Ordinal));
        }

        static Entry Inspect(Location location,string scope,ScanExclusions exclusions,ScanControl scan=null)
        {
            var entry = new Entry { App=location.App, Path=location.Path, Size="—", Rule=location.Rule??"",
                Source=location.Source??"", Risk=location.Risk??"",
                Type=location.Type??(location.ReadOnly && location.Note==null ? "聊天数据目录" : Path.GetFileName(location.Path)) };
            try {
                if (!Cleanup.AllowedPath(entry.Path)) {
                    entry.Reason=String.IsNullOrEmpty(location.Risk)?location.Note??"受保护路径，或路径经过链接":"路径受保护或经过链接，未扫描";
                    return entry;
                }
                entry.CanBrowse=true;
                entry.BrowsePath=location.File?Path.GetDirectoryName(location.Path):location.Path;
                if (exclusions.BlocksPath(entry.Path)) {
                    entry.Reason="命中路径排除规则或包含已排除的子项";
                    return entry;
                }
                if (location.ReadOnly) {
                    if (location.Note!=null && (location.Risk!="personal" || location.SeparateRows!=null)) {
                        entry.Bytes=Cleanup.Measure(entry.Path,scan,location.SeparateRows);
                        entry.Size=Util.Size(entry.Bytes);
                    }
                    entry.Reason=location.Note??"含聊天记录和附件，存储迁移或备份请在原应用中处理";
                    return entry;
                }
                var attrs=System.IO.File.GetAttributes(entry.Path);
                bool directory=!location.File;
                if ((attrs&(FileAttributes.ReparsePoint|FileAttributes.System))!=0 ||
                    directory!=attrs.HasFlag(FileAttributes.Directory)) {
                    entry.Reason="系统项目、链接或类型不符，仅供查看";
                    return entry;
                }
                if (location.Aged && System.IO.File.GetLastWriteTimeUtc(entry.Path)>DateTime.UtcNow.AddDays(-7))
                    entry.Reason="近 7 天修改，仅供查看";
                else if (location.Aged && IsProtectedFileExtension(entry.Path))
                    entry.Reason="程序、安装包或脚本，仅供查看";
                else if (Running(location.Process))
                    entry.Reason="应用仍在运行，请退出后重新扫描";
                if (entry.Reason!=null) {
                    entry.Bytes=location.File?new FileInfo(entry.Path).Length:Cleanup.Measure(entry.Path,scan);
                } else {
                    long bytes;
                    entry.Stamp=ReviewSnapshot.Capture(entry.Path,directory,scope,exclusions,scan,out bytes);
                    entry.Bytes=bytes;
                    entry.CanClean=true;
                    entry.Reason=location.Aged?"七天未修改的临时文件":
                        location.App.StartsWith("ComfyUI",StringComparison.Ordinal)?"本地模型文件，回收后需要重新获取":"可重建的缓存";
                }
                entry.Size=Util.Size(entry.Bytes);
            } catch(OperationCanceledException) { throw; }
            catch(Exception error) {
                entry.CanClean=false;
                entry.Reason="无法完整核验目录："+error.Message;
            }
            return entry;
        }

        public static List<Entry> Scan(string section,string custom,ScanControl scan=null,IEnumerable<string> rules=null)
        {
            var exclusions = ScanExclusions.Load();
            var rows=new List<Entry>();
            var seen=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var selectedRules=ResolveRules(section,rules);
            string scope=ReviewScope(section,custom,selectedRules);
            var locations=Catalog(section,custom,selectedRules,true);
            if(section!="system" && section!="models" && selectedRules.Contains("ai")) {
                string roaming=Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
                string home=Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
                if(Util.LocalPath(roaming)) locations=locations.Concat(AiClients.Select(app=>DiagnosticLog(app,Path.Combine(roaming,app,"logs"))));
                if(Util.LocalPath(home)) locations=locations.Concat(new[]{DiagnosticLog("Codex CLI",Path.Combine(home,".codex","log"))});
                locations=locations.Concat(OlderRuntimes(scan));
            }
            foreach (var location in locations) {
                if(scan!=null&&!scan.Step())break;
                if(!(location.File?File.Exists(location.Path):Directory.Exists(location.Path))||!seen.Add(location.Path))continue;
                try { rows.Add(Inspect(location,scope,exclusions,scan)); }
                catch(OperationCanceledException) { break; }
            }
            return rows.OrderByDescending(entry=>entry.CanClean).ThenByDescending(entry=>entry.Bytes).ToList();
        }

        internal static void RequireCacheSection(string section)
        {
            if (section=="installers") throw new IOException("安装包必须按本次审阅的文件状态复核。");
            if (section=="organize") throw new IOException("文件整理项目必须按本次审阅的状态复核。");
            if (section=="duplicates") throw new IOException("重复文件必须按本次核验的副本清单复核。");
            if (section=="downloads") throw new IOException("下载文件必须按本次审阅的状态复核。");
            if (section!="apps" && section!="system" && section!="models") throw new IOException("扫描范围无效，请重新扫描。");
        }

        public static string Recycle(Dictionary<string,string> requested,string section,string custom,IEnumerable<string> rules=null,
                                     Action<string,string> receipt=null)
        {
            RequireCacheSection(section);
            var paths=requested.Keys;
            var exclusions = ScanExclusions.Load();
            foreach (string path in paths) exclusions.RequirePath(path);
            var selectedRules=ResolveRules(section,rules);
            string scope=ReviewScope(section,custom,selectedRules);
            var catalog=Catalog(section,custom,selectedRules).Where(location=>!location.ReadOnly&&(location.File?System.IO.File.Exists(location.Path):Directory.Exists(location.Path)))
                .GroupBy(location=>location.Path,StringComparer.OrdinalIgnoreCase).Select(group=>group.First())
                .ToDictionary(location=>location.Path,StringComparer.OrdinalIgnoreCase);
            Action<Location,ScanExclusions> verify=(location,active)=>{
                var row=Inspect(location,scope,active);
                if(!row.CanClean) throw new IOException("目录已变化或应用仍在运行，请重新扫描："+location.Path);
                ReviewSnapshot.Require(location.Path,requested[location.Path],row.Stamp);
            };
            var locations=new List<Location>();
            foreach (string path in paths) {
                Location location;
                if (!catalog.TryGetValue(path,out location) || location.Path!=path)
                    throw new IOException("目录已变化或应用仍在运行，请重新扫描："+path);
                verify(location,exclusions);
                locations.Add(location);
            }
            int completed=0;
            foreach (var location in locations) {
                try {
                    if(location.File)using(System.IO.File.Open(location.Path,FileMode.Open,FileAccess.Read,FileShare.None)) {}
                    string destination=ShellRecycle.MoveChecked(location.Path, () => verify(location,ScanExclusions.Load()));
                    if(receipt!=null)receipt(location.Path,destination);
                    completed++;
                } catch (Exception error) {
                    throw new IOException("已移入回收站 "+completed+" 个项目。\n未完成："+location.Path+"\n"+error.Message,error);
                }
            }
            return "已移入回收站 "+completed+" 个项目";
        }

        internal static bool IsProtectedFileExtension(string path)
        {
            return ProtectedExtensions.Contains(Path.GetExtension(path),StringComparer.OrdinalIgnoreCase);
        }

        public static string RecycleAnalyzedFile(string path,long bytes,long modified,Action<string,string> receipt=null)
        {
            if (!Util.LocalPath(path) || path.IndexOf(':',2)>=0) throw new IOException("仅支持本机普通文件。");
            path=Util.Full(path);
            ScanExclusions.Load().RequirePath(path);
            var drive=new DriveInfo(Path.GetPathRoot(path));
            if(drive.DriveType!=DriveType.Fixed || !drive.IsReady || !Cleanup.AllowedPath(path))
                throw new IOException("保护范围内的文件不能回收。");
            if(IsSocialDataFile(ScanExclusions.NormalizePath(path)))
                throw new IOException("微信或 QQ 数据目录只可查看占用。已核验的渲染缓存可在应用缓存中审阅。");
            if(IsProtectedFileExtension(path)
                || new[]{Environment.SpecialFolder.ProgramFiles,Environment.SpecialFolder.ProgramFilesX86,
                    Environment.SpecialFolder.CommonApplicationData,Environment.SpecialFolder.ApplicationData,
                    Environment.SpecialFolder.LocalApplicationData}.Any(root=>Util.Under(path,Environment.GetFolderPath(root))))
                throw new IOException("应用程序、脚本和应用数据不能从磁盘占用页回收。");
            var info=new FileInfo(path);
            if(!info.Exists || (info.Attributes&(FileAttributes.ReparsePoint|FileAttributes.System|FileAttributes.Hidden))!=0
                || info.Length!=bytes || info.LastWriteTimeUtc.ToFileTimeUtc()!=modified)
                throw new IOException("目标文件已变化或受到保护，请重新扫描。");
            var warnings=new List<string>();
            var apps=Inventory.Scan(warnings,true,false);
            if(warnings.Count>0)throw new IOException("应用清单读取不完整，无法排除文件属于已安装软件。");
            if(apps.Any(app=>Cleanup.ReferencesPath(app,path)))
                throw new IOException("此文件位于已安装软件的目录中，请先核对所属软件。");
            using(System.IO.File.Open(path,FileMode.Open,FileAccess.Read,FileShare.None)) {}
            string destination=ShellRecycle.Move(path);
            if(receipt!=null)receipt(path,destination);
            return "已移入回收站："+path;
        }
    }
}
