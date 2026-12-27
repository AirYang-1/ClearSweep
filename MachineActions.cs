using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Security.Principal;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;

namespace ClearSweep
{
    internal static class MachineActions
    {
        internal static string NormalLaunchMessage() {
            string language=System.Globalization.CultureInfo.CurrentUICulture.Name;
            if(language.StartsWith("ja"))return "通常のデスクトップから ClearSweep を起動してください。管理者権限は必要な操作でのみ要求されます。";
            if(language=="zh-TW"||language=="zh-HK")return "請從一般桌面開啟 ClearSweep。需要管理員權限時，軟體會單獨請求授權。";
            if(language.StartsWith("zh"))return "请从普通桌面打开 ClearSweep。需要管理员权限时，软件会单独请求授权。";
            return "Open ClearSweep from your regular desktop. Only specific system actions request elevation.";
        }
        internal const string Cancelled="已取消管理员授权，未更改目标。";
        internal const string Unavailable="请使用本机固定磁盘上的 ClearSweep 单文件程序完成此操作。";
        internal const string Invalid="系统操作核验失败。请刷新目标与账户后重试。";
        internal const string Incomplete="无法确认系统操作结果。请先刷新核对，勿重复提交。";
        internal const string Changed="系统登记已变化、包含子项或不再符合移除条件。";
        const int Ready=1,Declined=2,Complete=3;
        const string Prefix="ClearSweep.Confirm.";
        [DllImport("kernel32.dll")] static extern bool GetNamedPipeClientProcessId(SafePipeHandle pipe,out uint id);
        [DllImport("kernel32.dll")] static extern bool GetNamedPipeServerProcessId(SafePipeHandle pipe,out uint id);
        [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int MessageBoxW(IntPtr hwnd,string text,string title,uint flags);

        static bool Administrator() {
            using(var user=WindowsIdentity.GetCurrent())
                return new WindowsPrincipal(user).IsInRole(WindowsBuiltInRole.Administrator);
        }
        // An environment value alone must never choose the executable receiving UAC.
        // The native engine, Qt application, one-file bootloader and live host
        // form one process family in the same desktop session.
        static string HostFor(int pid,string expected) {
            if(String.IsNullOrEmpty(expected))throw new IOException(Unavailable);
            string ui="";
            for(int level=0;level<3;level++) {
                using(var child=Process.GetProcessById(pid))
                using(var parent=Process.GetProcessById(UninstallWatch.ParentOf(pid))) {
                    if(child.SessionId!=parent.SessionId||parent.StartTime>child.StartTime)throw new IOException(Unavailable);
                    string image=parent.MainModule.FileName;
                    if(level==0)ui=image;
                    if(level==1&&!String.Equals(image,ui,StringComparison.OrdinalIgnoreCase))throw new IOException(Unavailable);
                    if(level==2) {
                        if(!String.Equals(image,expected,StringComparison.OrdinalIgnoreCase))throw new IOException(Unavailable);
                        string path=Rescue.RequireExecutable(image);
                        var version=FileVersionInfo.GetVersionInfo(path);
                        if(new DriveInfo(Path.GetPathRoot(path)).DriveType!=DriveType.Fixed||
                           version.ProductName!="ClearSweep"||version.OriginalFilename!="ClearSweep.exe")
                            throw new IOException(Unavailable);
                        return path;
                    }
                    pid=parent.Id;
                }
            }
            throw new IOException(Unavailable);
        }
        internal static string HostPath() {
            using(var current=Process.GetCurrentProcess())
                return HostFor(current.Id,Environment.GetEnvironmentVariable("CLEARSWEEP_HOST"));
        }
        static byte[] Read(PipeStream pipe,int length,int timeout) {
            byte[] bytes=new byte[length];
            var clock=Stopwatch.StartNew();
            for(int count=0;count<length;) {
                var task=pipe.BeginRead(bytes,count,length-count,null,null);
                using(var wait=task.AsyncWaitHandle) {
                    if(!wait.WaitOne(Math.Max(0,timeout-(int)clock.ElapsedMilliseconds)))throw new IOException(Incomplete);
                    int got=pipe.EndRead(task);
                    if(got<=0)throw new IOException(Incomplete);
                    count+=got;
                }
            }
            return bytes;
        }

        internal static string Fingerprint(string sid,AppEntry app) {
            using(var content=new MemoryStream())
            using(var writer=new BinaryWriter(content,Encoding.UTF8,true))
            using(var hash=SHA256.Create()) {
                foreach(var value in new[]{sid,app.Id,app.Name,app.Publisher,app.Version,app.Location,app.Command,
                    app.RegistryRevision,app.Category,app.ReadOnly.ToString(),app.MsiProduct})
                    writer.Write(value??"");
                writer.Flush();
                return BitConverter.ToString(hash.ComputeHash(content.ToArray())).Replace("-","");
            }
        }
        internal static AppEntry Match(string sid,string fingerprint,IEnumerable<AppEntry> apps) {
            if(String.IsNullOrEmpty(sid)||String.IsNullOrEmpty(fingerprint))throw new IOException(Changed);
            var entries=apps.Where(app=>app.Hive==RegistryHive.LocalMachine&&
                (app.View==RegistryView.Registry32||app.View==RegistryView.Registry64)&&
                (app.Category=="apps"||app.Category=="components")&&!app.ReadOnly&&
                !String.IsNullOrEmpty(app.RegistryRevision)&&!String.IsNullOrWhiteSpace(app.Name)&&
                !MsiDiagnostics.IsMsi(app)&&Fingerprint(sid,app)==fingerprint).Take(2).ToArray();
            if(entries.Length!=1)throw new IOException(Changed);
            return entries[0];
        }
        static AppEntry Lookup(string sid,string fingerprint) {
            DesktopAccount.Require(sid);
            var warnings=new List<string>();
            var app=Match(sid,fingerprint,Inventory.Scan(warnings,true,false));
            if(warnings.Count!=0||!Cleanup.IsOrphan(app))throw new IOException(Changed);
            using(var hive=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,app.View))
            using(var key=hive.OpenSubKey(app.Key)) {
                if(key==null||key.SubKeyCount!=0)throw new IOException(Changed);
            }
            return app;
        }
        static string NameForDialog(string text) {
            if(String.IsNullOrWhiteSpace(text)||text.Length>512||text.Any(c=>Char.IsControl(c)||
                Char.GetUnicodeCategory(c)==System.Globalization.UnicodeCategory.Format))throw new IOException(Changed);
            return text;
        }
        static bool ConfirmOrphan(AppEntry app) {
            string language=System.Globalization.CultureInfo.CurrentUICulture.Name;
            string question=language.StartsWith("ja")?"バックアップ後、以下の孤立した登録だけを削除しますか？":
                language=="zh-HK"||language=="zh-TW"?"備份後只移除以下孤立的解除安裝登錄項？":
                language.StartsWith("zh")?"备份后仅移除以下孤立卸载登记？":
                "Back up and remove only this orphaned uninstall entry?";
            using(var user=WindowsIdentity.GetCurrent()) {
                string text=question+"\n\n"+NameForDialog(user.Name)+"\n"+NameForDialog(app.Name)+
                    "\n"+NameForDialog(app.NativeKey)+"\n"+app.View;
                return MessageBoxW(IntPtr.Zero,text,"ClearSweep",0x00010000|0x00040000|0x00000100|0x30|0x01)==1;
            }
        }
        static bool CommitOrphan(string sid,string fingerprint) {
            var app=Lookup(sid,fingerprint);
            using(var transaction=new RegistryTransaction()) {
                if(!transaction.RemoveMachineLeaf(app))throw new IOException(Changed);
                DesktopAccount.Require(sid);
                transaction.Commit();
            }
            using(var hive=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,app.View))
            using(var key=hive.OpenSubKey(app.Key))return key==null;
        }
        internal const string AccountCheck="account-check",AccountConsent="account-consent";

