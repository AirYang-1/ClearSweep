using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;

namespace ClearSweep
{
    internal static class Rescue
    {
        internal sealed class PathDetails
        {
            public string Input, Target, Kind, Signature;
            public bool Directory;
        }

        internal sealed class Candidate
        {
            public AppEntry App;
            public string[] Evidence;
            public int Score;
            public bool CanUninstall;
        }

        static string LocalPath(string path)
        {
            try {
                string full = Util.Full(path);
                return Util.LocalPath(full) && full.IndexOf(':', 2) < 0 ? full : "";
            } catch (ArgumentException) { return ""; }
            catch (IOException) { return ""; }
            catch (NotSupportedException) { return ""; }
        }

        static FileAttributes ExistingAttributes(string path)
        {
            if (path.Length == 0) throw new IOException("请选择本机的完整文件或目录路径。");
            var drive = new DriveInfo(Path.GetPathRoot(path));
            if (drive.DriveType != DriveType.Fixed && drive.DriveType != DriveType.Removable)
                throw new IOException("请选择本机固定磁盘或可移动磁盘上的路径。");
            // Read ancestors before the leaf so a reparse point cannot redirect the lookup.
            var chain = new Stack<string>();
            for (string current = path; current != null; current = Path.GetDirectoryName(current)) chain.Push(current);
            FileAttributes attributes = 0;
            foreach (string current in chain) {
                attributes = File.GetAttributes(current);
                if ((attributes & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("路径包含链接或重解析点，请直接选择实际文件或目录。");
            }
            return attributes;
        }

        internal static string RequireDirectory(string input)
        {
            if (!Util.LocalPath(input) || input.IndexOf(':', 2) >= 0)
                throw new IOException("请选择本机的完整目录路径。");
            string path = Path.GetFullPath(input);
            string root = Path.GetPathRoot(path);
            if (path.Length > root.Length) path = path.TrimEnd('\\');
            if ((ExistingAttributes(path) & FileAttributes.Directory) == 0)
                throw new IOException("所选路径不是目录。");
            return path;
        }

        internal static PathDetails Inspect(string input)
        {
            string path = LocalPath(input);
            bool directory = (ExistingAttributes(path) & FileAttributes.Directory) != 0;
            if (directory) return new PathDetails {Input=path, Target=path, Kind="目录", Directory=true, Signature=""};

            string extension = Path.GetExtension(path);
            bool shortcut = String.Equals(extension,".lnk",StringComparison.OrdinalIgnoreCase);
            string target = shortcut ? LocalPath(Util.FilePath(ShortcutTarget(path))) : path;
            if (!String.Equals(Path.GetExtension(target),".exe",StringComparison.OrdinalIgnoreCase))
                throw new IOException(shortcut ? "该快捷方式没有可核对的本机 EXE 目标。" : "请选择 EXE、快捷方式或安装目录。");
            if (shortcut && (ExistingAttributes(target) & FileAttributes.Directory) != 0)
                throw new IOException("快捷方式指向目录，请直接选择该安装目录。");
            return new PathDetails {Input=path, Target=target, Kind=shortcut?"快捷方式":"EXE", Signature=Signature(target)};
        }

        internal static IEnumerable<Candidate> Match(PathDetails path, IEnumerable<AppEntry> apps)
        {
            var matches = new List<Candidate>();
            foreach (var app in apps) {
                var evidence = new List<string>();
                string install = LocalPath(app.Location), executable, arguments;
                Util.SplitCommand(app.Command,out executable,out arguments);
                executable = LocalPath(executable);
                string uninstallerFolder = executable.Length==0 ? "" : Path.GetDirectoryName(executable);
                var compare = StringComparison.OrdinalIgnoreCase;
                int score = 0;
                if (!path.Directory && path.Target.Equals(executable,compare) &&
                    !Path.GetFileName(executable).Equals("msiexec.exe",compare)) {
                    evidence.Add("路径与登记的卸载程序一致"); score += 8;
                }
                if (Util.Under(path.Target,install) && Cleanup.AllowedPath(install)) {
                    bool exact = path.Target.Equals(install,compare);
                    evidence.Add(exact ? "目录与登记的安装位置一致" : "路径位于登记的安装目录内"); score += exact ? 6 : 3;
                }
                if (path.Directory && path.Target.Equals(uninstallerFolder,compare)
                    && Cleanup.AllowedPath(uninstallerFolder)) {
                    evidence.Add("目录与登记的卸载程序所在目录一致"); score += 2;
                }
                string iconPath;
                int iconIndex;
                if (!path.Directory && Icons.Parse(app.IconLocation,out iconPath,out iconIndex,false)
                    && path.Target.Equals(LocalPath(iconPath),compare)) {
                    evidence.Add("路径与登记的显示图标文件一致"); score += 4;
                }
                if (score==0) continue;
                matches.Add(new Candidate {App=app, Evidence=evidence.ToArray(), Score=score,
                    CanUninstall=!app.ReadOnly&&HasLocalUninstaller(executable)});
            }
            return matches.OrderByDescending(item=>item.Score).ThenBy(item=>item.App.Name,StringComparer.CurrentCultureIgnoreCase)
                .ThenBy(item=>item.App.Id,StringComparer.OrdinalIgnoreCase);
        }

        static bool HasLocalUninstaller(string path)
        {
            if (!String.Equals(Path.GetExtension(path),".exe",StringComparison.OrdinalIgnoreCase)) return false;
            try { return (ExistingAttributes(path) & FileAttributes.Directory) == 0; }
            catch (IOException) { return false; }
            catch (UnauthorizedAccessException) { return false; }
        }

        internal static void RequireCurrentRegistration(AppEntry app)
        {
            if ((app.Hive != RegistryHive.CurrentUser && app.Hive != RegistryHive.LocalMachine) ||
                (app.View != RegistryView.Registry32 && app.View != RegistryView.Registry64) ||
                !app.Key.StartsWith(Inventory.UninstallKey + "\\",StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("卸载登记来源无法核对，请重新定位。");
            using (var root = RegistryKey.OpenBaseKey(app.Hive,app.View))
            using (var key = root.OpenSubKey(app.Key)) {
                if (!Cleanup.MatchesRegistration(key,app)) throw new IOException("原卸载登记已变化，请重新定位软件。");
                if (!Cleanup.MatchesDisplayIdentity(key,app))
                    throw new IOException("原卸载登记的版本或发布者已变化，请重新定位软件。");
            }
        }

        internal static void RequireLocalUninstaller(AppEntry app)
        {
            string exe, arguments;
            Util.SplitCommand(app.Command,out exe,out arguments);
            if (!HasLocalUninstaller(LocalPath(exe))) throw new IOException("原卸载程序已不可访问，请重新定位。");
        }

        [ComImport, Guid("000214F9-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IShellLinkPath
        {
            [PreserveSig] int GetPath([Out,MarshalAs(UnmanagedType.LPWStr)] StringBuilder path,int length,IntPtr findData,uint flags);
        }

        internal static string ShortcutTarget(string path)
        {
            object link = Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("00021401-0000-0000-C000-000000000046")));
            try {
                ((IPersistFile)link).Load(path,0);
                var target = new StringBuilder(32768);
                // SLGP_RAWPATH reads the stored target without invoking or resolving the link.
                int result = ((IShellLinkPath)link).GetPath(target,target.Capacity,IntPtr.Zero,4);
                if (result<0) Marshal.ThrowExceptionForHR(result);
                return target.ToString();
            } catch (COMException e) { throw new IOException("无法读取快捷方式的目标。",e); }
            finally { Marshal.ReleaseComObject(link); }
        }

        [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
        struct TrustFile
        {
            public uint Size;
            [MarshalAs(UnmanagedType.LPWStr)] public string Path;
            public IntPtr Handle, Subject;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct TrustData
        {
            public uint Size;
            public IntPtr Policy, Client;
            public uint UI, Revocation, Choice;
            public IntPtr File;
            public uint StateAction;
            public IntPtr State, Url;
            public uint Flags, Context;
            public IntPtr SignatureSettings;
        }

        [DllImport("wintrust.dll", ExactSpelling=true)]
        static extern int WinVerifyTrust(IntPtr window, [In] ref Guid action, [In] ref TrustData data);

        static string Signature(string path)
        {
            var file = new TrustFile {Size=(uint)Marshal.SizeOf(typeof(TrustFile)), Path=path};
            IntPtr pointer = Marshal.AllocHGlobal((int)file.Size);
            Marshal.StructureToPtr(file,pointer,false);
            try {
                // No UI, file trust, cached verification only. No publisher claim for an unverified chain.
                var data = new TrustData {Size=(uint)Marshal.SizeOf(typeof(TrustData)), UI=2, Choice=1, File=pointer, Flags=0x1000};
                var action = new Guid("00AAC56B-CD44-11D0-8CC2-00C04FC295EE");
                int status = WinVerifyTrust(new IntPtr(-1),ref action,ref data);
                if (status==0) return "签名通过本地信任校验";
                if (status==unchecked((int)0x800B0100)) return "未检测到可校验的内嵌签名";
                if (status==unchecked((int)0x80096010)) return "签名与文件内容不符";
                return "签名无法通过本地信任校验";
            } finally { Marshal.DestroyStructure(pointer,typeof(TrustFile)); Marshal.FreeHGlobal(pointer); }
        }
    }
}
