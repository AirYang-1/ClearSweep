using System;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Win32.SafeHandles;

namespace ClearSweep
{
    // The worker accepts a line number and a snapshot fingerprint. No paths,
    // hostnames, replacement text or commands can cross the privilege boundary.
    internal static class HostsReview
    {
        internal const string Pause="hosts-pause", Resume="hosts-resume", Marker="# ClearSweep duplicate | ";
        const int Limit=1024*1024, Rows=20000;
        static readonly UTF8Encoding Utf8=new UTF8Encoding(false,true);
        static readonly Regex Label=new Regex(@"\A[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\z");
        static string Folder {get{return Path.Combine(Environment.SystemDirectory,@"drivers\etc");}}
        internal static bool Authorized(string action){return action==Pause||action==Resume;}
        static IOException Invalid(){return new IOException(MachineActions.Invalid);}
        [DllImport("user32.dll",CharSet=CharSet.Unicode)]
        static extern int MessageBoxW(IntPtr window,string message,string title,uint flags);
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
        static extern SafeFileHandle CreateFileW(string name,uint access,FileShare share,IntPtr acl,FileMode mode,uint flags,IntPtr template);
        [StructLayout(LayoutKind.Sequential)]
        struct Meta {
            internal uint flags,c1,c2,a1,a2,w1,w2,volume,high,low,links,idHi,idLo;
            internal bool Safe {
                // Archive, normal and "not content indexed" only.
                get{return (flags&~0x20a0u)==0&&links==1&&high==0&&low<=Limit;}
            }
            internal bool Same(Meta other){
                return volume==other.volume&&idHi==other.idHi&&idLo==other.idLo;
            }
        }
        [DllImport("kernel32.dll",SetLastError=true)]
        static extern bool GetFileInformationByHandle(SafeFileHandle file,out Meta info);
        [DllImport("kernel32.dll",SetLastError=true)]
        static extern bool SetFileInformationByHandle(SafeFileHandle file,int kind,ref byte flag,uint size);
        static Meta Info(SafeFileHandle handle) {
            Meta data;
            if(handle.IsInvalid||!GetFileInformationByHandle(handle,out data)||!data.Safe)throw Invalid();
            return data;
        }
        static string Hash(byte[] input) {
            using(var sha=SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(input)).Replace("-","").ToLowerInvariant();
        }
        internal sealed class Plan {
            internal int number,kept;
            internal string text,before,after;
            internal byte[] bytes;
        }
        static bool Simple(string line,out string address,out string name) {
            address=name="";
            if(line.Length>320||line.Any(c=>c!='\t'&&(c<' '||c>'~')))return false;
            var pair=line.Split(new[]{' ','\t'},StringSplitOptions.RemoveEmptyEntries);
            if(pair.Length!=2||pair[1].Length>253||pair[0].IndexOf('%')>=0)return false;
            IPAddress ip;
            if(!IPAddress.TryParse(pair[0],out ip)||ip.ToString()!=pair[0])return false;
            var labels=pair[1].Split('.');
            if(labels.Length<2||labels.Any(piece=>!Label.IsMatch(piece))||
                    !Regex.IsMatch(labels.Last(),"[a-zA-Z]"))return false;
            address=pair[0]; name=pair[1];
            return true;
        }
        static string Body(string line){return line.EndsWith("\r",StringComparison.Ordinal)?line.Substring(0,line.Length-1):line;}
        internal static Plan Prepare(byte[] data,string action,string request) {
            if(!Authorized(action)||data==null||data.Length>Limit||request==null||request.Length!=32)throw Invalid();
            int number;
            string before=Hash(data);
            if(!Int32.TryParse(request.Substring(0,8),NumberStyles.AllowHexSpecifier,CultureInfo.InvariantCulture,out number)||
               number<=1||request!=number.ToString("x8")+before.Substring(0,24))throw Invalid();
            string all=Utf8.GetString(data);
            bool bom=all.Length>0&&all[0]=='\ufeff';
            if(bom)all=all.Substring(1);
            if(all.Any(c=>(Char.IsControl(c)&&c!='\n'&&c!='\t'&&c!='\r')||Char.GetUnicodeCategory(c)==UnicodeCategory.Format)||
               all.Replace("\r\n","").Contains("\r"))throw Invalid();
            string[] lines=all.Split('\n');
            int count=lines.Length-(lines.Last()==""?1:0);
            if(number>count||count>Rows)throw Invalid();
            var original=Body(lines[number-1]);
            bool resume=action==Resume;
            if(resume&&!original.StartsWith(Marker,StringComparison.Ordinal))throw Invalid();
            var text=resume?original.Substring(Marker.Length):original;
            string ip,name;
            if(!Simple(text,out ip,out name))throw Invalid();
            int kept=0;
            for(int i=0;i<count;i++) {
                string row=Body(lines[i]);
                if(i+1<number&&kept==0&&row==text)kept=i+1;
                var fields=row.Split('#')[0].Split(new[]{' ','\t'},StringSplitOptions.RemoveEmptyEntries);
                if(fields.Skip(1).Any(part=>part.TrimEnd('.').Equals(name,StringComparison.OrdinalIgnoreCase))&&
                   (fields.Length!=2||fields[0]!=ip))throw Invalid();
            }
            if(kept==0)throw Invalid();
            lines[number-1]=resume?lines[number-1].Substring(Marker.Length):Marker+lines[number-1];
            byte[] bytes=Utf8.GetBytes((bom?"\ufeff":"")+String.Join("\n",lines));
            if(bytes.Length>Limit)throw Invalid();
            return new Plan{number=number,kept=kept,text=text,before=before,after=Hash(bytes),bytes=bytes};
        }

