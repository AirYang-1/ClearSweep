using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Win32;

namespace ClearSweep
{
    // Three static, single-selection verbs. Neither a registry destination nor a
    // command line can be supplied through the engine's JSON interface.
    internal sealed class ExplorerMenu
    {
        const string Verb="ClearSweep.Locate";
        const string Owner="ClearSweep.Locate.1";
        const string Changed="资源管理器菜单已变化。请重新核对后再操作。";
        const string Error="无法核对资源管理器菜单。请刷新检查登记状态。";
        const string Unsupported="请从本机固定磁盘上的 ClearSweep EXE 管理右键入口。";
        static readonly string[] Types={@"SystemFileAssociations\.exe",@"SystemFileAssociations\.lnk","Directory"};
        static readonly string[] Kinds={"exe","lnk","directory"};
        static readonly Dictionary<string,string> Captions=new Dictionary<string,string>{
            {"zh-CN","用 ClearSweep 定位软件"},{"zh-TW","用 ClearSweep 定位軟體"},
            {"en-US","Locate app in ClearSweep"},{"ja-JP","ClearSweep でアプリを特定"}
        };
        static readonly IntPtr User=new IntPtr(unchecked((int)0x80000001));
        readonly IntPtr machine;
        readonly string root, machineRoot, account, target, caption;
        [DllImport("shell32.dll")] static extern void SHChangeNotify(int change,uint flags,IntPtr first,IntPtr second);

        internal sealed class Row {
            public string kind, state, key, command, label;
            internal int parents;
        }
        internal sealed class Report {
            public string account, target, command, caption, revision;
            public Row[] rows;
        }

        static string Command(string exe) {return "\""+exe+"\" --locate \"%1\"";}
        static bool SafePath(string path) {
            return !String.IsNullOrEmpty(path)&&path.Length<260&&path.Length>3&&path[1]==':'&&path[2]=='\\'
                &&((path[0]>='a'&&path[0]<='z')||(path[0]>='A'&&path[0]<='Z'))&&path.IndexOf(':',2)<0
                &&path.IndexOfAny(new[]{'"','%','/','<','>','|','?','*'})<0&&!path.Any(Char.IsControl)
                &&path.EndsWith(".exe",StringComparison.OrdinalIgnoreCase)
                &&path.Substring(3).Split('\\').All(p=>p.Length!=0&&!p.EndsWith(" ")&&!p.EndsWith("."));
        }
#if INVENTORY_FIXTURE
        internal ExplorerMenu(string sid,string exe,string language,string fixture):this(sid,exe,language) {
            if(!System.Text.RegularExpressions.Regex.IsMatch(fixture,@"^Software\\ClearSweepMenuTest-[0-9a-f]{32}$"))
                throw new ArgumentException();
            machine=User;root=fixture+@"\User";machineRoot=fixture+@"\Machine";
        }
        internal static Report LivePreview() {
            return new ExplorerMenu(DesktopAccount.Require(),@"C:\Example\ClearSweep.exe","zh-CN").Run("explorer-menu","");
        }
#endif
        ExplorerMenu(string sid,string exe,string language)
        {
            machine=new IntPtr(unchecked((int)0x80000002));
            root=machineRoot=@"Software\Classes";
            if(String.IsNullOrEmpty(sid)||!SafePath(exe)||!Captions.ContainsKey(language))throw new IOException(Unsupported);
            account=sid;target=exe;caption=Captions[language];
        }
#if !INVENTORY_FIXTURE
        internal static Report Execute(string action,string sid,string language,string revision) {
            var menu=new ExplorerMenu(sid,MachineActions.HostPath(),language);
            Report report=menu.Run(action,revision);
            if(action!="explorer-menu")SHChangeNotify(0x08000000,0,IntPtr.Zero,IntPtr.Zero);
            return report;
        }
#endif

