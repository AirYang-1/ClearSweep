using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Security;
using System.Text.RegularExpressions;

namespace ClearSweep
{
    // This protocol has no user-supplied paths, credential category, file
    // contents or write action. Browser names are fixed, never display names.
    internal static class PrivacyReview
    {
        internal const string Invalid="本次隐私审阅范围无效，请重新确认。";
        const int EntryBudget=32000;
        internal sealed class Entry {
            public string slot,state;
            public int count,skipped;
            public long? bytes;
            public bool limited;
        }
        internal sealed class Report {
            public string source,category,request,state="ready";
            public bool limited;
            public List<Entry> items=new List<Entry>();
        }

        internal static bool Valid(string source,string category,string request) {
            if(!Regex.IsMatch(request??"",@"\A[a-f0-9]{32}\z"))return false;
            if(source=="office"||source=="windows")return category=="recent";
            return (source=="chrome"||source=="edge"||source=="brave"||source=="firefox")
                && (category=="cache"||category=="history"||category=="session");
        }

        static IEnumerable<WindowsStorage.Location> Scopes(string source,string category,string root) {
            if(source=="firefox") {
                if(category=="cache")yield return new WindowsStorage.Location("scope",Path.Combine(root,"cache2"));
                if(category=="history")yield return new WindowsStorage.Location("scope",Path.Combine(root,"places.sqlite"),"",true);
                if(category=="session") {
                    yield return new WindowsStorage.Location("scope",Path.Combine(root,"sessionstore.jsonlz4"),"",true);
                    yield return new WindowsStorage.Location("scope",Path.Combine(root,"sessionstore-backups"));
                }
            } else if(category=="cache") {
                foreach(var name in CacheReview.CacheNames)
                    yield return new WindowsStorage.Location("scope",Path.Combine(root,name));
            } else if(category=="history") {
                yield return new WindowsStorage.Location("scope",Path.Combine(root,"History"),"",true);
            } else if(category=="session") {
                yield return new WindowsStorage.Location("scope",Path.Combine(root,"Sessions"));
            }
        }

        sealed class Review {
            internal readonly Report result;
            readonly ScanControl scan;
            readonly ScanExclusions exclusions;
            readonly Stopwatch elapsed=Stopwatch.StartNew();
            internal Review(Report report,ScanControl control,ScanExclusions rules) {
                result=report;
                scan=control;
                exclusions=rules;
            }
            public bool Continue() {
                if(!scan.Step()) {result.state="cancelled";return false;}
                if(scan.Checked<EntryBudget && elapsed.ElapsedMilliseconds<12000)return true;
                result.limited=true;return false;
            }
            public void Files(string slot,IEnumerable<WindowsStorage.Location> scopes) {
                var row=new Entry{slot=slot,state="missing"};
                bool incomplete=false;
                foreach(var scope in scopes) {
                    if(!Continue()){row.limited=result.limited;incomplete=true;break;}
                    int remaining=Math.Min(WindowsStorage.Limit,EntryBudget-scan.Checked);
                    var item=WindowsStorage.Check(scope,scan,exclusions,null,remaining);
                    var detail=item.Managed;
                    row.skipped+=detail.skipped;
                    row.limited|=detail.limited;
                    if(detail.state=="missing")continue;
                    if(detail.state!="ready") {
                        incomplete=true;
                        row.state=detail.state;
                    }
                    if(detail.state=="ready"||detail.files>0) {
                        row.count+=detail.files;
                        row.bytes=checked((row.bytes??0)+item.Bytes);
                    }
                }
                if(scan.Cancelled) {result.state="cancelled";return;}
                if(row.bytes!=null)row.state=incomplete?"partial":"ready";
                else if(incomplete&&row.state=="missing")row.state="partial";
                result.items.Add(row);
            }
            public void Profiles(string root,bool firefox) {
                if(!StorageMetadata.Local(root)) {result.state="blocked";return;}
                if(exclusions.SkipsSearchPath(ScanExclusions.NormalizePath(root))) {result.state="excluded";return;}
                var names=new List<string>();
                string access=StorageMetadata.WithDirectory(root,()=>{
                    int walked=0;
                    foreach(string sub in Directory.EnumerateDirectories(root)) {
                        if(!Continue())break;
                        if(++walked>256) {result.limited=true;break;}
                        string name=Path.GetFileName(sub);
                        if(!firefox&&!CacheReview.BrowserProfile(name))continue;
                        if(names.Count==32) {result.limited=true;break;}
                        names.Add(name);
                    }
                });
                if(access!="ready"){result.state=access;return;}
                names.Sort(StringComparer.Ordinal);
                int index=0;
                foreach(var name in names) {
                    if(!Continue())break;
                    string slot=firefox?"#"+(++index).ToString(System.Globalization.CultureInfo.InvariantCulture):name;
                    Files(slot,Scopes(result.source,result.category,Path.Combine(root,name)));
                }
                if(names.Count==0&&result.state=="ready"&&!result.limited)result.state="missing";
            }
        }

