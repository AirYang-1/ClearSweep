using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using FILETIME = System.Runtime.InteropServices.ComTypes.FILETIME;
using System.Security.Cryptography;
using Microsoft.Win32.SafeHandles;

namespace ClearSweep
{
    internal static class DuplicateReview
    {
        const int EntryLimit = 20000;
        const long ByteLimit = 8L * 1024 * 1024 * 1024;
        static readonly StringComparer Names = StringComparer.OrdinalIgnoreCase;
        static readonly string[] StorePackages = {".msix",".appx",".msixbundle",".appxbundle"};

        [StructLayout(LayoutKind.Sequential)]
        struct FileInformation
        {
            public uint Attributes;
            public FILETIME Created, Accessed, Modified;
            public uint Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
        }

        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool GetFileInformationByHandle(SafeFileHandle file, out FileInformation information);

        sealed class FileRecord
        {
            public string Path, Id, Stamp, Hash;
            public long Bytes;
            public uint Links;
        }

        internal sealed class Selection
        {
            public FolderReview.Target Target;
            public string Hash, KeepPath, KeepStamp;
        }

        static FileRecord ReadRecord(string path, FileStream stream)
        {
            FileInformation info;
            if (!GetFileInformationByHandle(stream.SafeFileHandle,out info) ||
                (info.IndexHigh==0 && info.IndexLow==0) || info.Links==0 ||
                !FolderReview.Ordinary((FileAttributes)info.Attributes))
                throw new IOException("无法确认文件身份。");
            string id = String.Format("{0:X8}:{1:X8}{2:X8}",info.Volume,info.IndexHigh,info.IndexLow);
            long bytes = ((long)info.SizeHigh<<32) | info.SizeLow;
            string stamp = String.Format("{0}:{1:X8}{2:X8}:{3:X8}{4:X8}:{5}:{6}",id,
                info.Created.dwHighDateTime,info.Created.dwLowDateTime,
                info.Modified.dwHighDateTime,info.Modified.dwLowDateTime,info.Links,bytes);
            return new FileRecord {Path=path,Id=id,Stamp=stamp,Bytes=bytes,Links=info.Links};
        }

        internal static void RequireSingleFile(string path,FileStream stream)
        {
            if (ReadRecord(path,stream).Links!=1) throw new IOException("共用文件不能按跟踪记录回收。");
        }

        static string Digest(FileStream stream, byte[] buffer, Func<bool> keepReading)
        {
            using (var hash=SHA256.Create()) {
                int count;
                while ((count=stream.Read(buffer,0,buffer.Length))>0) {
                    if (!keepReading()) throw new OperationCanceledException();
                    hash.TransformBlock(buffer,0,count,buffer,0);
                }
                hash.TransformFinalBlock(new byte[0],0,0);
                return BitConverter.ToString(hash.Hash).Replace("-","");
            }
        }

        static bool AllowedFile(string path, ScanExclusions exclusions)
        {
            if (FolderReview.IsProtected(path) || WindowsStorage.ProtectedPath(path) ||
                !Cleanup.AllowedPath(path) || exclusions.BlocksPath(path)) return false;
            var attrs=File.GetAttributes(path);
            return FolderReview.Ordinary(attrs) && (attrs&FileAttributes.Directory)==0;
        }

        static string Protection(FileRecord file, List<AppEntry> apps, bool complete)
        {
            if (ModelReview.IsModelPath(file.Path)) return ModelReview.Protected;
            if (file.Links>1) return "硬链接指向同一份文件，仅供查看";
            if (!complete) return "软件清单读取不完整，仅供查看";
            if (CacheReview.IsProtectedFileExtension(file.Path) || StorePackages.Contains(Path.GetExtension(file.Path),Names)
                || apps.Any(app=>Cleanup.ReferencesPath(app,file.Path)))
                return "程序、脚本或与已安装软件有关的文件，仅供查看";
            return "";
        }

        static CacheReview.Entry Entry(FileRecord file, List<AppEntry> apps, bool complete, string title)
        {
            string reason=Protection(file,apps,complete);
            return new CacheReview.Entry {App=Path.GetFileName(file.Path),Type=file.Links>1?"硬链接":"独立文件",
                Path=file.Path,BrowsePath=Path.GetDirectoryName(file.Path),Bytes=file.Bytes,Size=Util.Size(file.Bytes),
                Stamp=file.Stamp,Group=file.Hash,GroupTitle=title,CanBrowse=true,CanClean=reason.Length==0,
                Reason=reason.Length==0?"SHA-256 内容一致":reason};
        }

