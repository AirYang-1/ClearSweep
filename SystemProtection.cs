using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Management;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using Microsoft.Win32;

namespace ClearSweep
{
    // A snapshot only describes the points the provider returned. Empty and
    // access denied say nothing about whether protection is enabled on a drive.
    internal static class SystemProtection
    {
        internal const string Read="restore-points", Inspect="inspect-points", Create="create-point";
        internal const int PageSize=24, MaxPoints=1024, MaxMessage=65536;
        const string Policy=@"SOFTWARE\Policies\Microsoft\Windows NT\SystemRestore";
        internal sealed class Point {
            public uint sequence;
            public string time;
            public string title;
            public uint kind;
        }
        internal sealed class Report {
            public string action,account,request,state;
            public uint sequence;
            public int total;
            public Point[] rows=new Point[0];
        }
        internal sealed class Snapshot {
            public string state="ready";
            public List<Point> rows=new List<Point>();
        }
        static readonly JavaScriptSerializer Json=new JavaScriptSerializer {MaxJsonLength=MaxMessage,RecursionLimit=8};
        [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int MessageBoxW(IntPtr hwnd,string text,string title,uint flags);
        internal static bool Authorized(string action){return action==Inspect||action==Create;}
        internal static string Label(string id){return "ClearSweep "+id.Substring(0,12);}
        internal static string Token(string sid,string action,string id) {
            Guid guid;
            if(!Authorized(action)||!Guid.TryParseExact(id,"N",out guid)||guid==Guid.Empty||guid.ToString("N")!=id)
                throw new IOException(MachineActions.Invalid);
            using(var sha=SHA256.Create()) {
                var stamp=sha.ComputeHash(Encoding.UTF8.GetBytes(sid+"|"+action+"|"+id));
                return id+BitConverter.ToString(stamp,0,16).Replace("-","");
            }
        }
        internal static string RequestId(string sid,string action,string token) {
            if(token==null||token.Length!=64||token!=Token(sid,action,token.Substring(0,32)))throw new IOException(MachineActions.Invalid);
            return token.Substring(0,32);
        }
        static bool Blocked() {
            using(var hive=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,RegistryView.Registry64))
            using(var key=hive.OpenSubKey(Policy))
                return key!=null&&Object.Equals(key.GetValue("DisableSR"),1);
        }
        internal static string Clean(string title) {
            var result=new StringBuilder();
            foreach(char c in title??"") {
                if(result.Length>=200)break;
                if(Char.IsControl(c)||Char.IsSurrogate(c)||Char.GetUnicodeCategory(c)==UnicodeCategory.Format||
                   Char.IsWhiteSpace(c))result.Append(' ');
                else result.Append(c);
            }
            return result.ToString().Trim();
        }
        static Snapshot Query() {
            var result=new Snapshot();
            try {
                if(Blocked())return new Snapshot{state="policy"};
                var options=new EnumerationOptions {Rewindable=false,Timeout=TimeSpan.FromSeconds(10)};
                using(var search=new ManagementObjectSearcher(@"root\default",
                        "SELECT SequenceNumber,CreationTime,Description,RestorePointType FROM SystemRestore",options))
                using(var rows=search.Get()) {
                    var seen=new HashSet<uint>();
                    foreach(ManagementObject row in rows)using(row) {
                        if(result.rows.Count>=MaxPoints){result.state="partial";break;}
                        try {
                            uint id=(uint)row["SequenceNumber"];
                            if(id==0||!seen.Add(id))throw new InvalidDataException();
                            var time=ManagementDateTimeConverter.ToDateTime((string)row["CreationTime"]);
                            result.rows.Add(new Point{sequence=id,time=time.ToString("yyyy-MM-dd HH:mm:ss",CultureInfo.InvariantCulture),
                                title=Clean(row["Description"] as string),kind=(uint)row["RestorePointType"]});
                        }catch(Exception){result.state="partial";}
                    }
                }
            } catch(Exception e) {
                var wmi=e as ManagementException;
                bool denied=e is UnauthorizedAccessException||e.HResult==unchecked((int)0x80041003)||
                    e.HResult==unchecked((int)0x80070005)||(wmi!=null&&wmi.ErrorCode==ManagementStatus.AccessDenied);
                result.state=result.rows.Count!=0?"partial":denied?"denied":"unavailable";
            }
            return result;
        }
        // The provider may return S_OK even when the Windows creation interval
        // suppresses a new point. Never change that interval or retry the write.
        static bool RequestPoint(string sid,string title) {
            using(var provider=new ManagementClass(@"root\default:SystemRestore"))
            using(var input=provider.GetMethodParameters("CreateRestorePoint")) {
                input["Description"]=title;
                input["RestorePointType"]=12u;  // MODIFY_SETTINGS
                input["EventType"]=100u;        // BEGIN_SYSTEM_CHANGE
                DesktopAccount.Require(sid);
                if(Blocked())return false;
                using(var output=provider.InvokeMethod("CreateRestorePoint",input,
                        new InvokeMethodOptions{Timeout=TimeSpan.FromMinutes(3)}))
                    return output!=null&&Object.Equals(output["ReturnValue"],0u);
            }
        }
        static Report Pack(string action,string sid,string id,Snapshot snapshot,string state,uint sequence=0) {
            return new Report{
                action=action,account=sid,request=id,state=state,sequence=sequence,total=snapshot.rows.Count,
                rows=snapshot.rows.OrderByDescending(point=>point.sequence==sequence).ThenByDescending(point=>point.sequence)
                    .Take(PageSize).ToArray()
            };
        }
        internal static Report ProcessRequest(string action,string sid,string id,Func<Snapshot> query,
                Func<string,bool> create,Action pause) {
            if(action==Read) {
                if(id!="")throw new IOException(MachineActions.Invalid);
            } else Token(sid,action,id);
            DesktopAccount.Require(sid);
            var before=query();
            if(action!=Create||before.state!="ready")return Pack(action,sid,id,before,before.state);
            string title=Label(id);
            if(before.rows.Any(row=>row.title==title))return Pack(action,sid,id,before,"duplicate");
            var existing=new HashSet<uint>(before.rows.Select(row=>row.sequence));
            DesktopAccount.Require(sid);
            try {
                if(!create(title))return Pack(action,sid,id,new Snapshot(),"failed");
                Snapshot after=null;
                for(int i=0;i<4;i++) {
                    if(i>0)pause();
                    DesktopAccount.Require(sid);
                    after=query();
                    if(after.state!="ready")return Pack(action,sid,id,new Snapshot(),"unknown");
                    var matches=after.rows.Where(row=>row.title==title).Take(2).ToArray();
                    if(matches.Length==1&&!existing.Contains(matches[0].sequence))
                        return Pack(action,sid,id,after,"created",matches[0].sequence);
                    if(matches.Length!=0)return Pack(action,sid,id,after,"unknown");
                }
                return Pack(action,sid,id,after,"unchanged");
            } catch(Exception) {return Pack(action,sid,id,new Snapshot(),"unknown");}
        }
        internal static bool Confirm(string sid,string action,string token) {
            string id=RequestId(sid,action,token);
            bool create=action==Create;
            string lang=CultureInfo.CurrentUICulture.Name;
            string prompt=lang.StartsWith("ja")?
                (create?"Windows の復元ポイントを 1 件作成し、結果を確認しますか？":"このコンピューターの復元ポイントの一覧を読み取りますか？"):
                lang=="zh-HK"||lang=="zh-TW"?
                (create?"建立一個 Windows 還原點並核對結果？":"僅讀取這台電腦的 Windows 還原點清單？"):
                lang.StartsWith("zh")?
                (create?"创建一个 Windows 还原点并核对结果？":"仅读取本机 Windows 还原点列表？"):
                (create?"Create one Windows restore point and verify the result?":"Read this computer's Windows restore points only?");
            using(var user=WindowsIdentity.GetCurrent()) {
                string text=prompt+"\n\n"+Clean(user.Name)+"\n"+Clean(Environment.MachineName)+(create?"\n"+Label(id):"");
                return MessageBoxW(IntPtr.Zero,text,"ClearSweep",0x00010000|0x00040000|0x00000100|0x30|0x01)==1;
            }
        }
        internal static byte[] AuthorizedResult(string sid,string action,string token) {
            string id=RequestId(sid,action,token);
            var report=ProcessRequest(action,sid,id,Query,title=>RequestPoint(sid,title),()=>Thread.Sleep(1000));
            DesktopAccount.Require(sid);
            return Encoding.UTF8.GetBytes(Json.Serialize(report));
        }
        internal static Report Decode(byte[] bytes,string action,string sid,string id) {
            if(bytes==null||bytes.Length==0||bytes.Length>MaxMessage)throw new IOException(MachineActions.Incomplete);
            var report=Json.Deserialize<Report>(new UTF8Encoding(false,true).GetString(bytes));
            if(report==null||report.account!=sid||report.action!=action||report.request!=id||
               report.rows==null||report.rows.Length>PageSize)throw new IOException(MachineActions.Incomplete);
            return report;
        }
        internal static Report Execute(string action,string sid,string id) {
            DesktopAccount.Require(sid);
            if(action==Read)return ProcessRequest(action,sid,id,Query,null,null);
            string token=Token(sid,action,id);
            byte[] data=null;
            bool accepted=MachineActions.RequestReport(sid,action,token,bytes=>data=bytes);
            DesktopAccount.Require(sid);
            return accepted?Decode(data,action,sid,id):Pack(action,sid,id,new Snapshot(),"cancelled");
        }
    }
}
