using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace ClearSweep
{
    internal static class DownloadReview
    {
        static readonly StringComparer Names=StringComparer.OrdinalIgnoreCase;
        static readonly string[] Documents={".pdf",".doc",".docx",".ppt",".pptx",".xls",".xlsx",".odt",".epub",".txt",".md",".csv",".rtf"};
        static readonly string[] Archives={".zip",".7z",".rar",".tar",".gz",".bz2",".xz"};
        static readonly string[] Images={".png",".jpg",".jpeg",".gif",".webp",".bmp",".svg",".tif",".tiff",".heic"};
        static readonly string[] Media={".mp4",".mkv",".mov",".webm",".avi",".mp3",".wav",".flac",".m4a",".ogg"};
        static readonly string[] Installers={".msix",".appx",".msixbundle",".appxbundle",".msi",".msp"};
        static readonly string[] Incomplete={".crdownload",".download",".part",".tmp"};

        [DllImport("kernel32.dll", CharSet=CharSet.Unicode)]
        static extern SafeFileHandle CreateFile(string path,uint access,uint share,IntPtr security,uint disposition,uint flags,IntPtr template);

        static DateTime Cutoff(int age)
        {
            if(age!=7 && age!=30 && age!=90)throw new ArgumentException("请选择 7、30 或 90 天筛选范围。");
            return DateTime.UtcNow.AddDays(-age);
        }

        static string Category(string path)
        {
            string extension=Path.GetExtension(path);
            if(Documents.Contains(extension,Names))return "文档与数据";
            if(Archives.Contains(extension,Names))return "压缩文件";
            if(Images.Contains(extension,Names))return "图片";
            if(Media.Contains(extension,Names))return "音视频";
            if(Installers.Contains(extension,Names)||CacheReview.IsProtectedFileExtension(path))return "程序与安装包";
            if(Incomplete.Contains(extension,Names))return "未完成或临时文件";
            return "其他文件";
        }

        static string Source(string path)
        {
            try {
                using(var marker=CreateFile(path+":Zone.Identifier",0x80000000,7,IntPtr.Zero,3,0x80,IntPtr.Zero)) {
                    if(marker.IsInvalid)return "所选目录 · 来源未标记";
                    using(var reader=new StreamReader(new FileStream(marker,FileAccess.Read))) {
                        // Inspect only the zone marker. Web addresses or download tokens are not returned.
                        var chars=new char[1024];
                        var lines=new string(chars,0,reader.ReadBlock(chars,0,chars.Length)).Split(new[]{'\r','\n'},StringSplitOptions.RemoveEmptyEntries);
                        if(lines.Any(line=>line.Trim()=="ZoneId=3"||line.Trim()=="ZoneId=4"))
                            return "带 Windows 互联网下载标记";
                        if(lines.Any(line=>line.Trim()=="ZoneId=1"||line.Trim()=="ZoneId=2"))
                            return "带 Windows 网络区域标记";
                    }
                }
            } catch(IOException) {}
            catch(UnauthorizedAccessException) {}
            return "所选目录 · 来源未标记";
        }

        static CacheReview.Entry Inspect(string path, List<AppEntry> apps, bool complete, ScanExclusions exclusions, DateTime cutoff, bool source)
        {
            if(FolderReview.IsProtected(path)||!Cleanup.AllowedPath(path))return null;
            var info=new FileInfo(path);
            if(!info.Exists||!FolderReview.Ordinary(info.Attributes)||info.LastWriteTimeUtc>cutoff)return null;
            string type=Category(path);
            string reason="";
            switch(type) {
                case "程序与安装包": reason="程序或安装包可在对应入口审阅";break;
                case "未完成或临时文件": reason="可能仍在下载或使用，仅供查看";break;
                case "其他文件": reason="文件类型需要人工核对，仅供查看";break;
            }
            if (exclusions.BlocksPath(path)) reason="命中路径排除规则";
            else if(ModelReview.IsModelPath(path)) reason=ModelReview.Protected;
            else if(WindowsStorage.ProtectedPath(path)) reason=WindowsStorage.Protected;
            else if(!complete)reason="软件清单读取不完整，仅供查看";
            else if(apps.Any(app=>Cleanup.ReferencesPath(app,path)))reason="与已安装软件有关，保留此文件";
            return new CacheReview.Entry {App=info.Name,Type=type,Path=path,BrowsePath=info.DirectoryName,
                Target=source?Source(path):"",Bytes=info.Length,Size=Util.Size(info.Length),CanBrowse=true,
                CanClean=reason.Length==0,Reason=reason.Length==0?"请核对这份下载文件是否仍需保留":reason,
                Stamp=FolderReview.Stamp(info),Modified=info.LastWriteTime.ToString("yyyy-MM-dd",CultureInfo.InvariantCulture),Group=type};
        }

        internal static List<CacheReview.Entry> Scan(string input, int age, ScanControl scan, out string note)
        {
            var cutoff=Cutoff(age);
            string root=FolderReview.RequireDirectory(input);
            var exclusions=ScanExclusions.Load();
            if(exclusions.SkipsSearchPath(root))throw new IOException("所选目录命中排除规则。");
            if(scan!=null)scan.Begin("核对已安装软件和目录归属");
            var warnings=new List<string>();
            var apps=Inventory.Scan(warnings,true,false,scan);
            var results=new List<CacheReview.Entry>();
            var clock=Stopwatch.StartNew();
            int checkedFiles=0, skipped=0;
            note="";
            if(scan!=null&&scan.Cancelled)return results;
            if(scan!=null)scan.Begin("按修改日期和文件类型审阅下载");
            foreach(string path in Directory.EnumerateFiles(root)) {
                if(scan!=null&&!scan.Step())break;
                if(++checkedFiles>3000||results.Count>=FolderReview.MaximumResults||clock.Elapsed.TotalSeconds>=20) {
                    note="已达检查上限，显示已核对的部分结果。";
                    break;
                }
                try {
                    var entry=Inspect(path,apps,warnings.Count==0,exclusions,cutoff,true);
                    if(entry!=null)results.Add(entry);
                } catch(IOException) {skipped++;}
                catch(UnauthorizedAccessException) {skipped++;}
            }
            if(skipped>0)note+=" 有 "+skipped+" 个项目未能核验。";
            var groups=results.GroupBy(row=>row.Type).OrderByDescending(group=>group.Sum(row=>row.Bytes))
                .ThenBy(group=>group.Key,StringComparer.Ordinal);
            var rows=new List<CacheReview.Entry>();
            foreach(var group in groups) {
                string title=group.Key+" · "+group.Count()+" 项 · "+Util.Size(group.Sum(row=>row.Bytes));
                foreach(var row in group.OrderByDescending(item=>item.Bytes).ThenBy(item=>item.Path,Names)) {
                    row.GroupTitle=title;
                    rows.Add(row);
                }
            }
            return rows;
        }

        internal static string Recycle(string input, int age, FolderReview.Target[] targets, string account, Action<string,string> receipt=null)
        {
            var cutoff=Cutoff(age);
            return FolderReview.Recycle(input,targets,account,false,"个下载文件",
                (path,apps,exclusions)=>Inspect(path,apps,true,exclusions,cutoff,false),receipt);
        }
    }
}
