using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Principal;

namespace ClearSweep
{
    internal static class DesktopAccount
    {
        internal const string Blocked = "无法确认运行账户与桌面账户一致。请使用登录桌面的账户重新打开 ClearSweep。";

        [DllImport("user32.dll")] static extern IntPtr GetShellWindow();
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
        [DllImport("kernel32.dll")] static extern IntPtr OpenProcess(uint access, bool inherit, uint processId);
        [DllImport("advapi32.dll")] static extern bool OpenProcessToken(IntPtr process, uint access, out IntPtr token);
        [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);

        internal static string Match(SecurityIdentifier current,SecurityIdentifier desktop)
        {
            if(current==null||!current.Equals(desktop)
                ||current.IsWellKnown(WellKnownSidType.LocalSystemSid)
                ||current.IsWellKnown(WellKnownSidType.LocalServiceSid)
                ||current.IsWellKnown(WellKnownSidType.NetworkServiceSid))return "";
            return current.Value;
        }

        // Compare token users, never account names, profile paths or the active
        // console session. The shell belongs to this interactive desktop.
        internal static string VerifiedSid()
        {
            IntPtr window=GetShellWindow();
            uint pid;
            if(window==IntPtr.Zero||GetWindowThreadProcessId(window,out pid)==0||pid==0)return "";
            IntPtr process=OpenProcess(0x1000,false,pid); // PROCESS_QUERY_LIMITED_INFORMATION
            if(process==IntPtr.Zero)return "";
            try {
                IntPtr token;
                if(!OpenProcessToken(process,0x0008,out token))return ""; // TOKEN_QUERY
                try {
                    using(var shell=new WindowsIdentity(token))
                    using(var current=WindowsIdentity.GetCurrent()) {
                        uint latest;
                        if(GetShellWindow()!=window||GetWindowThreadProcessId(window,out latest)==0||latest!=pid)return "";
                        return Match(current.User,shell.User);
                    }
                } finally {CloseHandle(token);}
            } finally {CloseHandle(process);}
        }

        internal static string Require()
        {
            string sid=VerifiedSid();
            if(sid.Length==0)throw new IOException(Blocked);
            return sid;
        }

        internal static void Require(string expected)
        {
            if(Require()!=expected)throw new IOException(Blocked);
        }
    }
}
