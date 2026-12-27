using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;

namespace ClearSweep
{
    // Source review and archival are separate from ShellReview's narrow
    // invalid-verb removal list. No handler is loaded and no verb is invoked.
    internal sealed class ShellCatalog
    {
        const int MaxRows=4096, MaxClasses=16384, MaxBytes=1024*1024;
        static readonly StringComparer Names=StringComparer.OrdinalIgnoreCase;
        static readonly HashSet<string> Multi=new HashSet<string>(new[]{"ContextMenuHandlers","CopyHookHandlers",
            "DragDropHandlers","PropertySheetHandlers","ColumnHandlers"}, Names);
        static readonly HashSet<string> Single=new HashSet<string>(new[]{"DataHandler","DropHandler",
            "IconHandler","StorageHandler","PropertyHandler"}, Names);
        static readonly HashSet<string> SendTypes=new HashSet<string>(new[]{".lnk",".desklink",".zfsendtotarget",
            ".mapimail",".bluetooth",".mydocs"}, Names);
#if INVENTORY_FIXTURE
        internal static readonly string Classes=@"Software\ClearSweep.Test."+Guid.NewGuid().ToString("N")+@"\Classes";
        internal static string SendFolder,BackupFolder;
#else
        internal const string Classes=@"Software\Classes";
        static string SendFolder {get{return Environment.GetFolderPath(Environment.SpecialFolder.SendTo);}}
        static string BackupFolder {get{return Path.Combine(Util.DataRoot,"Backups","DesktopIntegration");}}
#endif
        internal sealed class Entry
        {
            public string name="",path="",kind="",scope="",target="",state="unknown",handler="",clsid="",
                ownerName="",ownerId="",proof="",evidence="",revision="",limit="";
            public bool canBackup;
            internal byte[] Bytes;
        }

        readonly ScanControl scan;
        readonly string wanted;
        readonly ScanExclusions exclusions;
        readonly StartupOrigins.Owners owners;
        readonly List<Entry> rows=new List<Entry>();
        readonly HashSet<string> gaps=new HashSet<string>();
        int classes;
        ShellCatalog(ScanControl scan, string wanted)
        {
            this.scan=scan;this.wanted=wanted;
            exclusions=ScanExclusions.Load();
            if(wanted==null) {
                if(scan!=null)scan.Begin("核对软件登记");
                var warnings=new List<string>();
                var apps=Inventory.Scan(warnings,true,false,scan);
                if(warnings.Count!=0)gaps.Add("inventory");
                owners=new StartupOrigins.Owners(apps,warnings.Count==0);
            }
        }

        bool Active
        {
            get {
                if((scan!=null&&scan.Cancelled)||(wanted!=null&&rows.Count!=0))return false;
                if(rows.Count<MaxRows&&classes<=MaxClasses)return true;
                gaps.Add("limit");
                return false;
            }
        }
        bool Wants(string path){return wanted==null||Names.Equals(wanted,path);}
        static string Read(RegistryKey key,string name)
        {
            return key==null?"":key.GetValue(name,null,RegistryValueOptions.DoNotExpandEnvironmentNames) as string??"";
        }
        internal static string Identifier(string value)
        {
            Guid id;return Guid.TryParseExact(value.Trim(),"B",out id)?id.ToString("B").ToUpperInvariant():"";
        }
        static string First(params string[] choices)
        {
            return choices.FirstOrDefault(value=>!String.IsNullOrWhiteSpace(value))??"";
        }

        // Distinguish verified absence from a disconnected drive, redirected
        // ancestor, unsupported target, or access denial.
        internal static string State(string path)
        {
            if(!Util.LocalPath(path)||path.IndexOf(':',2)>=0)return "unknown";
            try {
                var drive=new DriveInfo(Path.GetPathRoot(path));
                if(drive.DriveType!=DriveType.Fixed||!drive.IsReady)return "unknown";
                var parts=new Stack<string>();
                for(string p=path;p!=null;p=Path.GetDirectoryName(p))parts.Push(p);
                foreach(string part in parts) {
                    var attr=Util.AttributesOrMissing(part);
                    if(!attr.HasValue)return "missing";
                    if((attr.Value&FileAttributes.ReparsePoint)!=0)return "unknown";
                }
                return "present";
            } catch(Exception){return "unknown";}
        }
        void Attribute(Entry row,StartupOrigins.Row candidate)
        {
            row.target=candidate.target;
            if(row.target.Length>0) {
                row.state=State(row.target);
                if(exclusions.BlocksPath(row.target))row.limit="excluded";
            }
            if(owners!=null)owners.Match(candidate);
            row.ownerName=candidate.owner;row.ownerId=candidate.OwnerId;row.proof=candidate.proof;
            row.evidence=candidate.evidence;
        }
        static string Digest(byte[] bytes)
        {
            using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-","");
        }

