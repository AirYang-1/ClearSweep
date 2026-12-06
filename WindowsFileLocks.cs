using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text;

namespace ClearSweep
{
    internal static class WindowsFileLocks
    {
        [StructLayout(LayoutKind.Sequential)]
        struct ProcessKey { public uint Pid; public System.Runtime.InteropServices.ComTypes.FILETIME Created; }

        [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)]
        struct ProcessInfo
        {
            public ProcessKey Key;
            [MarshalAs(UnmanagedType.ByValTStr,SizeConst=256)] public string Name;
            [MarshalAs(UnmanagedType.ByValTStr,SizeConst=64)] public string Service;
            public uint Type, Status, Session;
            [MarshalAs(UnmanagedType.Bool)] public bool Restartable;
        }

        [DllImport("rstrtmgr.dll",CharSet=CharSet.Unicode)]
        static extern uint RmStartSession(out uint handle,uint flags,StringBuilder key);
        [DllImport("rstrtmgr.dll",CharSet=CharSet.Unicode)]
        static extern uint RmRegisterResources(uint handle,uint fileCount,string[] files,uint processCount,IntPtr processes,uint serviceCount,IntPtr services);
        [DllImport("rstrtmgr.dll")]
        static extern uint RmGetList(uint handle,out uint needed,ref uint capacity,[In,Out] ProcessInfo[] entries,out uint reasons);
        [DllImport("rstrtmgr.dll")] static extern uint RmEndSession(uint handle);
        [DllImport("kernel32.dll",SetLastError=true)] static extern IntPtr OpenProcess(uint access,bool inherit,uint pid);
        [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
        [DllImport("kernel32.dll")] static extern bool GetProcessTimes(IntPtr process,out long start,out long exit,out long kernel,out long user);
        [DllImport("kernel32.dll")] static extern bool IsProcessCritical(IntPtr process,out bool critical);
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
        static extern bool QueryFullProcessImageNameW(IntPtr process,uint flags,StringBuilder image,ref uint size);
        [DllImport("kernel32.dll",SetLastError=true)] static extern bool TerminateProcess(IntPtr process,uint exitCode);
        [DllImport("kernel32.dll")] static extern uint WaitForSingleObject(IntPtr handle,uint milliseconds);
        [DllImport("advapi32.dll")] static extern bool OpenProcessToken(IntPtr process,uint access,out IntPtr token);
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window,out uint pid);
        [DllImport("user32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
        static extern bool PostMessage(IntPtr window,uint message,IntPtr wParam,IntPtr lParam);

        const uint Query=0x1000, Synchronize=0x00100000, Terminate=1, TokenQuery=8;
        const uint MoreData=234, WaitTimeout=258, WmClose=0x0010;

        static long Started(ProcessKey entry)
        {
            return ((long)(uint)entry.Created.dwHighDateTime<<32)|(uint)entry.Created.dwLowDateTime;
        }

        internal static string LocalFile(string input)
        {
            string path=Util.Full(input);
            if(path.Length<=3 || path.IndexOf(':',2)>=0)
                throw new IOException("请选择带完整盘符路径的本机文件。");
            var drive=new DriveInfo(Path.GetPathRoot(path));
            if(drive.DriveType!=DriveType.Fixed && drive.DriveType!=DriveType.Removable)
                throw new IOException("此查询支持本机文件。请核对网络或虚拟驱动器上的路径。");
            for(string part=path;part!=null;part=Path.GetDirectoryName(part)) {
                var attributes=Util.AttributesOrMissing(part);
                if(!attributes.HasValue)throw new IOException("所选文件已不存在："+path);
                if((attributes.Value & FileAttributes.ReparsePoint)!=0)
                    throw new IOException("路径包含链接或占位文件，请选择实际文件。");
                if(part==path && (attributes.Value & FileAttributes.Directory)!=0)
                    throw new IOException("请选择具体文件。Windows Restart Manager 按文件查询占用。");
            }
            return path;
        }

        static void CheckResult(uint code)
        {
            if(code!=0)throw new IOException("Windows Restart Manager 未完成查询（"+code+"）："+new Win32Exception((int)code).Message);
        }

        static ProcessInfo[] FindOwners(string path)
        {
            uint handle;
            CheckResult(RmStartSession(out handle,0,new StringBuilder(33)));
            try {
                CheckResult(RmRegisterResources(handle,1,new[]{path},0,IntPtr.Zero,0,IntPtr.Zero));
                ProcessInfo[] entries=null;
                uint count=0;
                for(int attempt=0;attempt<4;attempt++) {
                    uint needed,reasons;
                    uint code=RmGetList(handle,out needed,ref count,entries,out reasons);
                    if(code==0)return entries==null ? new ProcessInfo[0] : entries.Take((int)count).ToArray();
                    if(code!=MoreData)CheckResult(code);
                    if(needed>512)throw new IOException("占用进程过多，无法完整核对。");
                    count=needed;
                    entries=new ProcessInfo[count];
                }
                throw new IOException("占用进程持续变化，请重新查询。");
            } finally { RmEndSession(handle); }
        }

        static string Image(IntPtr process,ProcessInfo row)
        {
            long start,exit,kernel,user;
            if(process==IntPtr.Zero || !GetProcessTimes(process,out start,out exit,out kernel,out user) || start!=Started(row.Key))return "";
            uint size=32768;
            var image=new StringBuilder((int)size);
            return QueryFullProcessImageNameW(process,0,image,ref size) ? image.ToString() : "";
        }

        static bool BelongsToDesktop(IntPtr process,string account)
        {
            IntPtr token;
            if(account.Length==0 || !OpenProcessToken(process,TokenQuery,out token))return false;
            try { using(var identity=new WindowsIdentity(token))return !identity.IsSystem&&identity.User.Value==account; }
            finally { CloseHandle(token); }
        }

        static IntPtr ClosableWindow(IntPtr process,ProcessInfo row,string image,string account,uint caller)
        {
            bool critical;
            if(row.Key.Pid==caller || row.Key.Pid==0 || (row.Type!=1 && row.Type!=2) || !String.IsNullOrEmpty(row.Service) ||
                !Util.LocalPath(image) || Util.Under(image,Environment.GetFolderPath(Environment.SpecialFolder.Windows)) ||
                !IsProcessCritical(process,out critical) || critical || !BelongsToDesktop(process,account))return IntPtr.Zero;
            using(var current=Process.GetCurrentProcess())if(row.Session!=current.SessionId)return IntPtr.Zero;
            try {
                using(var app=Process.GetProcessById((int)row.Key.Pid)) {
                    IntPtr window=app.MainWindowHandle;
                    uint owner;
                    return window!=IntPtr.Zero && GetWindowThreadProcessId(window,out owner)!=0&&owner==row.Key.Pid ? window : IntPtr.Zero;
                }
            } catch(InvalidOperationException) { return IntPtr.Zero; }
            catch(ArgumentException) { return IntPtr.Zero; }
            catch(Win32Exception) { return IntPtr.Zero; }
        }

        static string Kind(uint type)
        {
            if(type==1 || type==2)return "桌面应用";
            if(type==3)return "Windows 服务";
            if(type==4 || type==1000)return "系统进程";
            return type==5 ? "控制台进程" : "其他进程";
        }

        internal static object Inspect(string input,string account,uint caller)
        {
            string path=LocalFile(input);
            var rows=new List<object>();
            foreach(var row in FindOwners(path)) {
                IntPtr process=OpenProcess(Query,false,row.Key.Pid);
                try {
                    string image=Image(process,row);
                    rows.Add(new {pid=row.Key.Pid,start=Started(row.Key).ToString(CultureInfo.InvariantCulture),image,
                        name=String.IsNullOrWhiteSpace(row.Name) ? "进程 "+row.Key.Pid : row.Name,
                        kind=Kind(row.Type),canClose=ClosableWindow(process,row,image,account,caller)!=IntPtr.Zero});
                } finally { if(process!=IntPtr.Zero)CloseHandle(process); }
            }
            return new {path,rows,message=rows.Count==0 ? "Windows 未报告此文件的占用进程。" : "Windows 报告 "+rows.Count+" 个占用进程。"};
        }

        internal static bool IsOccupied(string path)
        {
            return FindOwners(LocalFile(path)).Length>0;
        }

        internal static object Release(string input,uint pid,string start,string image,string account,uint caller,bool force)
        {
            string path=LocalFile(input);
            var matches=FindOwners(path).Where(row=>row.Key.Pid==pid && Started(row.Key).ToString(CultureInfo.InvariantCulture)==start).ToArray();
            if(matches.Length!=1)throw new IOException("原进程已退出或已释放文件，请重新查询。");
            var target=matches[0];
            IntPtr process=OpenProcess(Query|Synchronize|(force?Terminate:0),false,pid);
            if(process==IntPtr.Zero)throw new IOException("Windows 拒绝访问进程，或进程已退出。");
            try {
                string currentImage=Image(process,target);
                IntPtr window=ClosableWindow(process,target,currentImage,account,caller);
                if(window==IntPtr.Zero || !String.Equals(image,currentImage,StringComparison.OrdinalIgnoreCase) ||
                    WaitForSingleObject(process,0)!=WaitTimeout)
                    throw new IOException("进程身份或权限已变化，请重新查询。");
                uint owner;
                if(GetWindowThreadProcessId(window,out owner)==0 || owner!=pid)
                    throw new IOException("应用窗口已变化，请重新查询。");
                bool sent=force ? TerminateProcess(process,1) : PostMessage(window,WmClose,IntPtr.Zero,IntPtr.Zero);
                if(!sent)throw new IOException("Windows 拒绝此操作："+new Win32Exception(Marshal.GetLastWin32Error()).Message);
                bool exited=WaitForSingleObject(process,1800)==0;
                return new {exited,message=exited ? "该进程已退出。" : force ? "已提交结束请求，请查询当前状态。" :
                    "已请求正常关闭。应用可能还在等待保存或退出。"};
            } finally { CloseHandle(process); }
        }
    }
}
