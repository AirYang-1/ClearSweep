using System;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security;
using System.Security.Principal;
using System.Text;
using System.Web.Script.Serialization;
using Microsoft.Win32;

namespace ClearSweep
{
    internal static class SearchIndex
    {
        internal const string Read="search-index", Inspect="inspect-index";
        static readonly string[] Files={"Windows.db","Windows.edb"};
        static readonly JavaScriptSerializer Json=new JavaScriptSerializer{MaxJsonLength=SystemProtection.MaxMessage,RecursionLimit=6};
        internal sealed class Report {
            public string action,account,request,service,state,source="",directory="";
            public StorageMetadata.FileSize[] rows=new StorageMetadata.FileSize[0];
        }

        [StructLayout(LayoutKind.Sequential)]
        struct ServiceStatus { public uint Type,State,Controls,Win32,Specific,Checkpoint,Wait; }
        [DllImport("advapi32.dll",CharSet=CharSet.Unicode)] static extern IntPtr OpenSCManagerW(string host,string db,uint access);
        [DllImport("advapi32.dll",CharSet=CharSet.Unicode)] static extern IntPtr OpenServiceW(IntPtr manager,string name,uint access);
        [DllImport("advapi32.dll")] static extern bool QueryServiceStatus(IntPtr service,out ServiceStatus status);
        [DllImport("advapi32.dll")] static extern bool CloseServiceHandle(IntPtr handle);
        [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int MessageBoxW(IntPtr hwnd,string text,string title,uint flags);
        static string Service() {
            IntPtr manager=OpenSCManagerW(null,null,1),service=IntPtr.Zero;
            try {
                if(manager==IntPtr.Zero)return "unknown";
                service=OpenServiceW(manager,"WSearch",4); // SERVICE_QUERY_STATUS only
                ServiceStatus status;
                if(service==IntPtr.Zero||!QueryServiceStatus(service,out status))return "unknown";
                return status.State==4?"running":status.State==1?"stopped":status.State==7?"paused":"changing";
            } finally {
                if(service!=IntPtr.Zero)CloseServiceHandle(service);
                if(manager!=IntPtr.Zero)CloseServiceHandle(manager);
            }
        }

        static object Setting() {
            using(var hive=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,RegistryView.Registry64))
            using(var key=hive.OpenSubKey(@"SOFTWARE\Microsoft\Windows Search",false))
                return key==null?null:key.GetValue("DataDirectory",null,RegistryValueOptions.DoNotExpandEnvironmentNames);
        }

        internal static string Location(object value,string programData) {
            const string known=@"%ProgramData%\";
            string path=value==null?Path.Combine(programData,"Microsoft","Search","Data"):value as string;
            if(String.IsNullOrWhiteSpace(path))return "";
            if(path.StartsWith(known,StringComparison.OrdinalIgnoreCase)) {
                string rest=path.Substring(known.Length);
                if(String.IsNullOrEmpty(rest)||Path.IsPathRooted(rest)||rest.Contains(":"))return "";
                path=Path.Combine(programData,rest);
            }
            path=path.TrimEnd('\\');
            return StorageMetadata.Local(path)?Path.Combine(path,"Applications","Windows"):"";
        }

        static Report Empty(string action,string sid,string id,string state) {
            return new Report{action=action,account=sid,request=id,service="unknown",state=state};
        }

        internal static Report Query(string action,string sid,string id,object value,string programData,string service,ScanExclusions exclusions) {
            var report=Empty(action,sid,id,"blocked");
            report.service=service;
            var directory=Location(value,programData);
            if(directory.Length==0)return report;
            report.source=value==null?"default":"configured";
            report.directory=directory;
            if(exclusions!=null&&exclusions.BlocksPath(directory)) {
                report.state="excluded";
                return report;
            }
            report.state=StorageMetadata.WithDirectory(directory,()=>{
                report.rows=Files.Select(name=>StorageMetadata.ReadFile(directory,name)).ToArray();
            });
            return report;
        }

