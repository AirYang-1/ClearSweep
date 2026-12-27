using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace ClearSweep
{
    // The only writable leaves are an orphan App Paths entry or the lone
    // DefaultIcon of an otherwise empty per-user Applications registration.
    // Commands are never invoked and association choices are never edited.
    internal static class BrokenReferences
    {
        internal const string Icon="应用图标登记", Command="打开方式登记", AppPath="App Paths";
        const string Apps=@"Software\Classes\Applications", IconLeaf=@"\DefaultIcon", Verb=@"\shell\open\command";
        const string Changed="登记、目标或关联状态已变化，请重新扫描。";
        const string Limited="部分程序引用无法完整核对，结果仅供查看。";
        const int MaxEntries=8192;
        static readonly IntPtr User=new IntPtr(unchecked((int)0x80000001)),Machine=new IntPtr(unchecked((int)0x80000002));
        static readonly StringComparer Equal=StringComparer.OrdinalIgnoreCase;
        static readonly RegistryView Native=RegistryView.Registry64;
        static readonly string[] Types={AppPath,Icon,Command};

        internal static bool Name(string name) {
            return !String.IsNullOrWhiteSpace(name)&&name.Length>4&&name.Length<=180&&name.Trim()==name&&
                name.EndsWith(".exe",StringComparison.OrdinalIgnoreCase)&&name.IndexOfAny(Path.GetInvalidFileNameChars())<0&&
                !name.Any(c=>c=='['||c==']'||Char.IsControl(c)||Char.GetUnicodeCategory(c)==System.Globalization.UnicodeCategory.Format);
        }
        internal static bool IsIconKey(string path) {
            string prefix=Apps+"\\";
            return path!=null&&path.Length>prefix.Length+IconLeaf.Length&&
                path.StartsWith(prefix,StringComparison.OrdinalIgnoreCase)&&path.EndsWith(IconLeaf,StringComparison.OrdinalIgnoreCase)&&
                Name(path.Substring(prefix.Length,path.Length-prefix.Length-IconLeaf.Length));
        }
        static string Leaf(string kind,string name) {
            if(!Types.Contains(kind)||!Name(name))throw new IOException(Changed);
            return kind==AppPath?Maintenance.AppPaths+"\\"+name:Apps+"\\"+name+(kind==Icon?IconLeaf:Verb);
        }
        static string Full(bool user,string path) {
            return (user?"HKEY_CURRENT_USER\\":"HKEY_LOCAL_MACHINE\\")+path;
        }
        static bool Unsupported(Exception error) {
            return error is IOException||error is UnauthorizedAccessException||error is ArgumentException||
                error is NotSupportedException||error is System.Security.SecurityException;
        }
        static RegistryKey Open(RegistryTransaction tx,string sid,bool user,RegistryView view,string path) {
            string parent="";
            foreach(string part in path.Split('\\')) {
                parent=parent==""?part:parent+"\\"+part;
                var key=tx.Open(user?User:Machine,parent,sid,view);
                if(key==null||parent==path)return key;
                key.Dispose();
            }
            return null;
        }
        [DllImport("advapi32.dll",CharSet=CharSet.Unicode)]
        static extern int RegQueryValueExW(SafeRegistryHandle key,string name,IntPtr reserved,out int type,byte[] data,ref int length);
        static readonly Encoding Strict=new UnicodeEncoding(false,false,true);
        internal static string Raw(RegistryKey key,string name,out string type) {
            type="";
            var buffer=new byte[8194];int n=buffer.Length,t;
            int code=RegQueryValueExW(key.Handle,name,IntPtr.Zero,out t,buffer,ref n);
            if(code==2)return "";
            type="Invalid";
            if(code!=0&&code!=234)throw new IOException(Limited);
            if(code!=0||(t!=1&&t!=2)||n<2||n%2!=0||buffer[n-1]!=0||buffer[n-2]!=0)return "";
            string raw;
            try {raw=Strict.GetString(buffer,0,n-2);}
            catch(DecoderFallbackException) {return "";}
            if(raw.Any(Char.IsControl))return "";
            type=t==1?"String":"ExpandString";
            return raw;
        }
        internal static string Parse(string kind,string raw,bool expand) {
            if(!Types.Contains(kind)||String.IsNullOrWhiteSpace(raw)||raw.Length>4096||
               raw.Any(c=>Char.IsControl(c)||Char.GetUnicodeCategory(c)==System.Globalization.UnicodeCategory.Format))return "";
            string path=expand?Environment.ExpandEnvironmentVariables(raw):raw;
            path=path.Trim();
            if(kind==Icon)path=Regex.Replace(path,@",\s*-?[0-9]{1,8}\z","").TrimEnd();
            if(kind==Command) {
                if(path.StartsWith("\"",StringComparison.Ordinal)) {
                    int end=path.IndexOf('"',1);
                    if(end<=1||end+1<path.Length&&!Char.IsWhiteSpace(path[end+1]))return "";
                    path=path.Substring(1,end-1);
                } else {
                    int end=path.IndexOf(' ');
                    if(end>=0)path=path.Substring(0,end);
                }
            } else if(path.Length>1&&path[0]=='"'&&path[path.Length-1]=='"')
                path=path.Substring(1,path.Length-2);
            if(!Util.LocalPath(path)||path.Length>1024||path.Any(Char.IsControl)||path.Contains("%")||path.Contains("/")||
                !path.EndsWith(".exe",StringComparison.OrdinalIgnoreCase)||path.IndexOf(':',2)>=0||
                path.Substring(3).Split('\\').Any(c=>c.Length==0||c.Trim()!=c||c.EndsWith(".")||
                    c.IndexOfAny(Path.GetInvalidFileNameChars())>=0||
                    Regex.IsMatch(c,@"\A(?:con|aux|prn|nul|com[1-9]|lpt[1-9])(?:\.|\z)",
                                  RegexOptions.IgnoreCase|RegexOptions.CultureInvariant)))return "";
            try {
                if(!Equal.Equals(Path.GetFullPath(path),path)||!StorageMetadata.Local(path))return "";
                return path;
            } catch(Exception error) {if(!Unsupported(error))throw;return "";}
        }

        internal sealed class Entry {
            internal string kind,name,raw,type,search="",searchType="";
            internal bool user,simple,related;
            internal RegistryView view;
            internal long revision;
            internal string Path {get{return Full(user,Leaf(kind,name));}}
            internal string Stamp(string target) {
                string[] facts={Path,kind,view.ToString(),revision.ToString(System.Globalization.CultureInfo.InvariantCulture),
                                type,raw,searchType,search,target};
                using(var hash=SHA256.Create())
                    return BitConverter.ToString(hash.ComputeHash(Encoding.Unicode.GetBytes(String.Join("\0",facts)))).Replace("-","");
            }
        }
        internal static Maintenance.Reference Review(Entry entry,List<AppEntry> installed,ScanExclusions exclusions) {
            string target=Parse(entry.kind,entry.raw,entry.type=="ExpandString");
            if((entry.type!="String"&&entry.type!="ExpandString")||target==""||!Maintenance.IsMissingExecutable(target))return null;
            var owner=installed.FirstOrDefault(app=>Cleanup.ReferencesPath(app,target));
            var reasons=new List<string>{"登记指向的 EXE 不存在"};
            if(owner!=null)reasons.Add("路径仍在「"+owner.Name+"」的登记目录内");
            if(!entry.user||entry.view!=Native)reasons.Add("此登记为系统范围，改动会影响所有用户");
            if(entry.kind==Command)reasons.Add("打开方式可能被文件关联使用，请在默认应用中核对");
            if(!Equal.Equals(Path.GetFileName(target),entry.name))reasons.Add("文件名与登记名称不同，可能是程序别名");
            if(!entry.simple)reasons.Add("登记还包含额外字段或子项");
            if(entry.related)reasons.Add("存在同名入口或其他引用，保留登记");
            if(entry.revision<=0)reasons.Add("无法核对登记时间");
            if(exclusions.BlocksKey(entry.Path))reasons.Add("命中注册表排除规则或包含已排除的子项");
            if(exclusions.BlocksPath(target))reasons.Add("目标命中路径排除规则");
            bool safe=reasons.Count==1;
            if(entry.kind==Icon&&safe)reasons.Add("仅移除独立的 DefaultIcon 子项，保留上层登记");
            return new Maintenance.Reference {
                Kind=entry.kind,Name=entry.name,Path=entry.Path,Target=target,
                Scope=(entry.user?"当前用户":"系统")+" / "+(entry.view==Native?"共享视图":"32 位"),
                CanRemove=safe,Reason=String.Join("。",reasons),Revision=safe?entry.Stamp(target):"",
                OwnerId=owner==null?"":owner.Id,OwnerName=owner==null?"":owner.Name
            };
        }

        // Look only at registrations, never at the command's arguments, user
        // documents, or recent-file history. Collect references once per pass.
        internal sealed class Associations {
            readonly HashSet<string> names=new HashSet<string>(Equal);
            const string Classes=@"Software\Classes",Exts=@"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts";
            internal void Add(string value) {
                const string prefix=@"Applications\";
                if(value.StartsWith(prefix,StringComparison.OrdinalIgnoreCase))value=value.Substring(prefix.Length);
                if(Name(value))names.Add(value);
            }
            internal Associations(RegistryTransaction tx,string sid,ScanControl scan) {
                int budget=MaxEntries;
                foreach(var path in new[]{Exts,Classes})
                foreach(bool user in new[]{true,false}) {
                    if(!user&&path==Exts)continue;
                    using(var root=Open(tx,sid,user,Native,path)) {
                        if(root==null)continue;
                        if(root.SubKeyCount>65536)throw new IOException(Limited);
                        foreach(string ext in root.GetSubKeyNames()) {
                            if(!ext.StartsWith(".",StringComparison.Ordinal))continue;
                            if(scan!=null&&!scan.Step())throw new OperationCanceledException();
                            if(--budget<0)throw new IOException(Limited);
                            string leaf=path+"\\"+ext;
                            IntPtr hive=user?User:Machine;
                            using(var key=tx.Open(hive,leaf,sid)) {
                                if(key==null)throw new IOException(Limited);
                                string type;
                                if(path==Classes)Add(Raw(key,"",out type));
                                else using(var choice=tx.Open(hive,leaf+@"\UserChoice",sid))
                                    if(choice!=null)Add(Raw(choice,"ProgId",out type));
                            }
                            using(var prog=tx.Open(hive,leaf+@"\OpenWithProgids",sid))
                                if(prog!=null)foreach(string name in prog.GetValueNames())Add(name);
                            using(var list=tx.Open(hive,leaf+@"\OpenWithList",sid)) {
                                if(list==null)continue;
                                foreach(string name in list.GetSubKeyNames())Add(name);
                                if(path==Exts)foreach(string label in list.GetValueNames()) {
                                    string type;
                                    if(label.Length==1)Add(Raw(list,label,out type));
                                }
                            }
                        }
                    }
                }
            }
            internal bool Uses(string name) {return names.Contains(name);}
        }
        static bool Related(RegistryTransaction tx,string sid,Entry entry,ScanControl scan,ref Associations assoc) {
            string app=Apps+"\\"+entry.name,alias=Leaf(AppPath,entry.name);
            using(var other=Open(tx,sid,false,Native,alias))if(other!=null)return true;
            using(var other=Open(tx,sid,false,Native,app))if(other!=null)return true;
            using(var other=Open(tx,sid,true,Native,entry.kind==Icon?alias:app))if(other!=null)return true;
            if(entry.kind==Icon) {
                using(var parent=Open(tx,sid,true,Native,app))
                    if(parent==null||parent.ValueCount!=0||parent.SubKeyCount!=1)return true;
            }
            if(assoc==null)assoc=new Associations(tx,sid,scan);
            return assoc.Uses(entry.name);
        }
        static Entry Read(RegistryTransaction tx,string sid,bool user,RegistryView view,string name,string kind) {
            using(var key=Open(tx,sid,user,view,Leaf(kind,name)))
                return Inspect(key,user,view,name,kind);
        }
        internal static Entry Inspect(RegistryKey key,bool user,RegistryView view,string name,string kind) {
            if(key==null)return null;
            var item=new Entry{kind=kind,name=name,user=user,view=view,revision=Inventory.RegistrationStamp(key)};
            item.raw=Raw(key,"",out item.type);
            if(item.raw=="")return null;
            if(kind==AppPath)item.search=Raw(key,"Path",out item.searchType);
            item.simple=key.SubKeyCount==0&&item.searchType!="Invalid"&&
                key.ValueCount==(item.searchType==""?1:2);
            if(item.revision!=Inventory.RegistrationStamp(key))throw new IOException(Limited);
            return item;
        }
        static Maintenance.Reference Check(RegistryTransaction tx,string sid,Entry item,List<AppEntry> installed,
                ScanExclusions exclusions,ScanControl scan,ref Associations assoc) {
            if(item==null)return null;
            var result=Review(item,installed,exclusions);
            if(result==null||!result.CanRemove)return result;
            item.related=Related(tx,sid,item,scan,ref assoc);
            return item.related?Review(item,installed,exclusions):result;
        }
        internal static IEnumerable<Maintenance.Reference> Scan(List<AppEntry> installed,List<string> warnings,
            ScanControl scan,ScanExclusions exclusions) {
            var rows=new List<Maintenance.Reference>();
            string sid=DesktopAccount.VerifiedSid();
            bool incomplete=false;
            int count=0;
            Associations assoc=null;
            try {
                foreach(string group in new[]{Maintenance.AppPaths,Apps}) {
                    if(scan!=null&&scan.Cancelled)break;
                    if(scan!=null)scan.Begin(group==Apps?"检查应用图标和打开方式":"检查 App Paths 登记");
                    // Both App Paths and Classes\Applications are shared on supported
                    // Windows versions. The WOW64 alias is not a second registration.
                    foreach(bool user in new[]{true,false}) {
                        using(var tx=new RegistryTransaction())
                        using(var parent=Open(tx,sid,user,Native,group)) {
                            if(parent==null)continue;
                            if(parent.SubKeyCount>MaxEntries-count)throw new IOException(Limited);
                            foreach(var name in parent.GetSubKeyNames()) {
                                if(scan!=null&&!scan.Step())throw new OperationCanceledException();
                                if(++count>MaxEntries)throw new IOException(Limited);
                                if(!Name(name))continue;
                                foreach(string kind in Types) {
                                    if((kind==AppPath)!=(group==Maintenance.AppPaths))continue;
                                    var item=Read(tx,sid,user,Native,name,kind);
                                    var row=Check(tx,sid,item,installed,exclusions,scan,ref assoc);
                                    if(row!=null)rows.Add(row);
                                }
                            }
                        }
                    }
                }
            } catch(OperationCanceledException){incomplete=true;}
              catch(Exception error) {
                if(!Unsupported(error))throw;
                warnings.Add(Limited);incomplete=true;
            }
            if(incomplete||warnings.Count!=0||String.IsNullOrEmpty(sid)||scan!=null&&scan.Cancelled)
                foreach(var row in rows) {row.CanRemove=false;row.Revision="";}
            return rows.OrderByDescending(r=>r.CanRemove).ThenBy(r=>r.Name,StringComparer.CurrentCultureIgnoreCase)
                       .ThenBy(r=>r.Kind,StringComparer.Ordinal);
        }

        static string RegValue(string raw,string type) {
            if(type=="String")return "\""+raw.Replace("\\","\\\\").Replace("\"","\\\"")+"\"";
            if(type!="ExpandString")throw new IOException(Changed);
            return "hex(2):"+BitConverter.ToString(Strict.GetBytes(raw+"\0")).Replace('-',',').ToLowerInvariant();
        }
        internal static bool ValidExport(Stream stream,Entry entry) {
            if(stream.Length<12||stream.Length>131072||stream.Length%2!=0)return false;
            if(stream.ReadByte()!=255||stream.ReadByte()!=254)return false;
            string text;
            using(var reader=new StreamReader(stream,Strict,false,4096,true))text=reader.ReadToEnd();
            string[] lines=Regex.Replace(text,@",\\\r?\n[ \t]+",",").Split(new[]{"\r\n","\n"},StringSplitOptions.RemoveEmptyEntries);
            if(lines.Length!=(entry.searchType==""?3:4)||lines[0]!="Windows Registry Editor Version 5.00"||
               !Equal.Equals(lines[1],"["+entry.Path+"]"))return false;
            bool value=false,search=false;
            foreach(var line in lines.Skip(2)) {
                if(!value&&line=="@="+RegValue(entry.raw,entry.type))value=true;
                else if(!search&&entry.searchType!=""&&line.StartsWith("\"Path\"=",StringComparison.OrdinalIgnoreCase)&&
                        line.Substring(7)==RegValue(entry.search,entry.searchType))search=true;
                else return false;
            }
            return value&&search==(entry.searchType!="");
        }
        internal static void RequireMatch(Maintenance.Reference row,string revision) {
            if(row==null||!row.CanRemove||String.IsNullOrEmpty(revision)||row.Revision!=revision)
                throw new IOException(Changed);
        }
        static Entry Current(RegistryTransaction tx,string sid,string name,string kind,string revision,List<AppEntry> installed) {
            DesktopAccount.Require(sid);
            Associations assoc=null;
            var item=Read(tx,sid,true,Native,name,kind);
            RequireMatch(Check(tx,sid,item,installed,ScanExclusions.Load(),null,ref assoc),revision);
            return item;
        }
        internal static string Remove(string name,string kind,string revision,List<AppEntry> installed,Action<string,string> saved) {
            if(String.IsNullOrEmpty(kind))kind=AppPath;
            if((kind!=AppPath&&kind!=Icon)||!Name(name)||revision==null||!Regex.IsMatch(revision,@"\A[A-F0-9]{64}\z"))
                throw new InvalidOperationException(Changed);
            string sid=DesktopAccount.Require(),leaf=Leaf(kind,name);
            Entry item;
            using(var tx=new RegistryTransaction())item=Current(tx,sid,name,kind,revision,installed);
            string file=Cleanup.ExportRegistry(item.Path,Native);
            using(var stream=File.OpenRead(file)) {
                if(!ValidExport(stream,item))throw new IOException("备份与所选登记不一致，已取消移除。");
                if(saved!=null)saved(item.Path,file);
                var warnings=new List<string>();
                var latest=Inventory.Scan(warnings,true,false);
                if(warnings.Count!=0)throw new IOException(Limited);
                return ScanExclusions.ProtectKey(item.Path,()=>{
                    using(var tx=new RegistryTransaction()) {
                        var checkedItem=Current(tx,sid,name,kind,revision,latest);
                        tx.Delete(leaf);
                        // Recheck the file target before committing the leaf-only transaction.
                        if(!Maintenance.IsMissingExecutable(Parse(kind,checkedItem.raw,checkedItem.type=="ExpandString")))
                            throw new IOException(Changed);
                        DesktopAccount.Require(sid);
                        tx.Commit();
                    }
                    return file;
                });
            }
        }
    }
}
