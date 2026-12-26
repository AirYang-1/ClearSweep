using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;

namespace ClearSweep
{
    internal static class FileOrganizer
    {
        const int MaximumEntries = 10000;

        // Attribute probes run from the root down and stop before a link or unverified volume.
        static string TargetStatus(string path, ScanExclusions exclusions, out bool missing)
        {
            missing = false;
            if (!Util.LocalPath(path) || path.IndexOf(':',2)>=0)
                return "目标不是可核验的本地路径，仅供查看";
            try {
                path=Path.GetFullPath(path);
                if (exclusions.SkipsSearchPath(path)) return "目标命中路径排除规则，仅供查看";
                var drive=new DriveInfo(Path.GetPathRoot(path));
                if (drive.DriveType!=DriveType.Fixed || !drive.IsReady)
                    return "目标磁盘未就绪或不是固定本机磁盘，仅供查看";
                var chain=new Stack<string>();
                for (string part=path;part!=null;part=Path.GetDirectoryName(part)) chain.Push(part);
                while (chain.Count>0) {
                    string part=chain.Pop();
                    var attributes=Util.AttributesOrMissing(part);
                    if (!attributes.HasValue) {
                        missing=drive.IsReady && !String.Equals(part,drive.RootDirectory.FullName,StringComparison.OrdinalIgnoreCase);
                        return missing ? "固定本机磁盘上的目标路径已缺失" : "目标磁盘无法核验，仅供查看";
                    }
                    if ((attributes.Value & (FileAttributes.ReparsePoint | FileAttributes.Offline))!=0)
                        return "目标路径含链接或脱机内容，仅供查看";
                }
                return ""; // Existing target.
            } catch (IOException) {}
            catch (UnauthorizedAccessException) {}
            catch (ArgumentException) {}
            catch (NotSupportedException) {}
            return "目标路径无法核验，仅供查看";
        }

        static CacheReview.Entry Inspect(string path, List<AppEntry> apps, bool complete, ScanExclusions exclusions)
        {
            if (FolderReview.IsProtected(path) || !Cleanup.AllowedPath(path)) return null;
            var attributes=File.GetAttributes(path);
            if (!FolderReview.Ordinary(attributes)) return null;
            bool directory=(attributes&FileAttributes.Directory)!=0;
            bool canClean;
            string target="", reason;
            long bytes=0;
            FileSystemInfo identity;
            if (directory) {
                if (Directory.EnumerateFileSystemEntries(path).Any()) return null;
                identity=new DirectoryInfo(path);
                reason="确认目录中没有子项";
                canClean=true;
            } else {
                if (!String.Equals(Path.GetExtension(path),".lnk",StringComparison.OrdinalIgnoreCase)) return null;
                var file=new FileInfo(path);
                identity=file;
                bytes=file.Length;
                try {
                    target=Util.FilePath(Rescue.ShortcutTarget(path));
                    reason=TargetStatus(target,exclusions,out canClean);
                } catch (IOException) {
                    reason="无法读取快捷方式目标，仅供查看";
                    canClean=false;
                }
                if (reason.Length==0) return null;
            }
            string protection=exclusions.BlocksPath(path) ? "命中路径排除规则"
                : !complete ? "软件清单读取不完整，仅供查看"
                : apps.Any(app=>Cleanup.ReferencesPath(app,path)) ? "与已安装软件有关，保留此项目" : "";
            return new CacheReview.Entry {App=identity.Name,Type=directory?"空文件夹":"快捷方式",Path=path,
                Target=target,BrowsePath=Path.GetDirectoryName(path),Bytes=bytes,Size=Util.Size(bytes),CanBrowse=true,
                Stamp=FolderReview.Stamp(identity)+":"+target,CanClean=canClean&&protection.Length==0,
                Reason=protection.Length==0?reason:protection};
        }

        internal static List<CacheReview.Entry> Scan(string input, ScanControl scan, out string note)
        {
            string directory=FolderReview.RequireDirectory(input);
            var exclusions=ScanExclusions.Load();
            if (exclusions.SkipsSearchPath(directory)) throw new IOException("所选目录命中排除规则。");
            if (scan!=null) scan.Begin("核对已安装软件和目录归属");
            var warnings=new List<string>();
            var apps=Inventory.Scan(warnings,true,false,scan);
            var rows=new List<CacheReview.Entry>();
            note="";
            if (scan!=null && scan.Cancelled) return rows;
            if (scan!=null) scan.Begin("查找快捷方式和空文件夹");
            var pending=new Stack<string>();
            pending.Push(directory);
            var clock=Stopwatch.StartNew();
            int count=0, skipped=0;
            bool limited=false;
            while (pending.Count>0 && !limited && (scan==null || !scan.Cancelled)) {
                string parent=pending.Pop();
                try {
                    if (!(parent==directory ? Cleanup.CanBrowseFolder(parent) : Cleanup.AllowedPath(parent)) || FolderReview.IsProtected(parent) ||
                        !FolderReview.Ordinary(File.GetAttributes(parent))) continue;
                    foreach (string path in Directory.EnumerateFileSystemEntries(parent)) {
                        if (scan!=null && !scan.Step()) break;
                        if (++count>MaximumEntries || rows.Count>=FolderReview.MaximumResults || clock.Elapsed.TotalSeconds>=20) {
                            limited=true;
                            break;
                        }
                        try {
                            var attributes=File.GetAttributes(path);
                            if (!FolderReview.Ordinary(attributes) || exclusions.SkipsSearchPath(path)) continue;
                            bool childDirectory=(attributes&FileAttributes.Directory)!=0;
                            if (!childDirectory && !String.Equals(Path.GetExtension(path),".lnk",StringComparison.OrdinalIgnoreCase)) continue;
                            var row=Inspect(path,apps,warnings.Count==0,exclusions);
                            if (row!=null) rows.Add(row);
                            else if (childDirectory && !FolderReview.IsProtected(path)) pending.Push(path);
                        } catch (IOException) { skipped++; }
                        catch (UnauthorizedAccessException) { skipped++; }
                    }
                } catch (IOException) { skipped++; }
                catch (UnauthorizedAccessException) { skipped++; }
            }
            if (limited) note="已达扫描上限，显示已核对的部分结果。";
            if (skipped>0) note+=" 有 "+skipped+" 个项目无法核验。";
            return rows.OrderByDescending(row=>row.CanClean).ThenBy(row=>row.Type,StringComparer.Ordinal)
                .ThenBy(row=>row.Path,StringComparer.OrdinalIgnoreCase).ToList();
        }

        internal static string Recycle(string input, FolderReview.Target[] targets, string account, Action<string,string> receipt=null)
        {
            return FolderReview.Recycle(input,targets,account,true,"个整理项目",
                (path,apps,exclusions)=>Inspect(path,apps,true,exclusions),receipt);
        }
    }
}
