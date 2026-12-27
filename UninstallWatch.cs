using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;

namespace ClearSweep
{
    // Observe the uninstaller and short-lived bootstrapper descendants without terminating them.
    internal static class UninstallWatch
    {
        [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
        struct Entry {
            public uint Size, Usage, Id;
            public UIntPtr Heap;
            public uint Module, Threads, Parent;
            public int Priority;
            public uint Flags;
            [MarshalAs(UnmanagedType.ByValTStr,SizeConst=260)] public string Name;
        }
        [DllImport("kernel32.dll",SetLastError=true)] static extern IntPtr CreateToolhelp32Snapshot(uint flags,uint id);
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode)] static extern bool Process32FirstW(IntPtr snapshot,ref Entry entry);
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode)] static extern bool Process32NextW(IntPtr snapshot,ref Entry entry);
        [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);

        static bool Exited(Process p) { try{return p.HasExited;}catch{return true;} }
        static bool Interactive(string name) {
            name=(name??"").ToLowerInvariant();
            return new[]{"explorer.exe","chrome.exe","msedge.exe","firefox.exe","brave.exe","iexplore.exe"}.Contains(name);
        }
        static List<Entry> Snapshot() {
            var result=new List<Entry>();
            IntPtr handle=CreateToolhelp32Snapshot(2,0);
            if(handle==new IntPtr(-1))return result;
            try {
                var entry=new Entry{Size=(uint)Marshal.SizeOf(typeof(Entry))};
                if(Process32FirstW(handle,ref entry))do{result.Add(entry);}while(Process32NextW(handle,ref entry));
            }finally{CloseHandle(handle);}
            return result;
        }
        internal static int ParentOf(int pid) {
            return checked((int)Snapshot().FirstOrDefault(entry=>entry.Id==pid).Parent);
        }
        public static int Wait(Process root) {
            if(root==null)throw new InvalidOperationException("无法取得卸载程序的进程句柄。");
            var tracked=new Dictionary<int,Process>{{root.Id,root}};
            int quiet=0;
            try {
                while(true) {
                    var entries=Snapshot();
                    bool added;
                    do {
                        added=false;
                        foreach(var e in entries) {
                            if(!tracked.ContainsKey((int)e.Parent)||tracked.ContainsKey((int)e.Id)||Interactive(e.Name))continue;
                            try {
                                var process=Process.GetProcessById((int)e.Id);
                                if(Exited(process)){process.Dispose();continue;}
                                tracked.Add((int)e.Id,process);added=true;
                            }catch{}
                        }
                    }while(added);
                    quiet=tracked.Values.All(Exited)?quiet+1:0;
                    if(quiet>=4)break;
                    Thread.Sleep(250);
                }
                root.WaitForExit();
                return root.ExitCode;
            }finally{
                foreach(var item in tracked)if(item.Key!=root.Id)item.Value.Dispose();
            }
        }
    }
}

