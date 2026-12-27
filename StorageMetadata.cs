using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace ClearSweep
{
    // Metadata only. Callers define the scope; no user-provided path is
    // accepted by a privileged request. Do not resolve a link to read its target.
    internal static class StorageMetadata
    {
        const uint Attributes=0x80, OpenLink=0x00200000, DirectoryFlag=0x02000000;
        [StructLayout(LayoutKind.Sequential)]
        struct Basic { public long Created,Accessed,Written,Changed; public FileAttributes Flags; }
        [StructLayout(LayoutKind.Sequential)]
        struct Standard { public long Allocated,Length; public uint Links; public byte DeletePending,Directory; }
        [StructLayout(LayoutKind.Sequential)]
        struct Compressed { public long Bytes; public ushort Format; public byte Unit,Chunk,Cluster,X,Y,Z; }
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
        static extern SafeFileHandle CreateFileW(string path,uint access,FileShare share,IntPtr acl,
            FileMode mode,uint flags,IntPtr template);
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
        static extern uint QueryDosDeviceW(string drive,StringBuilder target,uint length);
        [DllImport("kernel32.dll",EntryPoint="GetFileInformationByHandleEx",SetLastError=true)]
        static extern bool GetBasic(SafeFileHandle file,int kind,out Basic basic,int size);
        [DllImport("kernel32.dll",EntryPoint="GetFileInformationByHandleEx",SetLastError=true)]
        static extern bool GetStandard(SafeFileHandle file,int kind,out Standard info,int size);
        [DllImport("kernel32.dll",EntryPoint="GetFileInformationByHandleEx",SetLastError=true)]
        static extern bool GetCompression(SafeFileHandle file,int kind,out Compressed info,int size);

        [StructLayout(LayoutKind.Sequential)]
        struct ServiceStatus { public uint Type,State,Controls,Win32,Specific,Checkpoint,Wait; }
        [DllImport("advapi32.dll",CharSet=CharSet.Unicode)] static extern IntPtr OpenSCManagerW(string host,string db,uint access);
        [DllImport("advapi32.dll",CharSet=CharSet.Unicode)] static extern IntPtr OpenServiceW(IntPtr manager,string name,uint access);
        [DllImport("advapi32.dll")] static extern bool QueryServiceStatus(IntPtr service,out ServiceStatus status);
        [DllImport("advapi32.dll")] static extern bool CloseServiceHandle(IntPtr handle);
        internal static string IndexService(){return Service("WSearch");}
        internal static bool DeliveryRunning(){return Service("DoSvc")=="running";}
        static string Service(string name) {
            IntPtr manager=OpenSCManagerW(null,null,1),service=IntPtr.Zero;
            try {
                if(manager==IntPtr.Zero)return "unknown";
                service=OpenServiceW(manager,name,4); // SERVICE_QUERY_STATUS only
                ServiceStatus status;
                if(service==IntPtr.Zero||!QueryServiceStatus(service,out status))return "unknown";
                return status.State==4?"running":status.State==1?"stopped":status.State==7?"paused":"changing";
            } finally {
                if(service!=IntPtr.Zero)CloseServiceHandle(service);
                if(manager!=IntPtr.Zero)CloseServiceHandle(manager);
            }
        }

        internal sealed class FileSize {
            public string name,state;
            public long? length,allocated;
        }

        internal static bool Local(string path) {
            try {
                if(!Util.LocalPath(path)||path.Length<=3||path.Length>1024||path.IndexOf(':',2)>=0||
                   path.IndexOf('/')>=0||
                   !String.Equals(path,Path.GetFullPath(path),StringComparison.OrdinalIgnoreCase)||
                   path.IndexOfAny(new[]{'*','?','|','<','>','"','%'})>=0)return false;
                foreach(string part in path.Substring(3).Split('\\'))
                    if(part.Length==0||part.EndsWith(".")||part.Trim()!=part)return false;
                var target=new StringBuilder(1024);
                if(QueryDosDeviceW(path.Substring(0,2),target,(uint)target.Capacity)==0||
                    !target.ToString().StartsWith(@"\Device\HarddiskVolume",StringComparison.OrdinalIgnoreCase))return false;
                return new DriveInfo(Path.GetPathRoot(path)).DriveType==DriveType.Fixed;
            } catch(Exception error) {
                if(!(error is IOException||error is ArgumentException||error is NotSupportedException||
                     error is UnauthorizedAccessException))throw;
                return false;
            }
        }

        static string Failure(int code) {
            if(code==2||code==3)return "missing";
            if(code==5||code==1314)return "denied";
            if(code==32||code==33)return "busy";
            return "unavailable";
        }

        // Keep the checked parents open without delete sharing until the
        // metadata has been read. No backup privileges or read-data access.
        internal static string WithDirectory(string path,Action read) {
            if(!Local(path))return "blocked";
            var handles=new List<SafeFileHandle>();
            try {
                string current=Path.GetPathRoot(path);
                foreach(string part in path.Substring(current.Length).Split('\\')) {
                    current=Path.Combine(current,part);
                    var dir=CreateFileW(current,Attributes,FileShare.ReadWrite,IntPtr.Zero,FileMode.Open,
                                        OpenLink|DirectoryFlag,IntPtr.Zero);
                    int error=Marshal.GetLastWin32Error();
                    handles.Add(dir);
                    if(dir.IsInvalid)return Failure(error);
                    Basic basic;
                    if(!GetBasic(dir,0,out basic,Marshal.SizeOf(typeof(Basic))))return Failure(Marshal.GetLastWin32Error());
                    if((basic.Flags&(FileAttributes.ReparsePoint|FileAttributes.Offline|FileAttributes.Directory))
                          !=FileAttributes.Directory)return "blocked";
                }
                read();
                return "ready";
            } finally {
                for(int i=handles.Count-1;i>=0;--i)handles[i].Dispose();
            }
        }
        internal static FileSize ReadFile(string directory,string name) {
            var row=new FileSize{name=name,state="blocked"};
            if(String.IsNullOrEmpty(name)||Path.GetFileName(name)!=name||name=="."||name==".."||
                name.IndexOfAny(Path.GetInvalidFileNameChars())>=0)return row;
            using(var file=CreateFileW(Path.Combine(directory,name),Attributes,FileShare.ReadWrite|FileShare.Delete,
                                       IntPtr.Zero,FileMode.Open,OpenLink,IntPtr.Zero)) {
                int error=Marshal.GetLastWin32Error();
                if(file.IsInvalid){row.state=Failure(error);return row;}
                Basic basic; Standard info;
                if(!GetBasic(file,0,out basic,Marshal.SizeOf(typeof(Basic)))||
                   !GetStandard(file,1,out info,Marshal.SizeOf(typeof(Standard)))) {
                    row.state=Failure(Marshal.GetLastWin32Error());
                    return row;
                }
                if((basic.Flags&(FileAttributes.Directory|FileAttributes.ReparsePoint|FileAttributes.Offline))!=0||
                   info.DeletePending!=0||info.Directory!=0||info.Links!=1||info.Length<0)return row;
                row.length=info.Length;
                row.state="logical";
                if((basic.Flags&(FileAttributes.Compressed|FileAttributes.SparseFile))!=0) {
                    Compressed data;
                    if(!GetCompression(file,8,out data,Marshal.SizeOf(typeof(Compressed)))||data.Bytes<0)return row;
                    row.allocated=data.Bytes;
                } else {
                    if(info.Allocated<0)return row;
                    row.allocated=info.Allocated;
                }
                row.state="ready";
                return row;
            }
        }
    }
}
