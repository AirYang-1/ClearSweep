using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;

namespace ClearSweep
{
    // Explicitly chosen folders and the final checks shared by file review tools.
    internal static class FolderReview
    {
        internal const int MaximumResults = 250;
        static readonly StringComparer Names = StringComparer.OrdinalIgnoreCase;
        static readonly string[] ProtectedFolders = {"$Recycle.Bin","System Volume Information","Windows","Windows.old",
            "Program Files","Program Files (x86)","ProgramData","WindowsApps","WpSystem","Recovery"};

        internal sealed class Target
        {
            public string Path, Stamp;
            public long Bytes;
        }

        internal static string RequireDirectory(string input)
        {
            string path = ScanExclusions.NormalizePath(Rescue.RequireDirectory(input));
            var drive = new DriveInfo(Path.GetPathRoot(path));
            if (drive.DriveType != DriveType.Fixed || !drive.IsReady || !Cleanup.CanBrowseFolder(path) || IsProtected(path))
                throw new IOException("请选择本机固定磁盘上的文件目录。");
            return path;
        }

        internal static bool IsProtected(string path)
        {
            string topLevel = path.Substring(Path.GetPathRoot(path).Length).Split('\\')[0];
            return new[]{Environment.SpecialFolder.ProgramFiles,Environment.SpecialFolder.ProgramFilesX86,
                Environment.SpecialFolder.CommonApplicationData,Environment.SpecialFolder.ApplicationData,
                Environment.SpecialFolder.LocalApplicationData,Environment.SpecialFolder.Startup,
                Environment.SpecialFolder.CommonStartup}.Any(folder => Util.Under(path, Environment.GetFolderPath(folder)))
                || ProtectedFolders.Contains(topLevel, Names);
        }

        internal static bool Ordinary(FileAttributes attributes)
        {
            return (attributes & (FileAttributes.ReparsePoint | FileAttributes.System | FileAttributes.Hidden | FileAttributes.Offline)) == 0;
        }

        internal static string Stamp(FileSystemInfo info)
        {
            return info.LastWriteTimeUtc.Ticks.ToString(CultureInfo.InvariantCulture)+":"+
                info.CreationTimeUtc.Ticks.ToString(CultureInfo.InvariantCulture);
        }

        internal static string Recycle(string input, Target[] targets, string account, bool recursive, string label,
                                       Func<string,List<AppEntry>,ScanExclusions,CacheReview.Entry> inspect,
                                       Action<string,string> receipt=null)
        {
            if (String.IsNullOrEmpty(account)) throw new IOException("无法核对当前桌面账户，请重新以当前 Windows 用户运行。");
            string directory = RequireDirectory(input);
            if (targets.Length==0 || targets.Length>MaximumResults || targets.Select(target=>target.Path).Distinct(Names).Count()!=targets.Length)
                throw new IOException("待处理的项目清单无效。");
            var warnings = new List<string>();
            var apps = Inventory.Scan(warnings,true,false);
            if (warnings.Count>0) throw new IOException("软件清单读取不完整，无法核对项目归属。");
            var exclusions = ScanExclusions.Load();

            Action<Target> verify = target => {
                if (!Util.LocalPath(target.Path) || target.Path.IndexOf(':',2)>=0 ||
                    !Names.Equals(Path.GetFullPath(target.Path),target.Path) || Names.Equals(target.Path,directory) ||
                    (recursive ? !Util.Under(target.Path,directory) : !Names.Equals(Path.GetDirectoryName(target.Path),directory)))
                    throw new IOException("项目超出本次确认的目录。");
                var current = inspect(target.Path,apps,exclusions);
                if (current==null || !current.CanClean || current.Stamp!=target.Stamp || current.Bytes!=target.Bytes)
                    throw new IOException("文件或保护状态已变化，请重新扫描："+target.Path);
            };
            foreach (var target in targets) verify(target);
            int completed = 0;
            foreach (var target in targets) {
                try {
                    verify(target);
                    if (File.Exists(target.Path))
                        using (File.Open(target.Path,FileMode.Open,FileAccess.Read,FileShare.None)) {}
                    string destination=ShellRecycle.MoveChecked(target.Path, () => verify(target));
                    if(receipt!=null)receipt(target.Path,destination);
                    completed++;
                } catch(Exception error) {
                    throw new IOException("已移入回收站 "+completed+" "+label+"。\n"+error.Message,error);
                }
            }
            return "已移入回收站 "+completed+" "+label+"。";
        }
    }
}
