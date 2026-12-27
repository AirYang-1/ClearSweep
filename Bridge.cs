using Microsoft.Win32;
using System.Diagnostics.Eventing.Reader;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Media.Imaging;

namespace ClearSweep
{
    internal static partial class Bridge
    {
        static readonly JavaScriptSerializer Json=new JavaScriptSerializer{MaxJsonLength=16000000};
        static string S(Dictionary<string,object> d,string name){return d.ContainsKey(name)?Util.Text(d[name]):"";}
        static bool Flag(Dictionary<string,object> d,string name){object value;return d.TryGetValue(name,out value)&&value is bool&&(bool)value;}
        static FolderReview.Target FolderTarget(Dictionary<string,object> item)
        {
            return new FolderReview.Target {Path=S(item,"path"),Stamp=S(item,"stamp"),Bytes=Int64.Parse(S(item,"bytes"))};
        }
        static Dictionary<string,string> ReviewedPaths(Dictionary<string,object> input, bool includeNested=false)
        {
            object raw;
            var paths=input.TryGetValue("paths",out raw)?raw as System.Collections.ArrayList:null;
            var stamps=input.TryGetValue("stamps",out raw)?raw as Dictionary<string,object>:null;
            var result=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
            if(paths==null || paths.Count==0 || stamps==null || stamps.Count!=paths.Count)
                throw new IOException("目录已变化或审阅信息不完整，请重新扫描。");
            foreach(var value in paths) {
                string path=value as string;
                if(!Util.LocalPath(path)||result.ContainsKey(path)||!stamps.TryGetValue(path,out raw)
                    || !(raw is string)||((string)raw).Length!=64||((string)raw).Any(c=>!Uri.IsHexDigit(c)))
                    throw new IOException("目录已变化或审阅信息不完整，请重新扫描。");
                result.Add(path,(string)raw);
            }
            // Recheck explicit child selections as well, but never allow a child
            // receipt to extend the roots listed in the confirmation.
            if(includeNested && input.TryGetValue("nestedStamps",out raw)) {
                var nested=raw as Dictionary<string,object>;
                if(nested==null)throw new IOException("审阅数据不完整，请重新扫描。");
                var roots=result.Keys.ToArray();
                foreach(var item in nested) {
                    var stamp=item.Value as string;
                    if(stamp==null || stamp.Length!=64 || stamp.Any(c=>!Uri.IsHexDigit(c))
                        || result.ContainsKey(item.Key) || Util.Full(item.Key)!=item.Key
                        || !roots.Any(root=>Util.Under(item.Key,root)))
                        throw new IOException("审阅数据不完整，请重新扫描。");
                    result.Add(item.Key,stamp);
                }
            }
            return result;
        }
        static IEnumerable<string> CacheRules(Dictionary<string,object> input)
        {
            if (!input.ContainsKey("rules")) return null;
            var rules=input["rules"] as System.Collections.ArrayList;
            if (rules==null || rules.Count>4 || rules.Cast<object>().Any(rule=>!(rule is string)))
                throw new IOException("扫描类别无效，请重新选择清理规则。");
            return rules.Cast<string>();
        }
        static AppEntry App(Dictionary<string,object> d) {
            var previous=d.ContainsKey("previousPaths")?d["previousPaths"] as System.Collections.IEnumerable:null;
            return new AppEntry{Name=S(d,"name"),Publisher=S(d,"publisher"),Version=S(d,"version"),Location=S(d,"location"),Command=S(d,"command"),Key=S(d,"key"),Category=S(d,"category"),ReadOnly=d.ContainsKey("readOnly")&&(bool)d["readOnly"],Hive=(Microsoft.Win32.RegistryHive)Enum.Parse(typeof(Microsoft.Win32.RegistryHive),S(d,"hive")),View=(Microsoft.Win32.RegistryView)Enum.Parse(typeof(Microsoft.Win32.RegistryView),S(d,"view")),RegistryRevision=S(d,"registryRevision"),
                MsiProduct=S(d,"msiProduct"),MsiReceipt=S(d,"msiReceipt"),
                PreviousPaths=previous==null?null:previous.OfType<string>().Take(16).ToArray()};
        }
        static string SaveIcon(AppEntry a) {
            string root=Path.Combine(Util.DataRoot,"IconCache");
            string key;
            using(var hash=SHA256.Create())key=BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(a.Id+"|"+a.Version+"|"+a.IconLocation))).Replace("-","");
            string file=Path.Combine(root,key+".png");
            if(!File.Exists(file)) {
                DesktopAccount.Require();
                Directory.CreateDirectory(root);
                var encoder=new PngBitmapEncoder();encoder.Frames.Add(BitmapFrame.Create((BitmapSource)a.Icon));
                using(var stream=File.Create(file))encoder.Save(stream);
            }return file;
        }
        static object Pack(AppEntry a, bool saveIcon = true) {
            return new {id=a.Id,name=a.Name,publisher=a.Publisher,version=a.Version,size=a.Size,sizeMB=a.SizeMB,date=a.Date,dateSource=a.DateSource,dateEstimated=a.DateEstimated,reportedDate=a.ReportedDate,registryUpdated=a.RegistryUpdated,website=a.Website,location=a.Location,command=a.Command,key=a.Key,hive=a.Hive.ToString(),view=a.View.ToString(),source=a.NativeKey,icon=saveIcon?SaveIcon(a):"",ownIcon=a.HasOwnIcon,category=a.Category,readOnly=a.ReadOnly,sharedUserRecord=a.SharedUserRecord,registryRevision=a.RegistryRevision,msiProduct=a.MsiProduct};
        }
        static object PackRegistration(AppEntry app) {
            return new {id=app.Id,name=app.Name,publisher=app.Publisher,version=app.Version,location=app.Location,
                command=app.Command,key=app.Key,hive=app.Hive.ToString(),view=app.View.ToString(),source=app.NativeKey,
                category=app.Category,readOnly=app.ReadOnly,registryRevision=app.RegistryRevision};
        }

        // Never attach raw commands, icon paths or registry values to a tracking log.
        static object TrackingSnapshot(Dictionary<string,object> input, List<string> warnings)
        {
            var rules = ScanExclusions.Load();
            string folder = S(input,"directory"), package = S(input,"package");
            if (folder.Length>0 && (!Cleanup.CanBrowseFolder(folder)
                    || new DriveInfo(Path.GetPathRoot(folder)).DriveType!=DriveType.Fixed))
                throw new IOException("请选择本机固定磁盘上的普通软件目录。");
            object installer = null;
            if (package.Length>0) {
                long length;
                string stamp = CheckInstaller(package,rules,out length);
                installer = new {stamp,bytes=length};
            }
            var registrations = new List<object>();
            var candidates = new List<AppEntry>();
            int skipped = 0;
            foreach (var app in Inventory.Scan(warnings,true,false)) {
                try {
                    if (rules.BlocksKey(app.NativeKey) ||
                            (Util.LocalPath(app.Location) && rules.BlocksPath(app.Location))) {
                        skipped++;
                        continue;
                    }
                    candidates.Add(app);
                    registrations.Add(new {source=app.NativeKey,view=app.View.ToString(),name=app.Name,
                        publisher=app.Publisher,version=app.Version,location=Util.LocalPath(app.Location)?app.Location:"",
                        revision=app.RegistryRevision??"",shared=app.SharedUserRecord,restricted=app.ReadOnly});
                } catch (Exception error) {
                    if (!(error is IOException || error is UnauthorizedAccessException || error is ArgumentException)) throw;
                    warnings.Add("registration");
                }
            }
            var events = TrackingEvents(S(input,"since"),candidates);
            return new {registrations,skipped,errors=warnings.Count,installer,rules=rules.Pack(folder),events};
        }

        // Only pair successful MSI events with a unique, non-excluded registration.
        // A matching product and time do not prove that another installer started it.
        static object TrackingEvents(string since,List<AppEntry> candidates)
        {
            var matches = new List<object>();
            if (String.IsNullOrEmpty(since)) return new {state="off", matches};
            var culture = System.Globalization.CultureInfo.InvariantCulture;
            DateTimeOffset started;
            if (!DateTimeOffset.TryParseExact(since,"yyyy-MM-dd'T'HH:mm:sszzz",culture,
                    System.Globalization.DateTimeStyles.None,out started))
                throw new ArgumentException("无法核对跟踪时段。");
            var end = DateTime.UtcNow;
            if (started.UtcDateTime>end) return new {state="unavailable",matches};
            var earliest = end.AddHours(-1);
            bool limited = started.UtcDateTime<earliest;
            if (!limited) earliest = started.UtcDateTime;
            var distinct = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var clock = System.Diagnostics.Stopwatch.StartNew();
            try {
                var filter = "*[System[Provider[@Name='MsiInstaller'] and EventID=1033 and TimeCreated[@SystemTime >= '"+
                    earliest.ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'",culture)+"']]]";
                var query = new EventLogQuery("Application",PathType.LogName,filter) {ReverseDirection=true};
                using (var reader = new EventLogReader(query)) {
                    for(int index=0;;index++) {
                        if (index>=256 || clock.ElapsedMilliseconds>2500) { limited=true;break; }
                        using(var record = reader.ReadEvent(TimeSpan.FromSeconds(1))) {
                            if(record==null) break;
                            if(!record.TimeCreated.HasValue) {limited=true;continue;}
                            var when = record.TimeCreated.Value.ToUniversalTime();
                            if(when<earliest || when>end) continue;
                            var fields = record.Properties;
                            if(fields.Count<5) {limited=true;continue;}
                            var status = Convert.ToString(fields[3].Value,culture);
                            if(status!="0" && status!="3010" && status!="1641") continue;
                            var name = Convert.ToString(fields[0].Value,culture).Trim();
                            var version = Convert.ToString(fields[1].Value,culture).Trim();
                            var publisher = Convert.ToString(fields[4].Value,culture).Trim();
                            if(name.Length==0 || version.Length==0 || publisher.Length==0) continue;
                            var products = candidates.Where(a=>
                                String.Equals(name,a.Name,StringComparison.OrdinalIgnoreCase) &&
                                String.Equals(version,a.Version,StringComparison.OrdinalIgnoreCase) &&
                                String.Equals(publisher,a.Publisher,StringComparison.OrdinalIgnoreCase)).Take(2).ToArray();
                            if(products.Length!=1) continue;
                            var app = products[0];
                            if(!distinct.Add(app.View.ToString()+"\0"+app.NativeKey)) continue;
                            matches.Add(new {source=app.NativeKey,view=app.View.ToString(),
                                time=when.ToString("yyyy-MM-dd'T'HH:mm:ss'+00:00'",culture)});
                        }
                    }
                }
            } catch (Exception error) {
                if (!(error is EventLogException || error is UnauthorizedAccessException ||
                      error is System.Security.SecurityException || error is InvalidOperationException ||
                      error is NotSupportedException || error is ArgumentException)) throw;
                return new {state="unavailable",matches=new List<object>()};
            }
            return new {state=limited?"partial":"checked",matches};
        }

        static string CheckInstaller(string path, ScanExclusions rules, out long length)
        {
            if (!Util.LocalPath(path) || !Path.GetFullPath(path).Equals(path,StringComparison.OrdinalIgnoreCase)
                    || !new[]{".msi",".exe"}.Contains(Path.GetExtension(path),StringComparer.OrdinalIgnoreCase)
                    || new DriveInfo(Path.GetPathRoot(path)).DriveType!=DriveType.Fixed || !File.Exists(path))
                throw new IOException("仅支持本机固定磁盘上的 EXE 或 MSI 安装包。");
            return ReviewSnapshot.Capture(path,false,"install-tracking:"+CurrentAccount(),rules,null,out length);
        }

        static object StartTrackedInstaller(Dictionary<string,object> input)
        {
            string path = S(input,"package"), expected = S(input,"stamp");
            long length;
            var rules = ScanExclusions.Load();
            ReviewSnapshot.Require(path,expected,CheckInstaller(path,rules,out length));
            // Hold the reviewed file against replacement through the shell handoff.
            using (var file = File.Open(path,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                ReviewSnapshot.Require(path,expected,CheckInstaller(path,ScanExclusions.Load(),out length));
                DesktopAccount.Require(S(input,"desktopSid"));
                var command = new System.Diagnostics.ProcessStartInfo {
                    FileName=path,WorkingDirectory=Path.GetDirectoryName(path),UseShellExecute=true,Verb="open"
                };
                int pid = 0;
                string created = "";
                using (var process = System.Diagnostics.Process.Start(command)) {
                    if (process!=null) {
                        try {
                            created = process.StartTime.ToUniversalTime().ToFileTimeUtc().ToString(
                                System.Globalization.CultureInfo.InvariantCulture);
                            pid = process.Id;
                        } catch (Exception error) {
                            if (!(error is System.ComponentModel.Win32Exception || error is InvalidOperationException
                                    || error is NotSupportedException)) throw;
                            created = "";
                        }
                    }
                }
                return new {pid,created,stamp=expected};
            }
        }

        static AppEntry CleanupTarget(Dictionary<string,object> input,List<AppEntry> all,List<string> warnings,ScanControl scan=null)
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
            return Maintenance.Resolve(id,all,scan);
        }

        static string BackupDigest(string file)
        {
            using (var stream = File.OpenRead(file))
            using (var hash = SHA256.Create()) return BitConverter.ToString(hash.ComputeHash(stream)).Replace("-","");
        }

        static object RemoveRegistration(Dictionary<string,object> input,AppEntry app)
        {
            string sid=DesktopAccount.Require(),file="",digest="",error="";
            bool machine=app.Hive==RegistryHive.LocalMachine,cancelled=false,uncertain=false;
            if(!Flag(input,"receipt")) {
                if(machine)throw new IOException(MachineActions.Invalid);
                return "已备份："+Cleanup.RemoveOrphan(app);
            }
            Action<Action> prepare=commit=>{
                DesktopAccount.Require(sid);
                CheckTrackedAction(input,app,true);
                Cleanup.RemoveOrphan(app,backup=>{
                    file=backup;
                    digest=BackupDigest(file);
                },commit);
            };
            try {
                if(machine)cancelled=!MachineActions.Remove(app,prepare);
                else prepare(null);
            } catch(Exception problem) {
                error=problem.Message;
                if(file!=""&&machine) {
                    uncertain=true;
                    error=MachineActions.Incomplete;
                }
            }
            string message=cancelled?MachineActions.Cancelled:error.Length==0?"已备份："+file:"";
            return new {account=sid,backup=file,path=app.NativeKey,view=app.View.ToString(),
                        digest,message,error,cancelled,unverified=uncertain};
        }

        static string CurrentAccount()
        {
            using (var identity = WindowsIdentity.GetCurrent()) return identity.User.Value;
        }

        // Older direct callers still receive text. The desktop journal needs the
        // exact Windows receipts, including successes before a later failure.
        static object SpaceRecycle(Dictionary<string,object> input,Func<Action<string,string>,string> run)
        {
            if(!Flag(input,"receipts"))return run(null);
            string account=CurrentAccount(),message="",error="";
            var items=new List<object>();
            try {
                message=run((path,destination)=>items.Add(new {path,recycledPath=destination??""}));
            } catch(Exception failure) {
                error=failure.Message;
            }
            if(S(input,"action")=="cache-recycle")
                return new {items,account,message,error,ruleVersion=CacheReview.RuleVersion};
            return new {items,account,message,error};
        }

        static object ChangeRegistration(Dictionary<string,object> input,Func<Action<string,string>,string> run)
        {
            if(!Flag(input,"receipt"))return "已备份："+run(null);
            string account=CurrentAccount(),path="",backup="",digest="",error="";
            try {
                run((key,file)=>{
                    // Capture the export before the second live registration check.
                    path=key;
                    backup=file;
                    digest=BackupDigest(file);
                });
            } catch(Exception failure) {
                error=failure.Message;
            }
            return new {account,path,backup,digest,view="Registry64",error,
                        message=error.Length==0?"已备份："+backup:""};
        }

        static UninstallRetry.Result RetryReview(Dictionary<string,object> input,AppEntry app,bool msi)
        {
            return UninstallRetry.Check(app,S(input,"retryAccount"),DesktopAccount.VerifiedSid(),
                S(input,"retryAfter"),S(input,"retryPath"),msi);
        }

        static void RequireRetry(Dictionary<string,object> input,AppEntry app,bool msi)
        {
            if(!Flag(input,"fromRetry"))return;
            var review=RetryReview(input,app,msi);
            if(review.state!="ready")throw new IOException(review.message);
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
            if (!key.StartsWith(Inventory.UninstallKey+"\\",StringComparison.OrdinalIgnoreCase)) {
                if(hiveName!="HKEY_CURRENT_USER" || viewName!="Registry64")return "unknown";
                string prefix=Maintenance.AppPaths+"\\";
                bool appPath=key.StartsWith(prefix,StringComparison.OrdinalIgnoreCase)
                    && key.EndsWith(".exe",StringComparison.OrdinalIgnoreCase)
                    && key.Substring(prefix.Length).IndexOfAny(Path.GetInvalidFileNameChars())<0;
                if(!appPath&&!BrokenReferences.IsIconKey(key)&&!ShellReview.IsBackupKey(key))return "unknown";
            }
            if (!String.Equals(BackupDigest(file),digest,StringComparison.OrdinalIgnoreCase)) return "modified";
            var hive = hiveName=="HKEY_CURRENT_USER" ? RegistryHive.CurrentUser : RegistryHive.LocalMachine;
            var view = viewName=="Registry32" ? RegistryView.Registry32 : RegistryView.Registry64;
            using (var root = RegistryKey.OpenBaseKey(hive,view))
            using (var existing = root.OpenSubKey(key)) return existing==null ? "registry-clear" :
                Flag(item,"backupOnly") ? "registry-original-present" : "registry-conflict";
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

        [STAThread]static int Main(string[] args) {
            Console.InputEncoding=new UTF8Encoding(false);Console.OutputEncoding=new UTF8Encoding(false);
            try {
                bool streaming=args.Length==1&&args[0]=="--scan-control";
                var input=Json.Deserialize<Dictionary<string,object>>(streaming?Console.In.ReadLine():Console.In.ReadToEnd());
                var action=S(input,"action");var warnings=new List<string>();
                // Even inventory scans may write icon caches and install history.
                // Only the account probe is available without a verified desktop.
                if(action!="store-account")DesktopAccount.Require(S(input,"desktopSid"));
                ScanControl scan=null;
                if(streaming) {
                    if(action!="cleanup"&&action!="maintenance"&&action!="shell-review"&&action!="cache-scan"&&action!="keyword-search"&&action!="startup-origins"&&action!="shell-catalog"&&action!="advanced-evidence"&&action!="privacy-review"&&action!="queue-assess")
                        throw new InvalidOperationException("此操作不支持扫描控制。");
                    scan=new ScanControl((stage,count)=>{
                        Console.WriteLine("CLEARSWEEP_PROGRESS:"+Json.Serialize(new {stage,count}));
                        Console.Out.Flush();
                    });
                    var control=scan;
                    new Thread(()=>{
                        try { Console.In.ReadLine(); }
                        catch(IOException) {}
                        control.Cancel();
                    }) {IsBackground=true}.Start();
                }
                object data;
                if(action=="exclusions") {
                    data=ScanExclusions.Load().Pack(S(input,"directory"));
                } else if(action=="privacy-review") {
                    if(input.Count!=5||!input.ContainsKey("desktopSid"))throw new IOException(PrivacyReview.Invalid);
                    data=PrivacyReview.Read(S(input,"source"),S(input,"category"),S(input,"request"),scan);
                    if(scan!=null)scan.Finish();
                } else if(action=="diagnostic-hardware") {
                    data=SystemSnapshot.Hardware();
                } else if(action=="diagnostic-storage") {
                    data=SystemSnapshot.Storage();
                } else if(action=="recycle-bin-summary") {
                    data=DesktopCleanup.QueryBins(DesktopAccount.VerifiedSid());
                } else if(action=="recycle-bin-empty") {
                    data=DesktopCleanup.EmptyBin(DesktopAccount.VerifiedSid(),S(input,"account"),S(input,"root"),S(input,"volume"),
                        Int64.Parse(S(input,"count")),Int64.Parse(S(input,"bytes")));
                } else if(action=="clipboard-inspect") {
                    data=DesktopCleanup.InspectClipboard(DesktopAccount.VerifiedSid());
                } else if(action=="clipboard-clear") {
                    data=DesktopCleanup.ClearClipboard(DesktopAccount.VerifiedSid(),S(input,"account"),UInt32.Parse(S(input,"sequence")));
                } else if(action==MachineActions.AccountCheck||action==MachineActions.AccountConsent) {
                    if(input.Count!=3||!(input["request"] is string))throw new IOException(MachineActions.Invalid);
                    data=MachineActions.CheckAccount(S(input,"desktopSid"),action,S(input,"request"));
                } else if(action=="store-account") {
                    data=new {account=DesktopAccount.VerifiedSid()};
                } else if(action=="file-locks") {
                    data=WindowsFileLocks.Inspect(S(input,"path"),DesktopAccount.VerifiedSid(),UInt32.Parse(S(input,"caller")));
                } else if(action=="lock-close" || action=="lock-end") {
                    data=WindowsFileLocks.Release(S(input,"path"),UInt32.Parse(S(input,"pid")),S(input,"start"),
                        S(input,"image"),DesktopAccount.VerifiedSid(),UInt32.Parse(S(input,"caller")),action=="lock-end");
                } else if(action=="retry-review") {
                    data=RetryReview(input,App((Dictionary<string,object>)input["app"]),Flag(input,"msi"));
                } else if(action=="change-exclusion") {
                    string operation=S(input,"operation");
                    if(operation!="add"&&operation!="remove")throw new ArgumentException("排除规则操作无效。");
                    data=ScanExclusions.Change(S(input,"kind"),S(input,"value"),operation=="add");
                } else if(action=="export-exclusions") {
                    data=ScanExclusions.Export(S(input,"filename"));
                } else if(action=="preview-exclusions" || action=="import-exclusions" ||
                          action=="preview-undo-exclusions" || action=="undo-exclusions") {
                    data=ScanExclusions.Import(S(input,"filename"),action=="import-exclusions"||action=="undo-exclusions",
                        S(input,"revision"),input.ContainsKey("profile") ? S(input,"profile") : null,
                        input.ContainsKey("selection") ? S(input,"selection") : null,
                        action=="preview-undo-exclusions"||action=="undo-exclusions");
                } else if(HostsReview.Authorized(action)) {
                    if(input.Count!=3||!(input["request"] is string))throw new IOException(MachineActions.Invalid);
                    data=HostsReview.Execute(action,S(input,"desktopSid"),S(input,"request"));
                } else if(NetworkReview.Handles(action)) {
                    bool probe=action==NetworkReview.Check;
                    if(input.Count!=(probe?5:3)||!(input["request"] is string)||
                       (probe&&(!(input["host"] is string)||!(input["echo"] is bool))))throw new InvalidDataException();
                    data=NetworkReview.Execute(action,S(input,"desktopSid"),S(input,"request"),S(input,"host"),Flag(input,"echo"));
                } else if(action==SystemOptions.Action) {
                    if(input.Count!=3||!(input["request"] is string))throw new InvalidDataException();
                    data=SystemOptions.Read(S(input,"desktopSid"),S(input,"request"));
                } else if(WindowsUpdates.Handles(action)) {
                    if(input.Count!=3||!(input["request"] is string))throw new InvalidDataException();
                    data=WindowsUpdates.Read(action,S(input,"desktopSid"),S(input,"request"));
                } else if(action==ProvisionedApps.Inspect) {
                    if(input.Count!=3||!(input["request"] is string))throw new IOException(MachineActions.Invalid);
                    data=ProvisionedApps.Execute(S(input,"desktopSid"),S(input,"request"));
                } else if(action==SearchIndex.Read||action==SearchIndex.Inspect) {
                    if(input.Count!=3||!(input["request"] is string))throw new IOException(MachineActions.Invalid);
                    data=SearchIndex.Execute(action,S(input,"desktopSid"),S(input,"request"));
                } else if(action==SystemProtection.Read||SystemProtection.Authorized(action)) {
                    data=SystemProtection.Execute(action,S(input,"desktopSid"),S(input,"request"));
                } else if(action=="explorer-menu"||action=="enable-menu"||action=="disable-menu") {
                    data=ExplorerMenu.Execute(action,DesktopAccount.VerifiedSid(),S(input,"language"),S(input,"revision"));
                } else if(action=="release-evidence") {
                    data=ReleaseProof.Inspect(S(input,"filename"),S(input,"manifest"),S(input,"signature"));
                } else if(action=="rescue") {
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
                    string section=S(input,"section"), note="";
                    var coverage=new List<object>();
                    bool scopedReview=section=="installers"||section=="organize"||section=="duplicates"||section=="downloads"||section=="managed";
                    if(section=="managed"&&(!String.IsNullOrEmpty(S(input,"custom"))||input.ContainsKey("rules")))
                        throw new IOException("系统存储使用固定范围。");
                    var applied=scopedReview?null:CacheReview.AppliedRules(section,CacheRules(input));
                    if(scan!=null&&!scopedReview)scan.Begin("核验缓存位置和目录内容");
                    var cache=section=="installers"?InstallerReview.Scan(S(input,"custom"),scan,out note)
                        :section=="organize"?FileOrganizer.Scan(S(input,"custom"),scan,out note)
                        :section=="duplicates"?DuplicateReview.Scan(S(input,"custom"),scan,out note)
                        :section=="downloads"?DownloadReview.Scan(S(input,"custom"),Int32.Parse(S(input,"age")),scan,out note)
                        :section=="managed"?WindowsStorage.Scan(scan,ScanExclusions.Load(),true)
                        :CacheReview.Scan(section,S(input,"custom"),scan,applied,coverage);
                    bool cancelled=scan!=null&&scan.Finish();
                    bool accountVerified=!String.IsNullOrEmpty(DesktopAccount.VerifiedSid());
                    data=new {items=cache.Select(item=>new{app=item.App,type=item.Type,path=item.Path,browsePath=item.BrowsePath,
                        reason=!accountVerified&&item.CanClean?"无法核对桌面账户，仅供查看":item.Reason,
                        size=item.Size,bytes=item.Bytes,measured=!String.IsNullOrEmpty(item.Size)&&item.Size!="—",
                        canClean=!cancelled&&accountVerified&&item.CanClean,canBrowse=item.CanBrowse,
                        version=item.Version,modified=item.Modified,stamp=item.Stamp,target=item.Target,
                        group=item.Group,groupTitle=item.GroupTitle,rule=item.Rule,source=item.Source,risk=item.Risk,
                        modelInfo=item.Model,managed=item.Managed,selected=false}).ToArray(),note,coverage,
                        ruleSet=scopedReview?null:new {version=CacheReview.RuleVersion,section,rules=applied}};
                } else if(action=="duplicate-recycle") {
                    var choices=((System.Collections.ArrayList)input["items"]).Cast<Dictionary<string,object>>()
                        .Select(item=>new DuplicateReview.Selection {Target=FolderTarget(item),Hash=S(item,"group"),
                            KeepPath=S(item,"keepPath"),KeepStamp=S(item,"keepStamp")}).ToArray();
                    data=SpaceRecycle(input,report=>DuplicateReview.Recycle(S(input,"custom"),choices,DesktopAccount.VerifiedSid(),report));
                } else if(action=="installer-recycle"||action=="organize-recycle"||action=="download-recycle") {
                    var targets=((System.Collections.ArrayList)input["items"]).Cast<Dictionary<string,object>>()
                        .Select(FolderTarget).ToArray();
                    string folder=S(input,"custom"), account=DesktopAccount.VerifiedSid();
                    data=SpaceRecycle(input,report=>action=="installer-recycle"?InstallerReview.Recycle(folder,targets,account,report)
                        :action=="download-recycle"?DownloadReview.Recycle(folder,Int32.Parse(S(input,"age")),targets,account,report)
                        :FileOrganizer.Recycle(folder,targets,account,report));
                } else if(action=="cache-recycle") {
                    string section=S(input,"section");
                    CacheReview.RequireCacheSection(section);
                    data=SpaceRecycle(input,report=>{
                        CacheReview.RequireRuleVersion(input.ContainsKey("ruleVersion")?input["ruleVersion"] as string:null);
                        return CacheReview.Recycle(ReviewedPaths(input),section,S(input,"custom"),CacheRules(input),report);
                    });
                } else if(action=="space-recycle") {
                    data=SpaceRecycle(input,report=>CacheReview.RecycleAnalyzedFile(S(input,"path"),Convert.ToInt64(input["bytes"]),Int64.Parse(S(input,"modified")),report));
                } else if(action=="tracking-snapshot") {
                    data=TrackingSnapshot(input,warnings);
                } else if(action=="tracking-launch") {
                    data=StartTrackedInstaller(input);
                } else if(action=="tracking-proof") {
                    data=TrackingProof(input);
                } else if(action=="tracking-inspect") {
                    data=InspectTrackedChange(input);
                } else if(action=="tracking-recycle") {
                    data=SpaceRecycle(input,report=>RecycleTrackedFile(input,report));
                } else if(action=="queue-assess") {
                    var entries=input["targets"] as System.Collections.ArrayList;
                    if(entries==null||entries.Count>QueueAssessment.Limit)throw new ArgumentException(QueueAssessment.Invalid);
                    var targets=new List<AppEntry>();
                    foreach(var entry in entries) {
                        var row=entry as Dictionary<string,object>;
                        if(row==null)throw new ArgumentException(QueueAssessment.Invalid);
                        var app=App(row);
                        if(S(row,"id")!=app.Id||S(row,"source")!=app.NativeKey||app.ReadOnly||app.Category!="apps"||
                           S(row,"hive")!=app.Hive.ToString()||S(row,"view")!=app.View.ToString())
                            throw new ArgumentException(QueueAssessment.Invalid);
                        targets.Add(app);
                    }
                    data=QueueAssessment.Read(targets,scan);
                } else if(action=="inventory-readonly") {
                    // A CLI query must not observe an installation or populate the icon cache.
                    var apps=Inventory.Scan(warnings,true,false);
                    data=new {apps=apps.Select(a=>Pack(a,false)).ToArray(),warnings=warnings.ToArray()};
                } else if(action=="inventory") {
                    var apps=Inventory.Scan(warnings,true);
                    if(warnings.Count==0)try { Maintenance.Remember(apps); }
                    catch(Exception e) { Console.Error.WriteLine("Install history: "+e.Message); }
                    data=new {apps=apps.Select(a=>Pack(a)).ToArray(),warnings=warnings.ToArray()};
                } else if(action=="app-size-scope") {
                    data = Maintenance.MeasureScope(S(input, "id"), S(input, "location"), S(input, "version"));
                } else if(action=="shell-review") {
                    bool icon=S(input,"mode")=="icons";
                    if(scan!=null)scan.Begin(icon?"检查此电脑图标登记":"检查右键菜单登记");
                    var findings=ShellReview.Scan(icon,warnings,scan).ToArray();
                    bool cancelled=scan!=null&&scan.Finish();
                    data=new {items=findings.Where(r=>!r.Registered).Select(r=>new {kind=icon?"此电脑图标":"右键菜单",
                        id=r.Path,name=r.Name,path=r.Path,target=r.Target,scope=r.Scope,canReview=false,
                        canRemove=!cancelled&&r.CanRemove,revision=r.Revision,reason=r.Reason}).ToArray(),
                        ignored=findings.Count(r=>r.Registered),warnings=warnings.ToArray()};
                } else if(action=="shell-catalog") {
                    data=ShellCatalog.Scan(scan);
                    if(scan!=null)scan.Finish();
                } else if(action=="shell-backup") {
                    data=new{archive=ShellCatalog.Backup(S(input,"path"),S(input,"revision"))};
                } else if(action=="shell-change") {
                    data=ChangeRegistration(input,saved=>ShellReview.Change(S(input,"mode")=="icons",S(input,"path"),S(input,"revision"),saved));
                } else if(action=="keyword-search") {
                    data=KeywordSearch.Find(S(input,"kind"),S(input,"scope"),S(input,"query"),S(input,"view"),scan);
                } else if(action=="maintenance") {
                    string section=S(input,"section");
                    if(section!=""&&section!="history"&&section!="references")throw new ArgumentException("专项扫描范围无效。");
                    var exclusions=ScanExclusions.Load();
                    if(scan!=null)scan.Begin("读取软件登记");
                    var apps=Inventory.Scan(warnings,true,false,scan);
                    bool complete=warnings.Count==0, cancelled=scan!=null&&scan.Cancelled;
                    var items=new List<object>();
                    var history=new List<Maintenance.Record>();
                    var references=new Maintenance.Reference[0];
                    if(section!="references"&&complete&&!cancelled)try {
                        if(scan!=null)scan.Begin("核对历史安装目录");
                        foreach(var record in Maintenance.MissingApps(apps,scan))history.Add(record);
                    } catch(Exception e) { history.Clear(); warnings.Add("历史清单："+e.Message); }
                    if(section!="history"&&(scan==null||!scan.Cancelled)) {
                        references=Maintenance.ScanReferences(apps,warnings,scan,exclusions).ToArray();
                    }
                    cancelled=scan!=null&&scan.Finish();
                    items.AddRange(history.Select(r=>new {record=r,excluded=exclusions.BlocksPath(r.Location)})
                        .Select(row=>(object)new {kind="历史安装目录",
                            id=row.record.Id,name=row.record.Name,path=row.record.Location,target="",scope="原登记与卸载程序均已不存在",
                            canReview=!cancelled&&!row.excluded&&String.IsNullOrEmpty(row.record.ReviewBlock),canRemove=false,revision="",
                            reason=row.excluded?"命中路径排除规则或包含已排除的子项":row.record.ReviewBlock}));
                    items.AddRange(references.Select(r=>(object)new {kind=r.Kind,
                        id=r.Path+" ["+r.Scope+"]",name=r.Name,path=r.Path,target=r.Target,scope=r.Scope,
                        canReview=false,canRemove=!cancelled&&warnings.Count==0&&r.CanRemove,
                        revision=!cancelled&&warnings.Count==0?r.Revision:"",
                        reason=complete?r.Reason:r.Reason+"。软件清单读取不完整",
                        ownerName=r.OwnerName,ownerId=r.OwnerId}));
                    data=new {items,warnings=warnings.ToArray()};
                } else if(action=="remove-reference") {
                    var apps=Inventory.Scan(warnings,true,false);
                    if(warnings.Count>0)throw new IOException("应用清单读取不完整，请刷新后重试。");
                    data=ChangeRegistration(input,saved=>Maintenance.RemoveReference(S(input,"name"),S(input,"revision"),apps,saved,S(input,"referenceKind")));
                } else if(action=="startup-origins") {
                    data=StartupOrigins.Scan(scan,S(input,"scope")=="services");
                    if(scan!=null)scan.Finish();
                } else if(action=="startup") {
                    data=new {items=StartupStore.Scan(warnings).Select(i=>new{name=i.Name,command=i.Command,source=i.Source,scope=i.Scope,state=i.State,manage=i.Manage,disabled=i.Disabled,kind=i.Kind,path=i.Path,record=i.Record,valueKind=i.ValueKind.ToString(),account=i.Account,
                        approval=i.Approval,approvalSource=i.ApprovalSource,backupStatus=i.BackupStatus,revision=i.Revision,
                        batch=i.Batch,savedUtc=i.SavedUtc}).ToArray(),warnings=warnings.ToArray()};
                } else if(action=="advanced-evidence") {
                    if(scan!=null)scan.Begin("核对目标与读取软件登记");
                    var all=Inventory.Scan(warnings,true,false,scan);
                    AppEntry target=null;
                    bool changed=false;
                    if(warnings.Count==0&&(scan==null||!scan.Cancelled)) {
                        try {target=CleanupTarget(input,all,warnings,scan);}
                        catch(InvalidOperationException){changed=true;}
                        catch(IOException){changed=true;}
                    }
                    data=changed?new AdvancedEvidence.Report{gaps=new[]{"changed"}}:AdvancedEvidence.Scan(target,all,scan);
                    if(scan!=null)scan.Finish();
                } else if(action=="cleanup") {
                    var exclusions=ScanExclusions.Load();
                    if(scan!=null)scan.Begin("核对目标与读取软件登记");
                    string manualPath=input.ContainsKey("manualPath")?Rescue.RequireDirectory(S(input,"manualPath")):"";
                    var all=Inventory.Scan(warnings,true,false,scan);
                    bool complete=warnings.Count==0, partial=false, cancelled=scan!=null&&scan.Cancelled;
                    var rows=new List<Candidate>();
                    Maintenance.Record history=null;
                    AppEntry groupAnchor=null;
                    if(!cancelled&&manualPath.Length>0) {
                        if(scan!=null)scan.Begin("核验目录归属和内容");
                        rows=Maintenance.ReviewDirectory(manualPath,all,complete,out history,out partial,scan,exclusions);
                    } else if(!cancelled) {
                        if(scan!=null)scan.Begin("核验归属和残留目录");
                        var app=CleanupTarget(input,all,warnings,scan);
                        if (Flag(input,"fromRescue")) {
                            if (!complete||app.ReadOnly) throw new IOException("目前无法完整核对卸载登记，请重新定位。");
                            Rescue.RequireCurrentRegistration(app);
                        }
                        if(app!=null&&(scan==null||!scan.Cancelled)) {
                            rows=Cleanup.Scan(app,all,complete,scan,exclusions);
                            if(complete&&!app.Historical&&(scan==null||!scan.Cancelled))
                                groupAnchor=Cleanup.AddRegistryGroup(rows,app,all,exclusions);
                            if(scan!=null&&!scan.Cancelled)scan.Begin("预览第一层文件");
                            partial=Cleanup.AddFilePreviews(rows,null,scan,exclusions);
                        }
                    }
                    cancelled=scan!=null&&scan.Finish();
                    data=new {items=rows.Select(c=>new{kind=c.Kind,path=c.Path,parent=c.Parent??"",evidence=c.Evidence,
                        risk=cancelled&&(c.CanClean||c.Parent!=null)?"扫描中断，可重新扫描核对处理条件":c.Risk,
                        bytes=c.Bytes,size=c.Measured?c.Size:"—",canClean=!cancelled&&c.CanClean,selected=false,
                        stamp=!cancelled&&c.CanClean?c.Stamp??"":"",
                        relatedRegistry=c.RelatedRegistry,
                        registryBackup=cancelled||c.RegistryBackup==null?null:PackRegistration(c.RegistryBackup)}).ToArray(),
                        registryAnchor=cancelled||groupAnchor==null?null:PackRegistration(groupAnchor),inventoryComplete=complete,filePreviewPartial=partial,
                        manualPath,historyId=history==null?"":history.Id,historyName=history==null?"":history.Name};
                } else if(action=="msi-inspect") {
                    data=MsiDiagnostics.Inspect(App((Dictionary<string,object>)input["app"]),DesktopAccount.VerifiedSid());
                } else if(action=="msi-repair" || action=="msi-modify" || action=="msi-uninstall") {
                    var app=App((Dictionary<string,object>)input["app"]);
                    RequireRetry(input,app,true);
                    var package=MsiDiagnostics.RequireOperation(app,DesktopAccount.VerifiedSid(),action,S(input,"token"));
                    app.MsiProduct=package.Product;
                    var before=action=="msi-uninstall" ? MsiDiagnostics.BeforeUninstall(app,package) : null;
                    var previousPaths=action=="msi-uninstall" ? Cleanup.CapturePaths(app) : new string[0];
                    int exitCode;
                    using(var process=MsiDiagnostics.Launch(package,action)) {
                        process.WaitForExit();
                        exitCode=process.ExitCode;
                    }
                    bool removed=exitCode==0 && MsiDiagnostics.IsRemoved(package);
                    bool present;
                    using(var root=RegistryKey.OpenBaseKey(app.Hive,app.View))
                    using(var key=root.OpenSubKey(app.Key))present=key!=null;
                    data=new {exitCode,recordPresent=present,msiRemoved=removed,canReview=action=="msi-uninstall"&&removed&&!present,
                        msiProduct=package.Product,msiReceipt=removed?MsiDiagnostics.RemovalReceipt(app,before,exitCode,present):"",
                        previousPaths,account=CurrentAccount()};
                } else if(action=="uninstall") {
                    var request=(Dictionary<string,object>)input["app"];
                    var app=App(request);
                    if(!request.ContainsKey("readOnly")||app.ReadOnly||S(request,"id")!=app.Id
                        ||S(request,"source")!=app.NativeKey||S(request,"hive")!=app.Hive.ToString()
                        ||S(request,"view")!=app.View.ToString())
                        throw new IOException(Cleanup.UnverifiedUninstall);
                    if (Flag(input,"fromRescue")) {
                        Rescue.RequireCurrentRegistration(app);
                        Rescue.RequireLocalUninstaller(app);
                    }
                    RequireRetry(input,app,false);
                    CheckTrackedAction(input,app,false);
                    app=Cleanup.ResolveUninstallTarget(app,Flag(input,"fromQueue")||Flag(input,"fromRetry"));
                    if(input.ContainsKey("tracking") && !MsiDiagnostics.IsMsi(app)) {
                        // A user can uninstall immediately after recording an installation,
                        // before the usual inventory refresh has recorded a local owner.
                        Maintenance.Remember(new[]{app});
                        CheckTrackedAction(input,app,false);
                    }
                    var before=MsiDiagnostics.BeforeUninstall(app);
                    var previousPaths=Cleanup.CapturePaths(app);
                    int exitCode;
                    try {
                        using(var process=Util.LaunchUninstaller(app))exitCode=UninstallWatch.Wait(process);
                    } catch(System.ComponentModel.Win32Exception e) {
                        if(e.NativeErrorCode!=1223)throw;
                        exitCode=1602;
                    }
                    bool present=true;
                    for(int attempt=0;attempt<6;attempt++) {
                        using(var root=Microsoft.Win32.RegistryKey.OpenBaseKey(app.Hive,app.View))
                        using(var key=root.OpenSubKey(app.Key))present=key!=null;
                        if(!present||exitCode!=0)break;
                        System.Threading.Thread.Sleep(500);
                    }
                    bool removed=exitCode==0&&!present&&MsiDiagnostics.IsRemoved(before);
                    bool canReview=MsiDiagnostics.IsMsi(app) ? removed : exitCode==0&&(!present||Cleanup.IsOrphan(app));
                    data=new{exitCode,recordPresent=present,canReview,name=app.Name,previousPaths,account=CurrentAccount(),
                        msiRemoved=removed,msiProduct=app.MsiProduct,msiReceipt=removed?MsiDiagnostics.RemovalReceipt(app,before,exitCode,present):""};
                } else if(action=="recycle") {
                    var all=Inventory.Scan(warnings,true,false);var app=CleanupTarget(input,all,warnings);
                    if(app.ReadOnly)throw new InvalidOperationException("系统和隐藏项目仅供查看。");
                    if(warnings.Count>0)throw new IOException("软件清单读取不完整，请关闭受限环境后重试。");
                    var selected=ReviewedPaths(input,true);
                    var candidates=selected.Select(item=>new Candidate {Kind="文件夹",Path=item.Key,
                        Stamp=item.Value,CanClean=true,Selected=true}).ToArray();
                    if (input.ContainsKey("receipts") && input["receipts"] is bool && (bool)input["receipts"]) {
                        var receipts = new List<object>();
                        var backups = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                        string batch = S(input,"fileBatch");
                        string error = "";
                        try {
                            if (batch.Length != 0) {
                                try {
                                    foreach (var path in Cleanup.ConfirmRecyclePaths(app, all, candidates)) {
                                        Cleanup.RequireReviewedFolder(app,path,selected[path]);
                                        backups.Add(path, FileBackups.Create(batch, path));
                                    }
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
                            message = error.Length!=0 ? "移入回收站未完成。" :
                                batch.Length == 0 ? "已移入回收站。" : "已保存独立备份并移入回收站。", error};
                    } else {
                        Cleanup.Recycle(app, all, candidates);
                        data = "已移入回收站。";
                    }
                } else if(action=="restore-files") {
                    FileBackups.Restore(S(input,"batch"), S(input,"backupId"), S(input,"path"));
                    data="已将目录恢复到原位置。独立备份已保留。";
                } else if(action=="backup-registry") {
                    var anchor=App((Dictionary<string,object>)input["anchor"]);
                    var item=App((Dictionary<string,object>)input["item"]);
                    data=ScanExclusions.ProtectKey(item.NativeKey, () => {
                        Cleanup.RequireRegistryGroupItem(anchor,item);
                        string account=CurrentAccount();
                        string file=Cleanup.ExportRegistry(item.NativeKey,item.View);
                        try {
                            Cleanup.RequireRegistryGroupItem(anchor,item);
                            return new {backup=file,path=item.NativeKey,view=item.View.ToString(),account,digest=BackupDigest(file)};
                        } catch {
                            File.Delete(file);
                            throw;
                        }
                    });
                } else if(action=="remove-registry") {
                    var app=App((Dictionary<string,object>)input["app"]);
                    CheckTrackedAction(input,app,true);
                    if(app.ReadOnly)throw new InvalidOperationException("系统和隐藏项目仅供查看。");
                    data=RemoveRegistration(input,app);
                } else if(action=="disable"||action=="restore") {
                    var i=(Dictionary<string,object>)input["item"];
                    var entry=new StartupEntry{Name=S(i,"name"),Command=S(i,"command"),Kind=S(i,"kind"),Path=S(i,"path"),Record=S(i,"record"),Account=S(i,"account"),Manage=i.ContainsKey("manage")&&(bool)i["manage"],Disabled=i.ContainsKey("disabled")&&(bool)i["disabled"]};
                    entry.BackupStatus=S(i,"backupStatus");
                    entry.Approval=S(i,"approval");
                    entry.Batch=S(i,"batch");
                    entry.SavedUtc=S(i,"savedUtc");
                    entry.Revision=S(i,"revision");
                    Microsoft.Win32.RegistryValueKind kind;if(Enum.TryParse(S(i,"valueKind"),out kind))entry.ValueKind=kind;
                    if (action=="disable") {
                        string record=StartupStore.Disable(entry,S(input,"startupBatch"));
                        const string message="已备份并禁用启动入口。";
                        data=Flag(input,"receipt") ? (object)new {message, record} : message;
                    } else {
                        StartupStore.Restore(entry);
                        data="已恢复启动入口。";
                    }
                } else throw new InvalidOperationException("未知操作。");
                var scanResult=scan==null?null:new {cancelled=scan.Cancelled,stage=scan.Stage,count=scan.Checked};
                Console.Write("\nCLEARSWEEP_RESULT:"+Json.Serialize(new{ok=true,data=data,scan=scanResult}));return 0;
            }catch(Exception e){Console.Write("\nCLEARSWEEP_RESULT:"+Json.Serialize(new{ok=false,error=e.Message}));return 1;}
        }
    }
}
