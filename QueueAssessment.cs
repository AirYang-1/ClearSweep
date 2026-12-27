using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using Microsoft.Win32;

namespace ClearSweep
{
    // A report is not an execution token. Never return QuietUninstallString,
    // synthesize switches or replace the interactive uninstall command.
    internal static class QueueAssessment
    {
        internal const int Limit=1024;
        internal const string Invalid="队列检查结果与当前项目不一致，请重新检查。";
        static readonly StringComparer Equal=StringComparer.OrdinalIgnoreCase;

        internal sealed class Finding {
            public string id,revision,state,declaration;
            internal Finding(AppEntry entry,string status,string hint="unknown") {
                id=entry.Id;revision=entry.RegistryRevision;state=status;declaration=hint;
            }
        }

        internal static string Declaration(string normal,string value,string type) {
            if(type=="")return "none";
            if((type!="String"&&type!="ExpandString")||String.IsNullOrWhiteSpace(value)||
               value.Length>4096||value.Any(Char.IsControl))return "invalid";
            string original,args,other,options;
            Util.SplitCommand(normal,out original,out args);
            Util.SplitCommand(value,out other,out options);
            if(!StorageMetadata.Local(original)||!StorageMetadata.Local(other)||
               !other.EndsWith(".exe",StringComparison.OrdinalIgnoreCase))return "invalid";
            if(!Equal.Equals(original,other))return "other";
            if(options==args)return "identical";
            return options.Length==0?"invalid":"declared";
        }

        internal static string InspectPath(string command,bool msi) {
            string exe,args;
            Util.SplitCommand(command,out exe,out args);
            if(!StorageMetadata.Local(exe)||!exe.EndsWith(".exe",StringComparison.OrdinalIgnoreCase))return "unverified";
            // Only inspect metadata, starting at the volume so a link is never
            // traversed just to determine whether an uninstaller exists.
            string path=Path.GetPathRoot(exe);
            foreach(string part in exe.Substring(path.Length).Split('\\')) {
                path=Path.Combine(path,part);
                var attrs=Util.AttributesOrMissing(path);
                if(!attrs.HasValue)return "missing";
                const FileAttributes unsafeFlags=FileAttributes.ReparsePoint|FileAttributes.Device|FileAttributes.Offline;
                if((attrs.Value&unsafeFlags)!=0||((attrs.Value&FileAttributes.Directory)!=0)==Equal.Equals(path,exe))
                    return "unverified";
            }
            return msi?"msi":"found";
        }

        internal static bool Matches(AppEntry selected,AppEntry current) {
            return current!=null&&current.Category=="apps"&&!current.ReadOnly&&
                !String.IsNullOrWhiteSpace(current.Command)&&!String.IsNullOrEmpty(current.RegistryRevision)&&
                current.RegistryRevision==selected.RegistryRevision&&Cleanup.SameRegistration(current,selected);
        }

        static Finding Inspect(AppEntry selected,AppEntry current) {
            if(!Matches(selected,current))return new Finding(selected,"changed");
            try {
                using(var root=RegistryKey.OpenBaseKey(current.Hive,current.View))
                using(var key=root.OpenSubKey(current.Key)) {
                    if(!Cleanup.MatchesRegistration(key,current)||!Cleanup.MatchesDisplayIdentity(key,current))
                        return new Finding(selected,"changed");
                    string type,quiet=RegistryTransaction.ReadString(key,"QuietUninstallString",out type);
                    string state=InspectPath(current.Command,MsiDiagnostics.IsMsi(current));
                    if(Inventory.RegistrationStamp(key).ToString(CultureInfo.InvariantCulture)!=current.RegistryRevision)
                        return new Finding(selected,"changed");
                    return new Finding(selected,state,Declaration(current.Command,quiet,type));
                }
            } catch(Exception error) {
                if(!(error is IOException||error is ArgumentException||error is UnauthorizedAccessException||
                   error is NotSupportedException||error is System.Security.SecurityException))throw;
                return new Finding(selected,"unverified");
            }
        }

        internal static object Read(List<AppEntry> targets,ScanControl scan) {
            var warnings=new List<string>();
            if(targets.Count==0||targets.Count>Limit||targets.Select(t=>t.Id).Distinct(Equal).Count()!=targets.Count)
                throw new ArgumentException(Invalid);
            if(scan!=null)scan.Begin("读取软件登记");
            var index=Inventory.Scan(warnings,true,false,scan).ToLookup(a=>a.Id,Equal);
            var items=new List<Finding>();
            if(warnings.Count==0&&(scan==null||!scan.Cancelled)) {
                if(scan!=null)scan.Begin("核对队列和厂商声明");
                foreach(var target in targets) {
                    if(scan!=null&&!scan.Step())break;
                    var matches=index[target.Id].Take(2).ToArray();
                    items.Add(Inspect(target,matches.Length==1?matches[0]:null));
                }
            }
            if(scan!=null&&scan.Finish())items.Clear();
            return new {items,incomplete=warnings.Count!=0};
        }
    }
}