        static Report Local(string action,string sid,string id,bool privileged) {
            try {
                // Never load a user's files or settings in the elevated worker.
                return Query(action,sid,id,Setting(),
                    Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData,
                        Environment.SpecialFolderOption.DoNotVerify),Service(),privileged?null:ScanExclusions.Load());
            } catch(UnauthorizedAccessException){return Empty(action,sid,id,"unavailable");}
            catch(SecurityException){return Empty(action,sid,id,"unavailable");}
            catch(IOException){return Empty(action,sid,id,"unavailable");}
        }

        internal static bool Denied(Report report) {
            return report.state=="denied"||report.rows.Any(row=>row.state=="denied");
        }
        internal static bool Confirm(string sid,string token) {
            MachineActions.ReportId(sid,Inspect,token);
            string lang=CultureInfo.CurrentUICulture.Name;
            string prompt=lang.StartsWith("ja")?"Windows 検索のデータベースのサイズとサービスの状態のみを読み取りますか？インデックスの再構築は行いません。":
                lang=="zh-HK"||lang=="zh-TW"?"僅讀取 Windows 搜尋資料庫大小及服務狀態？不會重建索引。":
                lang.StartsWith("zh")?"仅读取 Windows 搜索数据库大小及服务状态？不会重建索引。":
                "Read only the Windows Search database sizes and service status? The index will not be rebuilt.";
            using(var user=WindowsIdentity.GetCurrent())
                return MessageBoxW(IntPtr.Zero,prompt+"\n\nWindows.db  /  Windows.edb\n"+
                    SystemProtection.Clean(user.Name)+"\n"+SystemProtection.Clean(Environment.MachineName),
                    "ClearSweep",0x00010000|0x00040000|0x00000100|0x30|0x01)==1;
        }
        internal static byte[] AuthorizedResult(string sid,string token) {
            var id=MachineActions.ReportId(sid,Inspect,token);
            var data=Local(Inspect,sid,id,true);
            DesktopAccount.Require(sid);
            return Encoding.UTF8.GetBytes(Json.Serialize(data));
        }
        internal static Report Decode(byte[] bytes,Report expected) {
            if(bytes==null||bytes.Length==0||bytes.Length>SystemProtection.MaxMessage)throw new IOException(MachineActions.Incomplete);
            var report=Json.Deserialize<Report>(new UTF8Encoding(false,true).GetString(bytes));
            if(report==null||report.account!=expected.account||report.action!=Inspect||report.request!=expected.request||
               report.directory!=expected.directory||report.source!=expected.source||report.rows==null||
               (report.state=="ready"?report.rows.Any(r=>r==null)||!report.rows.Select(r=>r.name).SequenceEqual(Files):report.rows.Length!=0))
                throw new IOException(MachineActions.Incomplete);
            return report;
        }
        internal static Report Execute(string action,string sid,string id) {
            Guid uuid;
            if((action!=Read&&action!=Inspect)||!Guid.TryParseExact(id,"N",out uuid)||uuid==Guid.Empty||uuid.ToString("N")!=id)
                throw new IOException(MachineActions.Invalid);
            DesktopAccount.Require(sid);
            var first=Local(action,sid,id,false);
            if(action==Read||!Denied(first))return first;
            string token=MachineActions.ReportToken(sid,Inspect,id);
            byte[] data=null;
            bool accepted=MachineActions.RequestReport(sid,Inspect,token,bytes=>data=bytes);
            DesktopAccount.Require(sid);
            if(!accepted)return Empty(action,sid,id,"cancelled");
            var now=Local(action,sid,id,false);
            if(!Denied(now))return now;
            if(now.directory!=first.directory||now.source!=first.source)throw new IOException(MachineActions.Incomplete);
            return Decode(data,now);
        }
    }
}
