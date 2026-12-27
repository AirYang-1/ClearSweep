using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace ClearSweep {
    // This worker has no caller-supplied paths, package names, arguments or commands.
    internal static class ProvisionedApps {
        internal const string Inspect="inspect-provisioned";
        internal const int Limit=512;
        static readonly Regex Family=new Regex(@"\A[A-Za-z0-9][A-Za-z0-9.-]{0,49}_[a-z0-9]{13}\z",RegexOptions.CultureInvariant);
        static readonly JavaScriptSerializer Json=new JavaScriptSerializer{MaxJsonLength=SystemProtection.MaxMessage,RecursionLimit=5};
        internal sealed class Report {
            public string action,account,request,state;
            public string[] families;
        }
        [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int MessageBoxW(IntPtr hwnd,string text,string title,uint flags);

        internal static bool Confirm(string sid,string token) {
            MachineActions.ReportId(sid,Inspect,token);
            string lang=CultureInfo.CurrentUICulture.Name;
            string prompt=lang.StartsWith("ja")?"新しいユーザーに配布予定のパッケージのファミリ名のみを確認しますか？アプリの変更は行いません。":
                lang=="zh-HK"||lang=="zh-TW"?"僅讀取為新使用者預裝的套件系列名稱？不會變更任何應用程式。":
                lang.StartsWith("zh")?"仅读取为新用户预装的软件包系列名称？不会修改任何应用。":
                "Read package family names provisioned for new users? This will not change any apps.";
            using(var user=WindowsIdentity.GetCurrent())
                return MessageBoxW(IntPtr.Zero,prompt+"\n\n"+SystemProtection.Clean(user.Name)+"\n"+
                    SystemProtection.Clean(Environment.MachineName),"ClearSweep",0x00010000|0x00040000|0x00000100|0x30|0x01)==1;
        }

        internal static Report Result(string sid,string id,string state,IEnumerable<string> names) {
            var items=names==null?null:names.Take(Limit+1).ToArray();
            if(items==null||items.Length>Limit||items.Any(s=>s==null||!Family.IsMatch(s))||
               items.Distinct(StringComparer.OrdinalIgnoreCase).Count()!=items.Length||
               (state!="ready"&&(!(new[]{"cancelled","unavailable","unsupported","limit"}).Contains(state)||items.Length!=0)))
                throw new IOException(MachineActions.Incomplete);
            return new Report {action=Inspect,account=sid,request=id,state=state,families=items};
        }

        static Report Query(string sid,string id) {
            // Late binding keeps .NET Framework builds independent of a Windows SDK.
            const string typeName="Windows.Management.Deployment.PackageManager, Windows.Management.Deployment, ContentType=WindowsRuntime";
            string state="unavailable";
            try {
                var type=Type.GetType(typeName,false);
                var method=type==null?null:type.GetMethod("FindProvisionedPackages",Type.EmptyTypes);
                if(method==null)return Result(sid,id,"unsupported",new string[0]);
                var package=method.ReturnType.GetGenericArguments()[0];
                var identity=package.GetProperty("Id");
                var family=identity.PropertyType.GetProperty("FamilyName");
                var list=(IEnumerable)method.Invoke(Activator.CreateInstance(type),null);
                var names=new SortedSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach(var entry in list) {
                    var key=identity.GetValue(entry,null);
                    names.Add((string)family.GetValue(key,null));
                    if(names.Count>Limit)return Result(sid,id,"limit",new string[0]);
                }
                return Result(sid,id,"ready",names);
            } catch(TypeLoadException) { state="unsupported"; }
              catch(PlatformNotSupportedException) { state="unsupported"; }
              catch(Exception) { /* Do not pass partial lists or system error text to the client. */ }
            return Result(sid,id,state,new string[0]);
        }

        internal static byte[] AuthorizedResult(string sid,string token) {
            string id=MachineActions.ReportId(sid,Inspect,token);
            DesktopAccount.Require(sid);
            var report=Query(sid,id);
            DesktopAccount.Require(sid);
            return Encoding.UTF8.GetBytes(Json.Serialize(report));
        }

        internal static Report Decode(byte[] bytes,string sid,string id) {
            if(bytes==null||bytes.Length==0||bytes.Length>SystemProtection.MaxMessage)
                throw new IOException(MachineActions.Incomplete);
            var report=Json.Deserialize<Report>(new UTF8Encoding(false,true).GetString(bytes));
            if(report==null||report.action!=Inspect||report.request!=id||report.account!=sid||report.state=="cancelled")
                throw new IOException(MachineActions.Incomplete);
            return Result(sid,id,report.state,report.families);
        }

        internal static Report Execute(string sid,string id) {
            DesktopAccount.Require(sid);
            string token=MachineActions.ReportToken(sid,Inspect,id);
            byte[] data=null;
            bool accepted=MachineActions.RequestReport(sid,Inspect,token,bytes=>data=bytes);
            DesktopAccount.Require(sid);
            return accepted?Decode(data,sid,id):Result(sid,id,"cancelled",new string[0]);
        }
    }
}
