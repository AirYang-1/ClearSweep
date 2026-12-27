using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;

namespace ClearSweep
{
    // This projection has no Candidate, command, backup token or removal capability.
    internal sealed class AdvancedEvidence
    {
        const int Limit=1024, ClassLimit=32768, RefLimit=48;
        static readonly StringComparer Equal=StringComparer.OrdinalIgnoreCase;
        internal sealed class Entry
        {
            public string kind="",role="",name="",source="",target="",view="",status="unknown",use="registered",start="";
            public bool shared,partial;
            public string[] references=new string[0],needs=new string[0];
        }
        internal sealed class Report
        {
            public string origin="unknown", installer="none";
            public Entry[] items=new Entry[0];
            public string[] gaps=new string[0];
        }

        readonly Report report=new Report();
        readonly HashSet<string> gaps=new HashSet<string>();
        readonly Dictionary<string,Entry> rows=new Dictionary<string,Entry>(Equal);
        readonly ScanExclusions rules;
        readonly ScanControl scan;
        readonly List<AppEntry> all;
        readonly string account;
        string folder="";
        bool shared;
        StartupOrigins.Owners componentOwners;
        internal AdvancedEvidence(ScanControl scan,List<AppEntry> all,string account)
        {
            this.scan=scan;this.all=all;this.account=account;
            rules=ScanExclusions.Load();
        }
        bool Active
        {
            get {
                if(scan!=null&&scan.Cancelled)return false;
                if(rows.Count<Limit)return true;
                gaps.Add("limit");
                return false;
            }
        }
        bool Step(){return Active&&(scan==null||scan.Step());}

        internal static Report Scan(AppEntry requested,List<AppEntry> all,ScanControl scan)
        {
            string sid=DesktopAccount.Require();
            var query=new AdvancedEvidence(scan,all,sid);
            var current=query.Resolve(requested);
            if(current!=null&&query.Active)query.Collect(current);
            DesktopAccount.Require(sid);
            return query.Finish();
        }
        static bool Same(AppEntry a,AppEntry b)
        {
            return Equal.Equals(a.Id,b.Id)&&a.Name==b.Name&&a.Publisher==b.Publisher&&a.Version==b.Version&&
                Equal.Equals(Util.Full(a.Location),Util.Full(b.Location))&&a.Command==b.Command;
        }
        internal AppEntry Resolve(AppEntry requested)
        {
            if(!Active)return null;
            if(requested==null) {gaps.Add("inventory");return null;}
            if(!AllowedKey(requested.NativeKey))return null;
            var live=all.Where(a=>Equal.Equals(requested.Id,a.Id)).Take(2).ToArray();
            AppEntry current=null;
            if(live.Length==1&&Same(live[0],requested)&&!String.IsNullOrEmpty(requested.RegistryRevision)&&
               requested.RegistryRevision==live[0].RegistryRevision) {
                current=live[0];
                report.origin="live";
            } else if(live.Length==0) {
                var records=new Maintenance.HistoryIndex(scan).ById[requested.Id].Take(2).ToArray();
                if(records.Length==1&&Same(records[0].ToApp(),requested)) {
                    current=records[0].ToApp();
                    report.origin="history";
                } else if(!String.IsNullOrEmpty(requested.MsiReceipt)&&!String.IsNullOrEmpty(requested.MsiProduct)
                          &&MsiDiagnostics.ReviewBlock(requested,requested.Location)=="") {
                    current=requested;
                    report.origin="receipt";
                }
            }
            if(!Active)return null;
            if(current==null) {gaps.Add("changed");return null;}
            try {
                if(Util.LocalPath(current.Location)&&Cleanup.AllowedPath(current.Location)
                    &&new DriveInfo(Path.GetPathRoot(current.Location)).DriveType==DriveType.Fixed) {
                    string path=Util.Full(current.Location);
                    if(rules.SkipsSearchPath(path))gaps.Add("excluded");
                    else {
                        shared=Cleanup.Shared(path,current,all)||new Maintenance.HistoryIndex(scan).OwnershipConflict(path,current.Id)!="";
                        folder=path;
                    }
                }
            } catch(Exception){gaps.Add("folder");}
            if(folder=="")gaps.Add("folder");
            return current;
        }
        internal Report Finish()
        {
            foreach(var group in rows.Values.Where(r=>r.target.Length!=0).GroupBy(r=>r.target,Equal))
                if(group.Skip(1).Any())foreach(var row in group)row.shared=true;
            report.items=rows.Values.OrderBy(r=>r.kind).ThenBy(r=>r.name,Equal).ThenBy(r=>r.source,Equal).ToArray();
            report.gaps=gaps.OrderBy(k=>k).ToArray();
            return report;
        }
        void Collect(AppEntry app)
        {
            if(folder!=""&&Active) {
                if(scan!=null)scan.Begin("读取服务依赖");
                Services(StartupOrigins.ServiceEvidence(scan,gaps));
                if(scan!=null)scan.Begin("核对 COM 与文件关联");
                Classes();
            }
            if(Active&&!String.IsNullOrEmpty(app.MsiProduct)) {
                if(scan!=null)scan.Begin("核对 MSI 组件引用");
                try{Installer(app);}catch(Exception){gaps.Add("msi");}
            }
        }

