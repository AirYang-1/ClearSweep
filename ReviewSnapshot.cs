using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace ClearSweep
{
    // A short-lived comparison value for a reviewed file or tree. The engine
    // still checks ownership, catalog eligibility and exclusions independently.
    internal static class ReviewSnapshot
    {
        const int EntryLimit=25000;
        const uint OpenReparsePoint=0x00200000, BackupSemantics=0x02000000;
        const uint ReadDataOrListDirectory=1, ReadAttributes=0x80;

        [StructLayout(LayoutKind.Sequential)]
        struct FileIdInfo
        {
            public ulong Volume, Low, High;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct BasicInfo
        {
            public long Created, Accessed, Written, Changed;
            public FileAttributes Attributes;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct StandardInfo
        {
            public long Allocated, Length;
            public uint Links;
            public byte DeletePending, Directory;
        }
        [DllImport("kernel32.dll", EntryPoint="GetFileInformationByHandleEx", SetLastError=true)]
        static extern bool Standard(SafeFileHandle file,int kind,out StandardInfo info,int size);

        // Count named files by volume and full file ID. Do not read any weights.
        internal static string FileIdentity(string path,out long bytes,out uint links)
        {
            using(var handle=CreateFile(path,ReadAttributes,FileShare.ReadWrite|FileShare.Delete,
                IntPtr.Zero,FileMode.Open,OpenReparsePoint,IntPtr.Zero)) {
                FileIdInfo id;BasicInfo basic;StandardInfo info;
                if(handle.IsInvalid||!ReadIdentity(handle,18,out id,IdSize)||(id.Low==0&&id.High==0)||
                   !ReadBasic(handle,0,out basic,BasicSize)||(basic.Attributes&(FileAttributes.ReparsePoint|FileAttributes.Offline))!=0||
                   !Standard(handle,1,out info,Marshal.SizeOf(typeof(StandardInfo)))||info.Links==0||
                   info.DeletePending!=0||info.Directory!=0||info.Length<0)throw new IOException();
                bytes=info.Length;
                links=info.Links;
                return String.Format(System.Globalization.CultureInfo.InvariantCulture,"{0:X16}:{1:X16}:{2:X16}",id.Volume,id.High,id.Low);
            }
        }

        [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        static extern SafeFileHandle CreateFile(string path,uint access,FileShare share,IntPtr security,
            FileMode mode,uint flags,IntPtr template);
        [DllImport("kernel32.dll", EntryPoint="GetFileInformationByHandleEx", SetLastError=true)]
        static extern bool ReadIdentity(SafeFileHandle file,int kind,out FileIdInfo info,int size);
        [DllImport("kernel32.dll", EntryPoint="GetFileInformationByHandleEx", SetLastError=true)]
        static extern bool ReadBasic(SafeFileHandle file,int kind,out BasicInfo info,int size);
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool GetFileSizeEx(SafeFileHandle file,out long bytes);

        static readonly int IdSize=Marshal.SizeOf(typeof(FileIdInfo)), BasicSize=Marshal.SizeOf(typeof(BasicInfo));

        // An uninstall changes the tree. Only the identity of the root must
        // survive it. The normal full-tree stamp still applies after review.
        internal static string DirectoryIdentity(string path)
        {
            using(var handle=CreateFile(path,ReadAttributes,FileShare.ReadWrite|FileShare.Delete,
                IntPtr.Zero,FileMode.Open,OpenReparsePoint|BackupSemantics,IntPtr.Zero)) {
                FileIdInfo id;
                BasicInfo info;
                if(handle.IsInvalid || !ReadIdentity(handle,18,out id,IdSize) || (id.Low==0 && id.High==0)
                    || !ReadBasic(handle,0,out info,BasicSize) || info.Created<=0
                    || (info.Attributes & (FileAttributes.ReparsePoint|FileAttributes.Directory))!=FileAttributes.Directory)
                    return "";
                return String.Format(System.Globalization.CultureInfo.InvariantCulture,
                    "{0:X16}:{1:X16}:{2:X16}:{3:X16}",id.Volume,id.High,id.Low,info.Created);
            }
        }

        // Use the same handle for identity, size and NTFS change time. Reading
        // metadata avoids loading model weights or private file contents.
        static void WriteEntry(BinaryWriter writer,string path,int rootLength,bool? expectDirectory,
            ScanControl scan,ref int count,ref long bytes,bool protectSystem)
        {
            if(scan!=null && scan.Cancelled)throw new OperationCanceledException();
            if(protectSystem&&WindowsStorage.ProtectedPath(path))throw new IOException(WindowsStorage.Protected);
            System.Runtime.CompilerServices.RuntimeHelpers.EnsureSufficientExecutionStack();
            // Keep each verified ancestor open without delete sharing while
            // descending. A rename cannot redirect enumeration to another tree.
            using(var handle=CreateFile(path,ReadAttributes|ReadDataOrListDirectory,FileShare.Read,
                IntPtr.Zero,FileMode.Open,OpenReparsePoint|BackupSemantics,IntPtr.Zero)) {
                FileIdInfo id;
                BasicInfo info;
                if(handle.IsInvalid || !ReadIdentity(handle,18 /* FileIdInfo */,out id,IdSize)
                    || (id.Low==0 && id.High==0) || !ReadBasic(handle,0 /* FileBasicInfo */,out info,BasicSize)
                    || info.Changed<=0)
                    throw new IOException("无法核验文件标识或更改时间，请关闭占用程序后重新扫描。");
                if((info.Attributes & FileAttributes.ReparsePoint)!=0)
                    throw new IOException("目录内包含链接");
                bool directory=(info.Attributes & FileAttributes.Directory)!=0;
                if(directory && String.Equals(Path.GetFileName(path),CleanupPaths.PortableDirectory,StringComparison.OrdinalIgnoreCase))
                    throw new IOException("目录中包含 ClearSweep 便携配置");
                if(expectDirectory.HasValue && directory!=expectDirectory.Value)throw Changed(path);
                long length=0;
                if(!directory && (!GetFileSizeEx(handle,out length)||length<0))
                    throw new IOException("无法核验文件大小。");
                writer.Write(path.Substring(rootLength));
                writer.Write(id.Volume); writer.Write(id.Low); writer.Write(id.High);
                writer.Write((uint)info.Attributes);
                writer.Write(info.Created); writer.Write(info.Written); writer.Write(info.Changed);
                writer.Write(length);
                bytes=checked(bytes+length);
                if(!directory)return;
                var children=new List<string>();
                foreach(string child in Directory.EnumerateFileSystemEntries(path)) {
                    if(scan!=null)scan.Check();
                    if(++count>EntryLimit)throw new IOException("目录项目超过 25000 个，请通过资源管理器审阅。");
                    children.Add(child);
                }
                children.Sort(StringComparer.Ordinal);
                foreach(string child in children)
                    WriteEntry(writer,child,rootLength,null,scan,ref count,ref bytes,protectSystem);
                BasicInfo after;
                if(!ReadBasic(handle,0,out after,BasicSize) || info.Changed!=after.Changed ||
                    info.Written!=after.Written || info.Attributes!=after.Attributes)throw Changed(path);
            }
        }

        internal static string Capture(string path,bool directory,string scope,ScanExclusions exclusions,
            ScanControl scan,out long bytes,bool protectSystem=false)
        {
            if(!Cleanup.AllowedPath(path))throw new IOException("受保护路径，或路径经过链接");
            exclusions.RequirePath(path);
            string root=Util.Full(path);
            bytes=0;
            using(var hash=SHA256.Create())
            using(var sink=new CryptoStream(Stream.Null,hash,CryptoStreamMode.Write))
            using(var writer=new BinaryWriter(sink,new UTF8Encoding(false,true))) {
                writer.Write(scope);
                writer.Write(root);
                writer.Write(exclusions.PathRevision);
                int count=0;
                WriteEntry(writer,root,root.Length,directory,scan,ref count,ref bytes,protectSystem);
                writer.Flush();
                sink.FlushFinalBlock();
                return BitConverter.ToString(hash.Hash).Replace("-","");
            }
        }

        internal static IOException Changed(string path)
        {
            return new IOException("审阅后项目或扫描规则已变化，请重新扫描并确认："+path);
        }

        internal static void Require(string path,string expected,string current)
        {
            if(String.IsNullOrEmpty(expected)||!String.Equals(expected,current,StringComparison.Ordinal))
                throw Changed(path);
        }
    }
}