        // Bound the exact subtree that may be exported. Include value kinds and
        // unexpanded values so a changed command cannot reuse an old review.
        static void WriteKey(BinaryWriter writer,RegistryKey key,int depth,ref int remaining)
        {
            if(depth>4||--remaining<0||key.ValueCount>128||key.SubKeyCount>48)
                throw new InvalidDataException();
            writer.Write(key.Name);
            string[] names=key.GetValueNames();
            writer.Write(names.Length);
            foreach(string name in names.OrderBy(n=>n,Names)) {
                writer.Write(name);
                var kind=key.GetValueKind(name);
                writer.Write((int)kind);
                object value=key.GetValue(name,null,RegistryValueOptions.DoNotExpandEnvironmentNames);
                if(value is string)writer.Write((string)value);
                else if(value is byte[]) {writer.Write(((byte[])value).Length);writer.Write((byte[])value);}
                else if(value is string[]) {
                    writer.Write(((string[])value).Length);
                    foreach(string s in (string[])value)writer.Write(s);
                }
                else if(value is int)writer.Write((int)value);
                else if(value is long)writer.Write((long)value);
                else throw new InvalidDataException();
                if(writer.BaseStream.Length>MaxBytes)throw new InvalidDataException();
            }
            string[] children=key.GetSubKeyNames();
            writer.Write(children.Length);
            foreach(string child in children.OrderBy(n=>n,Names))
                using(var sub=key.OpenSubKey(child)) {
                    if(sub==null)throw new IOException();
                    WriteKey(writer,sub,depth+1,ref remaining);
                }
        }
        void Finish(Entry row,RegistryKey key)
        {
            if(row.limit.Length==0)try {
                using(var stream=new MemoryStream())
                using(var writer=new BinaryWriter(stream,Encoding.Unicode)) {
                    writer.Write(row.kind);writer.Write(row.path);writer.Write(row.target);
                    writer.Write(row.clsid);writer.Write(row.state);
                    if(key!=null) {
                        int remaining=48;
                        WriteKey(writer,key,0,ref remaining);
                    } else writer.Write(row.Bytes);
                    writer.Flush();
                    row.revision=Digest(stream.ToArray());
                    row.canBackup=true;
                }
            } catch(Exception) {row.limit="size";}
            if(wanted==null)row.Bytes=null;
            rows.Add(row);
        }
        void SendTo()
        {
            string folder=SendFolder;
            if(String.IsNullOrEmpty(folder)||State(folder)!="present"){gaps.Add("send");return;}
            try {
                foreach(string path in Directory.EnumerateFiles(folder)) {
                    if(!Active||(scan!=null&&!scan.Step()))return;
                    if(!Wants(path)||Names.Equals(Path.GetFileName(path),"desktop.ini"))continue;
                    var row=new Entry{name=Path.GetFileName(path),path=path,scope="user",kind="send"};
                    try {
                        string ext=Path.GetExtension(path);
                        if(exclusions.BlocksPath(path))row.limit="excluded";
                        else if(!SendTypes.Contains(ext))row.limit="type";
                        else if(State(path)!="present")row.limit="unknown";
                        else {
                            using(var input=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read))
                            using(var binary=new BinaryReader(input)) {
                                if(input.Length>MaxBytes)row.limit="size";
                                else {
                                    row.Bytes=binary.ReadBytes((int)input.Length);
                                    if(row.Bytes.Length!=input.Length)throw new IOException();
                                    if(Names.Equals(ext,".lnk")) {
                                        var candidate=new StartupOrigins.Row();
                                        try {StartupOrigins.Target(candidate,Rescue.ShortcutTarget(path),false,true);}
                                        catch(Exception) {candidate.proof="unresolved";}
                                        Attribute(row,candidate);
                                    } else row.state="system";
                                }
                            }
                        }
                    } catch(Exception){row.limit="unknown";}
                    Finish(row,null);
                }
            } catch(Exception){gaps.Add("send");}
        }

