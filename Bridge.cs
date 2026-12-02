using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Media.Imaging;

namespace ClearSweep
{
    internal static class Bridge
    {
        static readonly JavaScriptSerializer Json=new JavaScriptSerializer{MaxJsonLength=16000000};
        static string S(Dictionary<string,object> d,string name){return d.ContainsKey(name)?Util.Text(d[name]):"";}
        static bool Flag(Dictionary<string,object> d,string name){object value;return d.TryGetValue(name,out value)&&value is bool&&(bool)value;}
        static AppEntry App(Dictionary<string,object> d) {
            var previous=d.ContainsKey("previousPaths")?d["previousPaths"] as System.Collections.IEnumerable:null;
            return new AppEntry{Name=S(d,"name"),Publisher=S(d,"publisher"),Version=S(d,"version"),Location=S(d,"location"),Command=S(d,"command"),Key=S(d,"key"),Category=S(d,"category"),ReadOnly=d.ContainsKey("readOnly")&&(bool)d["readOnly"],Hive=(Microsoft.Win32.RegistryHive)Enum.Parse(typeof(Microsoft.Win32.RegistryHive),S(d,"hive")),View=(Microsoft.Win32.RegistryView)Enum.Parse(typeof(Microsoft.Win32.RegistryView),S(d,"view")),PreviousPaths=previous==null?null:previous.OfType<string>().Take(16).ToArray()};
        }
        static string SaveIcon(AppEntry a) {
            string root=Path.Combine(Util.DataRoot,"IconCache");Directory.CreateDirectory(root);
            string key;
            using(var hash=SHA256.Create())key=BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(a.Id+"|"+a.Version+"|"+a.IconLocation))).Replace("-","");
            string file=Path.Combine(root,key+".png");
            if(!File.Exists(file)) {
                var encoder=new PngBitmapEncoder();encoder.Frames.Add(BitmapFrame.Create((BitmapSource)a.Icon));
                using(var stream=File.Create(file))encoder.Save(stream);
            }return file;
        }
        static object Pack(AppEntry a, bool saveIcon = true) {
            return new {id=a.Id,name=a.Name,publisher=a.Publisher,version=a.Version,size=a.Size,sizeMB=a.SizeMB,date=a.Date,dateSource=a.DateSource,dateEstimated=a.DateEstimated,reportedDate=a.ReportedDate,registryUpdated=a.RegistryUpdated,website=a.Website,location=a.Location,command=a.Command,key=a.Key,hive=a.Hive.ToString(),view=a.View.ToString(),source=a.NativeKey,icon=saveIcon?SaveIcon(a):"",ownIcon=a.HasOwnIcon,category=a.Category,readOnly=a.ReadOnly,sharedUserRecord=a.SharedUserRecord};
        }
        static AppEntry CleanupTarget(Dictionary<string,object> input,List<AppEntry> all,List<string> warnings)
        {
            string id=S(input,"historyId");
            if(input.ContainsKey("manualPath")) {
                if(id.Length==0)throw new IOException("指定目录缺少已核验的历史安装记录。");
                if(warnings.Count>0)throw new IOException("应用清单读取不完整，请刷新后重试。");
                return Maintenance.ResolveDirectory(S(input,"manualPath"),id,all);
            }
            if(id.Length==0&&!input.ContainsKey("app"))throw new IOException("缺少软件登记或历史安装记录。");
            if(id.Length==0)return App((Dictionary<string,object>)input["app"]);
            if(warnings.Count>0)throw new IOException("应用清单读取不完整，请刷新后重试。");
            return Maintenance.Resolve(id,all);
        }

        static string BackupDigest(string file)
        {
            using (var stream = File.OpenRead(file))
            using (var hash = SHA256.Create()) return BitConverter.ToString(hash.ComputeHash(stream)).Replace("-","");
        }

        static string CurrentAccount()
        {
            using (var identity = WindowsIdentity.GetCurrent()) return identity.User.Value;
        }

        static string RegistryBackupStatus(Dictionary<string,object> item)
        {
            string file = Util.Full(S(item,"backup"));
            string folder = Path.Combine(Util.DataRoot,"Backups");
            if (String.IsNullOrEmpty(file) || file.IndexOf(':',2)>=0 ||
                !String.Equals(Path.GetDirectoryName(file),folder,StringComparison.OrdinalIgnoreCase) ||
                !String.Equals(Path.GetExtension(file),".reg",StringComparison.OrdinalIgnoreCase)) return "unknown";
            foreach (string directory in new[] {Util.DataRoot, folder}) {
                var attributes = Util.AttributesOrMissing(directory);
                if (!attributes.HasValue) return "missing";
                if ((attributes.Value & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != FileAttributes.Directory)
                    return "unknown";
            }
            var backup = Util.AttributesOrMissing(file);
            if (!backup.HasValue) return "missing";
            if ((backup.Value & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0) return "unknown";

            string viewName = S(item,"view"), account = S(item,"account"), digest = S(item,"digest"), path = S(item,"path");
            if (viewName.Length==0 && account.Length==0 && digest.Length==0) return "registry-unlinked";
            if ((viewName!="Registry32" && viewName!="Registry64") || account.Length==0 || digest.Length!=64) return "unknown";
            if (account!=CurrentAccount()) return "other-account";
            int separator = path.IndexOf('\\');
            if (separator<=0) return "unknown";
            string hiveName = path.Substring(0,separator), key = path.Substring(separator+1);
            if (hiveName!="HKEY_CURRENT_USER" && hiveName!="HKEY_LOCAL_MACHINE") return "unknown";
            if (!key.StartsWith(Inventory.UninstallKey+"\\",StringComparison.OrdinalIgnoreCase)) return "unknown";
            if (!String.Equals(BackupDigest(file),digest,StringComparison.OrdinalIgnoreCase)) return "modified";
            var hive = hiveName=="HKEY_CURRENT_USER" ? RegistryHive.CurrentUser : RegistryHive.LocalMachine;
            var view = viewName=="Registry32" ? RegistryView.Registry32 : RegistryView.Registry64;
            using (var root = RegistryKey.OpenBaseKey(hive,view))
            using (var existing = root.OpenSubKey(key)) return existing==null ? "registry-clear" : "registry-conflict";
        }

        static string RecoveryStatus(Dictionary<string,object> item)
        {
            try {
                switch (S(item,"kind")) {
                    case "回收站":
                        return ShellRecycle.RecoveryStatus(S(item,"backup"));
                    case "独立文件备份":
                        return FileBackups.RecoveryStatus(S(item,"batch"),S(item,"backupId"),S(item,"path"));
                    case "注册表备份":
                        return RegistryBackupStatus(item);
                    case "启动项备份":
                        return StartupStore.RecoveryStatus(S(item,"backup"));
                    default:
                        return "";
                }
            } catch (IOException) { return "unknown"; }
            catch (UnauthorizedAccessException) { return "unknown"; }
            catch (ArgumentException) { return "unknown"; }
            catch (InvalidOperationException) { return "unknown"; }
            catch (NotSupportedException) { return "unknown"; }
        }

        [STAThread]static int Main() {
            Console.InputEncoding=new UTF8Encoding(false);Console.OutputEncoding=new UTF8Encoding(false);
            try {
                var input=Json.Deserialize<Dictionary<string,object>>(Console.In.ReadToEnd());
                var action=S(input,"action");var warnings=new List<string>();
                object data;
                if(action=="rescue") {
                    var path = Rescue.Inspect(S(input,"path"));
                    var apps = Inventory.Scan(warnings,true,false);
                    bool complete = warnings.Count==0;
                    var items = Rescue.Match(path,apps).Select(match => new {
                        app=Pack(match.App,false), evidence=match.Evidence,
                        canUninstall=complete&&match.CanUninstall, canReview=complete&&!match.App.ReadOnly
                    }).ToArray();
                    data = new {input=path.Input,target=path.Target,kind=path.Kind,signature=path.Signature,items,complete};
                } else if(action=="recovery-status") {
                    var items = (System.Collections.ArrayList)input["items"];
                    data = items.Cast<Dictionary<string,object>>().Select(RecoveryStatus).ToArray();
                } else if(action=="cache-scan") {
                    data=new {items=CacheReview.Scan(S(input,"section"),S(input,"custom")).Select(item=>new{app=item.App,type=item.Type,path=item.Path,browsePath=item.BrowsePath,
                        reason=item.Reason,size=item.Size,bytes=item.Bytes,canClean=item.CanClean,canBrowse=item.CanBrowse,selected=false}).ToArray()};
                } else if(action=="cache-recycle") {
                    data=CacheReview.Recycle(((System.Collections.ArrayList)input["paths"]).Cast<string>(),S(input,"section"),S(input,"custom"));
                } else if(action=="space-recycle") {
                    data=CacheReview.RecycleAnalyzedFile(S(input,"path"),Convert.ToInt64(input["bytes"]),Int64.Parse(S(input,"modified")));
                } else if(action=="inventory") {
                    var apps=Inventory.Scan(warnings,true);
                    if(warnings.Count==0)try { Maintenance.Remember(apps); }
                    catch(Exception e) { Console.Error.WriteLine("Install history: "+e.Message); }
                    data=new {apps=apps.Select(a=>Pack(a)).ToArray(),warnings=warnings.ToArray()};
                } else if(action=="app-size-scope") {
                    data = Maintenance.MeasureScope(S(input, "id"), S(input, "location"), S(input, "version"));
                } else if(action=="shell-review") {
                    bool icon=S(input,"mode")=="icons";
                    var findings=ShellReview.Scan(icon,warnings).ToArray();
                    data=new {items=findings.Where(r=>!r.Registered).Select(r=>new {kind=icon?"此电脑图标":"右键菜单",
                        id=r.Path,name=r.Name,path=r.Path,target=r.Target,scope=r.Scope,canReview=false,
                        canRemove=r.CanRemove,revision=r.Revision,reason=r.Reason}).ToArray(),
                        ignored=findings.Count(r=>r.Registered),warnings=warnings.ToArray()};
                } else if(action=="shell-change") {
                    data="已备份："+ShellReview.Change(S(input,"mode")=="icons",S(input,"path"),S(input,"revision"));
                } else if(action=="maintenance") {
                    var apps=Inventory.Scan(warnings,true,false);
                    bool complete=warnings.Count==0;
                    var items=new List<object>();
                    if(complete)try {
                        items.AddRange(Maintenance.MissingApps(apps).Select(r=>(object)new {kind="历史安装目录",
                            id=r.Id,name=r.Name,path=r.Location,target="",scope="原登记与卸载程序均已不存在",
                            canReview=true,canRemove=false,revision=""}).ToList());
                    } catch(Exception e) { warnings.Add("历史清单："+e.Message); }
                    items.AddRange(Maintenance.ScanReferences(apps,warnings).Select(r=>(object)new {kind="App Paths",
                        id=r.Path+" ["+r.Scope+"]",name=r.Name,path=r.Path,target=r.Target,scope=r.Scope,
                        canReview=false,canRemove=complete&&r.CanRemove,revision=r.Revision,
                        reason=complete?r.Reason:r.Reason+"。软件清单读取不完整",
                        ownerName=r.OwnerName,ownerId=r.OwnerId}));
                    data=new {items,warnings=warnings.ToArray()};
                } else if(action=="remove-reference") {
                    var apps=Inventory.Scan(warnings,true,false);
                    if(warnings.Count>0)throw new IOException("应用清单读取不完整，请刷新后重试。");
                    data="已备份："+Maintenance.RemoveReference(S(input,"name"),S(input,"revision"),apps);
                } else if(action=="startup") {
                    data=new {items=StartupStore.Scan(warnings).Select(i=>new{name=i.Name,command=i.Command,source=i.Source,scope=i.Scope,state=i.State,manage=i.Manage,disabled=i.Disabled,kind=i.Kind,path=i.Path,record=i.Record,valueKind=i.ValueKind.ToString()}).ToArray(),warnings=warnings.ToArray()};
                } else if(action=="cleanup") {
                    string manualPath=input.ContainsKey("manualPath")?Rescue.RequireDirectory(S(input,"manualPath")):"";
                    var all=Inventory.Scan(warnings,true,false);
                    bool complete=warnings.Count==0, partial;
                    List<Candidate> rows;
                    Maintenance.Record history=null;
                    if(manualPath.Length>0) {
                        rows=Maintenance.ReviewDirectory(manualPath,all,complete,out history,out partial);
                    } else {
                        var app=CleanupTarget(input,all,warnings);
                        if (Flag(input,"fromRescue")) {
                            if (!complete||app.ReadOnly) throw new IOException("目前无法完整核对卸载登记，请重新定位。");
                            Rescue.RequireCurrentRegistration(app);
                        }
                        rows=Cleanup.Scan(app,all,complete);
                        partial=Cleanup.AddFilePreviews(rows);
                    }
                    data=new {items=rows.Select(c=>new{kind=c.Kind,path=c.Path,parent=c.Parent??"",evidence=c.Evidence,risk=c.Risk,bytes=c.Bytes,size=c.Measured?c.Size:"—",canClean=c.CanClean,selected=false}).ToArray(),inventoryComplete=complete,filePreviewPartial=partial,
                        manualPath,historyId=history==null?"":history.Id,historyName=history==null?"":history.Name};
                } else if(action=="uninstall") {
                    var app=App((Dictionary<string,object>)input["app"]);
                    if(app.ReadOnly)throw new InvalidOperationException("此系统或隐藏条目仅供查看，请在 Windows 中管理。");
                    if (Flag(input,"fromRescue")) {
                        Rescue.RequireCurrentRegistration(app);
                        Rescue.RequireLocalUninstaller(app);
                    }
                    var previousPaths=Cleanup.CapturePaths(app);
                    int exitCode;
                    using(var process=Util.LaunchUninstaller(app))exitCode=UninstallWatch.Wait(process);
                    bool present=true;
                    for(int attempt=0;attempt<6;attempt++) {
                        using(var root=Microsoft.Win32.RegistryKey.OpenBaseKey(app.Hive,app.View))
                        using(var key=root.OpenSubKey(app.Key))present=key!=null;
                        if(!present||exitCode!=0)break;
                        System.Threading.Thread.Sleep(500);
                    }
                    bool canReview=exitCode==0&&(!present||Cleanup.IsOrphan(app));
                    data=new{exitCode=exitCode,recordPresent=present,canReview=canReview,name=app.Name,previousPaths=previousPaths};
                } else if(action=="recycle") {
                    var all=Inventory.Scan(warnings,true,false);var app=CleanupTarget(input,all,warnings);
                    if(app.ReadOnly)throw new InvalidOperationException("系统和隐藏项目仅供查看。");
                    if(warnings.Count>0)throw new IOException("软件清单读取不完整，请关闭受限环境后重试。");
                    var selected=((System.Collections.ArrayList)input["paths"]).Cast<string>().ToArray();
                    var candidates=Cleanup.Scan(app,all).Where(c=>c.CanClean&&c.Kind=="文件夹"&&selected.Contains(c.Path,StringComparer.OrdinalIgnoreCase)).ToArray();
                    if(candidates.Length!=selected.Distinct(StringComparer.OrdinalIgnoreCase).Count())throw new IOException("路径状态已改变，请重新扫描。");
                    foreach(var c in candidates)c.Selected=true;
                    if (input.ContainsKey("receipts") && input["receipts"] is bool && (bool)input["receipts"]) {
                        var receipts = new List<object>();
                        var backups = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                        string batch = S(input,"fileBatch");
                        string error = "";
                        try {
                            if (batch.Length != 0) {
                                try {
                                    foreach (var path in Cleanup.ConfirmRecyclePaths(app, all, candidates))
                                        backups.Add(path, FileBackups.Create(batch, path));
                                } catch (Exception e) {
                                    throw new IOException("独立备份未完成，尚未开始回收。\n" + e.Message, e);
                                }
                                all = Inventory.Scan(warnings,true,false);
                                if (warnings.Count > 0) throw new IOException("备份已保留；重新核对软件清单失败，尚未开始回收。");
                                app = CleanupTarget(input,all,warnings);
                            }
                            Action<string> verify = batch.Length == 0 ? (Action<string>)null :
                                path => FileBackups.VerifyOriginal(batch, backups[path], path);
                            Cleanup.Recycle(app, all, candidates,
                                (path, recycledPath) => receipts.Add(new {path, recycledPath}), verify);
                        } catch (Exception e) {
                            error = e.Message;
                        }
                        data = new {items = receipts.ToArray(), backups = backups.Select(pair=>new {path=pair.Key, backupId=pair.Value}).ToArray(),
                            message = batch.Length == 0 ? "已移入回收站。" : "已保存独立备份并移入回收站。", error};
                    } else {
                        Cleanup.Recycle(app, all, candidates);
                        data = "已移入回收站。";
                    }
                } else if(action=="restore-files") {
                    FileBackups.Restore(S(input,"batch"), S(input,"backupId"), S(input,"path"));
                    data="已将目录恢复到原位置。独立备份已保留。";
                } else if(action=="remove-registry") {
                    var app=App((Dictionary<string,object>)input["app"]);
                    if(app.ReadOnly)throw new InvalidOperationException("系统和隐藏项目仅供查看。");
                    if (Flag(input,"receipt")) {
                        string account = CurrentAccount(), digest = "";
                        string backup = Cleanup.RemoveOrphan(app, file => digest = BackupDigest(file));
                        data = new {message="已备份："+backup, backup, path=app.NativeKey, view=app.View.ToString(), account, digest};
                    } else data="已备份："+Cleanup.RemoveOrphan(app);
                } else if(action=="disable"||action=="restore") {
                    var i=(Dictionary<string,object>)input["item"];
                    var entry=new StartupEntry{Name=S(i,"name"),Command=S(i,"command"),Kind=S(i,"kind"),Path=S(i,"path"),Record=S(i,"record"),Manage=i.ContainsKey("manage")&&(bool)i["manage"],Disabled=i.ContainsKey("disabled")&&(bool)i["disabled"]};
                    Microsoft.Win32.RegistryValueKind kind;if(Enum.TryParse(S(i,"valueKind"),out kind))entry.ValueKind=kind;
                    if (action=="disable") {
                        string record=StartupStore.Disable(entry);
                        const string message="已备份并禁用启动入口。";
                        data=Flag(input,"receipt") ? (object)new {message, record} : message;
                    } else {
                        StartupStore.Restore(entry);
                        data="已恢复启动入口。";
                    }
                } else throw new InvalidOperationException("未知操作。");
                Console.Write("\nCLEARSWEEP_RESULT:"+Json.Serialize(new{ok=true,data=data}));return 0;
            }catch(Exception e){Console.Write("\nCLEARSWEEP_RESULT:"+Json.Serialize(new{ok=false,error=e.Message}));return 1;}
        }
    }
}
