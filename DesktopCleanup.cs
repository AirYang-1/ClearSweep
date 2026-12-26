using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;

namespace ClearSweep
{
    internal static class DesktopCleanup
    {
        [StructLayout(LayoutKind.Sequential)]
        struct RecycleBinInfo
        {
            public uint Size;
            public long Bytes;
            public long Count;
        }

        [DllImport("shell32.dll", CharSet=CharSet.Unicode)]
        static extern int SHQueryRecycleBin(string root, ref RecycleBinInfo info);
        [DllImport("shell32.dll", CharSet=CharSet.Unicode)]
        static extern int SHEmptyRecycleBin(IntPtr owner, string root, uint flags);
        [DllImport("kernel32.dll", CharSet=CharSet.Unicode)]
        static extern bool GetVolumeNameForVolumeMountPoint(string root, StringBuilder volume, uint capacity);
        [DllImport("user32.dll", SetLastError=true)]
        static extern bool OpenClipboard(IntPtr owner);
        [DllImport("user32.dll")]
        static extern bool CloseClipboard();
        [DllImport("user32.dll")]
        static extern uint GetClipboardSequenceNumber();
        [DllImport("user32.dll")]
        static extern int CountClipboardFormats();
        [DllImport("user32.dll", SetLastError=true)]
        static extern bool EmptyClipboard();

        internal sealed class Bin
        {
            public string root { get; set; }
            public long bytes { get; set; }
            public long count { get; set; }
            public bool readable { get; set; }
            public string volume { get; set; }
            public string detail { get; set; }
        }

        static void RequireAccount(string account, string expected)
        {
            if (String.IsNullOrEmpty(account) || !String.Equals(account, expected, StringComparison.Ordinal))
                throw new IOException("无法核对当前桌面账户。请用登录 Windows 的账户运行 ClearSweep。");
        }

        static bool IsDriveRoot(string root)
        {
            return root != null && root.Length == 3 && root[0] >= 'A' && root[0] <= 'Z' &&
                   root[1] == ':' && root[2] == '\\';
        }

        static bool IsLocalDisk(DriveType type)
        {
            return type == DriveType.Fixed || type == DriveType.Removable;
        }

        static Bin QueryBin(string root)
        {
            if (!IsDriveRoot(root)) throw new ArgumentException("请选择一块本机磁盘。");
            var bin = new Bin {root=root, volume="", detail="磁盘未就绪或不可访问"};
            try {
                var drive = new DriveInfo(root);
                if (!IsLocalDisk(drive.DriveType) || !drive.IsReady) return bin;
                var volume = new StringBuilder(64);
                if (GetVolumeNameForVolumeMountPoint(root, volume, (uint)volume.Capacity))
                    bin.volume = volume.ToString();
                var info = new RecycleBinInfo {Size=(uint)Marshal.SizeOf(typeof(RecycleBinInfo))};
                int status = SHQueryRecycleBin(root, ref info);
                if (status != 0 || info.Bytes < 0 || info.Count < 0) {
                    bin.detail = "Windows 无法读取（0x" + status.ToString("X8") + "）";
                    return bin;
                }
                bin.bytes = info.Bytes;
                bin.count = info.Count;
                bin.readable = true;
                bin.detail = bin.volume.Length > 0 ? "" : "卷标识无法核对";
            } catch (IOException) {}
            catch (UnauthorizedAccessException) {}
            return bin;
        }

        internal static object QueryBins(string account)
        {
            RequireAccount(account, account);
            var volumes = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var items = DriveInfo.GetDrives().Where(drive=>IsDriveRoot(drive.Name) && IsLocalDisk(drive.DriveType))
                .OrderBy(drive=>drive.Name,StringComparer.Ordinal).Select(drive=>QueryBin(drive.Name))
                .Where(bin=>!bin.readable || String.IsNullOrEmpty(bin.volume) || volumes.Add(bin.volume)).ToArray();
            return new {account, items};
        }

        internal static object EmptyBin(string account, string expected, string root, string volume, long count, long bytes)
        {
            // ClearSweep presents the drive-specific confirmation before starting the native operation.
            return EmptyVerifiedBin(account, expected, root, volume, count, bytes, QueryBin,
                drive=>SHEmptyRecycleBin(IntPtr.Zero,drive,1 | 2 | 4));
        }

        internal static object EmptyVerifiedBin(string account, string expected, string root, string volume, long count, long bytes,
                                                Func<string,Bin> query, Func<string,int> empty)
        {
            RequireAccount(account, expected);
            if (!IsDriveRoot(root) || String.IsNullOrEmpty(volume) || count <= 0 || bytes < 0)
                throw new ArgumentException("缺少已确认的磁盘及回收站数据，请重新读取。");
            var before = query(root);
            if (!before.readable || before.volume != volume || before.count != count || before.bytes != bytes)
                throw new IOException("磁盘或回收站内容已变化，请重新读取并确认。");
            int status = empty(root);
            var after = query(root);
            string message;
            if (status != 0)
                message = "Windows 返回 0x" + status.ToString("X8") + "。请检查该盘回收站的当前状态。";
            else if (!after.readable || after.volume != volume)
                message = "清空请求已结束，当前无法核验结果。";
            else if (after.count != 0)
                message = "清空请求已结束，Windows 仍报告 " + after.count + " 项。";
            else
                message = "已清空 " + root.Substring(0,2) + " 的回收站。";
            bool verifiedEmpty=status==0 && after.readable && after.volume==volume && after.count==0;
            return new {item=after, message, verifiedEmpty};
        }

        static T WithClipboard<T>(Func<T> action)
        {
            if (!OpenClipboard(IntPtr.Zero)) throw new IOException("剪贴板正在使用，请稍后重试。");
            try { return action(); }
            finally { CloseClipboard(); }
        }

        internal static object InspectClipboard(string account)
        {
            RequireAccount(account, account);
            return WithClipboard(() => {
                uint sequence = GetClipboardSequenceNumber();
                if (sequence == 0) throw new IOException("无法核对当前剪贴板状态。");
                return new {account, sequence, hasContent=CountClipboardFormats()>0};
            });
        }

        internal static object ClearClipboard(string account, string expected, uint sequence)
        {
            RequireAccount(account, expected);
            return WithClipboard(() => {
                bool cleared = ClearVerifiedClipboard(sequence, GetClipboardSequenceNumber, CountClipboardFormats, EmptyClipboard);
                return new {cleared};
            });
        }

        internal static bool ClearVerifiedClipboard(uint expected, Func<uint> sequence, Func<int> formats, Func<bool> empty)
        {
            if (expected == 0 || sequence() != expected)
                throw new IOException("剪贴板内容已变化，请重新确认。");
            if (formats() == 0) return false;
            if (!empty()) throw new Win32Exception(Marshal.GetLastWin32Error(), "Windows 无法清除当前剪贴板。");
            return true;
        }
    }
}
