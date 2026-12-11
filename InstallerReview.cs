using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml;

namespace ClearSweep
{
    internal static class InstallerReview
    {
        internal const int MinimumAgeDays = 30;
        const int MaximumFiles = 3000, MaximumResults = 250;
        static readonly StringComparer Names = StringComparer.OrdinalIgnoreCase;
        static readonly string[] PackageExtensions = {".msi",".exe",".msix",".appx",".msixbundle",".appxbundle"};
        static readonly string[] ProtectedFolders = {"$Recycle.Bin","System Volume Information","Windows","Windows.old",
            "Program Files","Program Files (x86)","ProgramData","WindowsApps","WpSystem","Recovery"};
        static readonly Regex InstallerName = new Regex(@"(?:setup|installer|bootstrapper)(?:$|[\s._-]|\d)|\binstall\b|安装",
            RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

        [DllImport("msi.dll", CharSet=CharSet.Unicode)]
        static extern uint MsiOpenDatabase(string path, IntPtr mode, out uint database);
        [DllImport("msi.dll", CharSet=CharSet.Unicode)]
        static extern uint MsiDatabaseOpenView(uint database, string sql, out uint view);
        [DllImport("msi.dll")] static extern uint MsiViewExecute(uint view, uint parameters);
        [DllImport("msi.dll")] static extern uint MsiViewFetch(uint view, out uint record);
        [DllImport("msi.dll", CharSet=CharSet.Unicode)]
        static extern uint MsiRecordGetString(uint record, uint field, StringBuilder value, ref uint length);
        [DllImport("msi.dll")] static extern uint MsiCloseHandle(uint handle);

        sealed class Package
        {
            public string Type, Version, Product, ProductCode;
            public bool Verified;
        }

        internal sealed class Target
        {
            public string Path, Stamp;
            public long Bytes;
        }

        static string RequireFolder(string input)
        {
            string directory = ScanExclusions.NormalizePath(Rescue.RequireDirectory(input));
            var drive = new DriveInfo(Path.GetPathRoot(directory));
            if (drive.DriveType != DriveType.Fixed || !drive.IsReady || !Cleanup.AllowedPath(directory) || ProtectedPath(directory))
                throw new IOException("请选择本机固定磁盘上的下载目录或安装包目录。");
            return directory;
        }

        static bool ProtectedPath(string path)
        {
            string topLevel = path.Substring(Path.GetPathRoot(path).Length).Split('\\')[0];
            return new[]{Environment.SpecialFolder.ProgramFiles,Environment.SpecialFolder.ProgramFilesX86,
                Environment.SpecialFolder.CommonApplicationData,Environment.SpecialFolder.ApplicationData,
                Environment.SpecialFolder.LocalApplicationData}.Any(folder => Util.Under(path, Environment.GetFolderPath(folder)))
                || ProtectedFolders.Contains(topLevel, Names);
        }

        static string MsiValue(uint database, string name)
        {
            uint view = 0, record = 0;
            try {
                string query = "SELECT `Value` FROM `Property` WHERE `Property` = '" + name + "'";
                if (MsiDatabaseOpenView(database,query,out view)!=0 || MsiViewExecute(view,0)!=0 || MsiViewFetch(view,out record)!=0)
                    return "";
                var value = new StringBuilder(256);
                uint length = (uint)value.Capacity;
                return MsiRecordGetString(record,1,value,ref length)==0 ? value.ToString() : "";
            } finally {
                if (record != 0) MsiCloseHandle(record);
                if (view != 0) MsiCloseHandle(view);
            }
        }

        static Package ReadMsi(string path)
        {
            uint database;
            if (MsiOpenDatabase(path, IntPtr.Zero, out database) != 0) return null;
            try {
                string code = MsiValue(database,"ProductCode");
                Guid product;
                return new Package {Type="MSI",Version=MsiValue(database,"ProductVersion"),
                    Product=MsiValue(database,"ProductName"),ProductCode=code,Verified=Guid.TryParse(code,out product)};
            } finally { MsiCloseHandle(database); }
        }

        static Package ReadAppPackage(FileStream file, string extension)
        {
            using (var archive = new ZipArchive(file, ZipArchiveMode.Read, true)) {
                bool bundle = extension.EndsWith("bundle",StringComparison.Ordinal);
                string manifest = bundle ? "AppxMetadata/AppxBundleManifest.xml" : "AppxManifest.xml";
                var entry = archive.GetEntry(manifest);
                if (entry == null || entry.Length > 65536) return null;
                using (var stream = entry.Open())
                using (var xml = XmlReader.Create(stream,new XmlReaderSettings {DtdProcessing=DtdProcessing.Prohibit,MaxCharactersInDocument=65536})) {
                    if (xml.MoveToContent()!=XmlNodeType.Element || xml.LocalName!=(bundle?"Bundle":"Package")) return null;
                    while (xml.Read()) {
                        if (xml.NodeType != XmlNodeType.Element || xml.Depth != 1 || xml.LocalName != "Identity") continue;
                        string version = xml.GetAttribute("Version");
                        Version parsed;
                        if (!Version.TryParse(version,out parsed) || String.IsNullOrWhiteSpace(xml.GetAttribute("Name"))) return null;
                        return new Package {Type=extension.Substring(1).ToUpperInvariant(),Version=version,Verified=true};
                    }
                }
            }
            return null;
        }

        static Package ReadPackage(string path)
        {
            string extension = Path.GetExtension(path).ToLowerInvariant();
            using (var file = new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                int first = file.ReadByte(), second = file.ReadByte();
                if (extension==".msi") return first==0xd0 && second==0xcf ? ReadMsi(path) : null;
                if (extension!=".exe") {
                    if (first!='P' || second!='K') return null;
                    file.Position=0;
                    return ReadAppPackage(file,extension);
                }
                string name = Path.GetFileNameWithoutExtension(path);
                if (first!='M' || second!='Z' || name.IndexOf("unins",StringComparison.OrdinalIgnoreCase)>=0) return null;
                var info = FileVersionInfo.GetVersionInfo(path);
                bool metadata = InstallerName.IsMatch(info.FileDescription??"") || InstallerName.IsMatch(info.OriginalFilename??"");
                if (!metadata && !InstallerName.IsMatch(name)) return null;
                return new Package {Type="EXE 安装包",Version=info.ProductVersion??info.FileVersion,
                    Product=info.ProductName,Verified=metadata};
            }
        }

        static CacheReview.Entry Inspect(string path, IEnumerable<AppEntry> apps, bool inventoryComplete,
                                         ScanExclusions exclusions, DateTime cutoff)
        {
            if (!PackageExtensions.Contains(Path.GetExtension(path),Names) || ProtectedPath(path) || !Cleanup.AllowedPath(path))
                return null;
            var info = new FileInfo(path);
            if (!info.Exists || (info.Attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint | FileAttributes.System
                    | FileAttributes.Hidden | FileAttributes.Offline)) != 0 || info.LastWriteTimeUtc > cutoff)
                return null;
            var package = ReadPackage(path);
            if (package == null) return null;
            string reason = "";
            if (exclusions.BlocksPath(path)) reason="命中路径排除规则";
            else if (!inventoryComplete) reason="软件清单读取不完整，仅供查看";
            else if (apps.Any(app=>Cleanup.ReferencesPath(app,path)
                    || (!String.IsNullOrEmpty(package.ProductCode) && Names.Equals(package.ProductCode,app.MsiProduct))
                    || (!String.IsNullOrWhiteSpace(package.Product) && Names.Equals(package.Product.Trim(),app.Name))))
                reason="与已安装软件有关，保留用于修复或回退";
            else if (!package.Verified) reason="安装包身份缺少足够证据，仅供查看";
            return new CacheReview.Entry {App=info.Name, Type=package.Type, Version=package.Version??"", Path=path,
                BrowsePath=info.DirectoryName, Bytes=info.Length, Size=Util.Size(info.Length), CanBrowse=true,
                Modified=info.LastWriteTime.ToString("yyyy-MM-dd",CultureInfo.InvariantCulture),
                Stamp=info.LastWriteTimeUtc.Ticks.ToString(CultureInfo.InvariantCulture)+":"+info.CreationTimeUtc.Ticks.ToString(CultureInfo.InvariantCulture),
                CanClean=reason.Length==0, Reason=reason.Length==0?"安装包可能用于重新安装、修复或回退":reason};
        }

