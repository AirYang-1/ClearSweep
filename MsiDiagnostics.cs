using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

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
            public string Product, Sid, Revision, Account;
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

        internal static bool IsRemoved(Snapshot package)
        {
            uint length=32;
            return MsiGetProductInfoExW(package.Product,package.Sid,package.Context,"State",new StringBuilder(32),ref length)==UnknownProduct;
        }

        internal static bool ProductMissing(string product)
        {
            uint size=256, context;
            uint error=MsiEnumProductsExW(product,null,AllContexts,0,new StringBuilder(39),out context,new StringBuilder(256),ref size);
            return error==NoMoreItems||error==UnknownProduct;
        }
    }
}
