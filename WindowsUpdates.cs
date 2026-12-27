using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Management;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace ClearSweep {
    // Ordinary-user observations only. No service control, update installers or policy writes.
    internal static class WindowsUpdates {
        internal const string Base="windows-update-summary", History="windows-update-events", Catalog="windows-update-catalog";
        internal const int MaxEvents=200, MaxItems=512;
        internal const string Filter="IsInstalled=1 and Type='Software'";
        static readonly Regex Knowledge=new Regex(@"\AKB[0-9]{4,10}\z",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant);
        static readonly Regex Digits=new Regex(@"\A[0-9]{4,10}\z",RegexOptions.CultureInvariant);
        static readonly Regex Day=new Regex(@"\A[0-9]{1,4}[-./][0-9]{1,2}[-./][0-9]{1,4}\z",RegexOptions.CultureInvariant);
        static readonly CultureInfo Invariant=CultureInfo.InvariantCulture;

        internal static bool Handles(string action) {
            return action==Base||action==History||action==Catalog;
        }

        internal static string SafeTitle(string text) {
            return new string((text??"").Where(c=>!Char.IsControl(c)&&!Char.IsSurrogate(c)&&
                CharUnicodeInfo.GetUnicodeCategory(c)!=UnicodeCategory.Format).Take(420).ToArray()).Trim();
        }

        internal static string InstalledOn(string text) {
            text=(text??"").Trim();
            // Never guess whether 04/07 was day first or month first.
            if(Day.IsMatch(text))return text;
            long time;
            if(Regex.IsMatch(text,@"\A[0-9A-Fa-f]{16}\z")&&Int64.TryParse(text,NumberStyles.HexNumber,Invariant,out time)&&time>0) {
                try {return DateTime.FromFileTimeUtc(time).ToString("yyyy-MM-dd",Invariant);}
                catch(ArgumentOutOfRangeException){}
            }
            return "";
        }

        internal sealed class QuickFix {
            public string kb,installed;
        }
        internal sealed class SecurityStatus {
            public bool? antivirus,realTime;
            public string mode="unknown",updated="";
        }
        internal sealed class Summary {
            public string hotfixes="unavailable",updatePolicy="unknown",protectionPolicy="unknown";
            public SecurityStatus defender;
            public List<QuickFix> items=new List<QuickFix>();
        }

        static ManagementObjectSearcher Query(string space,string fields) {
            return new ManagementObjectSearcher(new ManagementScope(space),new ObjectQuery(fields),
                new EnumerationOptions{ReturnImmediately=true,Rewindable=false,Timeout=TimeSpan.FromSeconds(5)});
        }

        internal static string Observation(string root,string[] markers) {
            try {
                using(var hive=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,RegistryView.Registry64))
                using(var key=hive.OpenSubKey(root,false)) {
                    if(key==null)return "absent";
                    var names=key.GetValueNames();
                    return markers.Any(s=>names.Contains(s,StringComparer.OrdinalIgnoreCase))?"present":"absent";
                }
            } catch(Exception){return "unknown";}
        }

        static SecurityStatus Defender() {
            using(var cmd=Query(@"root\Microsoft\Windows\Defender","SELECT AntivirusEnabled,RealTimeProtectionEnabled,AMRunningMode,AntivirusSignatureLastUpdated FROM MSFT_MpComputerStatus"))
            using(var result=cmd.Get()) {
                foreach(ManagementObject item in result)using(item) {
                    var status=new SecurityStatus();
                    foreach(PropertyData prop in item.Properties) {
                        switch(prop.Name) {
                            case "AntivirusEnabled": status.antivirus=prop.Value as bool?;break;
                            case "RealTimeProtectionEnabled": status.realTime=prop.Value as bool?;break;
                            case "AMRunningMode":
                                string raw=(Convert.ToString(prop.Value,Invariant)??"").Trim().ToLowerInvariant();
                                if(raw=="normal")status.mode="active";
                                else if(raw=="passive"||raw=="passive mode"||raw=="sxs passive mode")status.mode="passive";
                                else if(raw=="edr block mode")status.mode="edr";
                                break;
                            case "AntivirusSignatureLastUpdated":
                                try {
                                    DateTime dt=ManagementDateTimeConverter.ToDateTime(Convert.ToString(prop.Value,Invariant));
                                    if(dt.Year>=2000)status.updated=dt.ToString("yyyy-MM-dd HH:mm",Invariant);
                                }catch(ArgumentException){}
                                break;
                        }
                    }
                    return status;
                }
            }
            return null;
        }

        internal static Summary Snapshot() {
            var result=new Summary();
            try {
                using(var cmd=Query(@"root\CIMV2","SELECT HotFixID,InstalledOn FROM Win32_QuickFixEngineering"))
                using(var list=cmd.Get()) {
                    result.hotfixes="ready";
                    foreach(ManagementObject item in list)using(item) {
                        if(result.items.Count>=MaxItems){result.hotfixes="partial";break;}
                        string kb=Convert.ToString(item["HotFixID"],Invariant);
                        if(String.IsNullOrEmpty(kb)||!Knowledge.IsMatch(kb)){result.hotfixes="partial";continue;}
                        result.items.Add(new QuickFix{kb=kb.ToUpperInvariant(),installed=InstalledOn(Convert.ToString(item["InstalledOn"],Invariant))});
                    }
                }
            }catch(Exception){result.hotfixes="unavailable";result.items.Clear();}
            try {result.defender=Defender();}catch(Exception){result.defender=null;}
            // Presence only. Do not collect values, server names, exclusions or policy contents.
            result.updatePolicy=Observation(@"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU",
                new[]{"NoAutoUpdate","AUOptions","UseWUServer"});
            result.protectionPolicy=Observation(@"SOFTWARE\Policies\Microsoft\Windows Defender\Real-Time Protection",
                new[]{"DisableRealtimeMonitoring","DisableBehaviorMonitoring","DisableOnAccessProtection"});
            return result;
        }

        internal sealed class UpdateEntry {
            public string key,title,stamp,code;
            public int revision,operation,outcome;
            public bool? removable;
            public List<string> articles=new List<string>();
        }
        internal sealed class Entries {
            public int total;
            public bool partial;
            public List<UpdateEntry> items=new List<UpdateEntry>();
        }

        internal static UpdateEntry Identity(string raw,int revision,string title) {
            Guid id;
            string text=SafeTitle(title);
            if(!Guid.TryParseExact(raw,"D",out id)||id==Guid.Empty||revision<0||text.Length==0)
                throw new InvalidDataException("Invalid update metadata");
            return new UpdateEntry{key=id.ToString("D"),revision=revision,title=text,stamp="",code=""};
        }

        internal static Entries Events(dynamic searcher) {
            int total=(int)searcher.GetTotalHistoryCount();
            if(total<0)throw new InvalidDataException();
            var data=new Entries{total=total,partial=total>MaxEvents};
            int requested=Math.Min(MaxEvents,total);
            if(requested==0)return data;
            dynamic events=searcher.QueryHistory(0,requested);
            int count=(int)events.Count;
            if(count!=requested)data.partial=true;
            for(int n=0;n<Math.Min(requested,count);n++) {
                try {
                    dynamic item=events[n];
                    dynamic identity=item.UpdateIdentity;
                    var row=Identity((string)identity.UpdateID,(int)identity.RevisionNumber,(string)item.Title);
                    row.operation=(int)item.Operation;
                    row.outcome=(int)item.ResultCode;
                    row.code=unchecked((uint)(int)item.HResult).ToString("X8",Invariant);
                    DateTime date=(DateTime)item.Date;
                    if(date.Year>=1990)row.stamp=date.ToString("yyyy-MM-dd HH:mm:ss",Invariant);
                    if(row.operation<1||row.operation>2||row.outcome<0||row.outcome>5)throw new InvalidDataException();
                    data.items.Add(row);
                } catch(Exception){data.partial=true;}
            }
            return data;
        }

        internal static Entries Installed(dynamic searcher) {
            // These are per-query settings. Never change Windows Update policy.
            searcher.Online=false;
            searcher.CanAutomaticallyUpgradeService=false;
            if((bool)searcher.Online||(bool)searcher.CanAutomaticallyUpgradeService)throw new InvalidDataException();
            dynamic result=searcher.Search(Filter);
            int outcome=(int)result.ResultCode;
            if(outcome!=2&&outcome!=3)throw new InvalidDataException();
            dynamic updates=result.Updates;
            int count=(int)updates.Count;
            if(count<0)throw new InvalidDataException();
            var data=new Entries{total=count,partial=outcome!=2||count>MaxItems};
            for(int n=0;n<Math.Min(count,MaxItems);n++) {
                try {
                    dynamic item=updates[n];
                    if(!(bool)item.IsInstalled)throw new InvalidDataException();
                    dynamic identity=item.Identity;
                    var row=Identity((string)identity.UpdateID,(int)identity.RevisionNumber,(string)item.Title);
                    try {row.removable=(bool)item.IsUninstallable;}catch(Exception){data.partial=true;}
                    try {
                        dynamic ids=item.KBArticleIDs;
                        int length=(int)ids.Count;
                        if(length>16)data.partial=true;
                        for(int i=0;i<Math.Min(16,length);i++) {
                            string kb=(string)ids[i];
                            if(!String.IsNullOrEmpty(kb)&&Digits.IsMatch(kb))row.articles.Add("KB"+kb);
                            else data.partial=true;
                        }
                    } catch(Exception){data.partial=true;}
                    data.items.Add(row);
                } catch(Exception){data.partial=true;}
            }
            return data;
        }

        internal static object Read(string action,string account,string request) {
            Guid id;
            if(!Handles(action)||!Guid.TryParseExact(request,"N",out id)||request!=id.ToString("N")||id==Guid.Empty)
                throw new InvalidDataException();
            DesktopAccount.Require(account);
            object value;
            if(action==Base)value=Snapshot();
            else {
                dynamic session=Activator.CreateInstance(Type.GetTypeFromProgID("Microsoft.Update.Session",true));
                object searcher=session.CreateUpdateSearcher();
                value=action==History?Events(searcher):Installed(searcher);
            }
            DesktopAccount.Require(account);
            return new {action,account,request,value};
        }
    }
}