        internal static List<CacheReview.Entry> Scan(string input, ScanControl scan, out string note)
        {
            string directory = RequireFolder(input);
            var exclusions = ScanExclusions.Load();
            if (exclusions.SkipsSearchPath(ScanExclusions.NormalizePath(directory)))
                throw new IOException("所选目录命中排除规则。");
            if (scan!=null) scan.Begin("核对已安装软件和目录归属");
            var warnings = new List<string>();
            var apps = Inventory.Scan(warnings,true,false,scan);
            var rows = new List<CacheReview.Entry>();
            var clock = Stopwatch.StartNew();
            var cutoff = DateTime.UtcNow.AddDays(-MinimumAgeDays);
            int checkedFiles = 0, skipped = 0;
            note = "";
            if (scan!=null && scan.Cancelled) return rows;
            if (scan!=null) scan.Begin("核对所选目录中的安装包");
            foreach (string path in Directory.EnumerateFiles(directory)) {
                if (scan!=null && !scan.Step()) break;
                if (++checkedFiles>MaximumFiles || rows.Count>=MaximumResults || clock.Elapsed.TotalSeconds>=20) {
                    note="已达扫描上限，显示已核对的部分结果。";
                    break;
                }
                try {
                    var entry=Inspect(path,apps,warnings.Count==0,exclusions,cutoff);
                    if (entry!=null) rows.Add(entry);
                } catch (IOException) { skipped++; }
                catch (UnauthorizedAccessException) { skipped++; }
                catch (InvalidDataException) { skipped++; }
                catch (XmlException) { skipped++; }
            }
            if (skipped>0) note += " 有 "+skipped+" 个文件无法核验。";
            return rows.OrderByDescending(row=>row.CanClean).ThenByDescending(row=>row.Bytes).ToList();
        }

