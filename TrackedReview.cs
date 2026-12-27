using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;

namespace ClearSweep
{
    // A log supplies a candidate identity. Commands and paths for changes are
    // always resolved again from live Windows inventory or local install history.
    internal static partial class Bridge
    {
        const string TrackingChanged="登记或安装归属已变化，请刷新并重新核对。";
        const string TrackingUnknown="缺少唯一的本机安装归属，不能按此记录处理。";
        const string TrackingEdited="文件或目录身份已变化，已保留原文件。";

        static Dictionary<string,object> TrackingFields(Dictionary<string,object> input)
        {
            object value;
            if (!input.TryGetValue("tracking",out value) || !(value is Dictionary<string,object>))
                throw new IOException(TrackingUnknown);
            var fields = (Dictionary<string,object>)value;
            if (!Regex.IsMatch(S(fields,"session"),@"\A[a-f0-9]{32}\z") ||
                !Regex.IsMatch(S(fields,"revision"),@"\A[1-9][0-9]{0,18}\z") ||
                S(fields,"source").Length==0 || S(fields,"name").Length==0 ||
                (S(fields,"view")!="Registry32" && S(fields,"view")!="Registry64") ||
                !Util.LocalPath(S(fields,"location"))) throw new IOException(TrackingUnknown);
            return fields;
        }

        static bool SameTrackedOwner(Dictionary<string,object> fields,AppEntry app)
        {
            return app!=null && !app.ReadOnly && app.Category=="apps" &&
                String.Equals(app.NativeKey,S(fields,"source"),StringComparison.OrdinalIgnoreCase) &&
                app.View.ToString()==S(fields,"view") && app.Name==S(fields,"name") &&
                app.Version==S(fields,"version") && app.Publisher==S(fields,"publisher") &&
                String.Equals(Util.Full(app.Location),Util.Full(S(fields,"location")),StringComparison.OrdinalIgnoreCase);
        }

        static AppEntry TrackingOwner(Dictionary<string,object> input,bool historical)
        {
            var fields = TrackingFields(input);
            var rules = ScanExclusions.Load();
            string path = Util.Full(S(fields,"location"));
            rules.RequirePath(path);
            rules.RequireKey(S(fields,"source"));
            if (!Cleanup.AllowedPath(path) || new DriveInfo(Path.GetPathRoot(path)).DriveType!=DriveType.Fixed)
                throw new IOException(TrackingUnknown);
            var errors = new List<string>();
#if INVENTORY_FIXTURE
            var all = TestInventory;
#else
            var all = Inventory.Scan(errors,true,false);
#endif
            if (errors.Count>0) throw new IOException("软件清单读取不完整，请刷新后再试。");
            var matches = all.Where(a=>a.View.ToString()==S(fields,"view") &&
                String.Equals(a.NativeKey,S(fields,"source"),StringComparison.OrdinalIgnoreCase)).Take(2).ToArray();
            var history = new Maintenance.HistoryIndex();
            if (historical) {
                if (matches.Length!=0) throw new IOException("原登记仍存在，请先完成标准卸载。");
                var owners = history.ByPath[ScanExclusions.NormalizePath(path)].Take(2).ToArray();
                if (owners.Length!=1) throw new IOException(TrackingUnknown);
                var owner = Maintenance.ResolveDirectory(path,owners[0].Id,all);
                if (!SameTrackedOwner(fields,owner)) throw new IOException(TrackingChanged);
                return owner;
            }
            if (matches.Length!=1 || !SameTrackedOwner(fields,matches[0]) ||
                matches[0].RegistryRevision!=S(fields,"revision")) throw new IOException(TrackingChanged);
            var current = matches[0];
            if (Cleanup.Shared(path,current,all) || history.OwnershipConflict(path,current.Id).Length!=0)
                throw new IOException(TrackingUnknown);
            return current;
        }