        static string Text(RegistryKey key,string name) {
            var value=key.GetValue(name,null,RegistryValueOptions.DoNotExpandEnvironmentNames) as string;
            return value!=null&&key.GetValueKind(name)==RegistryValueKind.String?value:null;
        }
        static string[] Parents(int i) {
            string type=Types[i];
            return i==2?new[]{type,type+@"\shell"}:new[]{"SystemFileAssociations",type,type+@"\shell"};
        }
        static string Relative(int i){return Types[i]+@"\shell\"+Verb;}
        static string Digest(string data) {
            using(var hash=SHA256.Create())
                return BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(data))).Replace("-","").ToLowerInvariant();
        }
        string Marker(int i,string exe,string label,int mask) {
            return Owner+"|"+Digest(account+"\n"+Relative(i)+"\n"+Command(exe)+"\n"+label+"\n"+mask);
        }
        static bool Reachable(RegistryTransaction tx,IntPtr hive,string prefix,int index) {
            foreach(string p in Parents(index))
                using(var parent=tx.Open(hive,prefix+@"\"+p))if(parent==null)return false;
            return true;
        }
        Row Inspect(RegistryTransaction tx,int i) {
            string relative=Relative(i);
            var row=new Row{kind=Kinds[i],key=@"HKCU\Software\Classes\"+relative,state="conflict",command="",label=""};
            bool shadow=false;
            if(Reachable(tx,machine,machineRoot,i))
                using(var other=tx.Open(machine,machineRoot+@"\"+relative))shadow=other!=null;
            string path=root+@"\"+relative;
            using(var key=Reachable(tx,User,root,i)?tx.Open(User,path):null) {
                if(key==null) {if(!shadow)row.state="off";return row;}
                if(key.ValueCount!=6||key.SubKeyCount!=1||Text(key,"MultiSelectModel")!="Single"||
                   Text(key,"NeverDefault")!="")return row;
                string label=Text(key,"MUIVerb"),icon=Text(key,"Icon");
                if(!Captions.ContainsValue(label)||icon==null||icon.Length<5||!icon.StartsWith("\"")||!icon.EndsWith("\",0"))return row;
                string exe=icon.Substring(1,icon.Length-4);
                int mask;
                if(!SafePath(exe)||!Int32.TryParse(Text(key,"CreatedParents"),out mask)||mask<0||
                   mask>=(1<<Parents(i).Length)||mask.ToString()!=Text(key,"CreatedParents")||
                   Text(key,"ClearSweepOwner")!=Marker(i,exe,label,mask))return row;
                using(var command=tx.Open(User,path+@"\command")) {
                    if(command==null||command.SubKeyCount!=0||command.ValueCount!=1||Text(command,"")!=Command(exe))return row;
                }
                row.parents=mask;row.command=Command(exe);row.label=label;
                row.state=shadow?"overlap":String.Equals(exe,target,StringComparison.OrdinalIgnoreCase)?"active":"moved";
                return row;
            }
        }
        Report Snapshot(RegistryTransaction tx) {
            using(var baseKey=tx.Open(User,root,account))if(baseKey==null)throw new IOException(Error);
            var rows=Enumerable.Range(0,3).Select(i=>Inspect(tx,i)).ToArray();
            string data=account+"\n"+target+"\n"+caption+"\n"+String.Join("\n",rows.Select(r=>
                r.kind+"\n"+r.state+"\n"+r.command+"\n"+r.label+"\n"+r.parents));
            return new Report{account=account,target=target,command=Command(target),caption=caption,rows=rows,revision=Digest(data)};
        }

        void Enable(RegistryTransaction tx,int i) {
            int mask=0,bit=1;
            foreach(var parent in Parents(i)) {
                string name=root+@"\"+parent;
                using(var existing=tx.Open(User,name))if(existing==null) {
                    using(tx.Create(name))mask|=bit;
                }
                bit*=2;
            }
            string path=root+@"\"+Relative(i);
            using(var key=tx.Create(path)) {
                key.SetValue("MUIVerb",caption);key.SetValue("MultiSelectModel","Single");
                key.SetValue("Icon","\""+target+"\",0");key.SetValue("NeverDefault","");
                key.SetValue("ClearSweepOwner",Marker(i,target,caption,mask));key.SetValue("CreatedParents",mask.ToString());
            }
            using(var command=tx.Create(path+@"\command"))command.SetValue("",Command(target));
        }
        void Disable(RegistryTransaction tx,Row[] rows) {
            var parents=new HashSet<string>();
            for(int i=0;i<rows.Length;i++) {
                if(rows[i].command=="")continue;
                string path=root+@"\"+Relative(i);
                tx.Delete(path+@"\command");
                tx.Delete(path);
                string[] names=Parents(i);
                for(int j=0;j<names.Length;j++)
                    if((rows[i].parents&(1<<j))!=0)parents.Add(root+@"\"+names[j]);
            }
            foreach(var name in parents.OrderByDescending(s=>s.Length)) {
                using(var key=tx.Open(User,name))if(key==null||key.SubKeyCount!=0||key.ValueCount!=0)continue;
                tx.Delete(name);
            }
        }
#if INVENTORY_FIXTURE
        internal Action BeforeCommit,AfterFirst;
#endif
        internal Report Run(string action,string revision) {
            using(var tx=new RegistryTransaction()) {
                var state=Snapshot(tx);
                if(action=="explorer-menu")return state;
                if(revision!=state.revision)throw new IOException(Changed);
                bool enable=action=="enable-menu";
                if(enable&&state.rows.All(row=>row.state=="off")) {
                    for(int i=0;i<3;i++) {
                        Enable(tx,i);
#if INVENTORY_FIXTURE
                        if(i==0&&AfterFirst!=null)AfterFirst();
#endif
                    }
                } else if(action=="disable-menu"&&state.rows.Any(row=>row.command!="")) {
                    Disable(tx,state.rows);
                } else throw new IOException(Changed);
                var written=Snapshot(tx);
                if(enable?written.rows.Any(r=>r.state!="active"):written.rows.Any(r=>r.command!=""))throw new IOException(Changed);
#if INVENTORY_FIXTURE
                if(BeforeCommit!=null)BeforeCommit();
#else
                DesktopAccount.Require(account);
#endif
                tx.Commit();
                using(var check=new RegistryTransaction()){
                    var actual=Snapshot(check);
                    if(actual.revision!=written.revision)throw new IOException(Error);
                    return actual;
                }
            }
        }
    }
}