        static void CheckTarget(string directory, Target target, IEnumerable<AppEntry> apps,
                                ScanExclusions exclusions, DateTime cutoff)
        {
            if (!Util.LocalPath(target.Path) || target.Path.IndexOf(':',2)>=0 ||
                !Names.Equals(Path.GetFullPath(target.Path),target.Path) || !Names.Equals(Path.GetDirectoryName(target.Path),directory))
                throw new IOException("文件超出本次确认的目录。");
            var current = Inspect(target.Path,apps,true,exclusions,cutoff);
            if (current==null || !current.CanClean || current.Stamp!=target.Stamp || current.Bytes!=target.Bytes)
                throw new IOException("文件或保护状态已变化，请重新扫描："+target.Path);
        }

        internal static string Recycle(string input, Target[] targets, string account)
        {
            if (String.IsNullOrEmpty(account)) throw new IOException("无法核对当前桌面账户，请重新以当前 Windows 用户运行。");
            string directory = RequireFolder(input);
            var warnings = new List<string>();
            var apps = Inventory.Scan(warnings,true,false);
            if (warnings.Count>0) throw new IOException("软件清单读取不完整，无法核对安装包归属。");
            var exclusions = ScanExclusions.Load();
            var cutoff = DateTime.UtcNow.AddDays(-MinimumAgeDays);
            if (targets.Length==0 || targets.Length>MaximumResults || targets.Select(target=>target.Path).Distinct(Names).Count()!=targets.Length)
                throw new IOException("待处理的安装包清单无效。");
            foreach (var target in targets) CheckTarget(directory,target,apps,exclusions,cutoff);
            int completed = 0;
            foreach (var target in targets) {
                try {
                    CheckTarget(directory,target,apps,exclusions,cutoff);
                    using (File.Open(target.Path,FileMode.Open,FileAccess.Read,FileShare.None)) {}
                    ShellRecycle.Move(target.Path);
                    completed++;
                } catch(Exception error) {
                    throw new IOException("已移入回收站 "+completed+" 个安装包。\n"+error.Message,error);
                }
            }
            return "已移入回收站 "+completed+" 个安装包。";
        }
    }
}