        bool AllowedKey(string path)
        {
            try {if(!rules.BlocksKey(path))return true;}
            catch(ArgumentException){}
            gaps.Add("excluded");
            return false;
        }
        bool InFolder(string path)
        {
            if(folder.Length==0||String.IsNullOrEmpty(path)||!Util.Under(path,folder)||Equal.Equals(path,folder))return false;
            if(rules.BlocksPath(path)){gaps.Add("excluded");return false;}
            return true;
        }
        internal void Add(Entry row,IEnumerable<string> refs=null,IEnumerable<string> needs=null)
        {
            if(!Active)return;
            string key=String.Join("\0",row.kind,row.role,row.source,row.target,row.name,row.use);
            Entry existing;
            if(rows.TryGetValue(key,out existing)) {
                if(existing.view!=row.view)existing.view="both";
                existing.shared|=row.shared;
                existing.partial|=row.partial;
                row=existing;
            } else {
                if(row.target.Length!=0)row.status=ShellCatalog.State(row.target);
                if(row.kind!="msi"&&shared)row.shared=true;
                rows.Add(key,row);
            }
            row.references=Merge(row,row.references,refs);
            row.needs=Merge(row,row.needs,needs);
            if(row.references.Length>1||row.kind=="service"&&row.references.Length>0)row.shared=true;
        }
        static string[] Merge(Entry row,string[] current,IEnumerable<string> extra)
        {
            if(extra==null)return current;
            var names=current.Concat(extra).Where(x=>!String.IsNullOrEmpty(x)).Distinct(Equal).Take(RefLimit+1).ToArray();
            if(names.Length>RefLimit)row.partial=true;
            return names.Take(RefLimit).OrderBy(x=>x,Equal).ToArray();
        }

        internal void Services(List<StartupOrigins.Detail> services)
        {
            var excluded=new HashSet<string>(Equal);
            foreach(var service in services)if(!AllowedKey(service.source))excluded.Add(service.code);
            foreach(var s in services) {
                if(!Step())return;
                if(excluded.Contains(s.code))continue;
                if(InFolder(s.target))Service(s,s.target,s.source,"binary",excluded);
#if !INVENTORY_FIXTURE
                try {
                    string source=s.source+@"\Parameters";
                    if(!AllowedKey(source))continue;
                    using(var key=Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\"+s.code+@"\Parameters")) {
                        string library=Program(Read(key,"ServiceDll"),false,false);
                        if(InFolder(library))Service(s,library,source,"library",excluded);
                    }
                } catch(Exception){gaps.Add("parameters");}
#endif
            }
        }
        void Service(StartupOrigins.Detail s,string path,string source,string role,HashSet<string> excluded)
        {
            Add(new Entry{kind="service",role=role,name=s.code,source=source,target=path,use=s.runtime,start=s.state,
                partial=!s.complete||s.requires.Any(excluded.Contains)||s.requiredBy.Any(excluded.Contains)},
                s.requiredBy.Where(n=>!excluded.Contains(n)),s.requires.Where(n=>!excluded.Contains(n)).Concat(s.groups.Select(g=>"+"+g)));
        }
        static string Read(RegistryKey key,string name)
        {
            return key==null?"":key.GetValue(name,null,RegistryValueOptions.DoNotExpandEnvironmentNames) as string??"";
        }
        static string Program(string value,bool command,bool user)
        {
            var path=new StartupOrigins.Row();
            StartupOrigins.Target(path,value,command,user,true);
            return path.proof==""?path.target:"";
        }
        static bool Leaf(string name)
        {
            return name.Length>0&&name.Length<=255&&name!="."&&name!=".."&&!name.Contains("\\")&&!name.Any(Char.IsControl);
        }

