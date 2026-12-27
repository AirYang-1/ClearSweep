using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Management;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Xml;
using System.Xml.Linq;

namespace ClearSweep
{
    // Dedicated read-only projection. Never expose task XML, command arguments or
    // a StartupEntry (which the normal backup/restore commands can consume).
    internal static partial class StartupOrigins
    {
        const int MaxRows=4096, MaxTasks=4096, MaxFolders=512;
        internal class Row
        {
            internal string OwnerId="";
            public string kind="", name="", source="", target="", scope="", account="", trigger="",
                state="", owner="", publisher="", proof="", evidence="";
        }

        static readonly StringComparer Paths=StringComparer.OrdinalIgnoreCase;
        static readonly HashSet<string> Hosts=new HashSet<string>(new[]{"svchost.exe","rundll32.exe",
            "dllhost.exe","cmd.exe","powershell.exe","powershell_ise.exe","pwsh.exe","msiexec.exe",
            "wscript.exe","cscript.exe","mshta.exe","regsvr32.exe","taskhostw.exe","conhost.exe",
            "java.exe","javaw.exe","dotnet.exe","node.exe","python.exe","pythonw.exe","explorer.exe"}, Paths);

        static string Local(string path)
        {
            try {
                path=(path??"").Trim().Trim('"');
                if(!Util.LocalPath(path)||path.IndexOf(':',2)>=0||path.IndexOfAny(new[]{'"','*','?','%','\r','\n'})>=0)return "";
                return Util.Full(path);
            } catch(ArgumentException){return "";}
            catch(NotSupportedException){return "";}
            catch(IOException){return "";}
        }

        // A different account may expand user variables differently. Resolve
        // machine roots only in that case, without opening the target or a share.
        static string Expand(string value, bool currentUser)
        {
            return Regex.Replace(value??"", "%([^%]+)%", match=>{
                string key=match.Groups[1].Value;
                if(!currentUser&&!new[]{"SystemRoot","SystemDrive","windir","ProgramFiles","ProgramFiles(x86)",
                    "ProgramW6432","CommonProgramFiles","CommonProgramFiles(x86)","ProgramData"}.Contains(key,Paths))
                    return match.Value;
                return Environment.GetEnvironmentVariable(key)??match.Value;
            });
        }

        internal static void Target(Row row, string value, bool command, bool currentUser=false, bool allowLibrary=false)
        {
            string text=Expand(value,currentUser).Trim();
            string exe=text;
            if(command) {
                // Never include arguments in the result, even for a missing or
                // malformed program. An unquoted path containing spaces is ambiguous.
                if(text.StartsWith("\"")) {
                    int end=text.IndexOf('"',1);
                    exe=end>0&&(end==text.Length-1||Char.IsWhiteSpace(text[end+1])) ? text.Substring(1,end-1) : "";
                } else {
                    Match match=Regex.Match(text,@"^([^""\r\n]+?\.exe)(?=\s|$)",RegexOptions.IgnoreCase);
                    exe=match.Success?match.Groups[1].Value:"";
                    if(exe.Any(Char.IsWhiteSpace)) {
                        row.proof="ambiguous";
                        return;
                    }
                }
            }
            if(exe.StartsWith(@"\SystemRoot\",StringComparison.OrdinalIgnoreCase))
                exe=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),exe.Substring(12));
            row.target=Local(exe);
            if(!row.target.EndsWith(".exe",StringComparison.OrdinalIgnoreCase)&&
                !(allowLibrary&&row.target.EndsWith(".dll",StringComparison.OrdinalIgnoreCase)))row.proof="unresolved";
            else if(Hosts.Contains(Path.GetFileName(row.target)))row.proof="host";
        }

