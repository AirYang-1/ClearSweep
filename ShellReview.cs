using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace ClearSweep
{
    internal static class ShellReview
    {
        const string Namespace=@"Software\Microsoft\Windows\CurrentVersion\Explorer\MyComputer\NameSpace";
        static readonly string[] Verbs={
            @"Software\Classes\*\shell", @"Software\Classes\Directory\shell",
            @"Software\Classes\Directory\Background\shell", @"Software\Classes\Drive\shell"
        };

        static Maintenance.Reference Read(RegistryKey key, string leaf, bool user, bool icon)
        {
            if(key==null)return null;
            if(icon) {
                Guid id;
                if(!Guid.TryParseExact(leaf,"B",out id))return null;
                using(var clsid=Registry.ClassesRoot.OpenSubKey(@"CLSID\"+leaf)) {
                    string title=Util.Text(key.GetValue(""));
                    if(title.Length==0&&clsid!=null)title=Util.Text(clsid.GetValue(""));
                    return new Maintenance.Reference { Name=title.Length==0?leaf:title, Path=key.Name, Target=leaf,
                        Scope=(user?"当前用户":"系统")+" · "+(clsid==null?"目标标识未注册":"目标标识已注册"),
                        CanRemove=user&&clsid==null&&key.SubKeyCount==0, Registered=clsid!=null, Revision=leaf+"\n"+title,
                        Reason=clsid!=null?"该图标的 Windows 标识仍有效":!user?"系统范围的图标登记":
                            key.SubKeyCount!=0?"登记带有子项，需核对所属软件":"图标指向的 Windows 标识已不存在" };
                }
            }
            using(var command=key.OpenSubKey("command")) {
                string text=command==null?"":Util.Text(command.GetValue(""));
                if(text.Length==0||command.GetValue("DelegateExecute")!=null)return null;
                string exe,args; Util.SplitCommand(text,out exe,out args);
                if(!Maintenance.IsMissingExecutable(exe))return null;
                bool disabled=key.GetValueNames().Any(value=>value.Equals("LegacyDisable",StringComparison.OrdinalIgnoreCase));
                string title=Util.Text(key.GetValue("MUIVerb"));
                if(title.Length==0)title=Util.Text(key.GetValue(""));
                return new Maintenance.Reference { Name=title.Length==0?leaf:title, Path=key.Name, Target=exe,
                    Scope=(user?"当前用户":"系统")+" · "+(disabled?"已禁用":"目标 EXE 不存在"),
                    CanRemove=user&&!disabled&&key.SubKeyCount==1&&command.SubKeyCount==0, Revision=text,
                    Reason=disabled?"菜单项已经禁用":!user?"此菜单项由系统范围的登记提供":
                        key.SubKeyCount!=1||command.SubKeyCount!=0?"菜单项还有附加命令或子项":"静态菜单指向的 EXE 已不存在" };
            }
        }

        public static IEnumerable<Maintenance.Reference> Scan(bool icon,List<string> warnings,ScanControl scan=null)
        {
            var exclusions = ScanExclusions.Load();
            var result=new List<Maintenance.Reference>();
            foreach(var relative in icon?new[]{Namespace}:Verbs)
            foreach(var hive in new[]{RegistryHive.CurrentUser,RegistryHive.LocalMachine}) {
                try {
                    using(var root=RegistryKey.OpenBaseKey(hive,RegistryView.Registry64))
                    using(var container=root.OpenSubKey(relative)) {
                        if(container==null)continue;
                        foreach(string leaf in container.GetSubKeyNames()) {
                            if(scan!=null&&!scan.Step())break;
                            using(var key=container.OpenSubKey(leaf)) {
                                var row=Read(key,leaf,hive==RegistryHive.CurrentUser,icon);
                                if(row!=null) {
                                    if(!row.Registered&&exclusions.BlocksKey(row.Path)) {
                                        row.CanRemove=false;
                                        row.Reason+="。命中注册表排除规则或包含已排除的子项";
                                    }
                                    result.Add(row);
                                }
                            }
                        }
                    }
                }
                catch(UnauthorizedAccessException error) {warnings.Add(error.Message);}
                catch(System.Security.SecurityException error) {warnings.Add(error.Message);}
                catch(IOException error) {warnings.Add(error.Message);}
            }
            return result.OrderByDescending(row=>row.CanRemove).ThenBy(row=>row.Name,StringComparer.CurrentCultureIgnoreCase);
        }

        internal static bool IsBackupKey(string key)
        {
            int separator=key.LastIndexOf('\\');
            if(separator<=0 || separator==key.Length-1)return false;
            string parent=key.Substring(0,separator),leaf=key.Substring(separator+1);
            Guid id;
            return Verbs.Contains(parent,StringComparer.OrdinalIgnoreCase)
                || (String.Equals(parent,Namespace,StringComparison.OrdinalIgnoreCase) && Guid.TryParseExact(leaf,"B",out id));
        }

        public static string Change(bool icon,string path,string revision,Action<string,string> saved=null)
        {
            const string user=@"HKEY_CURRENT_USER\";
            if(!path.StartsWith(user,StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("仅允许处理当前用户的条目。");
            string relative=path.Substring(user.Length);
            int separator=relative.LastIndexOf('\\');
            if(separator<0)throw new IOException("条目路径无效。");
            string parent=relative.Substring(0,separator),leaf=relative.Substring(separator+1);
            if(!(icon?new[]{Namespace}:Verbs).Contains(parent,StringComparer.OrdinalIgnoreCase))
                throw new InvalidOperationException("该位置不在支持范围内。");
            ScanExclusions.Load().RequireKey(path);
            using(var root=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry64))
            using(var container=root.OpenSubKey(parent,true)) {
                if(container==null)throw new IOException("登记已变化，请重新扫描。");
                string backup;
                using(var key=container.OpenSubKey(leaf,true)) {
                    var current=Read(key,leaf,true,icon);
                    if(current==null||!current.CanRemove||current.Revision!=revision)
                        throw new IOException("登记已变化，请重新扫描。");
                    backup=Cleanup.ExportRegistry(current.Path,RegistryView.Registry64);
                    if(saved!=null)saved(current.Path,backup);
                }
                return ScanExclusions.ProtectKey(path, () => {
                    using (var key=container.OpenSubKey(leaf)) {
                        var current=Read(key,leaf,true,icon);
                        if(current==null||!current.CanRemove||current.Revision!=revision)
                            throw new IOException("登记已变化，已保留备份。");
                    }
                    DesktopAccount.Require();
                    if(icon)container.DeleteSubKey(leaf);
                    else container.DeleteSubKeyTree(leaf);
                    return backup;
                });
            }
        }
    }
}