        // Count MRU slots only. Never query value data, document names or targets.
        internal static int CountRecent(IEnumerable<string> names) {
            return names.Count(name=>Regex.IsMatch(name,@"\AItem [0-9]{1,6}\z",RegexOptions.CultureInvariant|RegexOptions.IgnoreCase));
        }
        internal static string OfficePath(string app) {
            return @"Software\Microsoft\Office\16.0\"+app;
        }
        internal static bool Excluded(string app,ScanExclusions rules) {
            string key=@"HKCU\"+OfficePath(app);
            return rules.BlocksKey(key+@"\File MRU")||rules.BlocksKey(key+@"\User MRU");
        }
        static Entry Office(string app,ScanExclusions rules) {
            var item=new Entry{slot=app,state="missing"};
            string root=OfficePath(app);
            if(Excluded(app,rules)) {
                item.state="excluded";return item;
            }
            Action<RegistryKey> add=key=>{
                if(key==null)return;
                if(key.ValueCount>512) {item.limited=true;return;}
                item.count+=CountRecent(key.GetValueNames());
                item.state="ready";
            };
            try {
                using(var key=Registry.CurrentUser.OpenSubKey(root+@"\File MRU"))add(key);
                using(var users=Registry.CurrentUser.OpenSubKey(root+@"\User MRU")) {
                    if(users!=null) {
                        if(users.SubKeyCount>32)item.limited=true;
                        else foreach(var user in users.GetSubKeyNames().Take(32))
                            using(var key=users.OpenSubKey(user+@"\File MRU"))add(key);
                    }
                }
                if(item.limited)item.state="partial";
            } catch(UnauthorizedAccessException){item.state="denied";item.count=0;}
            catch(SecurityException){item.state="denied";item.count=0;}
            catch(IOException){item.state="unavailable";item.count=0;}
            return item;
        }

        internal static Report Scan(string source,string category,string request,ScanControl scan,ScanExclusions rules,
                                    string local,string roaming,string recent,Func<string,ScanExclusions,Entry> office) {
            if(!Valid(source,category,request))throw new IOException(Invalid);
            var result=new Report{source=source,category=category,request=request};
            scan=scan??new ScanControl((stage,count)=>{});
            scan.Begin("正在核对已确认的隐私类别…");
            var review=new Review(result,scan,rules);
            try {
                if(source=="office") {
                    foreach(var app in new[]{"Word","Excel","PowerPoint"}) {
                        if(!review.Continue())break;
                        result.items.Add(office(app,rules));
                    }
                } else if(source=="windows") {
                    if(!StorageMetadata.Local(recent)){result.state="blocked";return result;}
                    if(review.Continue())review.Files("recent",new[]{new WindowsStorage.Location("scope",recent,".lnk")});
                    if(review.Continue())review.Files("automatic",new[]{new WindowsStorage.Location("scope",
                        Path.Combine(recent,"AutomaticDestinations"),".automaticDestinations-ms")});
                    if(review.Continue())review.Files("custom",new[]{new WindowsStorage.Location("scope",
                        Path.Combine(recent,"CustomDestinations"),".customDestinations-ms")});
                } else {
                    bool firefox=source=="firefox";
                    string home=firefox&&category!="cache"?roaming:local;
                    if(String.IsNullOrEmpty(home)){result.state="unavailable";return result;}
                    string folder=firefox?@"Mozilla\Firefox\Profiles":
                        source=="chrome"?@"Google\Chrome\User Data":
                        source=="edge"?@"Microsoft\Edge\User Data":@"BraveSoftware\Brave-Browser\User Data";
                    review.Profiles(Path.Combine(home,folder),firefox);
                }
            } catch(IOException){result.state="unavailable";}
            catch(UnauthorizedAccessException){result.state="denied";}
            catch(SecurityException){result.state="denied";}
            catch(ArgumentException){result.state="blocked";}
            catch(NotSupportedException){result.state="blocked";}
            catch(OverflowException){result.state="unavailable";}
            if(scan.Cancelled)result.state="cancelled";
            return result;
        }

        internal static Report Read(string source,string category,string request,ScanControl scan) {
            if(!Valid(source,category,request))throw new IOException(Invalid);
            return Scan(source,category,request,scan,ScanExclusions.Load(),
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
                source=="windows"?Environment.GetFolderPath(Environment.SpecialFolder.Recent):"",Office);
        }
    }
}
