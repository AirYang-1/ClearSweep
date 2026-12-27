using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace ClearSweep {
    // Ordinary desktop account only. No arguments selecting a file, registry value or power scheme.
    internal static class SystemOptions {
        internal const string Action="windows-system-options";
        static readonly string[] Files={"hiberfil.sys","pagefile.sys","swapfile.sys"};

        // Windows 10+ winnt.h, SYSTEM_POWER_CAPABILITIES. BOOLEAN and BYTE are one byte.
        [StructLayout(LayoutKind.Explicit,Size=76)]
        internal struct PowerCaps {
            [FieldOffset(6)] public byte S4;
            [FieldOffset(8)] public byte HasFile;
            [FieldOffset(22)] public byte FileType;
        }
        [DllImport("powrprof.dll")]
        [return:MarshalAs(UnmanagedType.U1)]
        static extern bool GetPwrCapabilities(out PowerCaps caps);
        [DllImport("user32.dll",SetLastError=true)]
        static extern bool SystemParametersInfoW(uint action,uint size,out int value,uint flags);

        internal sealed class Data {
            public string drive="";
            public long? free,total;
            public List<StorageMetadata.FileSize> files=new List<StorageMetadata.FileSize>();
            public bool? s4;
            public string fileType="unknown",fast="unknown",fastPolicy="unknown",animation="unknown",
                drag="unknown",cloudPolicy="unknown",recordingPolicy="unknown",longPaths="unknown",search="unknown";
        }

        internal static string Hibernation(byte present,byte type) {
            if(present==0&&type==0)return "none";
            if(present!=1)return "unknown";
            // HIBERFILE_TYPE_REDUCED and HIBERFILE_TYPE_FULL in the Windows SDK.
            return type==1?"reduced":type==2?"full":"unknown";
        }

        internal static void Apply(Data data,bool valid,PowerCaps caps) {
            if(!valid)return;
            if(caps.S4<=1)data.s4=caps.S4==1;
            data.fileType=Hibernation(caps.HasFile,caps.FileType);
        }

        internal static string Bit(object value) {
            return value is int&&((int)value==0||(int)value==1)?((int)value==1?"on":"off"):"unknown";
        }

        static string Policy(string path,string name) {
            try {
                using(var hive=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,RegistryView.Registry64))
                using(var key=hive.OpenSubKey(path,false)) {
                    if(key==null||!key.GetValueNames().Contains(name,StringComparer.OrdinalIgnoreCase))return "missing";
                    if(key.GetValueKind(name)!=RegistryValueKind.DWord)return "unknown";
                    return Bit(key.GetValue(name,null,RegistryValueOptions.DoNotExpandEnvironmentNames));
                }
            } catch(Exception){return "unknown";}
        }

        static string Visual(uint action) {
            int state;
            return SystemParametersInfoW(action,0,out state,0)?(state!=0?"on":"off"):"unknown";
        }

        internal static bool StandardFile(string name,FileAttributes flags) {
            return Files.Contains(name)&&(flags&(FileAttributes.Directory|FileAttributes.ReparsePoint|FileAttributes.Offline))==0;
        }

        static StorageMetadata.FileSize Measure(string root,string name) {
            var row=new StorageMetadata.FileSize{name=name,state="unavailable"};
            try {
                if(!Files.Contains(name)||!StorageMetadata.Local(Path.Combine(root,name)))return row;
                row=StorageMetadata.ReadFile(root,name);
                // Active paging files may reject even a metadata handle. A directory
                // entry gives logical length only. It is never a reclaimable total.
                if(row.state=="busy"||row.state=="denied") {
                    var info=new FileInfo(Path.Combine(root,name));
                    if(info.Exists&&StandardFile(name,info.Attributes)&&info.Length>=0) {
                        row.length=info.Length;
                        row.state="logical";
                    }
                }
            } catch(Exception){}
            return row;
        }

        internal static Data Snapshot() {
            var data=new Data();
            PowerCaps caps;
            try {Apply(data,GetPwrCapabilities(out caps),caps);}catch(EntryPointNotFoundException){}
            string root=Path.GetPathRoot(Environment.SystemDirectory);
            if(root==null||root.Length!=3||root[1]!=':'||root[2]!='\\')throw new InvalidDataException();
            data.drive=root.Substring(0,2).ToUpperInvariant();
            try {
                var info=new DriveInfo(root);
                long free=info.AvailableFreeSpace,total=info.TotalSize;
                if(total>0&&free>=0&&free<=total){data.free=free;data.total=total;}
            }catch(IOException){}catch(UnauthorizedAccessException){}
            foreach(string name in Files)data.files.Add(Measure(root,name));
            data.fast=Policy(@"SYSTEM\CurrentControlSet\Control\Session Manager\Power","HiberbootEnabled");
            data.fastPolicy=Policy(@"SOFTWARE\Policies\Microsoft\Windows\System","HiberbootEnabled");
            data.animation=Visual(0x1042);  // SPI_GETCLIENTAREAANIMATION
            data.drag=Visual(0x0026);       // SPI_GETDRAGFULLWINDOWS
            data.search=StorageMetadata.IndexService();
            data.cloudPolicy=Policy(@"SOFTWARE\Policies\Microsoft\Windows\OneDrive","DisableFileSyncNGSC");
            data.recordingPolicy=Policy(@"SOFTWARE\Policies\Microsoft\Windows\GameDVR","AllowGameDVR");
            data.longPaths=Policy(@"SYSTEM\CurrentControlSet\Control\FileSystem","LongPathsEnabled");
            return data;
        }

        internal static object Read(string account,string request) {
            Guid id;
            if(!Guid.TryParseExact(request,"N",out id)||request!=id.ToString("N")||id==Guid.Empty)
                throw new InvalidDataException();
            DesktopAccount.Require(account);
            Data value=Snapshot();
            DesktopAccount.Require(account);
            return new {action=Action,account,request,value};
        }
    }
}