        sealed class References
        {
            internal readonly Dictionary<string,HashSet<string>> ids=new Dictionary<string,HashSet<string>>(Equal);
            internal readonly Dictionary<string,HashSet<string>> apps=new Dictionary<string,HashSet<string>>(Equal);
            internal void Link(string id,string source)
            {
                id=ShellCatalog.Identifier(id);
                if(id!="")Insert(ids,id,source);
            }
            internal void Assoc(string prog,string extension)
            {
                if(Leaf(prog))Insert(apps,prog,extension);
            }
            static void Insert(Dictionary<string,HashSet<string>> map,string key,string value)
            {
                HashSet<string> set;
                if(!map.TryGetValue(key,out set))map[key]=set=new HashSet<string>(Equal);
                set.Add(value);
            }
        }
        void Roots(RegistryView view,Action<RegistryKey,bool> callback)
        {
            foreach(var hive in new[]{RegistryHive.CurrentUser,RegistryHive.LocalMachine}) {
                if(!Active)return;
#if INVENTORY_FIXTURE
                if(hive==RegistryHive.LocalMachine)continue;
#endif
                try {
                    using(var root=RegistryKey.OpenBaseKey(hive,view))
                    using(var classes=root.OpenSubKey(ShellCatalog.Classes)) {
                        if(classes!=null&&!rules.SkipsSearchKey(classes.Name))callback(classes,hive==RegistryHive.CurrentUser);
                        else if(classes!=null)gaps.Add("excluded");
                    }
                } catch(Exception){gaps.Add("classes");}
            }
        }
        void ShellLinks(RegistryKey classes,string name,References refs)
        {
            string part=name+@"\shellex";
            using(var handlers=classes.OpenSubKey(part)) {
                if(handlers==null)return;
                foreach(string type in handlers.GetSubKeyNames()) {
                    if(!Step())return;
                    using(var entry=handlers.OpenSubKey(type)) {
                        if(entry==null||rules.SkipsSearchKey(entry.Name))continue;
                        if(AllowedKey(entry.Name))refs.Link(Read(entry,""),entry.Name);
                        foreach(string child in entry.GetSubKeyNames()) {
                            if(!Step())return;
                            using(var handler=entry.OpenSubKey(child)) {
                                if(handler==null||!AllowedKey(handler.Name))continue;
                                string value=ShellCatalog.Identifier(Read(handler,""));
                                refs.Link(value==""?child:value,handler.Name);
                            }
                        }
                    }
                }
            }
        }
        void FileTypes(RegistryKey classes,References refs)
        {
            int count=0;
            foreach(string name in classes.GetSubKeyNames()) {
                if(!Step())return;
                if(++count>ClassLimit){gaps.Add("limit");return;}
                if(!Leaf(name))continue;
                if(rules.SkipsSearchKey(classes.Name+@"\"+name)){gaps.Add("excluded");continue;}
                try {
                    if(name.StartsWith(".",StringComparison.Ordinal)) {
                        using(var ext=classes.OpenSubKey(name)) {
                            if(ext==null||!AllowedKey(ext.Name))continue;
                            refs.Assoc(name,ext.Name);
                            refs.Assoc(Read(ext,""),ext.Name);
                            using(var open=ext.OpenSubKey("OpenWithProgids"))
                                if(open!=null)foreach(string id in open.GetValueNames())refs.Assoc(id,ext.Name);
                        }
                    }
                    ShellLinks(classes,name,refs);
                } catch(Exception){gaps.Add("classes");}
            }
            ShellLinks(classes,@"Directory\Background",refs);
        }
        void Commands(RegistryKey classes,bool user,References refs,string view)
        {
            foreach(var pair in refs.apps) {
                if(!Step())return;
                try {
                    string part=pair.Key+@"\shell\open\command";
                    if(!AllowedKey(classes.Name+@"\"+part))continue;
                    using(var cmd=classes.OpenSubKey(part)) {
                        if(cmd==null)continue;
                        string id=Read(cmd,"DelegateExecute");
                        if(id!=""){refs.Link(id,cmd.Name);continue;}
                        var target=Program(Read(cmd,""),true,user);
                        if(!InFolder(target))continue;
                        Add(new Entry{kind="association",role="open",name=pair.Key,source=cmd.Name,
                            target=target,view=view},pair.Value);
                    }
                } catch(Exception){gaps.Add("association");}
            }
        }
        void Servers(RegistryKey classes,bool user,References refs,string view)
        {
            using(var ids=classes.OpenSubKey("CLSID")) {
                if(ids==null)return;
                if(rules.SkipsSearchKey(ids.Name)){gaps.Add("excluded");return;}
                int count=0;
                foreach(string id in ids.GetSubKeyNames()) {
                    if(!Step())return;
                    if(++count>ClassLimit){gaps.Add("limit");return;}
                    if(ShellCatalog.Identifier(id)=="")continue;
                    foreach(string role in new[]{"InprocServer32","LocalServer32"}) {
                        try {
                            string part=id+@"\"+role;
                            if(!AllowedKey(ids.Name+@"\"+part))continue;
                            using(var entry=ids.OpenSubKey(part)) {
                                if(entry==null)continue;
                                bool local=role=="LocalServer32";
                                string value=local?Read(entry,"ServerExecutable"):"";
                                string program=value.Length==0?Read(entry,""):value;
                                string path=Program(program,local&&value.Length==0,user);
                                if(!InFolder(path))continue;
                                HashSet<string> links;
                                refs.ids.TryGetValue(ShellCatalog.Identifier(id),out links);
                                Add(new Entry{kind="com",role=local?"local":"inproc",name=id,source=entry.Name,
                                    target=path,view=view},links);
                            }
                        } catch(Exception){gaps.Add("com");}
                    }
                }
            }
        }
        internal void Classes()
        {
            foreach(var view in new[]{RegistryView.Registry64,RegistryView.Registry32}) {
                if(!Active)return;
                var refs=new References();
                string label=view==RegistryView.Registry64?"64":"32";
                Roots(view,(root,user)=>FileTypes(root,refs));
                Roots(view,(root,user)=>Commands(root,user,refs,label));
                Roots(view,(root,user)=>Servers(root,user,refs,label));
            }
        }

        [DllImport("msi.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
        static extern uint MsiEnumComponentsW(uint index,StringBuilder code);
        [DllImport("msi.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
        static extern uint MsiEnumClientsW(string component,uint index,StringBuilder code);
        [DllImport("msi.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
        static extern int MsiGetComponentPathW(string product,string component,StringBuilder path,ref uint length);

        internal void Component(string product,string component,string path,int state,List<string> clients,bool partial)
        {
            if(!clients.Contains(product,Equal))return;
            string target="";
            if(Util.LocalPath(path)) {
                target=Util.Full(path);
                if(rules.BlocksPath(target)){gaps.Add("excluded");return;}
            }
            var others=clients.Where(code=>!Equal.Equals(code,product)).ToArray();
            // An MSI product can have thousands of components. Resolve the other
            // owners once, without parsing every uninstall command for every file.
            bool common=others.Length>0;
            if(!common&&target!="") {
                if(folder!=""&&Util.Under(target,folder))common=shared;
                else {
                    if(componentOwners==null)
                        componentOwners=new StartupOrigins.Owners(all.Where(a=>!Equal.Equals(a.MsiProduct,product)),true);
                    var probe=new StartupOrigins.Row{target=target};
                    componentOwners.Match(probe);
                    common=probe.proof!="none";
                }
            }
            Add(new Entry{kind="msi",role="component",source=product,name=component,target=target,
                use=state==3?"installed":state==4?"source":state==2?"absent":"unknown",
                shared=common,partial=partial},others);
        }
        void Installer(AppEntry app)
        {
            string product=app.MsiProduct;
            report.installer="unverified";
            if(report.origin=="receipt")report.installer="removed";
            else {
                var instance=MsiDiagnostics.Read(app,account);
                if(instance.State=="已安装"&&instance.Product==product&&
                    (instance.Context==4||instance.Sid==account))report.installer="installed";
            }
            Add(new Entry{kind="msi",role="product",source=app.NativeKey,name=product,view=app.View==RegistryView.Registry32?"32":"64",
                use=report.installer=="unverified"?"unknown":report.installer});
            if(report.installer!="installed"){if(report.installer=="unverified")gaps.Add("msi");return;}
            var clock=Stopwatch.StartNew();
            var component=new StringBuilder(39);
            var client=new StringBuilder(39);
            for(uint index=0;Step();index++) {
                if(index>=100000||clock.ElapsedMilliseconds>=8000){gaps.Add("msi-limit");break;}
                component.Clear();
                uint error=MsiEnumComponentsW(index,component);
                if(error==259)break;
                if(error!=0){gaps.Add("msi");break;}
                string id=component.ToString();
                var clients=new List<string>();
                bool partial=false;
                for(uint n=0;n<64;n++) {
                    if(!Active)return;
                    client.Clear();
                    uint result=MsiEnumClientsW(id,n,client);
                    if(result==259)break;
                    if(result!=0){partial=true;break;}
                    clients.Add(client.ToString());
                    if(n==63)partial=true;
                }
                if(partial)gaps.Add("msi");
                if(!clients.Contains(product,Equal))continue;
                var buffer=new StringBuilder(32768);
                uint size=(uint)buffer.Capacity;
                int state=MsiGetComponentPathW(product,id,buffer,ref size);
                Component(product,id,state>0?buffer.ToString():"",state,clients,partial);
                if(rows.Count>=Limit){gaps.Add("msi-limit");return;}
            }
        }
    }
}
