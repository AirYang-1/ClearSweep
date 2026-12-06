using Microsoft.Win32;
using System;
using System.Diagnostics.Eventing.Reader;
using System.Globalization;
using System.IO;

namespace ClearSweep
{
    internal static class UninstallRetry
    {
        internal sealed class Result
        {
            public string state { get; set; }
            public string message { get; set; }
            public string path { get; set; }
            public string msiToken { get; set; }
        }

        static Result Status(string state,string message,string path="",string msiToken="")
        {
            return new Result {state=state,message=message,path=path,msiToken=msiToken};
        }

        static bool RestartedAfter(string time)
        {
            DateTimeOffset completed;
            if(!DateTimeOffset.TryParse(time,CultureInfo.InvariantCulture,DateTimeStyles.None,out completed))return false;
            try {
                var query=new EventLogQuery("System",PathType.LogName,
                    "*[System[Provider[@Name='Microsoft-Windows-Kernel-General'] and EventID=12]]") {ReverseDirection=true};
                using(var reader=new EventLogReader(query))
                using(var boot=reader.ReadEvent(TimeSpan.FromSeconds(3)))
                    return boot!=null&&boot.TimeCreated.HasValue&&boot.TimeCreated.Value.ToUniversalTime()>completed.UtcDateTime;
            } catch(EventLogException) { return false; }
            catch(UnauthorizedAccessException) { return false; }
        }

        internal static Result Check(AppEntry app,string account,string current,string after,string input,bool msi)
        {
            if(String.IsNullOrEmpty(account) || account!=current)
                return Status("blocked","请在本次卸载所用的 Windows 登录账户下重新核对。");
            string prefix=Inventory.UninstallKey+"\\";
            if(app.Key==null || !app.Key.StartsWith(prefix,StringComparison.OrdinalIgnoreCase) ||
                app.Key.Length==prefix.Length || app.Key.IndexOf('\\',prefix.Length)>=0 ||
                (app.Hive!=RegistryHive.CurrentUser&&app.Hive!=RegistryHive.LocalMachine) ||
                (app.View!=RegistryView.Registry32&&app.View!=RegistryView.Registry64))
                return Status("blocked","历史记录的卸载登记范围无法核对。");
            if(after.Length!=0&&!RestartedAfter(after))
                return Status("restart","这次操作需要重启。Windows 尚无晚于该操作的启动记录，请重启后再核对。");

            try {
                using(var root=RegistryKey.OpenBaseKey(app.Hive,app.View))
                using(var key=root.OpenSubKey(app.Key)) {
                    if(key==null) {
                        if(msi) {
                            Guid product;
                            if(!Guid.TryParseExact(app.Key.Substring(prefix.Length),"B",out product)||!MsiDiagnostics.ProductMissing(product.ToString("B")))
                                return Status("blocked","原清单登记已不在，但 Windows Installer 仍有产品登记或状态无法核对。");
                        }
                        return Status("gone","原卸载登记已不在。可刷新清单，并在历史残留中检查仍有明确归属的目录。");
                    }
                }
                Cleanup.RequireCurrentRegistrationSnapshot(app);
                string path, token="";
                if(msi) {
                    var package=MsiDiagnostics.Read(app,current);
                    if(!package.CanUninstall)return Status("blocked","Windows Installer 当前无法确认可卸载的产品实例。");
                    token=package.Token;
                    path=package.Cache=="已找到本机缓存" ? package.CacheFile : "";
                } else {
                    Rescue.RequireLocalUninstaller(app);
                    string arguments;
                    Util.SplitCommand(app.Command,out path,out arguments);
                }
                if(input.Length!=0) {
                    string selected=WindowsFileLocks.LocalFile(input);
                    string location=Util.Full(app.Location);
                    if(!String.Equals(selected,path,StringComparison.OrdinalIgnoreCase) &&
                        (!Cleanup.AllowedPath(location)||!Util.Under(selected,location)))
                        return Status("blocked","所选文件与该卸载登记的安装目录或卸载文件无法关联。");
                    path=selected;
                }
                if(String.IsNullOrEmpty(path))return Status("blocked","无法定位可核对的卸载文件。可选择该软件安装目录中的具体文件后重新检查。");
                path=WindowsFileLocks.LocalFile(path);
                if(WindowsFileLocks.IsOccupied(path))return Status("occupied","登记匹配。Windows 报告此文件仍有占用，可先查看占用结果。",path);
                return Status("ready","登记与历史快照匹配，Windows 未报告此文件的占用。可再次确认卸载。",path,token);
            } catch(IOException error) { return Status("blocked",error.Message); }
            catch(UnauthorizedAccessException error) { return Status("blocked",error.Message); }
            catch(ArgumentException error) { return Status("blocked",error.Message); }
        }
    }
}
