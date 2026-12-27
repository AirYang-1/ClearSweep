using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Management;
using System.Security;

namespace ClearSweep
{
    // System-managed paths are evidence only. They never enter the cache
    // recycle catalog and may not supply an arbitrary directory to the engine.
    internal static class WindowsStorage
    {
        internal const string Protected="系统管理或诊断数据，请在系统存储中核对";
        internal const int Limit=12000;
        const int MaxDepth=12;
        internal sealed class Detail {
            public string kind,state;
            public int files,skipped;
            public long? allocated;
            public bool limited;
        }
        internal sealed class Location {
            public string Kind,Root,Pattern;
            public bool File;
            internal Location(string key,string root,string pattern="",bool file=false) {
                Kind=key;Root=root;Pattern=pattern;File=file;
            }
        }
        static readonly HashSet<string> DiagnosticExtensions=new HashSet<string>(
            new[]{".dmp",".mdmp",".hdmp",".wer"},StringComparer.OrdinalIgnoreCase);
        internal static bool ProtectedPath(string path) {
            string name=Path.GetFileName(path);
            if(DiagnosticExtensions.Contains(Path.GetExtension(name)))return true;
            if(!Util.LocalPath(path))return false;
            var normalized=path.Replace('/','\\');
            if(Util.Under(normalized,Path.Combine(Path.GetPathRoot(normalized),"Windows.old")))return true;
            normalized+="\\";
            return normalized.IndexOf(@"\Microsoft\Windows\WER\",StringComparison.OrdinalIgnoreCase)>=0||
                normalized.IndexOf(@"\Windows\Logs\CBS\",StringComparison.OrdinalIgnoreCase)>=0||
                normalized.IndexOf(@"\Windows\Logs\DISM\",StringComparison.OrdinalIgnoreCase)>=0||
                normalized.IndexOf(@"\DeliveryOptimization\Cache\",StringComparison.OrdinalIgnoreCase)>=0||
                normalized.IndexOf(@"\SoftwareDistribution\Download\",StringComparison.OrdinalIgnoreCase)>=0||
                normalized.IndexOf(@"\Local\FontCache\",StringComparison.OrdinalIgnoreCase)>=0||
                String.Equals(name,"FNTCACHE.DAT",StringComparison.OrdinalIgnoreCase);
        }
        static long? DeliveryBytes() {
            if(!StorageMetadata.DeliveryRunning())return null;
            // The same status provider as Get-DeliveryOptimizationPerfSnap.
            // Never request an individual transfer or its URL, peer or file ID.
            try {
                var scope=new ManagementScope(@"\\.\root\Microsoft\Windows\DeliveryOptimization");
                scope.Options.Timeout=TimeSpan.FromSeconds(3);
                var settings=new EnumerationOptions {ReturnImmediately=true,Rewindable=false,Timeout=TimeSpan.FromSeconds(3)};
                using(var search=new ManagementObjectSearcher(scope,new ObjectQuery("SELECT CacheSizeBytes FROM MSFT_DOCurrentStatus"),settings))
                using(var rows=search.Get()) {
                    long? size=null;
                    foreach(ManagementObject row in rows)using(row) {
                        var bytes=row["CacheSizeBytes"];
                        if(size!=null||!(bytes is ulong)||(ulong)bytes>Int64.MaxValue)return null;
                        size=(long)(ulong)bytes;
                    }
                    return size;
                }
            } catch(ManagementException){}catch(UnauthorizedAccessException){}catch(SecurityException){}
            catch(System.Runtime.InteropServices.COMException){}catch(TimeoutException){}
            return null;
        }

        internal static IEnumerable<Location> Locations(string windows,string common,string local,string system,bool all) {
            yield return new Location("download",Path.Combine(windows,"SoftwareDistribution","Download"));
            yield return new Location("temporary",Path.Combine(windows,"Temp"));
            if(!all)yield break;
            yield return new Location("delivery","");
            yield return new Location("previous",Path.Combine(system,"Windows.old"));
            yield return new Location("wer-queue",Path.Combine(common,"Microsoft","Windows","WER","ReportQueue"));
            yield return new Location("wer-archive",Path.Combine(common,"Microsoft","Windows","WER","ReportArchive"));
            yield return new Location("wer-user-queue",Path.Combine(local,"Microsoft","Windows","WER","ReportQueue"));
            yield return new Location("wer-user-archive",Path.Combine(local,"Microsoft","Windows","WER","ReportArchive"));
            yield return new Location("crashes",Path.Combine(local,"CrashDumps"),".dmp");
            yield return new Location("mini",Path.Combine(windows,"Minidump"),".dmp");
            yield return new Location("memory",Path.Combine(windows,"MEMORY.DMP"),"",true);
            yield return new Location("cbs",Path.Combine(windows,"Logs","CBS"),".log");
            yield return new Location("dism",Path.Combine(windows,"Logs","DISM"),".log");
            yield return new Location("font",Path.Combine(windows,"ServiceProfiles","LocalService","AppData","Local","FontCache"),".dat");
            yield return new Location("font-file",Path.Combine(windows,"System32","FNTCACHE.DAT"),"",true);
        }

        sealed class Meter {
            public Detail Report;
            public long Bytes;
            public bool HasAllocation=true;
            readonly ScanControl scan;
            readonly Stopwatch clock;
            readonly int budget;
            int checkedCount;
            public Meter(ScanControl control,int max,string key) {
                scan=control;
                budget=max;
                clock=Stopwatch.StartNew();
                Report=new Detail{kind=key,state="ready"};
            }
            bool Step() {
                if(scan!=null&&!scan.Step()) {Report.state="cancelled";return false;}
                if(++checkedCount<=budget&&clock.ElapsedMilliseconds<2200)return true;
                Report.limited=true;
                return false;
            }
            void Add(StorageMetadata.FileSize data) {
                if(!data.length.HasValue){Report.skipped++;return;}
                Bytes=checked(Bytes+data.length.Value);
                Report.files++;
                if(data.allocated.HasValue)Report.allocated=checked((Report.allocated??0)+data.allocated.Value);
                else HasAllocation=false;
            }
            // A denied child makes this category partial, not the unread
            // siblings. Preserve a distinct failure for the root itself.
            static string Visit(string folder,Action read) {
                try {return StorageMetadata.WithDirectory(folder,read);}
                catch(UnauthorizedAccessException){return "denied";}
                catch(SecurityException){return "denied";}
                catch(IOException){return "unavailable";}
            }
            public void Measure(Location source) {
                if(source.File) {
                    var parent=StorageMetadata.WithDirectory(Path.GetDirectoryName(source.Root),()=>{
                        var data=StorageMetadata.ReadFile(Path.GetDirectoryName(source.Root),Path.GetFileName(source.Root));
                        if(data.length.HasValue)Add(data);
                        else Report.state=data.state;
                    });
                    if(parent!="ready")Report.state=parent;
                    return;
                }
                var queue=new Queue<Tuple<string,int>>();
                queue.Enqueue(Tuple.Create(source.Root,0));
                while(queue.Count>0&&!Report.limited&&Report.state=="ready") {
                    var work=queue.Dequeue();
                    string folder=work.Item1;
                    int depth=work.Item2;
                    var state=Visit(folder,()=>{
                        foreach(var item in new DirectoryInfo(folder).EnumerateFileSystemInfos()) {
                            if(!Step())break;
                            try {
                                if((item.Attributes&(FileAttributes.ReparsePoint|FileAttributes.Offline))!=0) {
                                    ++Report.skipped;continue;
                                }
                                if((item.Attributes&FileAttributes.Directory)!=0) {
                                    if(source.Pattern.Length>0)continue; // documented first level and extension only
                                    if(depth>=MaxDepth){++Report.skipped;continue;}
                                    queue.Enqueue(Tuple.Create(item.FullName,depth+1));
                                } else if(source.Pattern.Length==0||item.Name.EndsWith(source.Pattern,StringComparison.OrdinalIgnoreCase)) {
                                    Add(StorageMetadata.ReadFile(folder,item.Name));
                                }
                            } catch(IOException){++Report.skipped;}catch(UnauthorizedAccessException){++Report.skipped;}
                        }
                    });
                    if(state!="ready") {
                        if(depth==0)Report.state=state;
                        else ++Report.skipped;
                    }
                }
            }
        }

        internal static CacheReview.Entry Check(Location location,ScanControl scan,ScanExclusions rules,Func<long?> delivery,int max=Limit) {
            var meter=new Meter(scan,max,location.Kind);
            var report=meter.Report;
            bool total=location.Kind=="delivery";
            try {
                if(total) {
                    var bytes=delivery();
                    if(!bytes.HasValue||bytes.Value<0)report.state="unavailable";
                    else meter.Bytes=bytes.Value;
                } else if(!StorageMetadata.Local(location.Root))report.state="blocked";
                else if(rules.BlocksPath(location.Root))report.state="excluded";
                else meter.Measure(location);
            } catch(UnauthorizedAccessException){report.state="denied";}
            catch(SecurityException){report.state="denied";}
            catch(IOException){report.state="unavailable";}
            catch(NotSupportedException){report.state="unavailable";}
            catch(ArgumentException){report.state="unavailable";}
            catch(OverflowException){report.state="unavailable";}
            if(report.state!="cancelled"&&(report.skipped!=0||report.limited||
               (report.files>0&&report.state!="ready")))report.state="partial";
            bool measured=report.state=="ready"||report.files>0;
            report.allocated=measured&&!total&&meter.HasAllocation?(long?)(report.allocated??0):null;
            string title=location.Kind=="download"?"Windows 更新缓存":location.Kind=="temporary"?"Windows 临时目录":location.Kind;
            string note=location.Kind=="download"?"系统管理更新状态，可在 Windows 存储设置中处理":
                        location.Kind=="temporary"?"系统范围临时目录，可在 Windows 存储设置中处理":"系统存储使用固定范围。";
            return new CacheReview.Entry{App=title,Path=location.Root,BrowsePath="",Type=Path.GetFileName(location.Root),
                Bytes=measured?meter.Bytes:0, Size=measured?Util.Size(meter.Bytes):"—",Rule="windows",Reason=note,Managed=report};
        }
        internal static List<CacheReview.Entry> Scan(ScanControl scan,ScanExclusions rules,bool all) {
            string windows=Environment.GetFolderPath(Environment.SpecialFolder.Windows);
            string local=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            string common=Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData);
            var output=new List<CacheReview.Entry>();
            if(scan!=null)scan.Begin("核对 Windows 管理的文件与缓存");
            foreach(var location in Locations(windows,common,local,Path.GetPathRoot(windows)??"",all)) {
                if(scan!=null&&!scan.Step())break;
                try {
                    output.Add(Check(location,scan,rules,DeliveryBytes));
                } catch(OperationCanceledException){break;}
            }
            return output;
        }
    }
}
