using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

namespace ClearSweep
{
    internal static class MsiDiagnostics
    {
        const uint Success=0, NoMoreItems=259, UnknownProduct=1605;
        const uint UserManaged=1, UserUnmanaged=2, Machine=4, AllContexts=7;

        [DllImport("msi.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern uint MsiEnumProductsExW(string product, string user, uint filter, uint index,
            StringBuilder code, out uint context, StringBuilder sid, ref uint sidLength);
        [DllImport("msi.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern uint MsiGetProductInfoExW(string product, string sid, uint context, string property,
            StringBuilder value, ref uint length);
        [DllImport("msi.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern uint MsiEnumFeaturesW(string product, uint index, StringBuilder feature, StringBuilder parent);
        [DllImport("msi.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern uint MsiQueryFeatureStateExW(string product, string sid, uint context, string feature, out int state);

        internal sealed class Snapshot
        {
            public string Product, Sid, Revision, Account, InstallLocation;
            internal string DirectoryId;
            public uint Context;
            public string Scope="未确认", State="未确认", Cache="未核验", CacheFile="", Source="", Message="", InstalledName="";
            public bool CanModify, CanRepair, CanUninstall;
            public string Token { get { return CanUninstall ? String.Join("|", Product, Revision, Context.ToString(), Sid, Account) : ""; } }
        }

        static string Property(Snapshot package, string name)
        {
            uint length=512;
            var value=new StringBuilder((int)length);
            uint error=MsiGetProductInfoExW(package.Product, package.Sid, package.Context, name, value, ref length);
            if(error==234 && length<32768) {
                length++;
                value=new StringBuilder((int)length);
                error=MsiGetProductInfoExW(package.Product, package.Sid, package.Context, name, value, ref length);
            }
            return error==Success ? value.ToString() : "";
        }

        static string CacheStatus(string value)
        {
            if(String.IsNullOrWhiteSpace(value))return "未登记本机缓存";
            try {
                string path=Util.Full(value);
                string folder=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),"Installer");
                if(path.Length==0 || path.IndexOf(':',2)>=0 ||
                    !String.Equals(Path.GetDirectoryName(path),folder,StringComparison.OrdinalIgnoreCase) ||
                    !String.Equals(Path.GetExtension(path),".msi",StringComparison.OrdinalIgnoreCase))
                    return "缓存位置无法核验";
                var directory=Util.AttributesOrMissing(folder);
                if(!directory.HasValue || (directory.Value & FileAttributes.ReparsePoint)!=0)return "缓存位置无法核验";
                var file=Util.AttributesOrMissing(path);
                if(!file.HasValue)return "本机缓存缺失";
                return (file.Value & (FileAttributes.ReparsePoint | FileAttributes.Directory))==0 ? "已找到本机缓存" : "缓存文件无法核验";
            } catch(IOException) { return "缓存读取受限"; }
            catch(UnauthorizedAccessException) { return "缓存读取受限"; }
            catch(ArgumentException) { return "缓存位置无法核验"; }
            catch(NotSupportedException) { return "缓存位置无法核验"; }
        }

        internal static Snapshot Read(AppEntry app, string account)
        {
            string prefix=Inventory.UninstallKey+"\\";
            if(app.Key==null || !app.Key.StartsWith(prefix,StringComparison.OrdinalIgnoreCase) ||
                (app.Hive!=RegistryHive.CurrentUser && app.Hive!=RegistryHive.LocalMachine) ||
                (app.View!=RegistryView.Registry32 && app.View!=RegistryView.Registry64))
                throw new IOException("MSI 卸载登记范围无效。");
            var package=new Snapshot { Account=account };
            bool canChange=false, noModify=false, noRepair=false;
            using(var root=RegistryKey.OpenBaseKey(app.Hive,app.View))
            using(var key=root.OpenSubKey(app.Key)) {
                package.Product=Inventory.MsiProductCode(key,app.Key.Substring(prefix.Length));
                if(package.Product.Length==0)throw new IOException("此登记没有可核验的 MSI 产品代码，请刷新软件清单。");
                long stamp=Inventory.RegistrationStamp(key);
                package.Revision=stamp>0 ? stamp.ToString(CultureInfo.InvariantCulture) : "";
                if(package.Revision!=(app.RegistryRevision??"") || Util.Text(key.GetValue("DisplayName"))!=app.Name ||
                    !Cleanup.MatchesDisplayIdentity(key,app))throw new IOException("此登记已变化，请刷新软件清单再诊断。");
                string liveCategory=Inventory.Classify(app.Name,app.Publisher,Util.Text(key.GetValue("SystemComponent"))=="1",
                    key.GetValue("ParentKeyName")!=null || !String.IsNullOrWhiteSpace(Util.Text(key.GetValue("ReleaseType"))));
                canChange=!app.ReadOnly && app.Category=="apps" && liveCategory=="apps" && package.Revision.Length>0 &&
                    Cleanup.MatchesRegistration(key,app);
                noModify=Util.Text(key.GetValue("NoModify"))=="1";
                noRepair=Util.Text(key.GetValue("NoRepair"))=="1";
            }

            for(uint index=0;index<2;index++) {
                var code=new StringBuilder(39);
                var sid=new StringBuilder(256);
                uint size=(uint)sid.Capacity, context;
                uint status=MsiEnumProductsExW(package.Product,null,AllContexts,index,code,out context,sid,ref size);
                if(status==NoMoreItems || status==UnknownProduct)break;
                if(status!=Success) {
                    package.Message="Windows Installer 无法读取产品范围（"+status+"）。";
                    return package;
                }
                if(index!=0) {
                    package.Scope="检测到多个安装范围";
                    package.Message="同一个产品代码有多个登记范围，请在 Windows 中核对具体实例。";
                    return package;
                }
                package.Context=context;
                package.Sid=context==Machine ? null : sid.ToString();
            }
            if(package.Context==0) {
                package.State="未找到 Installer 登记";
                package.Message="Windows Installer 未返回可核验的已安装产品。";
                return package;
            }
            package.Scope=package.Context==Machine ? "整台电脑" : String.IsNullOrEmpty(account) ? "进程账户 · 仅供查看" :
                package.Context==UserManaged ? "当前用户 · 受管理" : "当前用户";
            bool matchingScope=app.Hive==RegistryHive.LocalMachine ? package.Context==Machine :
                (package.Context==UserManaged || package.Context==UserUnmanaged) && !String.IsNullOrEmpty(package.Sid);
            if(!matchingScope) {
                package.Message="Installer 安装范围与清单登记不一致，请在 Windows 中核对。";
                return package;
            }
            string state=Property(package,"State");
            package.State=state=="5" ? "已安装" : state=="1" ? "已发布，未确认安装" : "安装状态无法核验";
            if(state!="5") {
                package.Message="只有 Windows Installer 确认已安装的产品可运行维护操作。";
                return package;
            }
            package.CacheFile=Property(package,"LocalPackage");
            package.InstallLocation=Property(package,"InstallLocation");
            package.Cache=CacheStatus(package.CacheFile);
            package.Source=Property(package,"InstallSource");
            package.InstalledName=Property(package,"InstalledProductName");
            bool sameUser=!String.IsNullOrEmpty(account) && (package.Context==Machine || package.Sid==account);
            package.CanUninstall=canChange&&sameUser;
            package.CanModify=package.CanUninstall&&!noModify;
            package.CanRepair=package.CanUninstall&&!noRepair;
            if(!sameUser)package.Message="无法核对当前登录账户，维护操作需在目标账户的 Windows 中执行。";
            else if(!canChange)package.Message="此登记受保护或缺少有效快照，组件可供查看。";
            else if(package.Cache!="已找到本机缓存")package.Message="本机缓存未核实，Windows Installer 可能要求提供原安装源。";
            if(package.CanUninstall && (noModify || noRepair)) {
                string disabled=noModify && noRepair ? "修改与修复" : noModify ? "修改" : "修复";
                package.Message=(package.Message+" 安装登记未开放"+disabled+"。").TrimStart();
            }
            return package;
        }

        static string FeatureState(int state)
        {
            switch(state) {
                case 1: return "按需安装";
                case 2: return "未安装";
                case 3: return "本机已安装";
                case 4: return "从源运行";
                case 0: return "安装异常";
                case -4: return "安装源不可用";
                default: return "状态未确认";
            }
        }

        internal static object Inspect(AppEntry app, string account)
        {
            var package=Read(app,account);
            var features=new List<object>();
            string detail="当前登记无法枚举组件。";
            if(package.State=="已安装") {
                for(uint index=0;index<=1024;index++) {
                    var feature=new StringBuilder(256);
                    var parent=new StringBuilder(256);
                    uint error=MsiEnumFeaturesW(package.Product,index,feature,parent);
                    if(error==NoMoreItems) {
                        detail=features.Count==0 ? "Windows Installer 没有返回已发布的功能组件。" : "";
                        break;
                    }
                    if(error!=Success || index==1024) {
                        detail=error==Success ? "仅显示前 1024 个功能组件。" : "功能组件读取不完整（"+error+"）。";
                        break;
                    }
                    int state;
                    string name=feature.ToString();
                    uint queried=MsiQueryFeatureStateExW(package.Product,package.Sid,package.Context,name,out state);
                    features.Add(new {name,parent=parent.ToString(),state=queried==Success ? FeatureState(state) : "状态未确认（"+queried+"）"});
                }
            }
            return new {product=package.Product,scope=package.Scope,state=package.State,cache=package.Cache,
                source=package.Source,installedName=package.InstalledName,message=package.Message,featureStatus=detail,features,token=package.Token,
                canModify=package.CanModify,canRepair=package.CanRepair,canUninstall=package.CanUninstall};
        }

        internal static Snapshot RequireOperation(AppEntry app, string account, string operation, string token)
        {
            var package=Read(app,account);
            bool allowed=operation=="msi-repair" ? package.CanRepair : operation=="msi-modify" ? package.CanModify :
                operation=="msi-uninstall" && package.CanUninstall;
            if(!allowed || package.Token.Length==0 || token!=package.Token)
                throw new IOException("MSI 产品、账户或维护条件无法核对，请重新诊断后再操作。");
            return package;
        }

        internal static Process Launch(Snapshot package, string operation)
        {
            string option=operation=="msi-repair" ? "/fomus" : operation=="msi-modify" ? "/i" : "/x";
            string executable=Path.Combine(Environment.SystemDirectory,"msiexec.exe");
            DesktopAccount.Require();
            return Process.Start(new ProcessStartInfo(executable,option+" "+package.Product+" /norestart")
                {UseShellExecute=false,WorkingDirectory=Environment.SystemDirectory});
        }

        internal static bool InstallerCommand(string command)
        {
            if(String.IsNullOrEmpty(command)||command.IndexOf("msiexec",StringComparison.OrdinalIgnoreCase)<0)return false;
            string exe,args;
            Util.SplitCommand(command,out exe,out args);
            return Regex.IsMatch(exe,@"(?:^|[\\/])msiexec(?:\.exe)?$",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant)
                || Regex.IsMatch(command,@"^\s*msiexec(?:\s|$)",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
        }

        internal static bool IsMsi(AppEntry app)
        {
            return !String.IsNullOrEmpty(app.MsiProduct)||!String.IsNullOrEmpty(app.MsiReceipt)||InstallerCommand(app.Command);
        }

        // The standard uninstall entry point also launches MSI commands. Keep
        // the original command, but require an installed instance for review.
        internal static Snapshot BeforeUninstall(AppEntry app,Snapshot package=null)
        {
            if(package==null) {
                if(String.IsNullOrEmpty(app.MsiProduct))return null;
                try { package=Read(app,DesktopAccount.VerifiedSid()); }
                catch(Exception error) { if(!ReviewUnavailable(error))throw; return null; }
            }
            if(!package.CanUninstall || package.State!="已安装" || package.Revision!=app.RegistryRevision
                || !MatchesScope(app,package) || !String.Equals(package.Product,app.MsiProduct,StringComparison.OrdinalIgnoreCase))
                return null;
            package.DirectoryId="";
            try {
                string path=Util.Full(app.Location);
                if(path.Length==0 || !Cleanup.AllowedPath(path) || !Directory.Exists(path))return package;
                if(InstallerCommand(app.Command) && app.Command.IndexOf(package.Product,StringComparison.OrdinalIgnoreCase)<0)
                    return package;
                if(!String.IsNullOrEmpty(package.InstallLocation)
                    && !String.Equals(path,Util.Full(package.InstallLocation),StringComparison.OrdinalIgnoreCase))return package;
                // A second owner could be removed later in the same queue.
                var warnings=new List<string>();
                var installed=Inventory.Scan(warnings,true,false);
                if(warnings.Count==0 && !Cleanup.Shared(path,app,installed))
                    package.DirectoryId=ReviewSnapshot.DirectoryIdentity(path);
            } catch(Exception error) { if(!ReviewUnavailable(error))throw; package.DirectoryId=""; }
            return package;
        }

        static bool MatchesScope(AppEntry app,Snapshot package)
        {
            Guid code;
            if(String.IsNullOrEmpty(package.Account) || !Guid.TryParseExact(package.Product,"B",out code) || code==Guid.Empty
                || !String.Equals(app.Key,Inventory.UninstallKey+"\\"+package.Product,StringComparison.OrdinalIgnoreCase)
                || (app.View!=RegistryView.Registry32 && app.View!=RegistryView.Registry64))return false;
            return package.Context==Machine ? app.Hive==RegistryHive.LocalMachine && package.Sid==null :
                (package.Context==UserManaged || package.Context==UserUnmanaged) &&
                app.Hive==RegistryHive.CurrentUser && package.Sid==package.Account;
        }

        static bool ReviewUnavailable(Exception error)
        {
            return error is IOException || error is UnauthorizedAccessException || error is ArgumentException ||
                error is NotSupportedException || error is CryptographicException || error is FormatException ||
                error is System.Security.SecurityException || error is DllNotFoundException || error is EntryPointNotFoundException;
        }

#if INVENTORY_FIXTURE
        internal static Func<string,string,uint,uint> TestState;
        internal static Func<string,string,uint,uint> TestEnumeration;
#endif

        internal static bool IsRemoved(Snapshot package)
        {
            if(package==null || String.IsNullOrEmpty(package.Account) || package.Account!=DesktopAccount.VerifiedSid())
                return false;
#if INVENTORY_FIXTURE
            if(TestState!=null)return TestState(package.Product,package.Sid,package.Context)==UnknownProduct;
#endif
            uint length=32;
            return MsiGetProductInfoExW(package.Product,package.Sid,package.Context,"State",new StringBuilder(32),ref length)==UnknownProduct;
        }

        internal static bool ProductMissing(string product)
        {
            Guid code;
            if(!Guid.TryParseExact(product,"B",out code)||code==Guid.Empty)return false;
            product=code.ToString("B").ToUpperInvariant();
            // NULL only covers the caller and machine. Access denied when
            // enumerating other accounts is not evidence of product removal.
            const string everyone="S-1-1-0";
            uint size=256, context;
            uint error;
#if INVENTORY_FIXTURE
            if(TestEnumeration!=null)error=TestEnumeration(product,everyone,AllContexts);
            else
#endif
            error=MsiEnumProductsExW(product,everyone,AllContexts,0,new StringBuilder(39),out context,new StringBuilder(256),ref size);
            return error==NoMoreItems||error==UnknownProduct;
        }

        // Each bridge call is a new process. Bind the original context to the
        // account, registration and surviving directory with Windows DPAPI.
        // A receipt alone never substitutes for checking live Windows state.
        static byte[] Binding(AppEntry app,string account,string directoryId)
        {
            return Encoding.UTF8.GetBytes(String.Join("\0","ClearSweep.MSI.1",account,app.Id,app.RegistryRevision,
                app.Name,app.Publisher,app.Version,app.Command,app.MsiProduct,Util.Full(app.Location),directoryId));
        }

        internal static string RemovalReceipt(AppEntry app,Snapshot package,int exitCode,bool present)
        {
            try {
                if(exitCode!=0 || present || package==null || !package.CanUninstall || !MatchesScope(app,package)
                    || package.Revision!=app.RegistryRevision || package.Product!=app.MsiProduct
                    || String.IsNullOrEmpty(package.DirectoryId) || !IsRemoved(package))return "";
                return Convert.ToBase64String(ProtectedData.Protect(BitConverter.GetBytes(package.Context),
                    Binding(app,package.Account,package.DirectoryId),DataProtectionScope.CurrentUser));
            } catch(Exception error) { if(!ReviewUnavailable(error))throw; return ""; }
        }

        internal const string Unverified="无法核实 MSI 产品已移除且目录属于原安装，请保留此项";

        internal static string ReviewBlock(AppEntry app,string path)
        {
            try {
                if(app.Historical || app.ReadOnly || app.Category!="apps" || String.IsNullOrEmpty(app.RegistryRevision)
                    || String.IsNullOrEmpty(app.MsiReceipt) || app.MsiReceipt.Length>4096
                    || !String.Equals(path,Util.Full(app.Location),StringComparison.OrdinalIgnoreCase)
                    || !Cleanup.AllowedPath(path) || app.PreviousPaths==null
                    || !Array.Exists(app.PreviousPaths,p=>String.Equals(p,path,StringComparison.OrdinalIgnoreCase)))return Unverified;
                string account=DesktopAccount.Require(), id=ReviewSnapshot.DirectoryIdentity(path);
                if(id.Length==0)return Unverified;
                byte[] bytes=ProtectedData.Unprotect(Convert.FromBase64String(app.MsiReceipt),
                    Binding(app,account,id),DataProtectionScope.CurrentUser);
                if(bytes.Length!=4)return Unverified;
                uint context=BitConverter.ToUInt32(bytes,0);
                var instance=new Snapshot {Product=app.MsiProduct,Account=account,Context=context,Sid=context==Machine?null:account};
                if(!MatchesScope(app,instance) || !IsRemoved(instance))return Unverified;
                if(!ProductMissing(instance.Product))return "MSI 产品仍有登记或无法核对全部账户，仅供查看";
                // Hidden or incomplete entries can be absent from the app list.
                foreach(var hive in new[]{RegistryHive.CurrentUser,RegistryHive.LocalMachine})
                foreach(var view in new[]{RegistryView.Registry32,RegistryView.Registry64})
                using(var root=RegistryKey.OpenBaseKey(hive,view))
                using(var key=root.OpenSubKey(app.Key))if(key!=null)return Unverified;
                return "";
            } catch(Exception error) { if(!ReviewUnavailable(error))throw; return Unverified; }
        }
    }
}