        internal static List<CacheReview.Entry> Scan(string input, ScanControl scan, out string note)
        {
            string root=FolderReview.RequireDirectory(input);
            var exclusions=ScanExclusions.Load();
            if (exclusions.SkipsSearchPath(root)) throw new IOException("所选目录命中排除规则。");
            var warnings=new List<string>();
            if(scan!=null)scan.Begin("核对已安装软件和目录归属");
            var apps=Inventory.Scan(warnings,true,false,scan);
            var pending=new Stack<string>();
            pending.Push(root);
            var clock=Stopwatch.StartNew();
            var sizes=new Dictionary<long,List<string>>();
            int checkedEntries=0, skipped=0, tooLarge=0;
            bool treeLimited=false;
            if(scan!=null&&!scan.Cancelled)scan.Begin("按文件大小筛选");
            while (pending.Count>0 && !treeLimited && (scan==null || !scan.Cancelled)) {
                string parent=pending.Pop();
                try {
                    if (!(parent==root ? Cleanup.CanBrowseFolder(parent) : Cleanup.AllowedPath(parent)) || !FolderReview.Ordinary(File.GetAttributes(parent))) continue;
                    foreach (string path in Directory.EnumerateFileSystemEntries(parent)) {
                        if (scan!=null&&!scan.Step()) break;
                        if (++checkedEntries>EntryLimit || clock.Elapsed.TotalSeconds>=20) {
                            treeLimited=true;
                            break;
                        }
                        try {
                            if (FolderReview.IsProtected(path) || WindowsStorage.ProtectedPath(path) || exclusions.SkipsSearchPath(path)) continue;
                            var attrs=File.GetAttributes(path);
                            if (!FolderReview.Ordinary(attrs)) continue;
                            if ((attrs&FileAttributes.Directory)!=0) {
                                pending.Push(path);
                                continue;
                            }
                            long bytes=new FileInfo(path).Length;
                            if (bytes<=0) continue;
                            if (bytes>ByteLimit) {tooLarge++;continue;}
                            List<string> candidates;
                            if (!sizes.TryGetValue(bytes,out candidates)) sizes[bytes]=candidates=new List<string>();
                            candidates.Add(path);
                        } catch(IOException) { skipped++; }
                        catch(UnauthorizedAccessException) { skipped++; }
                    }
                } catch(IOException) { skipped++; }
                catch(UnauthorizedAccessException) { skipped++; }
            }

            var groups=new Dictionary<string,List<FileRecord>>(StringComparer.Ordinal);
            var hashed=new Dictionary<string,string>(StringComparer.Ordinal);
            var buffer=new byte[128*1024];
            long budget=ByteLimit;
            bool hashLimited=false, budgetLimited=false;
            clock.Restart();
            if(scan!=null&&!scan.Cancelled)scan.Begin("计算内容 SHA-256");
            foreach (var size in sizes.Where(item=>item.Value.Count>1).OrderByDescending(item=>item.Key)) {
                if (hashLimited || (scan!=null&&scan.Cancelled)) break;
                foreach (string path in size.Value.OrderBy(value=>value,Names)) {
                    if(scan!=null&&!scan.Step())break;
                    if(clock.Elapsed.TotalSeconds>=35) {hashLimited=true;break;}
                    try {
                        if(!AllowedFile(path,exclusions))continue;
                        using(var stream=File.Open(path,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                            var file=ReadRecord(path,stream);
                            if(file.Bytes!=size.Key) {skipped++;continue;}
                            if(!hashed.TryGetValue(file.Stamp,out file.Hash)) {
                                if(file.Bytes>budget) {budgetLimited=true;continue;}
                                budget-=file.Bytes;
                                file.Hash=Digest(stream,buffer,()=>clock.Elapsed.TotalSeconds<35&&(scan==null||!scan.Cancelled));
                                if(file.Stamp!=ReadRecord(path,stream).Stamp) {skipped++;continue;}
                                hashed[file.Stamp]=file.Hash;
                            }
                            List<FileRecord> group;
                            if(!groups.TryGetValue(file.Hash,out group))groups[file.Hash]=group=new List<FileRecord>();
                            group.Add(file);
                        }
                    } catch(OperationCanceledException) {hashLimited=true;break;}
                    catch(IOException) {skipped++;}
                    catch(UnauthorizedAccessException) {skipped++;}
                }
            }
            var rows=new List<CacheReview.Entry>();
            int number=0;
            foreach(var group in groups.Values.Where(files=>files.Count>1)
                         .OrderByDescending(files=>files[0].Bytes).ThenBy(files=>files[0].Path,Names)) {
                if(rows.Count>=FolderReview.MaximumResults) {hashLimited=true;break;}
                var shown=group.Take(FolderReview.MaximumResults-rows.Count).ToArray();
                if(shown.Length<group.Count)hashLimited=true;
                if(shown.Length<2)break;
                int copies=shown.Select(file=>file.Id).Distinct().Count();
                string title="重复组 "+(++number)+" · "+copies+" 份独立文件 · "+shown.Length+" 个路径";
                rows.AddRange(shown.Select(file=>Entry(file,apps,warnings.Count==0,title)));
            }
            note=treeLimited||hashLimited||budgetLimited?"已达检查上限，显示已完成核验的部分结果。":"";
            if(skipped>0)note+=" 有 "+skipped+" 个项目未能核验。";
            if(tooLarge>0)note+=" 有 "+tooLarge+" 个文件超过单次哈希上限。";
            return rows;
        }

        internal static string Recycle(string input, Selection[] selections, string account, Action<string,string> receipt=null)
        {
            if(String.IsNullOrEmpty(account))throw new IOException("无法核对当前桌面账户，请重新以当前 Windows 用户运行。");
            string root=FolderReview.RequireDirectory(input);
            var selected=selections.ToDictionary(item=>item.Target.Path,Names);
            foreach(var item in selections) {
                if(!Util.LocalPath(item.KeepPath) || item.KeepPath.IndexOf(':',2)>=0 ||
                    !Names.Equals(Path.GetFullPath(item.KeepPath),item.KeepPath) ||
                    !Util.Under(item.KeepPath,root) || Names.Equals(item.KeepPath,root) ||
                    selected.ContainsKey(item.KeepPath) || String.IsNullOrEmpty(item.KeepStamp) ||
                    String.IsNullOrEmpty(item.Hash) || item.Hash.Length!=64)
                    throw new IOException("每组须保留一份可核验的独立文件。请重新选择。");
            }
            var checkedHashes=new Dictionary<string,string>(StringComparer.Ordinal);
            var buffer=new byte[128*1024];
            long remaining=ByteLimit;
            Func<string,string,string,ScanExclusions,FileRecord> verify = (path, stamp, expectedHash, rules) => {
                if(!AllowedFile(path,rules))throw new IOException("文件受到保护，请重新扫描。");
                using(var stream=File.Open(path,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                    var file=ReadRecord(path,stream);
                    if(file.Stamp!=stamp || file.Bytes<=0)throw new IOException("所选文件或保留副本已变化。请重新扫描。");
                    if(!checkedHashes.TryGetValue(stamp,out file.Hash)) {
                        if(file.Bytes>remaining)throw new IOException("本次复核的数据量超过上限，请缩小选择范围。");
                        file.Hash=Digest(stream,buffer,()=>true);
                        if(file.Stamp!=ReadRecord(path,stream).Stamp)throw new IOException("文件在复核时发生变化，请重新扫描。");
                        checkedHashes[stamp]=file.Hash;
                        remaining-=file.Bytes;
                    }
                    if(file.Hash!=expectedHash)throw new IOException("文件内容已与原重复组不同，请重新扫描。");
                    return file;
                }
            };
            var retainedHandles=new List<FileStream>();
            try {
                var rules=ScanExclusions.Load();
                foreach(string keepPath in selections.Select(item=>item.KeepPath).Distinct(Names)) {
                    if(!AllowedFile(keepPath,rules))throw new IOException("保留副本无法核验，请重新扫描。");
                    // Keep the retained file readable and deny deletion or writes during recycling.
                    retainedHandles.Add(File.Open(keepPath,FileMode.Open,FileAccess.Read,FileShare.Read));
                }
                return FolderReview.Recycle(root,selections.Select(item=>item.Target).ToArray(),account,true,"个重复文件",
                    (path,apps,exclusions) => {
                        var item=selected[path];
                        var file=verify(path,item.Target.Stamp,item.Hash,exclusions);
                        var keep=verify(item.KeepPath,item.KeepStamp,item.Hash,exclusions);
                        if(file.Id==keep.Id || file.Bytes!=keep.Bytes)
                            throw new IOException("所选文件与保留路径不构成独立副本。请重新扫描。");
                        return Entry(file,apps,true,"");
                    },receipt);
            } finally { foreach(var handle in retainedHandles)handle.Dispose(); }
        }
    }
}