        internal sealed class Owners
        {
            readonly Dictionary<string,List<AppEntry>> directories=new Dictionary<string,List<AppEntry>>(Paths);
            readonly Dictionary<string,List<AppEntry>> programs=new Dictionary<string,List<AppEntry>>(Paths);
            readonly HashSet<string> roots=new HashSet<string>(Paths);
            readonly bool complete;
            static void Add(Dictionary<string,List<AppEntry>> index,string path,AppEntry app)
            {
                if(String.IsNullOrEmpty(path))return;
                List<AppEntry> owners;
                if(!index.TryGetValue(path,out owners))index[path]=owners=new List<AppEntry>();
                if(!owners.Contains(app))owners.Add(app);
            }
            internal Owners(IEnumerable<AppEntry> apps, bool complete)
            {
                this.complete=complete;
                if(!complete)return;
                foreach(var folder in new[]{Environment.SpecialFolder.Windows,Environment.SpecialFolder.System,
                    Environment.SpecialFolder.SystemX86,Environment.SpecialFolder.ProgramFiles,Environment.SpecialFolder.ProgramFilesX86,
                    Environment.SpecialFolder.CommonProgramFiles,Environment.SpecialFolder.CommonProgramFilesX86,
                    Environment.SpecialFolder.UserProfile,Environment.SpecialFolder.LocalApplicationData,
                    Environment.SpecialFolder.ApplicationData,Environment.SpecialFolder.CommonApplicationData})
                    roots.Add(Local(Environment.GetFolderPath(folder)));
                roots.Add(Local(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs")));
                foreach(var app in apps) {
                    string dir=Local(app.Location);
                    if(dir.Length>3&&!roots.Contains(dir)&&!Util.Under(dir,Environment.GetFolderPath(Environment.SpecialFolder.Windows)))
                        Add(directories,dir,app);
                    string icon=Local(Regex.Replace(Util.FilePath(app.IconLocation),@",\s*-?[0-9]+\s*$",""));
                    if(icon.EndsWith(".exe",StringComparison.OrdinalIgnoreCase))Add(programs,icon,app);
                    var uninstaller=new Row();
                    Target(uninstaller,app.Command,true,app.Hive==RegistryHive.CurrentUser);
                    if(uninstaller.proof.Length==0)Add(programs,uninstaller.target,app);
                }
            }
            internal void Match(Row row)
            {
                if(row.proof.Length>0)return;
                if(!complete){row.proof="inventory";return;}
                List<AppEntry> exact;
                bool direct=programs.TryGetValue(row.target,out exact);
                var matches=new HashSet<AppEntry>(exact??Enumerable.Empty<AppEntry>());
                for(string dir=Path.GetDirectoryName(row.target);!String.IsNullOrEmpty(dir);dir=Path.GetDirectoryName(dir)) {
                    List<AppEntry> entries;
                    if(!directories.TryGetValue(dir,out entries))continue;
                    matches.UnionWith(entries);
                }
                if(matches.Count!=1){row.proof=matches.Count==0?"none":"shared";return;}
                var owner=matches.First();
                row.OwnerId=owner.Id;
                row.owner=owner.Name;row.publisher=owner.Publisher??"";
                row.proof=direct?"program":"directory";
                row.evidence=direct?row.target:Local(owner.Location);
            }
        }

        internal static Row FromEntry(StartupEntry item)
        {
            bool file=item.Kind=="File",once=item.Kind=="RunOnce";
            string scope=item.CurrentUser?"current":once?"admin":"all";
            var row=new Row{kind=file?"link":once?"once":"run",name=item.Name,scope=scope,
                state=once?"once":item.Approval??"unknown",
                source=file?item.Path:(item.CurrentUser?"HKCU":"HKLM") + @"\"+item.Path+" ["+
                    (item.Source.EndsWith("Registry32",StringComparison.Ordinal)?"32":"64")+"]"};
            if(file) {
                try {
                    if((File.GetAttributes(item.Path)&FileAttributes.ReparsePoint)==0)
                        Target(row,Rescue.ShortcutTarget(item.Path),false,item.CurrentUser);
                    else row.proof="unresolved";
                } catch(Exception){row.proof="unresolved";}
            } else Target(row,item.Command,true,item.CurrentUser);
            return row;
        }

        static bool Enabled(XElement element)
        {
            return element==null||!new[]{"false","0"}.Contains(element.Value.Trim(),Paths);
        }
        internal static IEnumerable<Row> LogonRows(string path,string xml)
        {
            return TaskRows(path,xml,false,0);
        }
        internal static IEnumerable<Row> TaskRows(string path,string xml,bool detailed,int runtime)
        {
            XElement task;
            var settings=new XmlReaderSettings{DtdProcessing=DtdProcessing.Prohibit,XmlResolver=null,MaxCharactersInDocument=1024*1024};
            using(var reader=XmlReader.Create(new StringReader(xml),settings))task=XElement.Load(reader);
            XNamespace ns=task.Name.Namespace;
            var triggers=task.Element(ns+"Triggers");
            var logons=triggers==null?new List<XElement>():triggers.Elements(ns+"LogonTrigger").ToList();
            if(!detailed && logons.Count==0)yield break;
            var actions=task.Element(ns+"Actions");
            if(actions==null||!actions.HasElements)throw new InvalidDataException();
            if(actions.Elements().Skip(32).Any())throw new InvalidDataException();
            string context=(string)actions.Attribute("Context");
            var principal=task.Elements(ns+"Principals").Elements(ns+"Principal")
                .SingleOrDefault(p=>String.IsNullOrEmpty(context)||(string)p.Attribute("id")==context);
            string account=principal==null?"":(string)principal.Element(ns+"UserId")??"";
            string group=principal==null?"":(string)principal.Element(ns+"GroupId")??"";
            var options=task.Element(ns+"Settings");
            bool taskEnabled=options==null||Enabled(options.Element(ns+"Enabled"));
            if(detailed)logons=new List<XElement>{null}; // One row per action, independent of trigger count.
            foreach(var logon in logons) {
                string trigger=logon==null?"":(string)logon.Element(ns+"UserId")??"";
                int index=0;
                foreach(var action in actions.Elements()) {
                    Row row=detailed?TaskDetail(path,ns,triggers,options,runtime):new Row();
                    row.kind="task";
                    row.name=path.Substring(path.LastIndexOf('\\')+1);
                    row.source=path+(actions.Elements().Skip(1).Any()?"  #"+(++index):"");
                    row.account=account.Length==0?group:account;
                    row.scope=account.Length>0?"user":group.Length>0?"group":"unknown";
                    row.trigger=trigger;
                    row.state=!taskEnabled?"disabled":logon==null||Enabled(logon.Element(ns+"Enabled"))?"enabled":"trigger-off";
                    if(action.Name==ns+"Exec")Target(row,(string)action.Element(ns+"Command"),false);
                    else row.proof="non-exec";
                    if(detailed&&row.proof=="unresolved")row.target="";
                    yield return row;
                }
            }
        }

        static void Release(object value)
        {
            if(value!=null&&Marshal.IsComObject(value))Marshal.ReleaseComObject(value);
        }
        sealed class Reader
        {
            internal readonly List<Row> rows=new List<Row>();
            internal readonly HashSet<string> gaps=new HashSet<string>();
            readonly ScanControl scan;
            readonly Owners owners;
            readonly bool detailed;
            internal Reader(ScanControl scan,Owners owners,bool detailed){this.scan=scan;this.owners=owners;this.detailed=detailed;}
            internal bool Active
            {
                get {
                    if(scan!=null&&scan.Cancelled)return false;
                    if(rows.Count<MaxRows)return true;
                    gaps.Add("limit");
                    return false;
                }
            }
            internal void Add(Row row)
            {
                if(!Active)return;
                owners.Match(row);
                rows.Add(row);
            }
            // Read the current machine only. Never instantiate a task action.
            internal void Tasks()
            {
                dynamic scheduler=null;
                try {
                    scheduler=Activator.CreateInstance(Type.GetTypeFromProgID("Schedule.Service",true));
                    scheduler.Connect();
                    var pending=new Queue<string>();
                    pending.Enqueue(@"\");
                    int folders=1, visited=0;
                    while(Active&&pending.Count>0) {
                        dynamic folder=null, tasks=null, children=null;
                        try {
                            folder=scheduler.GetFolder(pending.Dequeue());
                            children=folder.GetFolders(0);
                            int count=children.Count;
                            for(int i=1;i<=count&&Active;i++) {
                                if(folders>=MaxFolders){gaps.Add("limit");break;}
                                dynamic child=null;
                                try {child=children[i];pending.Enqueue((string)child.Path);folders++;}
                                catch(Exception){gaps.Add("task");}
                                finally{Release((object)child);}
                            }
                            tasks=folder.GetTasks(1); // TASK_ENUM_HIDDEN
                            count=tasks.Count;
                            for(int i=1;i<=count&&Active;i++) {
                                if(visited++>=MaxTasks){gaps.Add("limit");return;}
                                if(scan!=null&&!scan.Step())return;
                                dynamic task=null;
                                try {
                                    task=tasks[i];
                                    int runtime=0;
                                    if(detailed) {
                                        try {runtime=(int)task.State;}
                                        catch(Exception){gaps.Add("state");}
                                    }
                                    foreach(var row in TaskRows((string)task.Path,(string)task.Xml,detailed,runtime)) {
                                        if(!Active)return;
                                        Add(row);
                                    }
                                } catch(Exception){gaps.Add("task");}
                                finally{Release((object)task);}
                            }
                        } catch(Exception){gaps.Add("task");}
                        finally{Release((object)children);Release((object)tasks);Release((object)folder);}
                    }
                } catch(Exception){gaps.Add("task");}
                finally{Release((object)scheduler);}
            }

            internal void Services()
            {
                try {
                    using(var search=new ManagementObjectSearcher("SELECT Name,DisplayName,StartMode,StartName,PathName,State FROM Win32_Service")) {
                        search.Options.ReturnImmediately=true;
                        search.Options.Rewindable=false;
                        search.Options.Timeout=TimeSpan.FromSeconds(8);
                        using(var found=search.Get())
                        foreach(ManagementBaseObject item in found)using(item) {
                            if(!Active||(scan!=null&&!scan.Step()))return;
                            try {
                                var row=Service(Util.Text(item["Name"]),Util.Text(item["DisplayName"]),
                                    Util.Text(item["StartMode"]),Util.Text(item["StartName"]),Util.Text(item["PathName"]),
                                    detailed?Util.Text(item["State"]):null);
                                Add(row);
                            } catch(Exception){gaps.Add("service");}
                        }
                    }
                } catch(Exception){gaps.Add("service");}
            }
        }
        internal static Row Service(string name,string display,string mode,string account,string command,string runtime=null)
        {
            Row row=runtime==null?new Row():new Detail{code=name,runtime=ServiceState(runtime)};
            row.name=String.IsNullOrEmpty(display)?name:display;
            row.kind="service";
            row.account=account;
            row.source=@"HKLM\SYSTEM\CurrentControlSet\Services\"+name;
            row.scope="service";
            row.state=mode=="Auto"?"auto":mode=="Manual"?"manual":mode=="Disabled"?"disabled":"unknown";
            Target(row,command,true);
            return row;
        }

        internal static List<Detail> ServiceEvidence(ScanControl scan,HashSet<string> gaps)
        {
            var read=new Reader(scan,new Owners(new List<AppEntry>(),false),true);
            read.Services();
            var rows=read.rows.OfType<Detail>().ToList();
            gaps.UnionWith(read.gaps);
            Dependencies(rows,scan,gaps);
            return rows;
        }

        internal static object Scan(ScanControl scan,bool detailed=false)
        {
            string account=DesktopAccount.Require();
            var warnings=new List<string>();
            if(scan!=null)scan.Begin("核对软件登记");
            var apps=Inventory.Scan(warnings,true,false,scan);
            bool complete=warnings.Count==0&&(scan==null||!scan.Cancelled);
            var read=new Reader(scan,new Owners(apps,complete),detailed);
            if(warnings.Count>0)read.gaps.Add("inventory");
            if(read.Active&&!detailed) {
                if(scan!=null)scan.Begin("读取启动登记和快捷方式");
                warnings.Clear();
                foreach(var entry in StartupStore.ReadEntries(warnings,scan,true)) {
                    if(!read.Active)break;
                    read.Add(FromEntry(entry));
                }
                if(warnings.Count>0)read.gaps.Add("run");
            }
            if(detailed&&read.Active) {
                if(scan!=null)scan.Begin("核对服务来源");
                read.Services();
                if(scan!=null)scan.Begin("读取服务依赖");
                Dependencies(read.rows.OfType<Detail>().ToList(),scan,read.gaps);
            }
            if(read.Active) {
                if(scan!=null)scan.Begin(detailed?"核对计划任务":"核对登录任务");
                read.Tasks();
            }
            if(read.Active&&!detailed) {
                if(scan!=null)scan.Begin("核对服务来源");
                read.Services();
            }
            DesktopAccount.Require(account);
            return new{items=read.rows.OrderBy(r=>r.kind=="service"?(detailed?0:2):r.kind=="task"?1:0)
                .ThenBy(r=>r.name,StringComparer.CurrentCultureIgnoreCase).ToArray(),gaps=read.gaps.ToArray()};
        }
    }
}