        static byte[] Read(string file,out Meta meta,bool replaceable) {
            var share=replaceable?FileShare.Read|FileShare.Delete:FileShare.Read;
            using(var handle=CreateFileW(file,0x80000000,share,IntPtr.Zero,FileMode.Open,0x00200000,IntPtr.Zero)) {
                meta=Info(handle);
                using(var input=new FileStream(handle,FileAccess.Read)) {
                    byte[] buffer=new byte[meta.low];
                    int pos=0;
                    while(pos<buffer.Length) {
                        int n=input.Read(buffer,pos,buffer.Length-pos);
                        if(n<=0)throw Invalid();
                        pos+=n;
                    }
                    if(input.ReadByte()!=-1)throw Invalid();
                    return buffer;
                }
            }
        }
        static void ReplaceChecked(string sid,string file,Meta expected,Plan plan) {
            string staged=Path.Combine(Path.GetDirectoryName(file),"cs-"+Guid.NewGuid().ToString("N")+".tmp");
            Meta stage=new Meta();
            bool created=false,swapped=false;
            try {
                using(var output=new FileStream(staged,FileMode.CreateNew,FileAccess.Write,FileShare.None)) {
                    stage=Info(output.SafeFileHandle);
                    created=true;
                    output.Write(plan.bytes,0,plan.bytes.Length);
                    output.Flush(true);
                }
                Meta check;
                if(!Read(staged,out check,false).SequenceEqual(plan.bytes)||!stage.Same(check))throw Invalid();
                // Keep the old file closed to writers across the final comparison
                // and replacement. The fixed system directory stays pinned.
                using(var handle=CreateFileW(file,0x80000000,FileShare.Read|FileShare.Delete,
                        IntPtr.Zero,FileMode.Open,0x00200000,IntPtr.Zero)) {
                    if(!expected.Same(Info(handle))||Hash(Read(file,out check,true))!=plan.before||!expected.Same(check))
                        throw Invalid();
                    DesktopAccount.Require(sid);
                    File.Replace(staged,file,null,false);
                    swapped=true;
                }
                if(Hash(Read(file,out check,false))!=plan.after||!stage.Same(check))throw Invalid();
            } finally {
                if(created&&!swapped) {
                    // Discard only our own staging identity, even on short writes.
                    using(var pending=CreateFileW(staged,0x10080,FileShare.None,IntPtr.Zero,
                            FileMode.Open,0x00200000,IntPtr.Zero)) {
                        byte remove=1;
                        if(!pending.IsInvalid&&stage.Same(Info(pending))&&
                            !SetFileInformationByHandle(pending,4,ref remove,1))throw Invalid();
                    }
                }
            }
        }
        static Plan Inspect(string folder,string sid,string action,string id,bool commit) {
            DesktopAccount.Require(sid);
            if(new DriveInfo(Path.GetPathRoot(folder)).DriveFormat!="NTFS")throw Invalid();
            Plan plan=null;
            string status=StorageMetadata.WithDirectory(folder,()=>{
                string file=Path.Combine(folder,"hosts");
                Meta expected;
                plan=Prepare(Read(file,out expected,false),action,id);
                if(commit)ReplaceChecked(sid,file,expected,plan);
            });
            if(status!="ready"||plan==null)throw Invalid();
            DesktopAccount.Require(sid);
            return plan;
        }
        internal static bool Confirm(string sid,string action,string token) {
            var plan=Inspect(Folder,sid,action,MachineActions.ReportId(sid,action,token),false);
            bool pause=action==Pause;
            string lang=CultureInfo.CurrentUICulture.Name;
            string prompt=lang.StartsWith("ja")?(pause?"Hosts の重複行 {0} をコメントにしますか？":"Hosts の重複行 {0} を元に戻しますか？")+" 行 {1} は有効なままです。":
                lang=="zh-TW"||lang=="zh-HK"?(pause?"將 Hosts 第 {0} 行改為註解？":"恢復 Hosts 第 {0} 行？")+"第 {1} 行保持生效。":
                lang.StartsWith("zh")?(pause?"将 Hosts 第 {0} 行改为注释？":"恢复 Hosts 第 {0} 行？")+"第 {1} 行保持生效。":
                (pause?"Comment out duplicate Hosts line {0}?":"Restore duplicate Hosts line {0}?")+" Line {1} will stay active.";
            return MessageBoxW(IntPtr.Zero,String.Format(prompt,plan.number,plan.kept)+"\n\n"+plan.text.Trim()+
                "\n\n"+Path.Combine(Folder,"hosts"),"ClearSweep",0x00010000|0x00040000|0x00000100|0x30|0x01)==1;
        }
        internal static byte[] AuthorizedResult(string sid,string action,string token) {
            var id=MachineActions.ReportId(sid,action,token);
            return Encoding.ASCII.GetBytes(Inspect(Folder,sid,action,id,true).after);
        }
        internal static object Execute(string action,string sid,string request) {
            string token=MachineActions.ReportToken(sid,action,request);
            var plan=Inspect(Folder,sid,action,request,false);
            bool accepted=MachineActions.RequestReport(sid,action,token,bytes=>{
                if(!bytes.SequenceEqual(Encoding.ASCII.GetBytes(plan.after)))throw new IOException(MachineActions.Incomplete);
            });
            DesktopAccount.Require(sid);
            return new {account=sid,action,request,cancelled=!accepted,digest=accepted?plan.after:""};
        }
#if INVENTORY_FIXTURE
        internal static Plan TestCommit(string folder,string sid,string action,string id) {
            if(!Path.GetFileName(folder).StartsWith("cs-hosts-test-",StringComparison.Ordinal))throw Invalid();
            return Inspect(folder,sid,action,id,true);
        }
#endif
    }
}