        static string Server(string id)
        {
#if INVENTORY_FIXTURE
            using(var root=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry64))
            using(var clsid=root.OpenSubKey(Classes+@"\CLSID\"+id))
#else
            using(var clsid=Registry.ClassesRoot.OpenSubKey(@"CLSID\"+id))
#endif
                if(clsid!=null)using(var inproc=clsid.OpenSubKey("InprocServer32"))
                    return Read(inproc,"");
            return "";
        }

        void Registration(RegistryKey key,bool user,string handler)
        {
            if(key==null||!Wants(key.Name))return;
            string leaf=Path.GetFileName(key.Name);
            var row=new Entry{name=leaf,path=key.Name,kind=handler==""?"verb":"extension",scope=user?"user":"machine",
                handler=handler};
            if(key.Name.IndexOf('"')>=0||key.Name.Any(Char.IsControl))row.limit="unknown";
            else if(exclusions.BlocksKey(row.path))row.limit="excluded";
            if(row.limit!=""){Finish(row,key);return;}
            var candidate=new StartupOrigins.Row();
            bool disabled=false;
            if(handler=="") {
                string title=First(Read(key,"MUIVerb"),Read(key,""));
                if(title!=""&&!title.StartsWith("@")&&!title.Contains("%"))row.name=title;
                disabled=key.GetValueNames().Any(n=>Names.Equals(n,"LegacyDisable"));
                using(var command=key.OpenSubKey("command")) {
                    string delegateId=First(Read(key,"ExplorerCommandHandler"),Read(command,"DelegateExecute"));
                    row.clsid=Identifier(delegateId);
                    if(delegateId==""&&command!=null&&command.GetValue("DelegateExecute")==null)
                        StartupOrigins.Target(candidate,Read(command,""),true,user);
                    else candidate.proof="non-exec";
                }
            } else {
                row.clsid=First(Identifier(Read(key,"")),Identifier(leaf));
                if(row.clsid=="")candidate.proof="unresolved";
            }
            if(row.clsid!="") {
                string server=Server(row.clsid);
                // No COM activation or module loading. A missing in-process
                // value can also mean a different activation model.
                candidate=new StartupOrigins.Row();
                StartupOrigins.Target(candidate,server,false,user,true);
                if(Identifier(leaf)!=""&&candidate.target!="")row.name=Path.GetFileName(candidate.target);
            }
            if(candidate.target==""&&candidate.proof=="")candidate.proof="unresolved";
            Attribute(row,candidate);
            if(disabled)row.state="disabled";
            Finish(row,key);
        }

        void Children(RegistryKey parent,bool user,string handler)
        {
            if(parent==null)return;
            foreach(string child in parent.GetSubKeyNames()) {
                if(!Active)return;
                if(!Wants(parent.Name+@"\"+child))continue;
                try {
                    using(var key=parent.OpenSubKey(child))Registration(key,user,handler);
                } catch(Exception){gaps.Add("registry");}
            }
        }
        void Class(RegistryKey root,string relative,bool user)
        {
            if(!Active||++classes>MaxClasses||(scan!=null&&!scan.Step()))return;
            if(wanted!=null&&!Util.Under(wanted,root.Name+@"\"+relative))return;
            try {
                using(var verbs=root.OpenSubKey(relative+@"\shell"))Children(verbs,user,"");
                using(var extensions=root.OpenSubKey(relative+@"\shellex")) {
                    if(extensions==null)return;
                    foreach(string type in extensions.GetSubKeyNames()) {
                        if(!Active)return;
                        using(var key=extensions.OpenSubKey(type)) {
                            if(Multi.Contains(type))Children(key,user,type);
                            else if(Single.Contains(type)||Identifier(type)!="")Registration(key,user,type);
                        }
                    }
                }
            } catch(Exception){gaps.Add("registry");}
        }
        void RegistryEntries()
        {
            foreach(var hive in new[]{RegistryHive.CurrentUser,RegistryHive.LocalMachine}) {
                if(!Active)return;
                bool user=hive==RegistryHive.CurrentUser;
#if INVENTORY_FIXTURE
                if(!user)continue;
#endif
                try {
                    using(var root=RegistryKey.OpenBaseKey(hive,RegistryView.Registry64))
                    using(var classesKey=root.OpenSubKey(Classes)) {
                        if(classesKey==null)continue;
                        foreach(string name in classesKey.GetSubKeyNames()) {
                            if(!Active)return;
                            Class(classesKey,name,user);
                            if(Names.Equals(name,"SystemFileAssociations")||Names.Equals(name,"Applications")) {
                                using(var nested=classesKey.OpenSubKey(name))if(nested!=null)
                                foreach(string child in nested.GetSubKeyNames()) {
                                    if(!Active)return;
                                    Class(classesKey,name+@"\"+child,user);
                                }
                            }
                        }
                        Class(classesKey,@"Directory\Background",user);
                        Class(classesKey,@"LibraryFolder\Background",user);
#if !INVENTORY_FIXTURE
                        using(var overlays=root.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Explorer\ShellIconOverlayIdentifiers"))
                            Children(overlays,user,"ShellIconOverlayIdentifiers");
#endif
                    }
                } catch(Exception){gaps.Add("registry");}
            }
        }
        void Collect()
        {
            if(Active&&(wanted==null||Util.LocalPath(wanted))) {
                if(scan!=null)scan.Begin("核对发送到目录");
                SendTo();
            }
            if(Active&&(wanted==null||!Util.LocalPath(wanted))) {
                if(scan!=null)scan.Begin("核对右键菜单和外壳扩展");
                RegistryEntries();
            }
        }
        internal static object Scan(ScanControl control)
        {
            string[] missing;
            Entry[] items=CollectRows(control,out missing);
            return new {items,gaps=missing};
        }
        internal static Entry[] CollectRows(ScanControl control,out string[] missing)
        {
            string account=DesktopAccount.Require();
            var data=new ShellCatalog(control,null);
            data.Collect();
            DesktopAccount.Require(account);
            missing=data.gaps.ToArray();
            return data.rows.OrderBy(e=>e.kind=="send"?0:e.state=="missing"?1:2)
                .ThenBy(e=>e.name,StringComparer.CurrentCultureIgnoreCase).ToArray();
        }
        internal static Entry Verify(string path,string revision)
        {
            if(String.IsNullOrWhiteSpace(path)||String.IsNullOrEmpty(revision))throw new IOException("请重新核对桌面集成。");
            var data=new ShellCatalog(null,path);
            data.Collect();
            var row=data.rows.SingleOrDefault();
            if(row==null||!row.canBackup||row.path!=path||row.revision!=revision)
                throw new IOException("来源已变化或不允许备份，请重新扫描。");
            return row;
        }

        static byte[] Export(Entry row,string folder)
        {
            if(row.kind=="send")return row.Bytes;
            string temporary=Path.Combine(folder,Guid.NewGuid().ToString("N")+".tmp");
            try {
                string args="export "+Util.Quote(row.path)+" "+Util.Quote(temporary)+" /reg:64";
                using(var reg=Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"reg.exe"),args)
                    {UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true})) {
                    if(!reg.WaitForExit(12000)||reg.ExitCode!=0)throw new IOException("无法导出选中的登记。");
                }
                var file=new FileInfo(temporary);
                if(!file.Exists||file.Length<=0||file.Length>MaxBytes*8||State(temporary)!="present")
                    throw new IOException("未能核对导出的登记。");
                return File.ReadAllBytes(temporary);
            } finally {if(File.Exists(temporary))File.Delete(temporary);}
        }
        static void Add(ZipArchive zip,string leaf,byte[] bytes)
        {
            using(var output=zip.CreateEntry(leaf).Open())output.Write(bytes,0,bytes.Length);
        }
        internal static string Backup(string path,string revision)
        {
            string account=DesktopAccount.Require();
            var row=Verify(path,revision);
            string folder=BackupFolder;
            if(String.IsNullOrEmpty(folder)||State(folder)=="unknown")throw new IOException("无法核对桌面集成备份目录。");
            Directory.CreateDirectory(folder);
            if(State(folder)!="present")throw new IOException("无法核对桌面集成备份目录。");
            string directoryId=ReviewSnapshot.DirectoryIdentity(folder);
            if(directoryId=="")throw new IOException("无法核对桌面集成备份目录。");
            byte[] bytes=Export(row,folder);
            string leaf=row.kind=="send"?Path.GetFileName(path):"registration.reg";
            string id=Guid.NewGuid().ToString("N");
            string temporary=Path.Combine(folder,id+".tmp");
            string archive=Path.Combine(folder,"Shell-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+"-"+id+".zip");
            var manifest=new {format=1,source=row.path,kind=row.kind,payload=leaf,sha256=Digest(bytes),
                savedUtc=DateTime.UtcNow.ToString("o",System.Globalization.CultureInfo.InvariantCulture)};
            bool created=false;
            try {
                using(var file=new FileStream(temporary,FileMode.CreateNew,FileAccess.Write,FileShare.None)) {
                    created=true;
                    using(var zip=new ZipArchive(file,ZipArchiveMode.Create,false,Encoding.UTF8)) {
                        Add(zip,leaf,bytes);
                        Add(zip,"source.json",Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(manifest)));
                    }
                }
                Func<string> commit=()=>{
                    Verify(path,revision);
                    DesktopAccount.Require(account);
                    if(State(folder)!="present"||ReviewSnapshot.DirectoryIdentity(folder)!=directoryId)
                        throw new IOException("备份目录已变化。");
                    File.Move(temporary,archive);
                    return archive;
                };
                return row.kind=="send"?ScanExclusions.ProtectPath(row.path,commit):ScanExclusions.ProtectKey(row.path,commit);
            } finally {if(created&&File.Exists(temporary))File.Delete(temporary);}
        }
    }
}