        static void CheckTrackedAction(Dictionary<string,object> input,AppEntry target,bool orphan)
        {
            if (!input.ContainsKey("tracking")) return;
            var current = TrackingOwner(input,false);
            if (!SameTrackedOwner(TrackingFields(input),target) || current.Id!=target.Id ||
                current.Command!=target.Command || current.RegistryRevision!=target.RegistryRevision ||
                Cleanup.IsOrphan(current)!=orphan) throw new IOException(TrackingChanged);
        }

        static string TrackingStamp(Dictionary<string,object> fields,AppEntry owner,string rootId,string file,ScanExclusions rules)
        {
            string root = Util.Full(owner.Location);
            if (String.IsNullOrEmpty(rootId) || rootId!=ReviewSnapshot.DirectoryIdentity(root) ||
                !Util.LocalPath(file) || !String.Equals(Path.GetFullPath(file),file,StringComparison.Ordinal) ||
                !file.StartsWith(root+"\\",StringComparison.OrdinalIgnoreCase) ||
                file.IndexOf(':',2)>=0 || !Cleanup.AllowedPath(file) || !File.Exists(file))
                throw new IOException(TrackingEdited);
            rules.RequireKey(owner.NativeKey);
            rules.RequirePath(root);
            rules.RequirePath(file);
            string scope = String.Join("\0","tracking",CurrentAccount(),S(fields,"session"),owner.Id,
                S(fields,"revision"),owner.Version,owner.Publisher,owner.Name,rootId);
            long bytes;
            using(var stream=File.Open(file,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                DuplicateReview.RequireSingleFile(file,stream);
                return ReviewSnapshot.Capture(file,false,scope,rules,null,out bytes);
            }
        }

        static object TrackingProof(Dictionary<string,object> input)
        {
            var fields = TrackingFields(input);
            var current = TrackingOwner(input,false);
            string rootId = ReviewSnapshot.DirectoryIdentity(current.Location);
            if (rootId.Length==0) throw new IOException(TrackingUnknown);
            var stamps = new List<string>();
            var rules = ScanExclusions.Load();
            var clock = System.Diagnostics.Stopwatch.StartNew();
            foreach (var file in ((System.Collections.IEnumerable)input["paths"]).Cast<string>()) {
                if (stamps.Count>=1024 || clock.ElapsedMilliseconds>12000) break;
                try {
                    stamps.Add(TrackingStamp(fields,current,rootId,file,rules));
                } catch (Exception error) {
                    if (!(error is IOException || error is UnauthorizedAccessException ||
                          error is ArgumentException || error is NotSupportedException)) throw;
                    stamps.Add("");
                }
            }
            if (rootId!=ReviewSnapshot.DirectoryIdentity(current.Location)) throw new IOException(TrackingEdited);
            return new {rootId,stamps};
        }

        static void VerifyTrackedFile(Dictionary<string,object> input)
        {
            var fields = TrackingFields(input);
            var previous = TrackingOwner(input,true);
            string path = S(input,"path");
            string stamp = TrackingStamp(fields,previous,S(input,"rootId"),path,ScanExclusions.Load());
            ReviewSnapshot.Require(path,S(input,"stamp"),stamp);
        }

        static object InspectTrackedChange(Dictionary<string,object> input)
        {
            if (input.ContainsKey("path")) {
                VerifyTrackedFile(input);
                return new {kind="file",path=S(input,"path"),stamp=S(input,"stamp")};
            }
            var app = TrackingOwner(input,false);
            bool orphan = Cleanup.IsOrphan(app);
            if (!orphan) {
                app = Cleanup.ResolveUninstallTarget(app,true);
                if (!MsiDiagnostics.IsMsi(app)) Rescue.RequireLocalUninstaller(app);
            }
            return new {kind=orphan?"orphan":"uninstall",app=Pack(app,false)};
        }

        static string RecycleTrackedFile(Dictionary<string,object> input,Action<string,string> report)
        {
            if (report==null) throw new IOException(TrackingUnknown);
            VerifyTrackedFile(input);
            string path=S(input,"path");
            string moved = ShellRecycle.MoveChecked(path,()=>VerifyTrackedFile(input));
            report(path,moved);
            return "已将核对过的跟踪文件移入回收站。";
        }
    }
}