        // The check has no target or command. A successful worker returns only
        // the original request ID. It cannot be reused for a different action.
        internal static object CheckAccount(string sid,string action,string request) {
            DesktopAccount.Require(sid);
            Guid id;
            if(!Guid.TryParseExact(request,"N",out id)||id==Guid.Empty||id.ToString("N")!=request)
                throw new IOException(Invalid);
            string state;
            if(action==AccountCheck) {
                state=Administrator()?"elevated":"local";
                if(state=="local") {
                    try {
                        var host=HostPath();
                        if(!Util.AttributesOrMissing(host+".config").HasValue)state="hosted";
                    } catch(IOException) {}
                    catch(UnauthorizedAccessException) {}
                    catch(InvalidOperationException) {}
                    catch(Win32Exception) {}
                    catch(ArgumentException) {}
                }
            } else if(action==AccountConsent) {
                string token=ReportToken(sid,action,request);
                byte[] reply=null;
                bool accepted=RequestReport(sid,action,token,bytes=>reply=bytes);
                state=AccountResult(accepted,request,reply);
            } else throw new IOException(Invalid);
            DesktopAccount.Require(sid);
            return new {action,request,state};
        }

        internal static string AccountResult(bool accepted,string request,byte[] reply) {
            if(!accepted&&reply==null)return "cancelled";
            if(!accepted||reply==null||!reply.SequenceEqual(Encoding.ASCII.GetBytes(request)))
                throw new IOException(Invalid);
            return "approved";
        }
        static int ReplyAccount(PipeStream pipe,string sid,string fingerprint) {
            string request=ReportId(sid,AccountConsent,fingerprint);
            DesktopAccount.Require(sid);
            pipe.WriteByte(Ready);
            if(Read(pipe,1,60000)[0]!=Complete)return 10;
            DesktopAccount.Require(sid);
            SendReport(pipe,Encoding.ASCII.GetBytes(request));
            return 0;
        }
        static bool FixedReport(string action) {
            return SystemProtection.Authorized(action)||HostsReview.Authorized(action)||
                action==SearchIndex.Inspect||action==ProvisionedApps.Inspect||action==AccountConsent;
        }
        internal static string ReportToken(string sid,string action,string id) {
            Guid guid;
            if(!FixedReport(action)||!Guid.TryParseExact(id,"N",out guid)||guid==Guid.Empty||guid.ToString("N")!=id)
                throw new IOException(MachineActions.Invalid);
            using(var sha=SHA256.Create()) {
                var stamp=sha.ComputeHash(Encoding.UTF8.GetBytes(sid+"|"+action+"|"+id));
                return id+BitConverter.ToString(stamp,0,16).Replace("-","");
            }
        }
        internal static string ReportId(string sid,string action,string token) {
            if(token==null||token.Length!=64||token!=ReportToken(sid,action,token.Substring(0,32)))throw new IOException(MachineActions.Invalid);
            return token.Substring(0,32);
        }
        internal static bool IsWorker(string[] args) {
            Guid id;
            return args.Length==3&&args[0]=="--system-action"&&(args[1]=="orphan"||FixedReport(args[1]))&&
                Guid.TryParseExact(args[2],"N",out id)&&id!=Guid.Empty;
        }
        internal static int Serve(string[] args) {
            if(!IsWorker(args)||!Administrator())return 10;
            string sid=DesktopAccount.Require();
            using(var pipe=new NamedPipeClientStream(".",Prefix+args[2],PipeDirection.InOut,PipeOptions.Asynchronous,
                    TokenImpersonationLevel.Identification)) {
                pipe.Connect(6000);
                uint id;
                if(!GetNamedPipeServerProcessId(pipe.SafePipeHandle,out id))return 10;
                HostFor(checked((int)id),System.Reflection.Assembly.GetExecutingAssembly().Location);
                string fingerprint=Encoding.ASCII.GetString(Read(pipe,64,8000));
                string action=args[1];
                // Separate from every operation that can change system state.
                if(action==AccountConsent)return ReplyAccount(pipe,sid,fingerprint);
                bool confirm=action==ProvisionedApps.Inspect?ProvisionedApps.Confirm(sid,fingerprint):
                    HostsReview.Authorized(action)?HostsReview.Confirm(sid,action,fingerprint):
                    action==SearchIndex.Inspect?SearchIndex.Confirm(sid,fingerprint):
                    SystemProtection.Authorized(action)?SystemProtection.Confirm(sid,action,fingerprint):
                    ConfirmOrphan(Lookup(sid,fingerprint));
                if(!confirm) {
                    pipe.WriteByte(Declined);
                    return 0;
                }
                DesktopAccount.Require(sid);
                pipe.WriteByte(Ready);
                if(Read(pipe,1,60000)[0]!=Complete)return 10;
                if(FixedReport(action)) {
                    SendReport(pipe,action==ProvisionedApps.Inspect?ProvisionedApps.AuthorizedResult(sid,fingerprint):
                        HostsReview.Authorized(action)?HostsReview.AuthorizedResult(sid,action,fingerprint):
                        action==SearchIndex.Inspect?SearchIndex.AuthorizedResult(sid,fingerprint):
                        SystemProtection.AuthorizedResult(sid,action,fingerprint));
                    return 0;
                }
                if(!CommitOrphan(sid,fingerprint))return 10;
                pipe.WriteByte(Complete);
                return 0;
            }
        }
        static NamedPipeServerStream Open(string id,string sid) {
            var acl=new PipeSecurity();
            acl.SetAccessRuleProtection(true,false);
            acl.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.NetworkSid,null),
                PipeAccessRights.FullControl,AccessControlType.Deny));
            acl.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(sid),PipeAccessRights.FullControl,AccessControlType.Allow));
            return new NamedPipeServerStream(Prefix+id,PipeDirection.InOut,1,PipeTransmissionMode.Byte,
                PipeOptions.Asynchronous,512,512,acl);
        }
        static void SendReport(PipeStream pipe,byte[] data) {
            if(data.Length==0||data.Length>SystemProtection.MaxMessage)throw new IOException(Incomplete);
            byte[] size=BitConverter.GetBytes(data.Length);
            pipe.WriteByte(Complete);
            pipe.Write(size,0,size.Length);
            pipe.Write(data,0,data.Length);
        }
        internal static bool RequestReport(string sid,string action,string token,Action<byte[]> result) {
            ReportId(sid,action,token);
            return Request(sid,token,commit=>commit(),action,result);
        }
        static bool Request(string sid,string fingerprint,Action<Action> prepare,string action="orphan",Action<byte[]> result=null) {
            DesktopAccount.Require(sid);
            if(Administrator()||fingerprint.Length!=64||
               (action=="orphan"?result!=null:!FixedReport(action)||result==null))throw new IOException(Invalid);
            string host=HostPath();
            using(var image=File.Open(host,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                if(Util.AttributesOrMissing(host+".config").HasValue||HostPath()!=host)throw new IOException(Unavailable);
                return Exchange(sid,fingerprint,prepare,id=>
                    new ProcessStartInfo(host,"--system-action "+action+" "+id){
                        UseShellExecute=true,Verb="runas",WorkingDirectory=Environment.SystemDirectory
                    },result);
            }
        }
        static bool Exchange(string sid,string fingerprint,Action<Action> prepare,Func<string,ProcessStartInfo> info,
                Action<byte[]> result=null) {
            string id=Guid.NewGuid().ToString("N");
            using(var pipe=Open(id,sid)) {
                var connected=pipe.BeginWaitForConnection(null,null);
                Process child;
                try {child=Process.Start(info(id));}
                catch(Win32Exception e){if(e.NativeErrorCode==1223)return false;throw new IOException(Invalid,e);}
                if(child==null)throw new IOException(Invalid);
                using(child)
                using(var wait=connected.AsyncWaitHandle) {
                    var clock=Stopwatch.StartNew();
                    while(!wait.WaitOne(120))if(child.HasExited||clock.ElapsedMilliseconds>15000)throw new IOException(Invalid);
                    pipe.EndWaitForConnection(connected);
                    uint pid;
                    if(!GetNamedPipeClientProcessId(pipe.SafePipeHandle,out pid)||pid!=child.Id)throw new IOException(Invalid);
                    DesktopAccount.Require(sid);
                    byte[] data=Encoding.ASCII.GetBytes(fingerprint);
                    pipe.Write(data,0,data.Length);
                    int answer=Read(pipe,1,180000)[0];
                    if(answer==Declined)return false;
                    if(answer!=Ready)throw new IOException(Invalid);
                    DesktopAccount.Require(sid);
                    bool done=false;
                    prepare(()=>{
                        if(done)throw new IOException(Invalid);
                        DesktopAccount.Require(sid);
                        pipe.WriteByte(Complete);
                        if(Read(pipe,1,result==null?30000:300000)[0]!=Complete)throw new IOException(Incomplete);
                        if(result!=null) {
                            int size=BitConverter.ToInt32(Read(pipe,4,8000),0);
                            if(size<1||size>SystemProtection.MaxMessage)throw new IOException(Incomplete);
                            result(Read(pipe,size,8000));
                        }
                        done=true;
                    });
                    if(!done)throw new IOException(Incomplete);
                    return true;
                }
            }
        }
#if INVENTORY_FIXTURE
        internal static string SimulateConsent(string sid,string request) {
            if(Administrator())throw new IOException(Invalid);
            byte[] reply=null;
            bool ok=Exchange(sid,ReportToken(sid,AccountConsent,request),commit=>commit(),id=>
                new ProcessStartInfo(System.Reflection.Assembly.GetExecutingAssembly().Location,"--permission-fixture account "+id) {
                    UseShellExecute=false,CreateNoWindow=true
                },bytes=>reply=bytes);
            return AccountResult(ok,request,reply);
        }
        internal static bool SimulateReport(string sid,string mode,Action<byte[]> callback) {
            if(Administrator()||!new[]{"report","oversize","truncated","decline"}.Contains(mode))throw new IOException(Invalid);
            return Exchange(sid,new string('A',64),commit=>commit(),id=>
                new ProcessStartInfo(System.Reflection.Assembly.GetExecutingAssembly().Location,"--permission-fixture "+mode+" "+id) {
                    UseShellExecute=false,CreateNoWindow=true
                },callback);
        }
        internal static bool Simulate(string sid,string mode,Action<Action> prepare) {
            if(Administrator()||!new[]{"approve","decline","fail","cancel"}.Contains(mode))throw new IOException(Invalid);
            return Exchange(sid,new string('A',64),prepare,id=>{
                if(mode=="cancel")throw new Win32Exception(1223);
                var file=System.Reflection.Assembly.GetExecutingAssembly().Location;
                return new ProcessStartInfo(file,"--permission-fixture "+mode+" "+id){
                    UseShellExecute=false,CreateNoWindow=true
                };
            });
        }
        internal static int SimulatedClient(string mode,string id) {
            Guid guid;
            if(Administrator()||!Guid.TryParseExact(id,"N",out guid))return 1;
            using(var pipe=new NamedPipeClientStream(".",Prefix+id,PipeDirection.InOut,PipeOptions.Asynchronous,
                    TokenImpersonationLevel.Identification)) {
                pipe.Connect(6000);
                uint server;
                if(!GetNamedPipeServerProcessId(pipe.SafePipeHandle,out server)||
                   server!=UninstallWatch.ParentOf(Process.GetCurrentProcess().Id))return 1;
                string fingerprint=Encoding.ASCII.GetString(Read(pipe,64,8000));
                if(mode=="account")return ReplyAccount(pipe,DesktopAccount.Require(),fingerprint);
                if(fingerprint!=new string('A',64))return 1;
                if(mode=="decline"){pipe.WriteByte(Declined);return 0;}
                pipe.WriteByte(Ready);
                if(Read(pipe,1,8000)[0]!=Complete)return 1;
                if(mode=="report"){SendReport(pipe,new byte[16384]);return 0;}
                if(mode=="oversize"||mode=="truncated") {
                    pipe.WriteByte(Complete);
                    pipe.Write(BitConverter.GetBytes(mode=="oversize"?SystemProtection.MaxMessage+1:4),0,4);
                    return 0;
                }
                if(mode!="approve")return 1;
                pipe.WriteByte(Complete);
                return 0;
            }
        }
#endif
        internal static bool Remove(AppEntry app,Action<Action> prepare) {
            string sid=DesktopAccount.Require();
            string key=Fingerprint(sid,app);
            Lookup(sid,key);
            ScanExclusions.Load().RequireKey(app.NativeKey);
            return Request(sid,key,prepare);
        }
    }
}
