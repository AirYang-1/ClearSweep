using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Security.Principal;
using System.Xml.Linq;
using System.Web.Script.Serialization;
using Microsoft.Win32;
using ClearSweep;

internal static class InventoryVerification
{
    static AppEntry Record(RegistryHive hive,RegistryView view,string key="app",string version="1",string command="uninstall",bool readOnly=false)
    {
        return new AppEntry{Hive=hive,View=view,Key=key,Name="Example",Publisher="Publisher",Version=version,
            Location="C:\\Example",Command=command,Category="apps",ReadOnly=readOnly,Date="unknown",IconLocation="icon",SizeMB=100};
    }
    static void Check(bool condition,string label)
    {
        if(!condition)throw new Exception(label);
        Console.WriteLine("PASS: "+label);
    }
    static void Main(string[] args)
    {
        if(args.Length==1&&args[0]=="--queue-assessment") {
            try {VerifyQueueAssessment();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--broken-references") {
            try {VerifyBrokenReferences();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--hosts-review") {
            try {VerifyHostsReview();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--network-review") {
            try {VerifyNetworkReview();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--system-options") {
            try {VerifySystemOptions();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--update-review") {
            try {VerifyUpdateReview();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--provisioned-apps") {
            try {VerifyProvisionedApps();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--privacy-review") {
            try {VerifyPrivacyReview();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--windows-storage") {
            try {VerifyWindowsStorage();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--search-index") {
            try {VerifySearchIndex();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--models") {
            try {VerifyModelFamilies();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--system-protection") {
            try {VerifySystemProtection();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&(args[0]=="--privileges"||args[0]=="--consent")) {
            try {VerifyPermissions(args[0]=="--consent");}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==3&&args[0]=="--permission-fixture") {
            try {Environment.ExitCode=MachineActions.SimulatedClient(args[1],args[2]);}
            catch(IOException){Environment.ExitCode=2;}
            return;
        }
        if(args.Length==1 && (args[0]=="--tracked" || args[0]=="--tracked-recycle")) {
            try { Bridge.VerifyTracking(args[0]=="--tracked-recycle"); }
            catch(Exception error) { Console.Error.WriteLine(error); Environment.ExitCode=1; }
            return;
        }
        if(args.Length==1&&args[0]=="--explorer") {
            try {VerifyExplorer();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--signature") {
            try {VerifySignature();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--evidence") {
            try {VerifyAdvanced();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1&&args[0]=="--shell") {
            try {VerifyShellCatalog();}
            catch(Exception error){Console.Error.WriteLine(error);Environment.ExitCode=1;}
            return;
        }
        if(args.Length==1 && args[0]=="--origins") {
            try { VerifyStartupOrigins(); }
            catch(Exception error) { Console.Error.WriteLine(error); Environment.ExitCode=1; }
            return;
        }
        if (args.Length == 1 && args[0] == "--cache-coverage") {
            try { VerifyCacheCoverage(); }
            catch(Exception error) { Console.Error.WriteLine(error); Environment.ExitCode=1; }
            return;
        }
        if (args.Length == 1 && args[0] == "--recovery") {
            try { VerifyFileRecovery(); VerifyShortcutBackup(); VerifyAccount(); }
            catch(Exception error) { Console.Error.WriteLine(error); Environment.ExitCode=1; }
            return;
        }
        if (args.Length == 1 && args[0] == "--msi-residual") {
            try { VerifyMsiResiduals(); }
            catch(Exception error) { Console.Error.WriteLine(error); Environment.ExitCode=1; }
            return;
        }
        if (args.Length == 1 && args[0] == "--account") {
            try { VerifyAccount(); VerifyShortcutBackup(); }
            catch(Exception error) { Console.Error.WriteLine(error); Environment.ExitCode=1; }
            return;
        }
        if (args.Length == 1 && args[0] == "--review-snapshot") {
            try { VerifyReviewSnapshots(); }
            catch(Exception error) { Console.Error.WriteLine(error); Environment.ExitCode=1; }
            return;
        }
        if (args.Length == 1 && args[0] == "--residual-protection") {
            try { VerifyResidualProtection(); }
            catch(Exception error) { Console.Error.WriteLine(error.Message); Environment.ExitCode=1; }
            return;
        }
        if (args.Length == 1 && args[0] == "--desktop-cleanup") {
            VerifyDesktopCleanup();
            return;
        }
        if (args.Length == 1 && args[0] == "--scan-rules") {
            VerifyExclusions();
            VerifyRuleTransfer();
            VerifyRecycleCallback();
            return;
        }
        var user=RegistryHive.CurrentUser;var machine=RegistryHive.LocalMachine;
        var x64=RegistryView.Registry64;var x86=RegistryView.Registry32;
        var merged=Inventory.ConsolidateSharedViews(new[]{Record(user,x64),Record(user,x86)});
        Check(merged.Count==1&&merged[0].SharedUserRecord&&merged[0].View==x64,"shared user view appears once with stable identity");
        Check(Inventory.ConsolidateSharedViews(new[]{Record(machine,x64),Record(machine,x86)}).Count==2,"machine architecture views remain distinct");
        Check(Inventory.ConsolidateSharedViews(new[]{Record(user,x64),Record(machine,x86)}).Count==2,"user and machine scopes remain distinct");
        Check(Inventory.ConsolidateSharedViews(new[]{Record(user,x64),Record(user,x86,"another")}).Count==2,"different keys remain addressable");
        Check(Inventory.ConsolidateSharedViews(new[]{Record(user,x64),Record(user,x86,version:"2")}).Count==2,"different versions remain distinct");
        Check(Inventory.ConsolidateSharedViews(new[]{Record(user,x64),Record(user,x86,command:"other")}).Count==2,"different uninstall commands remain distinct");
        Check(Inventory.ConsolidateSharedViews(new[]{Record(user,x64),Record(user,x86,readOnly:true)}).Count==2,"protection flags never weakened");
        var another=Record(user,x86);another.Location="D:\\Example";
        Check(Inventory.ConsolidateSharedViews(new[]{Record(user,x64),another}).Count==2,"separate installation directories remain distinct");
        another=Record(user,x86);another.Category="hidden";
        Check(Inventory.ConsolidateSharedViews(new[]{Record(user,x64),another}).Count==2,"different categories remain distinct");
        another=Record(user,x86);another.SizeMB=101;
        Check(Inventory.ConsolidateSharedViews(new[]{Record(user,x64),another}).Count==2,"conflicting metadata remains visible");
        Check(Inventory.ConsolidateSharedViews(new[]{Record(user,x64,"APP"),Record(user,x86,"app")}).Count==1,"registry paths compare without case");
        var components=new[]{
            new[]{"Creative Sound Blaster USB Audio Drivers Installer","Creative Technology Ltd."},
            new[]{"Creative USB Native ASIO","Creative Technology Ltd."},
            new[]{"Intel(R) Chipset Device Software","Intel(R) Corporation"},
            new[]{"Intel(R) Management Engine Components","Intel Corporation"},
            new[]{"Microsoft .NET Core 1.0.16 - Runtime (x86)","Microsoft Corporation"},
            new[]{"Microsoft .NET Core Runtime - 3.1.32 (x64)","Microsoft Corporation"},
            new[]{"Microsoft .NET Runtime - 10.0.12 (x64)","Microsoft Corporation"},
            new[]{"Microsoft Windows Desktop Runtime 10.0.12 (x64)","Microsoft Corporation"},
            new[]{"Microsoft Visual C++ v14 Redistributable (x64)","Microsoft Corporation"},
            new[]{"Microsoft Edge WebView2 Runtime","Microsoft Corporation"},
            new[]{"NVIDIA 图形驱动程序 621.14","NVIDIA Corporation"},
            new[]{"NVIDIA PhysX 系统软件 9.26.0904","NVIDIA Corporation"},
            new[]{"Realtek USB Audio","Realtek Semiconductor Corp."},
            new[]{"OpenAL",""}
        };
        foreach(var pair in components)Check(Inventory.Classify(pair[0],pair[1],false,false)=="components","component: "+pair[0]);
        var applications=new[]{
            new[]{"NVIDIA App 11.0.9.585","NVIDIA Corporation"},
            new[]{"Intel Driver & Support Assistant","Intel Corporation"},
            new[]{"Creative App","Creative Technology Ltd."},
            new[]{"Microsoft .NET SDK 9.0.300 (x64)","Microsoft Corporation"},
            new[]{"Microsoft Visual Studio Code","Microsoft Corporation"},
            new[]{"Runtime Designer","Example"},
            new[]{"Realtek Audio Console","Realtek Semiconductor Corp."},
            new[]{"Microsoft .NET Runtime - 8.0.1","Another Publisher"}
        };
        foreach(var pair in applications)Check(Inventory.Classify(pair[0],pair[1],false,false)=="apps","ordinary app retained: "+pair[0]);
        Check(Inventory.Classify(components[0][0],components[0][1],true,false)=="hidden","hidden flag has classification priority");
        Check(Inventory.Classify(components[0][0],components[0][1],false,true)=="system","system flag has classification priority");
        var dated=new AppEntry();
        Inventory.SetDate(dated,"20240102",DateTime.Today);
        Check(dated.Date=="2024-01-02"&&!dated.DateEstimated,"reported date takes precedence over registry write");
        Check(dated.ReportedDate=="2024-01-02"&&dated.RegistryUpdated==DateTime.Today.ToString("yyyy-MM-dd"),"reported date and registry write are both available");
        Inventory.SetDate(dated,"2024-02-03",null);
        Check(dated.Date=="2024-02-03"&&!dated.DateEstimated,"ISO installer date supported");
        Inventory.SetDate(dated,"2024/02/03",null);
        Check(dated.Date=="2024-02-03"&&!dated.DateEstimated,"slash installer date supported");
        Inventory.SetDate(dated,"",DateTime.Today);
        Check(dated.Date==DateTime.Today.ToString("yyyy-MM-dd")&&dated.DateEstimated&&dated.DateSource.Contains("参考"),"missing date uses explicitly marked registration reference");
        Inventory.SetDate(dated,"20261340",DateTime.Today);
        Check(dated.DateEstimated,"invalid installer date falls back to registration");
        Inventory.SetDate(dated,"",null);
        Check(dated.Date=="未提供"&&!dated.DateEstimated,"missing evidence does not fabricate a date");
        Inventory.SetDate(dated,"",DateTime.Today.AddDays(2));
        Check(dated.Date=="未提供","future registration date rejected");
        Inventory.SetDate(dated,"",new DateTime(1601,1,1));
        Check(dated.Date=="未提供","invalid file time epoch rejected");
        Inventory.SetDate(dated,"",DateTime.Today);Inventory.SetDate(dated,"2024-02-03",null);
        Check(!dated.DateEstimated&&dated.DateSource=="安装器登记 InstallDate","reported date clears previous reference marker");
        if(args.Length==1&&args[0]=="--inventory") {
            var icon=Record(user,x64);
            icon.Command="";
            icon.Location="";
            icon.IconLocation=Path.Combine(Environment.SystemDirectory,"shell32.dll")+",0";
            Icons.Load(icon);
            Check(icon.Icon!=null&&icon.Icon.IsFrozen&&icon.HasOwnIcon,"in-memory icon from local system resource");
            icon.IconLocation="";
            Icons.Load(icon);
            Check(icon.Icon!=null&&icon.Icon.IsFrozen&&!icon.HasOwnIcon,"in-memory icon fallback without writing the cache");
            return;
        }
        VerifyShortcutBackup();
        VerifyResidualProtection();
        VerifyReviewSnapshots();
        VerifyExclusions();
        VerifyRuleTransfer();
        VerifyRecycleCallback();
        VerifyDesktopCleanup();
    }

    static void MustBlock(Action check,string label)
    {
        try { check(); }
        catch(IOException) { Check(true,label); return; }
        catch(InvalidOperationException) { Check(true,label); return; }
        throw new Exception("Unexpected permission: "+label);
    }

    static Maintenance.Record MissingRecord(string path,string name)
    {
        var app=Record(RegistryHive.CurrentUser, RegistryView.Registry64,
            Inventory.UninstallKey+@"\ClearSweepFixture-"+Guid.NewGuid().ToString("N"));
        return new Maintenance.Record { Id=app.Id, Hive=app.Hive, View=app.View, Key=app.Key,
            Name=name, Publisher="Fixture", Location=path, Seen=DateTime.UtcNow.Ticks,
            Command=Util.Quote(Path.Combine(path,"removed.exe")) };
    }

    static IEnumerable<string> DeniedAfterOne()
    {
        yield return "readable";
        throw new UnauthorizedAccessException();
    }

    [System.Runtime.InteropServices.DllImport("kernel32.dll",SetLastError=true)]
    static extern bool DeviceIoControl(Microsoft.Win32.SafeHandles.SafeFileHandle file,uint code,IntPtr input,uint inputBytes,
        IntPtr output,uint outputBytes,out uint bytes,IntPtr overlapped);
    [System.Runtime.InteropServices.DllImport("kernel32.dll",CharSet=System.Runtime.InteropServices.CharSet.Unicode,SetLastError=true)]
    static extern uint GetCompressedFileSizeW(string path,out uint high);
    [System.Runtime.InteropServices.DllImport("kernel32.dll",CharSet=System.Runtime.InteropServices.CharSet.Unicode,SetLastError=true)]
    static extern bool CreateHardLinkW(string name,string existing,IntPtr security);

    static void VerifyPrivacyReview()
    {
        string root=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Privacy."+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        string local=Path.Combine(root,"Local"),roaming=Path.Combine(root,"Roaming"),recent=Path.Combine(root,"Recent");
        ScanExclusions.TestFile=Path.Combine(root,"rules.json");
        try {
            string id=Guid.NewGuid().ToString("N");
            int officeCalls=0;
            Func<string,ScanExclusions,PrivacyReview.Entry> office=(app,rules)=>{
                ++officeCalls;
                return new PrivacyReview.Entry{slot=app,state="ready",count=PrivacyReview.CountRecent(
                    new[]{"Item 1","Item 23","Settings","Item 22a","Item 2\n","Private identity"})};
            };
            Func<string,string,PrivacyReview.Report> read=(app,category)=>PrivacyReview.Scan(app,category,id,
                null,ScanExclusions.Load(),local,roaming,recent,office);
            Action<string,int> put=(file,count)=>{
                Directory.CreateDirectory(Path.GetDirectoryName(file));
                File.WriteAllBytes(file,new byte[count]);
            };
            Check(!DesktopHost.Elevated(),"ordinary account");
            foreach(string source in new[]{"edge","chrome","brave","firefox","office","windows"}) {
                Check(!PrivacyReview.Valid(source,"signin",id),"no login lookup for "+source);
                Check(!PrivacyReview.Valid(source,"all",id),"no implicit all for "+source);
            }
            Check(!PrivacyReview.Valid("edge","cache",id+" ")&&!PrivacyReview.Valid("office","cache",id)
                &&!PrivacyReview.Valid(local,"recent",id),"fixed source, request and category");
            foreach(string app in new[]{"edge","chrome","brave"}) {
                Check(read(app,"history").state=="missing",app+" absent directory");
                string home=Path.Combine(local,app=="edge"?@"Microsoft\Edge\User Data":
                    app=="chrome"?@"Google\Chrome\User Data":@"BraveSoftware\Brave-Browser\User Data");
                string profile=Path.Combine(home,"Default");
                put(Path.Combine(profile,"Cache","Data","CacheEntry"),75);
                put(Path.Combine(profile,"Code Cache","File"),17);
                put(Path.Combine(profile,"GPUCache","File"),8);
                put(Path.Combine(profile,"History"),41);
                put(Path.Combine(profile,"History-journal"),201);
                put(Path.Combine(profile,"Sessions","private-tab"),11);
                put(Path.Combine(profile,"Sessions","private-window"),25);
                put(Path.Combine(profile,"Other","irrelevant"),128);
                put(Path.Combine(home,"Profile 7","History"),0);
                put(Path.Combine(home,"Private identity","History"),55);
                put(Path.Combine(home,"Profile 7.old","History"),51);
                var data=read(app,"cache");
                Check(data.source==app&&data.request==id&&data.category=="cache"&&data.state=="ready"
                    &&data.items.Count==2&&data.items[0].slot=="Default"&&data.items[1].slot=="Profile 7",app+" confirmed profiles only");
                Check(data.items[0].count==3&&data.items[0].bytes==100&&data.items[1].state=="missing",app+" shared cache rules");
                data=read(app,"history");
                Check(data.items[0].bytes==41&&data.items[0].count==1&&data.items[1].state=="ready"
                    &&data.items[1].bytes==0&&data.items[1].count==1,app+" zero length and missing are distinct");
                data=read(app,"session");
                Check(data.items[0].count==2&&data.items[0].bytes==36&&data.items[1].bytes==null,app+" sessions separate");
                string json=new JavaScriptSerializer().Serialize(data);
                Check(!json.Contains("Private")&&!json.Contains("private")&&!json.Contains(root.Substring(3))
                    &&!json.Contains("irrelevant")&&!json.Contains("profilePath"),app+" aggregate response only");
                File.WriteAllText(ScanExclusions.TestFile,new JavaScriptSerializer().Serialize(new {
                    version=1,paths=new[]{Path.Combine(profile,"History")},keys=new string[0]
                }));
                data=read(app,"history");
                Check(data.items[0].state=="excluded"&&data.items[0].bytes==null&&data.items[1].state=="ready",
                    app+" exact excluded history");
                Check(read(app,"cache").items[0].bytes==100,app+" unrelated cache remains visible");
                File.Delete(ScanExclusions.TestFile);
                string link=Path.Combine(profile,"Cache","AnotherEntry");
                Check(CreateHardLinkW(link,Path.Combine(profile,"History"),IntPtr.Zero),app+" synthetic shared data");
                data=read(app,"cache");
                Check(data.items[0].state=="partial"&&data.items[0].skipped==1&&data.items[0].bytes==100,app+" hard link omitted");
                File.Delete(link);
                for(int i=20;i<53;++i)Directory.CreateDirectory(Path.Combine(home,"Profile "+i));
                data=read(app,"cache");
                Check(data.items.Count==32&&data.limited,app+" show profile limit");
            }
            string ff=@"Mozilla\Firefox\Profiles\private-name";
            put(Path.Combine(local,ff,"cache2","new"),67);
            put(Path.Combine(roaming,ff,"places.sqlite"),20);
            put(Path.Combine(roaming,ff,"sessionstore.jsonlz4"),29);
            put(Path.Combine(roaming,ff,"sessionstore-backups","backup"),2);
            Check(read("firefox","history").items[0].bytes==20,"Firefox shared database, not cache");
            var records=read("firefox","cache");
            Check(records.items[0].bytes==67&&records.items[0].slot=="#1","Firefox local cache only");
            records=read("firefox","session");
            Check(records.items[0].bytes==31&&!new JavaScriptSerializer().Serialize(records).Contains("private-name"),
                "Firefox roaming sessions and anonymous profile");
            put(Path.Combine(recent,"fake.lnk"),130);
            put(Path.Combine(recent,"not-a-shortcut.txt"),20);
            put(Path.Combine(recent,"AutomaticDestinations","fake.automaticDestinations-ms"),29);
            put(Path.Combine(recent,"CustomDestinations","fake.customDestinations-ms"),61);
            records=read("windows","recent");
            Check(records.items.Select(row=>row.bytes.Value).SequenceEqual(new long[]{130,29,61})&&officeCalls==0,
                "shortcut metadata only, separate Jump List groups");
            records=read("office","recent");
            Check(officeCalls==3&&records.items.All(row=>row.count==2&&!row.bytes.HasValue)
                &&records.items.Select(row=>row.slot).SequenceEqual(new[]{"Word","Excel","PowerPoint"}),
                "only Office slot names, no value data");
            var stopped=new ScanControl((stage,count)=>{});
            stopped.Cancel();
            records=PrivacyReview.Scan("office","recent",id,stopped,ScanExclusions.Load(),local,roaming,recent,office);
            Check(officeCalls==3&&records.state=="cancelled"&&records.items.Count==0,"early stop does not query Office");
            File.WriteAllText(ScanExclusions.TestFile,new JavaScriptSerializer().Serialize(new {
                version=1,paths=new[]{Path.Combine(local,@"Mozilla\Firefox")},
                keys=new[]{@"HKCU\Software\Microsoft\Office\16.0\Word\User MRU\example\File MRU",
                           @"HKEY_CURRENT_USER\Software\Microsoft\Office\16.0\Excel"}
            }));
            var excluded=ScanExclusions.Load();
            Check(PrivacyReview.Excluded("Word",excluded)&&PrivacyReview.Excluded("Excel",excluded)
                &&!PrivacyReview.Excluded("PowerPoint",excluded),"Office parent and child registration exclusions");
            Check(read("firefox","cache").state=="excluded"&&read("firefox","history").items[0].bytes==20,
                "profile root excludes only the corresponding tree");
            File.Delete(ScanExclusions.TestFile);
            for(int i=0;i<260;++i)Directory.CreateDirectory(Path.Combine(local,@"Microsoft\Edge\User Data","ignored-"+i));
            Check(read("edge","cache").limited,"subdirectory traversal limit");
            MustBlock(()=>read("edge","signin"),"engine refuses any login query");
        } finally {
            ScanExclusions.TestFile=null;
            Directory.Delete(root,true);
        }
    }

    static void VerifyWindowsStorage()
    {
        string root=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Storage."+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        ScanExclusions.TestFile=Path.Combine(root,"rules.json");
        try {
            string windows=Path.Combine(root,"Windows"),local=Path.Combine(root,"Data"),common=Path.Combine(root,"Common");
            var locations=WindowsStorage.Locations(windows,common,local,root,true).ToList();
            var shortList=WindowsStorage.Locations(windows,common,local,root,false).ToList();
            var rules=ScanExclusions.Load();
            Check(!DesktopHost.Elevated(),"ordinary account only");
            Check(locations.Count==15 && locations.Select(v=>v.Kind).Distinct().Count()==15,"fixed system categories");
            Check(shortList.Count==2 && shortList[0].Root==locations[0].Root && shortList[1].Root==locations[1].Root,
                "temporary review reuses Windows scopes");
            int deliveries=0;
            Func<WindowsStorage.Location,CacheReview.Entry> read=scope=>WindowsStorage.Check(scope,null,rules,
                ()=>{ deliveries++;return 4294967297L; });
            foreach(var location in locations) {
                var item=read(location);
                bool delivery=location.Kind=="delivery";
                Check(!item.CanClean&&!item.CanBrowse&&String.IsNullOrEmpty(item.Stamp)&&item.Rule=="windows"
                      &&(delivery?item.Managed.state=="ready"&&item.Bytes==4294967297L&&item.Path==""&&item.Managed.allocated==null:
                          item.Managed.state=="missing"&&item.Size=="—"&&item.Bytes==0&&item.Managed.allocated==null),
                      location.Kind+" no action, no invented zero or allocation");
                if(delivery)continue;
                string directory=location.File?Path.GetDirectoryName(location.Root):location.Root;
                Directory.CreateDirectory(directory);
                if(!location.File) {
                    var empty=read(location);
                    Check(empty.Managed.state=="ready"&&empty.Bytes==0&&empty.Managed.allocated==0&&empty.Size!="—",
                          location.Kind+" measured zero");
                }
                string file=location.File?location.Root:Path.Combine(location.Root,"EXAMPLE"+location.Pattern.ToUpperInvariant());
                File.WriteAllBytes(file,new byte[37]);
                if(!location.File) {
                    string child=Directory.CreateDirectory(Path.Combine(directory,"deeper")).FullName;
                    File.WriteAllBytes(Path.Combine(child,"child"+location.Pattern),new byte[11]);
                    if(location.Pattern!="")File.WriteAllBytes(Path.Combine(directory,"ignore"+location.Pattern+".bak"),new byte[5]);
                }
                var measured=read(location);
                bool flat=location.File||location.Pattern!="";
                Check(measured.Managed.state=="ready"&&measured.Bytes==(flat?37:48)&&measured.Managed.files==(flat?1:2)
                      &&measured.Managed.allocated.HasValue&&!measured.CanClean&&!measured.CanBrowse,
                      location.Kind+" exact depth and extension");
            }
            Check(deliveries==1,"provider called only for the service total");
            foreach(long? value in new long?[]{0,-1,null}) {
                var snapshot=WindowsStorage.Check(locations[2],null,rules,()=>value);
                Check(snapshot.Managed.state==(value==0?"ready":"unavailable")&&snapshot.Managed.allocated==null,
                      "service unavailable is not a measured zero");
            }
            var temp=locations[1];
            var limited=WindowsStorage.Check(temp,null,rules,()=>0L,1);
            Check(limited.Managed.limited&&limited.Managed.state=="partial"&&!limited.CanClean,"traversal limit");
            var stop=new ScanControl((stage,count)=>{});
            stop.Cancel();
            var stopped=WindowsStorage.Check(temp,stop,rules,()=>0L);
            Check(stopped.Managed.state=="cancelled"&&stopped.Size=="—","stopped category");
            string filePath=Path.Combine(temp.Root,"EXAMPLE");
            string link=Path.Combine(temp.Root,"another");
            Check(CreateHardLinkW(link,filePath,IntPtr.Zero),"create hard link within fixture");
            var shared=read(temp);
            Check(shared.Managed.state=="partial"&&shared.Managed.skipped==2&&shared.Managed.files==1&&shared.Bytes==11,
                  "skip both shared names, count remaining data");
            File.WriteAllText(ScanExclusions.TestFile,new JavaScriptSerializer().Serialize(new{
                version=1,paths=new[]{filePath},keys=new string[0]
            }));
            var excluded=WindowsStorage.Check(temp,null,ScanExclusions.Load(),()=>0L);
            Check(excluded.Managed.state=="excluded"&&excluded.Size=="—","excluded child protects whole scope");
            string cache=Directory.CreateDirectory(Path.Combine(root,"Cache","nested")).FullName;
            string dump=Path.Combine(cache,"private.DMP");
            File.WriteAllBytes(dump,new byte[9]);
            long bytes;
            string parent=Path.GetDirectoryName(cache);
            MustBlock(()=>ReviewSnapshot.Capture(parent,true,"cache",rules,null,out bytes,true),"cache containing a dump");
            File.Delete(dump);
            Check(ReviewSnapshot.Capture(parent,true,"cache",rules,null,out bytes,true).Length==64,"ordinary cache still reviewable");
            foreach(string suffix in new[]{@"Windows.old\User\data.txt",@"Windows\Logs\CBS\cb.log",@"Windows\Logs\DISM\work.log",
                     @"Data\Microsoft\Windows\WER\ReportQueue\x",@"Windows\SoftwareDistribution\Download\x",@"Data\test.HDMP",
                     @"Data\test.MDMP",@"Data\test.wer",@"Windows\System32\FNTCACHE.DAT"})
                Check(WindowsStorage.ProtectedPath(@"C:\"+suffix),"protect "+suffix);
            Check(!WindowsStorage.ProtectedPath(@"C:\Windows.older\test.dmp.txt"),"no approximate name filter");
            MustBlock(()=>CacheReview.RequireCacheSection("managed"),"no managed recycle action");
        } finally {
            ScanExclusions.TestFile=null;
            Directory.Delete(root,true);
        }
    }

    internal sealed class LocalUpdateSearch
    {
        public bool Online {get;set;}
        public bool CanAutomaticallyUpgradeService {get;set;}
        public bool Asked;
        public object[] Current;
        public List<object> History=new List<object>();
        public int Result=2;
        public int GetTotalHistoryCount(){return History.Count;}
        public List<object> QueryHistory(int first,int count){
            if(first!=0||count<1||count>WindowsUpdates.MaxEvents)throw new Exception();
            return History.Take(count).ToList();
        }
        public object Search(string filter){
            if(Online||CanAutomaticallyUpgradeService||filter!="IsInstalled=1 and Type='Software'")throw new Exception();
            Asked=true;
            return new {ResultCode=Result,Updates=Current.ToList()};
        }
    }

    static void VerifyQueueAssessment()
    {
        string folder=Path.Combine(Path.GetTempPath(),"ClearSweep-queue-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(folder);
        try {
            string file=Path.Combine(folder,"Remove example.exe"),command="\""+file+"\" /normal";
            string quiet="\""+file+"\" /demo";
            Check(QueueAssessment.InspectPath(command,false)=="missing","missing uninstaller is not interpreted as success");
            File.WriteAllText(file,"metadata test only");
            Check(QueueAssessment.InspectPath(command,false)=="found","local presence checks only the file metadata");
            Check(QueueAssessment.InspectPath(@"\\server\example\demo.exe",false)=="unverified","no network share probes");
            Check(QueueAssessment.InspectPath("not-a-command",false)=="unverified","bare non-installer commands remain unverified");
            Check(QueueAssessment.InspectPath("msiexec.exe /i {test}",true)=="msi","installer entry is distinct from an ordinary EXE");
            Check(QueueAssessment.Declaration(command,"","")=="none","missing secondary entry is treated as unknown support");
            Check(QueueAssessment.Declaration(command,command,"String")=="identical","identical declaration distinguished from separate arguments");
            Check(QueueAssessment.Declaration(command,quiet,"String")=="declared","separate arguments with matching executable");
            Check(QueueAssessment.Declaration(command,quiet.Replace("Remove","Other"),"String")=="other","another program is never treated as the same");
            foreach(string invalid in new[]{"","not a valid EXE",quiet+"\0extra",new String('a',4097),@"\\host\example\demo.exe"}) {
                Check(QueueAssessment.Declaration(command,invalid,"String")=="invalid","invalid or remote declaration is ignored");
            }
            Check(QueueAssessment.Declaration(command,quiet,"Invalid")=="invalid","invalid registry value type is rejected");
            var app=Record(RegistryHive.CurrentUser,RegistryView.Registry64,Inventory.UninstallKey+@"\demo","1",command);
            var current=Record(RegistryHive.CurrentUser,RegistryView.Registry64,app.Key,"1",command);
            app.RegistryRevision=current.RegistryRevision="123";
            Check(QueueAssessment.Matches(app,current),"exact identity can be inspected");
            current.RegistryRevision="234";
            Check(!QueueAssessment.Matches(app,current),"replaced entry rejected");
            current.RegistryRevision="123";current.Command=quiet;
            Check(!QueueAssessment.Matches(app,current),"a different launch command is not a match");
            current.Command=command;current.ReadOnly=true;
            Check(!QueueAssessment.Matches(app,current),"protected registration is never evaluated as a queue target");
            var serializer=new JavaScriptSerializer();
            var finding=serializer.Serialize(new QueueAssessment.Finding(current,"found","declared"));
            Check(!finding.Contains("normal")&&!finding.Contains("demo.exe")&&!finding.Contains("Remove")&&
                  serializer.Deserialize<Dictionary<string,object>>(finding).Count==4,"return codes only, never arguments or launch paths");
            bool stopped=false;
            try {QueueAssessment.Read(new List<AppEntry>{app,app},null);}
            catch(ArgumentException){stopped=true;}
            Check(stopped,"ambiguous request rejected before enumeration");
        } finally {
            if(Directory.Exists(folder))Directory.Delete(folder,true);
        }
    }

    static void VerifyBrokenReferences()
    {
        const string icon=BrokenReferences.Icon,cmd=BrokenReferences.Command,alias=BrokenReferences.AppPath;
        string root=Path.Combine(Path.GetTempPath(),"ClearSweep-reference-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        string name="Example 软件.exe",target=Path.Combine(root,name),raw="\""+target+"\",-7";
        string leaf=@"Software\Classes\Applications\"+name+@"\DefaultIcon";
        string fixture=@"Software\ClearSweepReferenceTest-"+Guid.NewGuid().ToString("N");
        var apps=new List<AppEntry>();
        ScanExclusions.TestFile=Path.Combine(root,"Rules.json");
        try {
            Check(BrokenReferences.IsIconKey(leaf)&&!BrokenReferences.IsIconKey(leaf+@"\Child")&&
                  !BrokenReferences.IsIconKey(leaf.Replace(".exe",".com"))&&!BrokenReferences.IsIconKey(leaf.Replace("Example",@"Dir\Example")),
                  "only one particular Applications executable and DefaultIcon leaf can be recovered");
            Check(BrokenReferences.Parse(cmd,"\""+target+"\" \"%1\" /a",false)==target&&
                  BrokenReferences.Parse(cmd,target+" %1",false)==""&&BrokenReferences.Parse(icon,raw,false)==target,
                  "a quoted command yields only the executable, icons allow an index and an ambiguous command is refused");
            foreach(string bad in new[]{@"\\host\share\app.exe",@"C:\x\..\app.exe",@"C:\x\app.exe:bad.exe",@"C:\aux.exe",
                                         @"C:\%MISSING%\x.exe","C:\\x\\a.exe\0",@"C:\x\app.exe,foo","shell:appsFolder"}) {
                Check(BrokenReferences.Parse(icon,bad,false)=="","unsupported reference skipped");
            }
            var item=new BrokenReferences.Entry{kind=icon,name=name,user=true,simple=true,raw=raw,
                                                type="String",revision=18,view=RegistryView.Registry64};
            Func<Maintenance.Reference> review=()=>BrokenReferences.Review(item,apps,ScanExclusions.Load());
            var ready=review();
            Check(ready.CanRemove&&ready.Revision.Length==64&&ready.Path=="HKEY_CURRENT_USER\\"+leaf,
                  "verified user icon produces a revision bound to the exact key");
            BrokenReferences.RequireMatch(ready,ready.Revision);
            item.revision++;
            bool refused=false;
            try {BrokenReferences.RequireMatch(review(),ready.Revision);}catch(IOException){refused=true;}
            Check(refused,"recreated leaf with identical values fails the previous confirmation");
            item.related=true;Check(!review().CanRemove,"other registration or file association blocks icon removal");
            item.related=false;item.simple=false;Check(!review().CanRemove,"extra values or subkeys block removal");
            item.simple=true;item.user=false;Check(!review().CanRemove,"machine entries are read-only");
            item.user=true;item.kind=cmd;item.raw="\""+target+"\" \"%1\"";
            Check(!review().CanRemove&&review().Target==target,"Open With commands remain diagnostic");
            item.kind=alias;item.raw=target;
            Check(review().CanRemove&&review().Revision!=ready.Revision,"App Paths and icons have distinct receipts");
            item.name="Alias.exe";Check(!review().CanRemove,"non-matching name is kept");item.name=name;
            apps.Add(new AppEntry{Name="Owner",Location=root,Command=""});
            Check(!review().CanRemove&&review().OwnerName=="Owner","live inventory claims block removal");apps.Clear();
            ScanExclusions.Change("path",root,true);
            Check(!review().CanRemove,"target path exclusion applies to App Paths");
            item.kind=icon;item.raw=raw;
            Check(!review().CanRemove,"target path exclusion applies to icons");
            ScanExclusions.Change("path",root,false);ScanExclusions.Change("registry",ready.Path,true);
            Check(!review().CanRemove,"registration exclusions apply to icons");
            ScanExclusions.Change("registry",ready.Path,false);
            File.WriteAllText(target,"sample");
            Check(review()==null,"a file that reappears revokes removal");
            File.Delete(target);
            string header="Windows Registry Editor Version 5.00\r\n\r\n["+item.Path+"]\r\n";
            string text=header+"@=\""+raw.Replace("\\","\\\\").Replace("\"","\\\"")+"\"\r\n";
            Func<string,bool> matches=body=>{
                var bytes=System.Text.Encoding.Unicode.GetBytes("\ufeff"+body);
                using(var stream=new MemoryStream(bytes))return BrokenReferences.ValidExport(stream,item);
            };
            Check(matches(text)&&!matches(text.Replace(name,"other.exe"))&&!matches(text+"\r\n[HKEY_CURRENT_USER\\Extra]\r\n")&&
                  !matches(text.Replace("-7","-6"))&&!matches(text+"\"extra\"=\"1\"\r\n"),"backup must match a single key and exact value");
            item.kind=alias;item.raw=target;item.searchType="ExpandString";item.search="%Path%";
            string other=text.Replace(ready.Path,item.Path).Replace("\\\"","").Replace(",-7","")+
                "\"Path\"=hex(2):25,00,50,00,61,00,\\\r\n  74,00,68,00,25,00,00,00\r\n";
            Check(matches(other)&&!matches(other.Replace("25,00","24,00")),"wrapped expandable search paths round-trip exactly");
            foreach(string kind in new[]{cmd,"Unknown"}) {
                refused=false;
                try {BrokenReferences.Remove(name,kind,ready.Revision,apps,null);}catch(InvalidOperationException){refused=true;}
                Check(refused,"unapproved reference types fail before export");
            }
            var stop=new ScanControl((stage,count)=>{});
            stop.Cancel();
            Check(!BrokenReferences.Scan(apps,new List<string>(),stop,ScanExclusions.Load()).Any(),"early cancel has no actionable results");
            using(var tx=new RegistryTransaction()) {
                string sid=DesktopAccount.Require();
                var links=new BrokenReferences.Associations(tx,sid,null);
                string example="Test-"+Guid.NewGuid().ToString("N")+".exe";
                Check(!links.Uses(example),"file association catalog can be read without executing a command");
                links.Add("Applications\\"+example);
                Check(links.Uses(example.ToUpperInvariant()),"Applications ProgID blocks removal across letter case");
            }
            using(var tx=new RegistryTransaction()) {
                using(var key=tx.Create(fixture)) {
                    key.SetValue("",raw,RegistryValueKind.String);
                    var actual=BrokenReferences.Inspect(key,true,RegistryView.Registry64,name,icon);
                    Check(actual.raw==raw&&actual.simple&&actual.revision>0,"strict native value read includes the last-write stamp");
                    key.SetValue("Path",root,RegistryValueKind.String);
                    Check(!BrokenReferences.Inspect(key,true,RegistryView.Registry64,name,icon).simple,"icon cannot own other named values");
                    key.DeleteValue("Path");
                    key.SetValue("",target+"\0extra",RegistryValueKind.String);
                    Check(BrokenReferences.Inspect(key,true,RegistryView.Registry64,name,icon)==null,"embedded NUL is never treated as a valid target");
                    key.SetValue("",raw,RegistryValueKind.String);
                }
                tx.Delete(fixture);
                using(var absent=tx.Open(new IntPtr(unchecked((int)0x80000001)),fixture))Check(absent==null,"only the test leaf is staged for deletion");
            }
            using(var absent=Registry.CurrentUser.OpenSubKey(fixture))Check(absent==null,"no live test registration after rollback");
        } finally {
            ScanExclusions.TestFile=null;
            if(Directory.Exists(root))Directory.Delete(root,true);
        }
    }

    static void VerifyHostsReview()
    {
        var utf8=System.Text.Encoding.UTF8;
        string sid=DesktopAccount.Require(),pause=HostsReview.Pause,resume=HostsReview.Resume;
        Func<byte[],int,string> stamp=(buffer,n)=>{
            using(var sha=System.Security.Cryptography.SHA256.Create())
                return n.ToString("x8")+BitConverter.ToString(sha.ComputeHash(buffer),0,12).Replace("-","").ToLowerInvariant();
        };
        string row="127.0.0.1\texample.test",prefix="\ufeff# 说明\r\n"+row+"\n";
        var data=utf8.GetBytes(prefix+row+"\r\n# other");
        string id=stamp(data,3);
        var plan=HostsReview.Prepare(data,pause,id);
        Check(plan.kept==2&&plan.number==3&&utf8.GetString(plan.bytes)==prefix+HostsReview.Marker+row+"\r\n# other","one exact redundant line, preserving BOM, EOLs and comments");
        Check(HostsReview.Prepare(plan.bytes,resume,stamp(plan.bytes,3)).bytes.SequenceEqual(data),"resume restores byte for byte");
        Action<Action,string> reject=(run,label)=>{
            try {run();}catch(IOException){Check(true,label);return;}
            throw new Exception(label);
        };
        reject(()=>HostsReview.Prepare(data,pause,stamp(data,2)),"must keep first active copy");
        reject(()=>HostsReview.Prepare(data,resume,id),"resume requires exact marker");
        reject(()=>HostsReview.Prepare(data,pause,stamp(utf8.GetBytes("other"),3)),"no stale snapshot");
        reject(()=>HostsReview.Prepare(data,"edit",id),"no arbitrary host operation");
        foreach(string line in new[]{"# "+row,row+" alias.test",row+" # note","127.1 example.test","invalid example.test","::1 localhost"}) {
            byte[] bad=utf8.GetBytes(line+"\n"+line);
            reject(()=>HostsReview.Prepare(bad,pause,stamp(bad,2)),"non-simple entries stay read-only");
        }
        foreach(string tail in new[]{"\n::1 EXAMPLE.test.","\n127.0.0.1 a.example example.test","\rmore","\0","\u202e"}) {
            byte[] bad=utf8.GetBytes(prefix+row+tail);
            reject(()=>HostsReview.Prepare(bad,pause,stamp(bad,3)),"ambiguous or malformed host records blocked");
        }
        string token=MachineActions.ReportToken(sid,pause,id);
        Check(MachineActions.ReportId(sid,pause,token)==id&&MachineActions.IsWorker(new[]{"--system-action",pause,id})&&
            !MachineActions.IsWorker(new[]{"--system-action",pause,id,"extra"}),"fixed worker switch, no extra argument");
        reject(()=>MachineActions.ReportId(sid,resume,token),"action bound confirmation");
        reject(()=>MachineActions.ReportId(sid+"1",pause,token),"desktop bound confirmation");
        string folder=Path.Combine(Path.GetTempPath(),"cs-hosts-test-"+Guid.NewGuid().ToString("N"));
        string file=Path.Combine(folder,"hosts");
        Directory.CreateDirectory(folder);
        try {
            File.WriteAllBytes(file,data);
            using(var held=File.Open(file,FileMode.Open,FileAccess.Read,FileShare.None))
                reject(()=>HostsReview.TestCommit(folder,sid,pause,id),"busy file cannot change");
            reject(()=>HostsReview.TestCommit(folder,sid+"1",pause,id),"foreign desktop cannot change");
            using(var held=File.Open(file,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                reject(()=>HostsReview.TestCommit(folder,sid,pause,id),"replacement denied by shared reader");
                Check(File.ReadAllBytes(file).SequenceEqual(data)&&Directory.GetFiles(folder).Length==1,
                    "discard only the staged copy on sharing failure");
            }
            HostsReview.TestCommit(folder,sid,pause,id);
            Check(File.ReadAllBytes(file).SequenceEqual(plan.bytes),"replace in isolated NTFS fixture");
            reject(()=>HostsReview.TestCommit(folder,sid,pause,id),"no repeat after success");
            HostsReview.TestCommit(folder,sid,resume,stamp(plan.bytes,3));
            Check(File.ReadAllBytes(file).SequenceEqual(data)&&Directory.GetFiles(folder).Length==1,"restore isolated file, no staging files");
        } finally {
            File.Delete(file);
            Directory.Delete(folder);
        }
    }

    static void VerifyNetworkReview()
    {
        int queries=0,pings=0;
        string host="my-site.example";
        Func<string,System.Net.IPAddress[]> fake=name=>{
            if(name!=host+".")throw new Exception("absolute name");
            queries++;
            return new[]{System.Net.IPAddress.Parse("1.1.1.1"),System.Net.IPAddress.Parse("1.1.1.1")};
        };
        Func<System.Net.IPAddress,long> echo=address=>{
            pings++;
            if(address.ToString()!="1.1.1.1")throw new Exception("unexpected address");
            return 34;
        };
        Check(NetworkReview.ValidHost(host)&&!NetworkReview.ValidHost("127.0.0.1")&&
            !NetworkReview.ValidHost("a.test")&&!NetworkReview.ValidHost("ab")&&!NetworkReview.ValidHost("a.b.net:443")&&
            !NetworkReview.ValidHost("https://example.com")&&!NetworkReview.ValidHost("a.com\n")&&
            !NetworkReview.ValidHost("a,b.c")&&!NetworkReview.ValidHost("a*.example"),"only a single, normalized full name");
        var result=NetworkReview.Lookup(host,false,fake,echo);
        Check(result.echo=="off"&&result.lookup=="ok"&&result.answers.Length==1&&queries==1&&pings==0,"resolver only");
        result=NetworkReview.Lookup(host,true,fake,echo);
        Check(result.echo=="ok"&&result.echoMs==34&&pings==1&&queries==2,"one echo and distinct answer");
        result=NetworkReview.Lookup(host,true,fake,a=>-1);
        Check(result.lookup=="ok"&&result.echo=="timeout"&&result.echoMs==null,"timeout independent from resolution");
        result=NetworkReview.Lookup(host,true,h=>{throw new TimeoutException();},echo);
        Check(result.lookup=="timeout"&&result.echo=="skipped"&&pings==1,"resolver timeout skips echo");
        result=NetworkReview.Lookup(host,true,h=>new System.Net.IPAddress[0],echo);
        Check(result.lookup=="none"&&result.echo=="skipped"&&pings==1,"empty answer");
        foreach(string text in new[]{"10.0.0.1","192.168.1.1","127.0.0.2","169.254.1.1","224.0.0.1","255.255.255.255",
            "100.64.0.1","172.16.0.1","192.0.2.1","198.18.0.1","203.0.113.2","::1","2001:db8::1","fc00::1","::ffff:127.0.0.1","fe80::1"}) {
            var ip=System.Net.IPAddress.Parse(text);
            result=NetworkReview.Lookup(host,true,h=>fake(h).Concat(new[]{ip}).ToArray(),echo);
            if(result.lookup!="ok"||result.echo!="skipped"||pings!=1)throw new Exception("protected range");
        }
        Check(pings==1,"local and mixed results never probed");
        result=NetworkReview.Lookup(host,true,h=>Enumerable.Range(1,17).Select(n=>System.Net.IPAddress.Parse("1.1.1."+n)).ToArray(),echo);
        Check(result.limited&&result.answers.Length==16&&pings==1,"lookup cap and no echo for partial data");
        Check(NetworkReview.PublicAddress(System.Net.IPAddress.Parse("2606:4700:4700::1111")),"IPv6 eligibility");
        try { NetworkReview.Lookup("bad/name",true,fake,echo);throw new Exception("unexpected"); }
        catch(InvalidDataException){Check(pings==1,"malformed target rejected before lookup");}
    }

    static void VerifySystemOptions()
    {
        var p=new SystemOptions.PowerCaps{S4=1,HasFile=1,FileType=2};
        Check(System.Runtime.InteropServices.Marshal.SizeOf(p)==76,"power capability size matches the Windows 10 SDK");
        Check((int)System.Runtime.InteropServices.Marshal.OffsetOf(p.GetType(),"S4")==6,"system S4 field offset");
        Check((int)System.Runtime.InteropServices.Marshal.OffsetOf(p.GetType(),"HasFile")==8,"hibernation file flag offset");
        Check((int)System.Runtime.InteropServices.Marshal.OffsetOf(p.GetType(),"FileType")==22,"hibernation file kind offset");
        var data=new SystemOptions.Data();
        SystemOptions.Apply(data,false,p);
        Check(!data.s4.HasValue&&data.fileType=="unknown","failed capabilities never become off");
        SystemOptions.Apply(data,true,p);
        Check(data.s4==true&&data.fileType=="full","full file and S4");
        Check(SystemOptions.Hibernation(1,1)=="reduced","reduced is not full");
        Check(SystemOptions.Hibernation(0,0)=="none","no hibernation file");
        Check(SystemOptions.Hibernation(1,0)=="unknown"&&SystemOptions.Hibernation(0,2)=="unknown","conflicting file reports");
        Check(SystemOptions.Hibernation(1,3)=="unknown"&&SystemOptions.Hibernation(2,1)=="unknown","unknown byte values");
        Check(SystemOptions.Bit(0)=="off"&&SystemOptions.Bit(1)=="on","exact DWORD switches");
        foreach(object bad in new object[]{"1",null,2,true,1L})
            Check(SystemOptions.Bit(bad)=="unknown","non-DWORD or invalid data stays unknown");
        foreach(string name in new string[]{"hiberfil.sys","swapfile.sys","pagefile.sys"})
            Check(SystemOptions.StandardFile(name,FileAttributes.System|FileAttributes.Hidden),"fixed system file name");
        foreach(var flags in new[]{FileAttributes.Directory,FileAttributes.ReparsePoint,FileAttributes.Offline})
            Check(!SystemOptions.StandardFile("hiberfil.sys",flags),"skip linked and offline files");
        Check(!SystemOptions.StandardFile("random.dat",FileAttributes.Normal),"no arbitrary file scope");
        bool invalid=false;
        try{SystemOptions.Read("account",new string('0',32));}catch(InvalidDataException){invalid=true;}
        Check(invalid,"request identity required before any lookup");
    }

    static void VerifyUpdateReview()
    {
        Check(!DesktopHost.Elevated(),"ordinary session only");
        string sid=DesktopAccount.Require(),request=Guid.NewGuid().ToString("N");
        foreach(string action in new[]{WindowsUpdates.Base,WindowsUpdates.History,WindowsUpdates.Catalog}){
            Check(WindowsUpdates.Handles(action)&&!MachineActions.IsWorker(new[]{"--system-action",action,request}),"no UAC worker for "+action);
            bool blocked=false;
            try{WindowsUpdates.Read(action,sid,"not-an-id");}catch(InvalidDataException){blocked=true;}
            Check(blocked,"reject noncanonical request "+action);
        }
        Check(!WindowsUpdates.Handles("remove-update"),"no remove command");
        Check(WindowsUpdates.SafeTitle("A\r\nB\u202eC")=="ABC","safe one-line history title");
        Check(WindowsUpdates.InstalledOn("03/04/2024")=="03/04/2024","ambiguous date retained as supplied");
        Check(WindowsUpdates.InstalledOn("not-a-date")=="","unverified date omitted");
        var identity=new {UpdateID=Guid.NewGuid().ToString("D"),RevisionNumber=7};
        var item=new {Title="Example (KB1234567)",UpdateIdentity=identity,Operation=1,ResultCode=4,
            Date=new DateTime(2025,02,03,15,20,21),HResult=unchecked((int)0x80070005)};
        var local=new LocalUpdateSearch{Online=true,CanAutomaticallyUpgradeService=true};
        Check(WindowsUpdates.Events(local).items.Count==0&&!local.Asked,"empty history stays local");
        local.History.Add(item);
        local.History.Add(new {Title="Missing identity"});
        var history=WindowsUpdates.Events(local);
        Check(history.partial&&history.total==2&&history.items.Count==1&&history.items[0].revision==7,"malformed events do not hide valid ones");
        Check(history.items[0].code=="80070005"&&history.items[0].outcome==4&&history.items[0].removable==null,"HRESULT and operation are separate from current state");
        local.History=Enumerable.Repeat((object)item,210).ToList();
        history=WindowsUpdates.Events(local);
        Check(history.partial&&history.total==210&&history.items.Count==200,"history capped at recent 200");
        var installed=new {Title="Demo",Identity=identity,IsInstalled=true,IsUninstallable=true,KBArticleIDs=new List<string>{"1234567"}};
        local.Current=new object[]{installed};
        var rows=WindowsUpdates.Installed(local);
        Check(local.Asked&&!local.Online&&!local.CanAutomaticallyUpgradeService,"local catalog only, no service upgrade");
        Check(!rows.partial&&rows.items.Count==1&&rows.items[0].removable==true&&rows.items[0].articles.Single()=="KB1234567","installed flag and KB list");
        local.Current=new object[]{new {IsInstalled=false},new {Title="Test",Identity=identity,IsInstalled=true}};
        rows=WindowsUpdates.Installed(local);
        Check(rows.partial&&rows.items.Count==1&&rows.items[0].removable==null,"unknown removal stays unknown");
        local.Result=4;
        bool failed=false;
        try{WindowsUpdates.Installed(local);}catch(InvalidDataException){failed=true;}
        Check(failed,"failed offline catalog never means zero");
    }

    static void VerifyProvisionedApps()
    {
        string sid=DesktopAccount.Require(),id=Guid.NewGuid().ToString("N");
        Check(!DesktopHost.Elevated(),"non-elevated simulation only");
        const string action=ProvisionedApps.Inspect;
        string token=MachineActions.ReportToken(sid,action,id);
        Check(MachineActions.ReportId(sid,action,token)==id,"single fixed provisioned family query");
        Check(!MachineActions.IsWorker(new[]{"--system-action",action,id,"arbitrary"}),"no additional arguments");
        var json=new JavaScriptSerializer();
        Func<ProvisionedApps.Report,byte[]> encode=r=>System.Text.Encoding.UTF8.GetBytes(json.Serialize(r));
        var families=new[]{"Example.Tool_123456789abcd","Demo.Framework_0123456789abc"};
        var good=ProvisionedApps.Result(sid,id,"ready",families);
        Check(ProvisionedApps.Decode(encode(good),sid,id).families.SequenceEqual(families),"only family names returned");
        Action<Action,string> reject=(operation,label)=>{
            bool refused=false;
            try{operation();}catch(IOException){refused=true;}
            Check(refused,label);
        };
        reject(()=>MachineActions.ReportId(sid,SearchIndex.Inspect,token),"wrong action cannot use token");
        reject(()=>MachineActions.ReportId(sid+"1",action,token),"wrong account cannot use token");
        reject(()=>ProvisionedApps.Decode(encode(good),sid+"1",id),"account binding");
        reject(()=>ProvisionedApps.Decode(encode(good),sid,id+"0"),"request binding");
        reject(()=>ProvisionedApps.Result(sid,id,"ready",new[]{families[0],families[0].ToLowerInvariant()}),"no ambiguous families");
        reject(()=>ProvisionedApps.Result(sid,id,"ready",new[]{@"C:\unexpected"}),"no paths");
        reject(()=>ProvisionedApps.Result(sid,id,"unavailable",families),"no stale partial replies");
        reject(()=>ProvisionedApps.Result(sid,id,"ready",Enumerable.Range(0,513).Select(i=>"Test."+i+"_123456789abcd")),"family count bounded");
        reject(()=>ProvisionedApps.Decode(new byte[SystemProtection.MaxMessage+1],sid,id),"message bounded");
        var text=ProvisionedApps.Result(sid,id,"unsupported",new string[0]);
        Check(ProvisionedApps.Decode(encode(text),sid,id).state=="unsupported","unavailable API is not an empty inventory");
        var api=Type.GetType("Windows.Management.Deployment.PackageManager, Windows.Management.Deployment, ContentType=WindowsRuntime",false);
        var method=api==null?null:api.GetMethod("FindProvisionedPackages",Type.EmptyTypes);
        if(method!=null) {
            var family=method.ReturnType.GetGenericArguments()[0].GetProperty("Id").PropertyType.GetProperty("FamilyName");
            Check(family.PropertyType==typeof(string),"Windows Runtime metadata resolved without elevation");
        }
    }

    static void VerifySearchIndex()
    {
        string sid=DesktopAccount.Require(),id=Guid.NewGuid().ToString("N");
        string root=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Index."+id);
        string data=Path.Combine(root,"Microsoft","Search","Data");
        string directory=Directory.CreateDirectory(Path.Combine(data,"Applications","Windows")).FullName;
        string db=Path.Combine(directory,"Windows.db"),edb=Path.Combine(directory,"Windows.edb");
        ScanExclusions.TestFile=Path.Combine(root,"rules.json");
        try {
            Check(!DesktopHost.Elevated(),"ordinary account only");
            var rules=ScanExclusions.Load();
            const string read=SearchIndex.Read,inspect=SearchIndex.Inspect;
            Func<SearchIndex.Report> query=()=>SearchIndex.Query(read,sid,id,data,root,"stopped",rules);
            Check(SearchIndex.Location(null,root)==directory,"known default");
            Check(SearchIndex.Location(@"%ProgramData%\Microsoft\Search\Data\",root)==directory,"known variable");
            foreach(object item in new object[]{"",42,@"%TEST%\dir",@"..\temp",@"D:\..\other",@"\\server\share",
                      @"%ProgramData%\C:\foreign",@"C:\File:stream",root+"\\..\\temp",root+"\\x.\\path"})
                Check(SearchIndex.Location(item,root)=="","reject unverified catalog location");
            var missing=query();
            Check(missing.state=="ready"&&missing.rows.All(row=>row.state=="missing"&&row.length==null&&row.allocated==null),
                  "missing files are not zero bytes");
            File.WriteAllBytes(db,new byte[5001]);
            File.WriteAllBytes(edb,new byte[0]);
            File.WriteAllBytes(Path.Combine(directory,"extra.log"),new byte[77]);
            var present=query();
            Check(present.state=="ready"&&present.service=="stopped"&&present.source=="configured"&&present.directory==directory,
                  "service state independent of files");
            Check(present.rows.Length==2&&present.rows[0].name=="Windows.db"&&present.rows[1].name=="Windows.edb","no adjacent logs");
            Check(present.rows[0].state=="ready"&&present.rows[0].length==5001&&present.rows[0].allocated>=5001,"logical vs allocation");
            Check(present.rows[1].state=="ready"&&present.rows[1].length==0&&present.rows[1].allocated==0,"measured zero");
            using(var handle=File.Open(db,FileMode.Open,FileAccess.ReadWrite,FileShare.None)) {
                var row=query().rows[0];
                Check(row.state=="busy"||(row.state=="ready"&&row.length==5001),"open file either verified or busy");
            }
            using(var stream=new FileStream(edb,FileMode.Open,FileAccess.Write,FileShare.Read)) {
                uint returned;
                Check(DeviceIoControl(stream.SafeFileHandle,0x900c4,IntPtr.Zero,0,IntPtr.Zero,0,out returned,IntPtr.Zero),
                      "mark only the local fixture sparse");
                stream.SetLength(8*1024*1024);
                var chunk=new byte[8192];
                new Random(79).NextBytes(chunk);
                stream.Position=1024*1024;
                stream.Write(chunk,0,chunk.Length);
                stream.Flush(true);
            }
            var sparse=query().rows[1];
            uint high;
            long actual=GetCompressedFileSizeW(edb,out high)+((long)high<<32);
            Console.WriteLine("Sparse file: state="+sparse.state+" allocated="+sparse.allocated+" length="+sparse.length+" Win32="+actual);
            Check(sparse.state=="ready"&&sparse.allocated==actual&&actual>0&&sparse.length>actual,
                  "sparse allocation matches Windows and is smaller than logical length");
            string other=Path.Combine(directory,"copy");
            Check(CreateHardLinkW(other,db,IntPtr.Zero)&&query().rows[0].state=="blocked","hard link excluded");
            File.Delete(other);
            File.WriteAllText(ScanExclusions.TestFile,new JavaScriptSerializer().Serialize(new{
                version=1,paths=new[]{db},keys=new string[0]
            }));
            var excluded=SearchIndex.Query(read,sid,id,data,root,"running",ScanExclusions.Load());
            Check(excluded.state=="excluded"&&excluded.rows.Length==0&&!SearchIndex.Denied(excluded),"excluded scope not elevated");
            var args=new[]{"--system-action",inspect,id};
            Check(MachineActions.IsWorker(args)&&MachineActions.Serve(args)==10,"worker needs UAC");
            foreach(string key in new[]{read,"reindex","open-search-db","query-path"})
                Check(!MachineActions.IsWorker(new[]{"--system-action",key,id}),"no privileged worker for "+key);
            string token=MachineActions.ReportToken(sid,inspect,id);
            Check(MachineActions.ReportId(sid,inspect,token)==id,"fixed search scope");
            MustBlock(()=>MachineActions.ReportId(sid,SystemProtection.Inspect,token),"cannot reuse for restore points");
            MustBlock(()=>MachineActions.ReportId(sid+"1",inspect,token),"wrong account");
            MustBlock(()=>SystemProtection.Token(sid,inspect,id),"restore module cannot approve search queries");
            MustBlock(()=>SearchIndex.Execute(read,sid,"bad"),"no user path or custom request id");
            var report=SearchIndex.Query(inspect,sid,id,data,root,"stopped",rules);
            var encoded=System.Text.Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(report));
            Check(SearchIndex.Decode(encoded,report).rows[0].length==5001,"read-only report envelope");
            report.directory=root;
            MustBlock(()=>SearchIndex.Decode(encoded,report),"changed scope rejected");
            report.directory=directory;report.request=Guid.NewGuid().ToString("N");
            MustBlock(()=>SearchIndex.Decode(encoded,report),"stale response rejected");
        } finally {
            ScanExclusions.TestFile=null;
            Directory.Delete(root,true);
        }
    }

    static void VerifyModelFamilies()
    {
        string root=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Models."+Guid.NewGuid().ToString("N"));
        string models=Path.Combine(root,"ComfyUI","models");
        string folder=Directory.CreateDirectory(Path.Combine(models,"checkpoints")).FullName;
        string path=Path.Combine(folder,"standalone.safetensors"),index=Path.Combine(folder,"claimed.index.json");
        string hub=Path.Combine(root,"hub"),ollama=Path.Combine(root,"ollama");
        Environment.SetEnvironmentVariable("HF_HUB_CACHE",hub);
        Environment.SetEnvironmentVariable("OLLAMA_MODELS",ollama);
        ScanExclusions.TestFile=Path.Combine(root,"rules.json");
        try {
            File.WriteAllBytes(path,new byte[]{0,1,2});
            var rules=ScanExclusions.Load();
            Func<List<CacheReview.Location>> catalog=()=>ModelReview.Catalog(root,models,
                new CacheReview.Coverage(null,ScanExclusions.Load()),false).ToList();
            var single=catalog().Single();
            Check(single.Path==path&&single.Model.bytes==3&&!single.ReadOnly&&single.File,"standalone eligible before process check");
            Check(single.Process=="python;pythonw;ComfyUI","active client check retained");
            ModelReview.VerifySingle(path,rules);
            string shard=Path.Combine(folder,"sample-00001-of-00002.safetensors");
            File.WriteAllText(shard,"a");
            Check(catalog().Single(r=>r.Path==shard).ReadOnly,"incomplete set locked");
            Check(!catalog().Single(r=>r.Path==path).ReadOnly,"a known missing shard does not block unrelated files");
            MustBlock(()=>ModelReview.VerifySingle(shard,rules),"shard blocked in final check");
            File.WriteAllText(index,"{\"weight_map\":{\"layer\":\"standalone.safetensors\"}}");
            Check(!catalog().Any(r=>!r.ReadOnly||r.Path==path),"a new index consumes a formerly eligible file");
            MustBlock(()=>ModelReview.VerifySingle(path,rules),"unchanged file newly claimed before shell callback");
            File.WriteAllText(index,"{\"weight_map\":{\"layer\":\"..\\\\other.safetensors\"}}");
            Check(catalog().All(r=>r.ReadOnly),"unknown references freeze candidates");
            MustBlock(()=>ModelReview.VerifySingle(path,rules),"traversal rejected before final operation");
            File.WriteAllText(index,"{}");
            MustBlock(()=>ModelReview.VerifySingle(path,rules),"unrecognized index blocks callback");
            File.WriteAllBytes(index,new byte[2*1024*1024+1]);
            MustBlock(()=>ModelReview.VerifySingle(path,rules),"metadata size limit before callback");
            File.Delete(index);
            File.WriteAllText(ScanExclusions.TestFile,new JavaScriptSerializer().Serialize(new {
                version=1,paths=new[]{path},keys=new string[0]
            }));
            Check(!catalog().Any(r=>r.Path==path),"excluded weights never listed");
            MustBlock(()=>ModelReview.VerifySingle(path,ScanExclusions.Load()),"late path exclusion blocks candidate");
            File.Delete(ScanExclusions.TestFile);
            string repo=Path.Combine(hub,"models--test--example");
            string link=Path.Combine(repo,"snapshots","one","name.safetensors");
            string blobs=Path.Combine(repo,"blobs");
            Func<string,byte[]> linkBytes=(relative)=>{
                var text=System.Text.Encoding.Unicode.GetBytes(relative);
                byte[] data=new byte[20+text.Length];
                BitConverter.GetBytes(0xa000000cu).CopyTo(data,0);
                BitConverter.GetBytes((ushort)(data.Length-8)).CopyTo(data,4);
                BitConverter.GetBytes((ushort)text.Length).CopyTo(data,10);
                BitConverter.GetBytes(1u).CopyTo(data,16);
                text.CopyTo(data,20);
                return data;
            };
            var valid=linkBytes(@"..\..\blobs\hash");
            Check(ModelReview.LinkDestination(valid,valid.Length,link,blobs)==Path.Combine(blobs,"hash"),
                  "relative snapshot link resolves to the known blob directory");
            foreach(var value in new[]{@"..\..\..\outside",@".\not-a-blob",@"\\server\share\weight",path,@"..\..\blobs\hash:extra"}) {
                var bytes=linkBytes(value);
                Check(ModelReview.LinkDestination(bytes,bytes.Length,link,blobs)=="","never follow a foreign link or stream");
            }
            Check(ModelReview.LinkDestination(valid,valid.Length-1,link,blobs)=="","truncated link rejected");
            valid[16]=0;
            Check(ModelReview.LinkDestination(valid,valid.Length,link,blobs)=="","absolute link flag rejected");
            string unmanaged=Directory.CreateDirectory(Path.Combine(ollama,"blobs")).FullName;
            File.WriteAllText(Path.Combine(unmanaged,"unused"),"test");
            ScanControl stop=null;
            stop=new ScanControl((stage,count)=>{if(stage.Contains("分片"))stop.Cancel();});
            var partial=CacheReview.Scan("models",models,stop);
            Check(stop.Cancelled&&partial.Count==1&&partial[0].Bytes==4,"cancel retains the completed library");
            Check(!partial[0].CanClean&&!partial[0].CanBrowse&&partial[0].Stamp=="","interrupted scan carries no action");
            Check(ModelReview.IsModelPath(shard)&&ModelReview.IsModelPath(Path.Combine(unmanaged,"file")),
                  "shared model path shield");
            Check(!ModelReview.IsModelPath(Path.Combine(root,"outputs","photo.png")),"ordinary files unaffected");
        } finally {
            ScanExclusions.TestFile=null;
            Directory.Delete(root,true);
        }
    }

    static void VerifyCacheCoverage()
    {
        string root=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Coverage."+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        ScanExclusions.TestFile=Path.Combine(root,"rules.json");
        var serializer=new JavaScriptSerializer();
        try {
            var rules=ScanExclusions.Load();
            var report=new CacheReview.Coverage(null,rules);
            Action<int,string> checkGap=(limit,rule)=>{
                Check(report.Gaps.Count==1,"one coverage event for "+rule);
                var gap=serializer.Deserialize<Dictionary<string,object>>(serializer.Serialize(report.Gaps.Single()));
                Check((int)gap["limit"]==limit && (string)gap["rule"]==rule &&
                      (bool)gap["canBrowse"]==(limit>0),"scope and limit "+rule+" "+limit);
                report.Gaps.Clear();
            };
            string browser=Path.Combine(root,"User Data");
            for(int i=1;i<=33;i++) {
                Directory.CreateDirectory(Path.Combine(browser,"Profile "+i));
                if(i>=31) {
                    var count=CacheReview.Browser(browser,"Chrome","chrome",report).Count();
                    Check(count==Math.Min(i,32)*3,"profile candidates at "+i);
                    if(i<=32)Check(report.Gaps.Count==0,"no false positive at "+i);
                    else checkGap(32,"browser");
                }
            }
            string other=Path.Combine(root,"Mixed");
            for(int i=1;i<=257;i++) {
                Directory.CreateDirectory(Path.Combine(other,"Other "+i));
                if(i>=255) {
                    Check(!CacheReview.Browser(other,"Chrome","chrome",report).Any(),"ignore non-profile directories at "+i);
                    if(i<=256)Check(report.Gaps.Count==0,"directory limit not exceeded at "+i);
                    else checkGap(256,"browser");
                }
            }
            string models=Directory.CreateDirectory(Path.Combine(root,"models")).FullName;
            for(int i=1;i<=1501;i++) {
                File.WriteAllText(Path.Combine(models,"model"+i+".bin"),"");
                if(i>=1499) {
                    Check(CacheReview.Files(report,models,"*.bin","Test",false).Count()==Math.Min(i,1500),"matching files at "+i);
                    if(i<=1500)Check(report.Gaps.Count==0,"file limit not exceeded at "+i);
                    else checkGap(1500,"models");
                }
            }
            string social=Path.Combine(root,"Tencent Files");
            for(int i=1;i<=97;i++) {
                Directory.CreateDirectory(Path.Combine(social,(10000+i).ToString()));
                if(i>=95) {
                    var rows=CacheReview.Social(social,"test",true,report).ToList();
                    Check(rows.Count==Math.Min(i,96)+1 && (rows[0].SeparateRows==null)==(i>96),"account remainder at "+i);
                    if(i<=96)Check(report.Gaps.Count==0,"account limit not exceeded at "+i);
                    else checkGap(96,"social");
                }
            }
            string ai=Path.Combine(root,"AI");
            for(int i=1;i<=49;i++) {
                Directory.CreateDirectory(Path.Combine(ai,"app-1."+i));
                if(i>=47) {
                    Check(CacheReview.RuntimeDirectories(ai,"Client",report).Count==Math.Min(i,48),"versions at "+i);
                    if(i<=48)Check(report.Gaps.Count==0,"version limit not exceeded at "+i);
                    else checkGap(48,"ai");
                }
            }
            Check(report.Read(root,"temp","test",DeniedAfterOne,1500,"limit").Single()=="readable",
                  "retain previously enumerated items on access denied");
            checkGap(0,"temp");
            Check(!report.Read(Path.Combine(root,"missing"),"temp","test",DeniedAfterOne,1500,"limit").Any()
                  && report.Gaps.Count==0,"missing optional source is not a read failure");
            var scan=new ScanControl((stage,count)=>{});
            scan.Cancel();
            var stopped=new CacheReview.Coverage(scan,rules);
            Check(!CacheReview.Files(stopped,models,"*.bin","Test",false).Any() && stopped.Gaps.Count==0,
                  "cancellation is not a file limit");
        } finally {
            ScanExclusions.TestFile=null;
            Directory.Delete(root,true);
        }
    }

    static void VerifyMsiResiduals()
    {
        string root=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.MSI."+Guid.NewGuid().ToString("N"));
        string path=Path.Combine(root,"Product"), old=path+".previous";
        string product=Guid.NewGuid().ToString("B").ToUpperInvariant(), account=DesktopAccount.Require();
        Directory.CreateDirectory(path);
        Maintenance.TestHistoryFile=Path.Combine(root,"history.json");
        ScanExclusions.TestFile=Path.Combine(root,"rules.json");
        try {
            var app=Record(RegistryHive.CurrentUser,RegistryView.Registry64,Inventory.UninstallKey+"\\"+product);
            app.Command="MsiExec.exe /X"+product;
            app.MsiProduct=product;
            app.Location=path;
            app.RegistryRevision="42";
            app.Name=Path.GetFileName(root);
            app.PreviousPaths=Cleanup.CapturePaths(app);
            var empty=new AppEntry[0];
            Func<Candidate> review=()=>Cleanup.Scan(app,empty).Single(row=>row.Path==path);
            var package=new MsiDiagnostics.Snapshot {Account=account,Context=2,Sid=account,Product=product,
                State="已安装",CanUninstall=true,Revision="42"};
            Check(!review().CanClean && !Cleanup.IsOrphan(app),"a missing random product without removal evidence stays read-only");
            Check(!Cleanup.Scan(app,empty).Any(row=>row.Path.Equals(Environment.SystemDirectory,StringComparison.OrdinalIgnoreCase)),
                "the system installer directory is never a candidate");
            Check(MsiDiagnostics.IsRemoved(package),"Windows Installer reports the random user product as unknown");
            // Only the verification build can substitute Windows Installer statuses.
            uint state=1605, enumeration=259;
            MsiDiagnostics.TestState=(code,sid,context)=>code==product && context==package.Context &&
                sid==(context==4 ? null : account) ? state : 87;
            MsiDiagnostics.TestEnumeration=(code,sid,contexts)=>code==product && sid=="S-1-1-0" && contexts==7 ? enumeration : 87;
            Func<string> receipt=()=>MsiDiagnostics.RemovalReceipt(app,package,0,false);
            app.Command="msiexec /X "+Guid.NewGuid().ToString("B");
            Check(MsiDiagnostics.BeforeUninstall(app,package)!=null && receipt()=="","another product in the command cannot authorize the directory");
            app.Command="MsiExec.exe /X"+product;
            package.InstallLocation=old;
            Check(MsiDiagnostics.BeforeUninstall(app,package)!=null && receipt()=="","conflicting Installer location prevents directory approval");
            package.InstallLocation=path;
            Check(MsiDiagnostics.BeforeUninstall(app,package)!=null && !String.IsNullOrEmpty(package.DirectoryId),
                "verified current-user instance binds the original directory");
            File.WriteAllText(Path.Combine(path,"left.txt"),"left");
            Check(new[]{1602,1603,1641,3010}.All(code=>MsiDiagnostics.RemovalReceipt(app,package,code,false)=="")
                && MsiDiagnostics.RemovalReceipt(app,package,0,true)=="","cancel, failure, reboot and retained registration cannot issue a receipt");
            state=0;
            Check(receipt()=="","installed product cannot issue removal evidence");
            state=1605;
            app.MsiReceipt=receipt();
            var accepted=review();
            Check(accepted.CanClean && !accepted.Selected && accepted.Stamp.Length==64 && accepted.Bytes==4 &&
                accepted.Evidence.Contains("已核实 MSI"),"removed user product allows review of the original folder only");
            accepted.Selected=true;
            Action confirm=()=>Cleanup.ConfirmRecyclePaths(app,empty,new[]{accepted});
            confirm();
            Cleanup.RequireReviewedFolder(app,path,accepted.Stamp);
            Check(true,"review and final verification agree without moving files");
            Check(!Cleanup.Scan(app,empty,false).Any(row=>row.CanClean),"incomplete inventory stays read-only");
            Check(!Cleanup.Scan(app,new[]{app}).Any(row=>row.CanClean),"a remaining registration blocks file and registry cleanup");
            var other=Record(RegistryHive.LocalMachine,RegistryView.Registry32);
            other.Location=Path.Combine(path,"Shared");
            Check(!Cleanup.Scan(app,new[]{other}).Any(row=>row.CanClean),"a nested install owned by another app blocks the parent");
            foreach(uint value in new uint[]{0,5,1610}) {
                state=value;
                Check(!review().CanClean,"installed, inaccessible or corrupt product state "+value+" blocks review");
            }
            MustBlock(confirm,"loss of product evidence invalidates confirmation");
            state=1605;
            foreach(uint value in new uint[]{0,5,234}) {
                enumeration=value;
                Check(!review().CanClean,"other account, access denied or incomplete enumeration "+value+" blocks review");
            }
            MustBlock(()=>Cleanup.RequireReviewedFolder(app,path,accepted.Stamp),"final callback rejects an unverified product");
            enumeration=259;
            package.Sid="S-1-5-21-0-0-0-99";
            Check(MsiDiagnostics.BeforeUninstall(app,package)==null && receipt()=="","different user instance blocked");
            package.Sid=account;
            package.Context=4;
            package.Sid=null;
            Check(MsiDiagnostics.BeforeUninstall(app,package)==null,"machine context cannot back a user registration");
            app.Hive=RegistryHive.LocalMachine;
            Check(!review().CanClean,"a user receipt cannot be reused for a machine install");
            Check(MsiDiagnostics.BeforeUninstall(app,package)!=null,"matching machine context accepted");
            app.MsiReceipt=receipt();
            Check(review().CanClean,"verified machine product uses a null user SID");
            app.Hive=RegistryHive.CurrentUser;
            package.Context=1; package.Sid=account;
            Check(MsiDiagnostics.BeforeUninstall(app,package)!=null,"managed-user context accepted");
            app.MsiReceipt=receipt();
            Check(review().CanClean,"verified managed user uses the original account");
            app.RegistryRevision="43";
            Check(!review().CanClean,"changed registration revision blocked");
            app.RegistryRevision="42";
            app.MsiProduct=Guid.NewGuid().ToString("B");
            Check(!review().CanClean,"another product code cannot reuse removal evidence");
            app.MsiProduct=product;
            app.MsiReceipt="broken";
            Check(!review().CanClean,"malformed receipt blocked");
            app.MsiReceipt=receipt();
            app.PreviousPaths=new string[0];
            Check(!review().CanClean,"missing pre-uninstall path blocked");
            app.PreviousPaths=new[]{path};
            Directory.Move(path,old);
            Directory.CreateDirectory(path);
            Check(!review().CanClean,"a replacement directory at the same path cannot inherit the receipt");
            Check(File.ReadAllText(Path.Combine(old,"left.txt"))=="left","fixture contents remain intact");
        } finally {
            MsiDiagnostics.TestState=null;
            MsiDiagnostics.TestEnumeration=null;
            Maintenance.TestHistoryFile=null;
            ScanExclusions.TestFile=null;
            foreach(string folder in new[]{path,old})if(Directory.Exists(folder)) {
                File.Delete(Path.Combine(folder,"left.txt"));
                Directory.Delete(folder);
            }
            Directory.Delete(root);
        }
    }

    static void VerifyReviewSnapshots()
    {
        string root=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Review."+Guid.NewGuid().ToString("N"));
        string path=Path.Combine(root,"Product"), shared=Path.Combine(root,"Shared"), old=path+".previous";
        string nested=Path.Combine(path,"测试"), file=Path.Combine(nested,"fixture.dat");
        string extra=Path.Combine(nested,"extra"), renamed=file+".new";
        Directory.CreateDirectory(nested);
        Directory.CreateDirectory(shared);
        Maintenance.TestHistoryFile=Path.Combine(root,"history.json");
        ScanExclusions.TestFile=Path.Combine(root,"rules.json");
        try {
            File.WriteAllText(file,"alpha");
            var record=MissingRecord(path,Path.GetFileName(root));
            var app=record.ToApp();
            app.Historical=false;
            app.Command=Util.Quote(Path.Combine(shared,"removed.exe"));
            var installed=new AppEntry[0];
            Func<Candidate[]> review=()=>Cleanup.Scan(app,installed).Where(c=>c.CanClean).ToArray();
            var rows=review();
            var item=rows.Single(c=>c.Path==path);
            var other=rows.Single(c=>c.Path==shared);
            item.Selected=other.Selected=true;
            Action confirm=()=>Cleanup.ConfirmRecyclePaths(app,installed,rows);
            Check(item.Stamp.Length==64&&item.Bytes==5&&other.Stamp!=item.Stamp,"separate scopes and logical sizes");
            Check(Cleanup.ConfirmRecyclePaths(app,installed,rows).Length==2,"repeat scan accepts unchanged selections");
            var nestedApp=record.ToApp();
            nestedApp.Historical=false;
            nestedApp.Command=Util.Quote(Path.Combine(nested,"removed.exe"));
            var pair=Cleanup.Scan(nestedApp,installed).Where(c=>c.CanClean).ToArray();
            foreach(var c in pair)c.Selected=true;
            Check(pair.Length==2 && pair.All(c=>c.Bytes==5) &&
                  Cleanup.ConfirmRecyclePaths(nestedApp,installed,pair.Reverse()).Single()==path,
                  "nested selections collapse to the reviewed parent regardless of order");
            pair.Single(c=>c.Path==path).Selected=false;
            Check(Cleanup.ConfirmRecyclePaths(nestedApp,installed,pair).Single()==nested,
                  "selecting only the child cannot broaden the scope");
            Check(!Util.Under(@"C:\ExampleTwo",@"C:\Example")&&!Util.Under(@"D:\Example\Child",@"C:\Example") &&
                  Util.Under(@"C:\EXAMPLE\Child",@"C:\Example"),"folder boundaries, casing and drive letters");
            string expected=item.Stamp;
            item.Stamp=null;
            MustBlock(confirm,"missing original stamp fails closed");
            item.Stamp=other.Stamp;
            MustBlock(confirm,"another path's stamp cannot be reused");
            item.Stamp=expected;
            using(var writer=File.Open(file,FileMode.Open,FileAccess.Write,FileShare.ReadWrite)) {
                Check(!review().Any(c=>c.Path==path),"an active writer keeps the directory read-only");
                MustBlock(confirm,"an active writer blocks old selections");
            }
            var otherApp=MissingRecord(path,"Another fixture").ToApp();
            otherApp.Historical=false;
            MustBlock(()=>Cleanup.RequireReviewedFolder(otherApp,path,expected),"the same path cannot reuse another app's review");
            Directory.CreateDirectory(extra);
            MustBlock(confirm,"new empty directory stops the full set");
            Check(Cleanup.ConfirmRecyclePaths(app,installed,new[]{other}).Single()==shared,
                "an unaffected selection can be confirmed separately");
            Directory.Delete(extra);
            var fresh=review().Single(c=>c.Path==path);
            fresh.Selected=true;
            Action confirmOne=()=>Cleanup.ConfirmRecyclePaths(app,installed,new[]{fresh});
            var time=File.GetLastWriteTimeUtc(file);
            File.WriteAllText(file,"bravo");
            File.SetLastWriteTimeUtc(file,time);
            MustBlock(confirmOne,"same-size nested rewrite with restored modification time");
            fresh=review().Single(c=>c.Path==path);
            fresh.Selected=true;
            File.Move(file,renamed);
            MustBlock(confirmOne,"rename without a size change");
            File.Move(renamed,file);
            fresh=review().Single(c=>c.Path==path);
            fresh.Selected=true;
            Directory.Move(path,old);
            Directory.CreateDirectory(nested);
            File.WriteAllText(file,"bravo");
            File.SetLastWriteTimeUtc(file,time);
            MustBlock(confirmOne,"same-name directory replacement with the same contents");
            var latest=review().Single(c=>c.Path==path);
            latest.Selected=true;
            Cleanup.RequireReviewedFolder(app,path,latest.Stamp);
            var sink=new RecycleSink {BeforeRecycle=()=>Cleanup.RequireReviewedFolder(app,path,latest.Stamp)};
            Check(sink.PreDeleteItem(0x80,null)==0,"unchanged target accepted at the Shell callback");
            File.Delete(file);
            Check(sink.PreDeleteItem(0x80,null)<0 && sink.ValidationError is IOException,
                "change after preflight cancels the Shell callback");
            string portable=Path.Combine(nested,"clearsweep.PROFILE"),prefs=Path.Combine(portable,"Preferences.json");
            Directory.CreateDirectory(portable);
            try {
                File.WriteAllText(prefs,"fixture");
                Check(!Cleanup.AllowedPath(portable)&&!Cleanup.AllowedPath(prefs)&&!Cleanup.CanBrowseFolder(portable),
                    "portable preferences are protected at any depth including disconnected profiles");
                Check(Cleanup.AllowedPath(portable+".other"),"similar folder names remain reviewable");
                Check(!review().Any(c=>c.Path==path),"parent containing a portable profile cannot receive a cleanup stamp");
                long size;
                MustBlock(()=>ReviewSnapshot.Capture(path,true,"cache",ScanExclusions.Load(),null,out size,true),
                          "cached folder containing portable preferences cannot be recycled");
            } finally {
                File.Delete(prefs);
                Directory.Delete(portable);
            }
            fresh=review().Single(c=>c.Path==path);
            fresh.Selected=true;
            ScanExclusions.Change("path",Path.Combine(root,"unrelated"),true);
            MustBlock(confirmOne,"changed path rules require new confirmation");
            Check(review().Any(c=>c.Path==path),"new review evaluates the updated rules");
            ScanExclusions.Change("path",nested,true);
            Check(!review().Any(c=>c.Path==path),"excluded child locks the parent");
            long bytes;
            var cancelled=new ScanControl((stage,count)=>{});
            cancelled.Cancel();
            try {
                ReviewSnapshot.Capture(shared,true,"scope",ScanExclusions.Load(),cancelled,out bytes);
                throw new Exception("cancelled capture was accepted");
            } catch(OperationCanceledException) { Check(true,"cancelled scan produces no stamp"); }
            string originalFile=Path.Combine(old,"测试","fixture.dat");
            string stamp=ReviewSnapshot.Capture(originalFile,false,"models",ScanExclusions.Load(),null,out bytes);
            Check(bytes==5&&stamp!=ReviewSnapshot.Capture(originalFile,false,"temp",ScanExclusions.Load(),null,out bytes),
                "file stamp binds the review scope");
            File.WriteAllText(originalFile,"gamma");
            File.SetLastWriteTimeUtc(originalFile,time);
            Check(stamp!=ReviewSnapshot.Capture(originalFile,false,"models",ScanExclusions.Load(),null,out bytes),
                "single-file rewrite invalidates the original model stamp");
        } finally {
            File.Delete(ScanExclusions.TestFile);
            ScanExclusions.TestFile=null;
            Maintenance.TestHistoryFile=null;
            foreach(string folder in new[]{path,old}) {
                string child=Path.Combine(folder,"测试");
                if(Directory.Exists(child)) {
                    File.Delete(Path.Combine(child,"fixture.dat"));
                    File.Delete(Path.Combine(child,"fixture.dat.new"));
                    if(Directory.Exists(Path.Combine(child,"extra")))Directory.Delete(Path.Combine(child,"extra"));
                    Directory.Delete(child);
                }
                if(Directory.Exists(folder))Directory.Delete(folder);
            }
            Directory.Delete(shared);
            Directory.Delete(root);
        }
    }

    static void VerifyResidualProtection()
    {
        string root=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.History."+Guid.NewGuid().ToString("N"));
        string path=Path.Combine(root,"Product");
        Directory.CreateDirectory(path);
        Maintenance.TestHistoryFile=Path.Combine(root,"InstallHistory.json");
        ScanExclusions.TestFile=Path.Combine(root,"ScanExclusions.json");
        try {
            var installed=new List<AppEntry>();
            var first=MissingRecord(path,"Alpha");
            var second=MissingRecord(path,"Beta");
            var json=new JavaScriptSerializer();
            Action<Maintenance.Record[]> save=records=>File.WriteAllText(Maintenance.TestHistoryFile,json.Serialize(records));
            // Use the fixture program's own protected directory, never a personal library.
            string reserved=Util.Full(AppDomain.CurrentDomain.BaseDirectory);
            var fake=MissingRecord(reserved,Path.GetFileName(root)).ToApp();
            fake.Historical=false;
            var denied=Cleanup.Scan(fake,installed).Single(c=>c.Path==reserved);
            Check(!denied.CanClean&&!denied.Measured&&!Cleanup.CapturePaths(fake).Contains(reserved),
                "ordinary cleanup does not measure or capture a protected root");
            Maintenance.Record history;
            bool partial;
            var manualDenied=Maintenance.ReviewDirectory(reserved,installed,true,out history,out partial).Single();
            Check(!manualDenied.CanClean&&!manualDenied.Measured&&history==null,"manual review shows protected path only");
            MustBlock(()=>FileBackups.ValidateOriginal(reserved),"backup and restore refuse protected roots");
            MustBlock(()=>Cleanup.ConfirmRecyclePaths(fake,installed,new[]{
                new Candidate{Selected=true,CanClean=true,Kind="文件夹",Path=reserved}}),
                "revalidation refuses protected root even if marked eligible");
            save(new[]{first});
            var app=Maintenance.Resolve(first.Id,installed);
            var single=Cleanup.Scan(app,installed).Single();
            single.Selected=true;
            var ordinary=first.ToApp();
            ordinary.Historical=false;
            ordinary.Name=Path.GetFileName(root);
            Check(Cleanup.Scan(ordinary,installed).Single(c=>c.Path==path).CanClean,
                "ordinary review accepts matching ownership");
            Func<bool,Candidate> manual=complete=>Maintenance.ReviewDirectory(path,installed,complete,
                out history,out partial).First();
            Check(single.CanClean&&Maintenance.ResolveDirectory(path,first.Id,installed).Id==app.Id
                &&Cleanup.ConfirmRecyclePaths(app,installed,new[]{single}).Single()==path,
                "one owner accepted by id, path and final validation");
            Check(manual(true).CanClean&&!manual(false).CanClean&&
                !Cleanup.Scan(app,installed,false).Single().CanClean,"incomplete inventory blocks review");
            Check(Maintenance.MissingApps(installed).Single().ReviewBlock=="","unique history row is actionable");
            var cancelled=new ScanControl((stage,count)=>{});
            cancelled.Cancel();
            Check(Maintenance.Resolve(first.Id,installed,cancelled)==null&&
                !Maintenance.MissingApps(installed,cancelled).Any(),"cancelled history is not actionable");
            second.Location=path.ToUpperInvariant()+@"\.";
            save(new[]{first,second});
            var conflicts=Maintenance.MissingApps(installed).ToArray();
            Check(conflicts.Length==2&&conflicts.All(r=>r.ReviewBlock.Contains("Alpha")&&r.ReviewBlock.Contains("Beta")),
                "case and dot aliases show both owners on both read-only rows");
            var blocked=manual(true);
            Check(!blocked.CanClean&&blocked.Risk==conflicts[0].ReviewBlock,"manual and list show the same conflict");
            var ordinaryRow=Cleanup.Scan(ordinary,installed).Single(c=>c.Path==path);
            Check(!ordinaryRow.CanClean&&ordinaryRow.Risk==blocked.Risk,"same conflict in ordinary and batch scans");
            MustBlock(()=>Cleanup.ConfirmRecyclePaths(ordinary,installed,new[]{single}),"ordinary stale selection rejected");
            MustBlock(()=>Maintenance.ResolveDirectory(path,first.Id,installed),"ambiguous path rejected");
            MustBlock(()=>Maintenance.Resolve(first.Id,installed),"ambiguous history id rejected");
            MustBlock(()=>Cleanup.ConfirmRecyclePaths(app,installed,new[]{single}),"stale historical selection rejected");
            save(new[]{second});
            Check(!Cleanup.Scan(ordinary,installed).Single(c=>c.Path==path).CanClean,"another product owns this path");
            MustBlock(()=>Maintenance.ResolveDirectory(path,first.Id,installed),"different historical owner rejected");
            second.Seen=DateTime.UtcNow.AddDays(-91).Ticks;
            save(new[]{first,second});
            Check(manual(true).CanClean&&Maintenance.Resolve(first.Id,installed).Id==first.Id,
                "expired second owner does not mask the single recent owner");
            var reinstalled=first.ToApp();
            reinstalled.Key+="Reinstalled";
            reinstalled.Location=Path.Combine(root,"Elsewhere");
            reinstalled.Command="";
            installed.Add(reinstalled);
            Check(!manual(true).CanClean&&!Maintenance.MissingApps(installed).Any(),"same product reinstalled under a different key");
            MustBlock(()=>Maintenance.Resolve(first.Id,installed),"reinstallation rejects stale id");
            MustBlock(()=>Cleanup.ConfirmRecyclePaths(app,installed,new[]{single}),"reinstallation rejects stale confirmation");
            reinstalled.Name="Other";
            reinstalled.Location=Path.Combine(path,"Shared");
            Check(!manual(true).CanClean&&Maintenance.MissingApps(installed).Single().ReviewBlock.Contains("Other"),
                "installed child blocks historical parent");
            MustBlock(()=>Maintenance.Resolve(first.Id,installed),"installed child rejects stale id");
            installed.Clear();
            first.Seen=second.Seen;
            save(new[]{first});
            Check(!manual(true).CanClean&&!Maintenance.MissingApps(installed).Any(),"expired history remains read-only");
            MustBlock(()=>Maintenance.Resolve(first.Id,installed),"expired id rejected");
            MustBlock(()=>Cleanup.ConfirmRecyclePaths(app,installed,new[]{single}),"expired confirmation rejected");
            first.Seen=DateTime.UtcNow.Ticks;
            save(new[]{first,first});
            MustBlock(()=>Maintenance.Resolve(first.Id,installed),"duplicate history id rejected");
            Check(!manual(true).CanClean,"duplicate record cannot make a path actionable");
            save(new[]{first});
            File.WriteAllText(ScanExclusions.TestFile,"{malformed");
            MustBlock(()=>Cleanup.ConfirmRecyclePaths(app,installed,new[]{single}),"unreadable exclusion rules stop submission");
            var redirected=new CleanupPaths(path);
            Check(!redirected.Allows(root,false)&&!redirected.Allows(path,false)
                &&!redirected.Allows(path.ToUpperInvariant()+@"\.",false),"redirected download root and ancestors protected");
            Check(redirected.Allows(path,true)&&redirected.Allows(Path.Combine(path,"ProductA"),false)
                &&redirected.Allows(path+"Backup",false),"explicit browse, dedicated child and same-prefix sibling preserved");
        } finally {
            File.Delete(Maintenance.TestHistoryFile);
            File.Delete(ScanExclusions.TestFile);
            Maintenance.TestHistoryFile=null;
            ScanExclusions.TestFile=null;
            Directory.Delete(path);
            Directory.Delete(root);
        }
        foreach(var folder in new[]{Environment.SpecialFolder.DesktopDirectory, Environment.SpecialFolder.MyDocuments,
                Environment.SpecialFolder.MyMusic, Environment.SpecialFolder.MyPictures, Environment.SpecialFolder.MyVideos,
                Environment.SpecialFolder.ProgramFiles, Environment.SpecialFolder.LocalApplicationData,
                Environment.SpecialFolder.Startup, Environment.SpecialFolder.CommonStartup}) {
            string location=Environment.GetFolderPath(folder, Environment.SpecialFolderOption.DoNotVerify);
            if(!Util.LocalPath(location))continue;
            Check(!Cleanup.AllowedPath(location),"protected root "+folder);
            if(folder==Environment.SpecialFolder.Startup||folder==Environment.SpecialFolder.CommonStartup)
            {
                Check(!Cleanup.AllowedPath(Path.Combine(location,"sample.lnk"))&&!Cleanup.CanBrowseFolder(location)
                    &&!Cleanup.AllowedPath(Path.GetDirectoryName(location)),"startup subtree and ancestor protected "+folder);
                MustBlock(()=>FileBackups.ValidateOriginal(Path.Combine(location,"sample.lnk")),"startup restore blocked "+folder);
            }
        }
        string profile=Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        Check(!Cleanup.AllowedPath(Path.Combine(profile,"Downloads"))&&!Cleanup.AllowedPath(Path.GetPathRoot(profile))
            &&!Cleanup.AllowedPath(Path.Combine(Path.GetPathRoot(profile),@"$Recycle.Bin\test")),"downloads, volume and recycle storage protected");
    }

    static void Rejected(Action operation,string label)
    {
        try { operation(); }
        catch (IOException) { Check(true,label); return; }
        catch (InvalidOperationException) { Check(true,label); return; }
        throw new Exception(label);
    }

    static void VerifyAccount()
    {
        VerifyStartupApproval();
        var current=new SecurityIdentifier(DesktopAccount.Require());
        var other=new SecurityIdentifier("S-1-5-21-1-2-3-1234");
        Check(current.Value==DesktopAccount.Match(current,current),"current interactive desktop is verified");
        Check(DesktopAccount.Match(current,other)==""&&DesktopAccount.Match(null,current)==""
              &&DesktopAccount.Match(current,null)=="","different or missing identities cannot authorize");
        foreach(var type in new[]{WellKnownSidType.LocalSystemSid,WellKnownSidType.LocalServiceSid,WellKnownSidType.NetworkServiceSid}) {
            var service=new SecurityIdentifier(type,null);
            Check(DesktopAccount.Match(service,service)=="","service identity blocked: "+type);
        }
        string run=StartupStore.Run;
        if(!run.StartsWith(@"Software\ClearSweep.Test.",StringComparison.Ordinal))
            throw new Exception("Test registration path not isolated");
        string folder=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Test."+Guid.NewGuid().ToString("N"));
        StartupStore.TestFolder=folder;
        const string name="Owned fixture", command=@"%TEMP%\ClearSweep-test-unused.exe";
        using(var user=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry64)) {
            if(user.OpenSubKey(run)!=null)throw new Exception("Registration already exists");
            try {
                using(var key=user.CreateSubKey(run)) {
                    key.SetValue(name,command,RegistryValueKind.ExpandString);
                    var entry=StartupStore.Scan(new List<string>()).Single(i=>i.Path==run&&i.Name==name);
                    Check(entry.Account==current.Value&&entry.Manage,"scanned entry is bound to the desktop SID");
                    Check(entry.Approval=="registered"&&entry.State=="已注册","missing approval is registration only");
                    const string group=@"Approval\Run";
                    using(var approval=key.CreateSubKey(group)) {
                        byte[] flag=new byte[12];
                        flag[0]=2;
                        approval.SetValue(name,flag,RegistryValueKind.Binary);
                        Rejected(()=>StartupStore.Disable(entry),"new approval since review rejects pending disable");
                        var active=StartupStore.Scan(new List<string>()).Single(i=>i.Path==run&&i.Name==name);
                        Check(active.Approval=="enabled"&&active.Manage&&active.ApprovalSource.EndsWith(group),
                              "Windows approval matches the user Run name and key");
                        flag[0]=3;
                        approval.SetValue(name,flag,RegistryValueKind.Binary);
                        var blocked=StartupStore.Scan(new List<string>()).Single(i=>i.Path==run&&i.Name==name);
                        Check(blocked.Approval=="disabled"&&!blocked.Disabled&&!blocked.Manage,
                              "Windows-disabled registration is not a ClearSweep backup");
                        Rejected(()=>StartupStore.Disable(active),"changed Windows state blocks local disable");
                        Check(!Directory.Exists(folder)&&key.GetValue(name)!=null&&((byte[])approval.GetValue(name))[0]==3,
                              "rejected action preserves registration and approval without a backup");
                        approval.SetValue(name,"enabled",RegistryValueKind.String);
                        var unknown=StartupStore.Scan(new List<string>()).Single(i=>i.Path==run&&i.Name==name);
                        Check(unknown.Approval=="unknown"&&!unknown.Manage,"wrong registry type stays read-only");
                        approval.DeleteValue(name);
                    }
                    key.DeleteSubKey(group);
                    key.DeleteSubKey("Approval");
                    entry.Account=other.Value;
                    Rejected(()=>StartupStore.Disable(entry),"foreign registration cannot be disabled");
                    Check(!Directory.Exists(folder)&&key.GetValue(name)!=null,"failed check leaves registration and backup storage untouched");
                    entry.Account=current.Value;
                    Rejected(()=>StartupStore.Disable(entry,"bad batch"),"reject invalid session before disable");
                    Check(key.GetValue(name)!=null&&!Directory.Exists(folder),"bad batch leaves Run and backup folder untouched");
                    string batch=Guid.NewGuid().ToString("N");
                    string record=StartupStore.Disable(entry,batch);
                    Check(key.GetValue(name)==null&&StartupStore.RecoveryStatus(record)=="present","isolated registration backed up before disable");
                    var backup=StartupStore.Scan(new List<string>()).Single(i=>i.Record==record);
                    var data=XElement.Load(record);
                    Check((string)data.Element("Account")==current.Value,"backup stores verified SID");
                    Check(backup.Batch==batch&&backup.SavedUtc.EndsWith("Z")&&backup.SavedUtc.Length==28,
                        "register backup has an explicit session and UTC timestamp");
                    var brokenBatch=new XElement(data);
                    brokenBatch.Element("Batch").SetAttributeValue("Id",Guid.NewGuid().ToString("N"));
                    brokenBatch.Save(record);
                    var ungrouped=StartupStore.Scan(new List<string>()).Single(i=>i.Record==record);
                    Check(ungrouped.Batch==""&&ungrouped.SavedUtc==""&&ungrouped.BackupStatus=="present",
                        "damaged optional metadata cannot relabel the entry or replace the restore check");
                    Rejected(()=>StartupStore.Restore(backup),"changed batch invalidates the selected restore");
                    var olderData=new XElement(data);
                    olderData.Element("Batch").Remove();
                    olderData.Save(record);
                    var old=StartupStore.Scan(new List<string>()).Single(i=>i.Record==record);
                    Check(old.Batch==""&&old.SavedUtc==""&&old.Revision==backup.Revision&&old.Manage,
                        "older format-2 records are usable without a guessed time");
                    data.Save(record);
                    Rejected(()=>StartupStore.Restore(old),"replaced metadata requires another review");
                    key.SetValue(name,"new command",RegistryValueKind.String);
                    var conflict=StartupStore.Scan(new List<string>()).Single(i=>i.Record==record);
                    Check(StartupStore.RecoveryStatus(record)=="conflict"&&conflict.BackupStatus=="conflict"&&!conflict.Manage,
                          "Run collision is visible in both recovery views");
                    Rejected(()=>StartupStore.Restore(backup),"late Run conflict rejected");
                    Check((string)key.GetValue(name)=="new command"&&File.Exists(record),"conflicting Run value and backup retained");
                    key.DeleteValue(name);
                    data.Element("Command").Value="changed";
                    data.Save(record);
                    Check(StartupStore.RecoveryStatus(record)=="modified","changed Run command detected before restoration");
                    data.Element("Command").Value=command;
                    data.Element("ValueKind").Value="DWord";
                    data.Save(record);
                    Check(StartupStore.RecoveryStatus(record)=="backup-incomplete","unsupported value type rejected");
                    data.Element("ValueKind").Value="ExpandString";
                    data.Element("Account").Value=other.Value;
                    data.Save(record);
                    var warnings=new List<string>();
                    Check(StartupStore.RecoveryStatus(record)=="other-account"&&
                        !StartupStore.Scan(warnings).Any(i=>i.Record==record)&&warnings.Count>0,
                        "foreign backup skipped and flagged during inventory and recovery");
                    Rejected(()=>StartupStore.Restore(backup),"changed account blocks restoration");
                    data.Add(new XElement("Account",current.Value));
                    data.Save(record);
                    Rejected(()=>StartupStore.Restore(backup),"duplicate account fields fail closed");
                    data.Elements("Account").Remove();
                    data.Save(record);
                    var owner=File.GetAccessControl(record).GetOwner(typeof(SecurityIdentifier));
                    Check(StartupStore.RecoveryStatus(record)==(owner.Equals(current)?"present":"other-account"),
                        "legacy backup requires matching file owner");
                    data.Add(new XElement("Account",current.Value));
                    data.Save(record);
                    backup.Command="stale command";
                    Rejected(()=>StartupStore.Restore(backup),"stale selection cannot restore another command");
                    Check(key.GetValue(name)==null&&File.Exists(record),"blocked restore retains backup without writing");
                    backup.Command=command;
                    StartupStore.Restore(backup);
                    Check(!File.Exists(record)&&key.GetValueKind(name)==RegistryValueKind.ExpandString&&
                        (string)key.GetValue(name,null,RegistryValueOptions.DoNotExpandEnvironmentNames)==command,
                        "verified restore preserves text and expansion type");
                }
            } finally {
                user.DeleteSubKey(run,false);
                StartupStore.TestFolder=null;
                if(Directory.Exists(folder)) {
                    foreach(string file in Directory.GetFiles(folder,"*.xml"))File.Delete(file);
                    Directory.Delete(folder);
                }
            }
        }
    }

    static void VerifySystemProtection()
    {
        string sid=DesktopAccount.Require();
        string id=Guid.NewGuid().ToString("N");
        const string create=SystemProtection.Create, inspect=SystemProtection.Inspect;
        string token=SystemProtection.Token(sid,create,id),label=SystemProtection.Label(id);
        Action<Action,string> rejects=(action,name)=>{
            bool failed=false;try{action();}catch(IOException){failed=true;}
            Check(failed,name);
        };
        Check(!DesktopHost.Elevated(),"all system protection checks run without elevation");
        Check(SystemProtection.RequestId(sid,create,token)==id,"account and request round-trip");
        rejects(()=>SystemProtection.RequestId(sid,inspect,token),"read and create cannot be exchanged");
        rejects(()=>SystemProtection.RequestId(sid+"1",create,token),"wrong account cannot submit");
        rejects(()=>SystemProtection.Token(sid,"delete",id),"only two authorized requests");
        rejects(()=>SystemProtection.Token(sid,create,"free text"),"no arbitrary label");
        rejects(()=>SystemProtection.Token(sid,create,Guid.Empty.ToString("N")),"no empty identifier");
        foreach(string action in new[]{create,inspect}) {
            var args=new[]{"--system-action",action,id};
            Check(MachineActions.IsWorker(args)&&MachineActions.Serve(args)==10,"standard token cannot serve "+action);
        }
        foreach(string action in new[]{"restore","enable-protection","reset-policy",SystemProtection.Read})
            Check(!MachineActions.IsWorker(new[]{"--system-action",action,id}),"no worker for "+action);
        Func<uint,string,SystemProtection.Point> point=(n,text)=>new SystemProtection.Point{
            sequence=n,title=text,kind=12,time="2026-12-27 11:40:38"};
        var before=new SystemProtection.Snapshot();
        before.rows.Add(point(11,"Existing"));
        var after=new SystemProtection.Snapshot();
        after.rows.Add(point(11,"Existing"));
        after.rows.Add(point(12,label));
        int reads=0,writes=0,pauses=0;
        Func<string,bool> accepted=text=>{if(text!=label)throw new Exception();writes++;return true;};
        Func<Func<SystemProtection.Snapshot>,SystemProtection.Report> submit=query=>{
            reads=writes=pauses=0;
            return SystemProtection.ProcessRequest(create,sid,id,()=>{reads++;return query();},accepted,()=>pauses++);
        };
        Check(SystemProtection.ProcessRequest(SystemProtection.Read,sid,"",()=>before,null,null).state=="ready",
              "ordinary list cannot attempt creation");
        Check(SystemProtection.ProcessRequest(inspect,sid,id,()=>new SystemProtection.Snapshot(),null,null).total==0,
              "empty list is a valid read");
        foreach(string issue in new[]{"denied","policy","partial","unavailable"})
            Check(submit(()=>new SystemProtection.Snapshot{state=issue}).state==issue&&writes==0,"no write when "+issue);
        Check(submit(()=>after).state=="duplicate"&&writes==0,"old request never writes twice");
        var result=submit(()=>reads<4?before:after);
        Check(result.state=="created"&&result.sequence==12&&result.rows[0].title==label&&reads==4&&writes==1&&pauses==2,
              "delayed visibility retries only the list");
        Check(submit(()=>before).state=="unchanged"&&writes==1&&reads==5,"S_OK with no new record is not success");
        after.rows[1].title="Created by another program";
        Check(submit(()=>reads==1?before:after).state=="unchanged"&&writes==1,"ignore other applications");
        after.rows[1]=point(11,label);
        Check(submit(()=>reads==1?before:after).state=="unknown","sequence reused");
        after.rows[1]=point(12,label);
        after.rows.Add(point(13,label));
        Check(submit(()=>reads==1?before:after).state=="unknown","ambiguous titles");
        Check(submit(()=>reads==1?before:new SystemProtection.Snapshot{state="denied"}).state=="unknown","lost access after submission");
        Check(SystemProtection.ProcessRequest(create,sid,id,()=>before,text=>false,null).state=="failed","provider refused");
        Check(SystemProtection.ProcessRequest(create,sid,id,()=>before,text=>{throw new IOException();},null).state=="unknown","provider interrupted");
        var many=new SystemProtection.Snapshot();
        for(uint i=1;i<55;i++)many.rows.Add(point(i,"row"));
        result=SystemProtection.ProcessRequest(inspect,sid,id,()=>many,null,null);
        Check(result.rows.Length==24&&result.rows[0].sequence==54&&result.total==54,"bounded view with total count");
        Check(SystemProtection.Clean("\u202eHello\tworld\n")=="Hello world","control and bidi marks removed");
        byte[] data=System.Text.Encoding.UTF8.GetBytes(new JavaScriptSerializer().Serialize(result));
        Check(SystemProtection.Decode(data,inspect,sid,id).rows.Length==24,"report decodes");
        rejects(()=>SystemProtection.Decode(data,create,sid,id),"response bound to action");
        rejects(()=>SystemProtection.Decode(data,inspect,sid+"1",id),"response bound to user");
        rejects(()=>SystemProtection.Decode(data,inspect,sid,"bad"),"response bound to request");
        byte[] received=null;
        Check(MachineActions.SimulateReport(sid,"report",bytes=>received=bytes)&&received.Length==16384,
              "large response crosses two unprivileged fixture processes");
        Check(!MachineActions.SimulateReport(sid,"decline",bytes=>{throw new Exception();}),"declined request has no report");
        rejects(()=>MachineActions.SimulateReport(sid,"oversize",bytes=>{}),"reject oversized response");
        rejects(()=>MachineActions.SimulateReport(sid,"truncated",bytes=>{}),"reject truncated response");
    }

    static void VerifyPermissions(bool consentOnly=false)
    {
        Action<Action,string> refused=(action,name)=>{
            bool failed=false;try{action();}catch(IOException){failed=true;}
            Check(failed,name);
        };
        string sid=DesktopAccount.Require();
        string[] example={"--system-action","orphan",Guid.NewGuid().ToString("N")};
        Check(MachineActions.IsWorker(example),"fixed request with one operation identifier");
        foreach(var bad in new[]{new[]{"--system-action"},new[]{"--system-action","orphan","."},
                new[]{"--system-action","orphan",Guid.Empty.ToString("N")},new[]{"--system-action","file",example[2]},
                new[]{"--system-action","orphan",example[2],"extra"}})
            Check(!MachineActions.IsWorker(bad),"reject noncanonical request");
        Check(!DesktopHost.Elevated(),"non-elevated verification process");
        string probe=MachineActions.AccountConsent,request=example[2];
        string token=MachineActions.ReportToken(sid,probe,request);
        Check(!MachineActions.IsWorker(new[]{"--system-action",MachineActions.AccountCheck,request}),"local check never elevates");
        Check(MachineActions.IsWorker(new[]{"--system-action",probe,request}),"one fixed consent operation");
        Check(MachineActions.Serve(new[]{"--system-action",probe,request})==10,"ordinary worker cannot attest consent");
        refused(()=>MachineActions.ReportId(sid+"1",probe,token),"consent cannot cross accounts");
        refused(()=>MachineActions.ReportId(sid,SearchIndex.Inspect,token),"consent cannot authorize another request");
        refused(()=>MachineActions.CheckAccount(sid,probe,"."),"reject malformed check before authorization");
        refused(()=>MachineActions.CheckAccount(sid+"1",probe,request),"reject switched desktop before authorization");
        Check(MachineActions.SimulateConsent(sid,request)=="approved","ordinary fixture exercises isolated consent reply without elevation");
        Check(MachineActions.AccountResult(false,request,null)=="cancelled","cancelled consent cannot grant a result");
        refused(()=>MachineActions.AccountResult(true,request,null),"absent consent reply");
        refused(()=>MachineActions.AccountResult(true,request,new byte[32]),"wrong consent receipt");
        refused(()=>MachineActions.AccountResult(false,request,new byte[32]),"contradictory consent reply");
        Check(MachineActions.Serve(example)==10,"a normal process cannot serve a privileged request");
        Check(DesktopHost.Quote("D:\\工具 与 空格\\")=="\"D:\\工具 与 空格\\\\\"","trailing slashes and spaces preserved");
        Check(DesktopHost.Quote("A\"B")=="\"A\\\"B\"","embedded quotation round trip");
        var app=Record(RegistryHive.LocalMachine,RegistryView.Registry64,Inventory.UninstallKey+@"\Example");
        app.RegistryRevision="971";
        var hash=MachineActions.Fingerprint(sid,app);
        Check(hash.Length==64&&MachineActions.Match(sid,hash,new[]{app})==app,"bind one verified registration");
        refused(()=>MachineActions.Match(sid,hash,new[]{app,app}),"no ambiguous matches");
        refused(()=>MachineActions.Match(sid+"other",hash,new[]{app}),"another account cannot confirm");
        app.RegistryRevision="972";
        refused(()=>MachineActions.Match(sid,hash,new[]{app}),"reject changed registration revision");
        app.RegistryRevision="971";app.Command+="extra";
        refused(()=>MachineActions.Match(sid,hash,new[]{app}),"reject changed uninstall command");
        app.ReadOnly=true;
        refused(()=>MachineActions.Match(sid,MachineActions.Fingerprint(sid,app),new[]{app}),"reject system and protected records");
        app.ReadOnly=false;app.Hive=RegistryHive.CurrentUser;
        refused(()=>MachineActions.Match(sid,MachineActions.Fingerprint(sid,app),new[]{app}),"user registrations never cross the boundary");
        app.Hive=RegistryHive.LocalMachine;app.MsiProduct="{3949AE86-CA29-4BFC-A998-19FDFD372AB2}";
        refused(()=>MachineActions.Match(sid,MachineActions.Fingerprint(sid,app),new[]{app}),"MSI stays with Windows Installer");
        bool prepared=false;
        Check(!MachineActions.Simulate(sid,"cancel",commit=>prepared=true)&&!prepared,"Windows cancellation leaves target and backup untouched");
        Check(!MachineActions.Simulate(sid,"decline",commit=>prepared=true)&&!prepared,"declining target confirmation does not prepare");
        refused(()=>MachineActions.Simulate(sid,"fail",commit=>commit()),"missing final receipt is never success");
        refused(()=>MachineActions.Simulate(sid,"approve",commit=>{throw new IOException("backup failed");}),"no commit after backup failure");
        refused(()=>MachineActions.Simulate(sid,"approve",commit=>{}),"no success without a backup acknowledgement");
        Check(MachineActions.Simulate(sid,"approve",commit=>{prepared=true;commit();})&&prepared,
              "separate ordinary processes agree on request and sequential acknowledgements");
        if(consentOnly)return;  // No registry fixture for account/transport checks.
        string fixture=@"Software\ClearSweepPrivilegeTest-"+Guid.NewGuid().ToString("N");
        if(Registry.CurrentUser.OpenSubKey(fixture)!=null)throw new IOException("test key exists");
        try {
            app.MsiProduct="";app.Command="Example.exe";app.Key=fixture;
            using(var test=Registry.CurrentUser.CreateSubKey(fixture)) {
                test.SetValue("DisplayName",app.Name);
                test.SetValue("Publisher",app.Publisher);
                test.SetValue("DisplayVersion",app.Version);
                test.SetValue("InstallLocation",app.Location);
                test.SetValue("UninstallString",app.Command);
                app.RegistryRevision=Inventory.RegistrationStamp(test).ToString();
                using(var child=test.CreateSubKey("shared")){}
            }
            using(var tx=new RegistryTransaction())Check(!tx.VerifyLeaf(app),"never remove a key with children");
            using(var test=Registry.CurrentUser.OpenSubKey(fixture,true)) {
                test.DeleteSubKey("shared");
                app.RegistryRevision=Inventory.RegistrationStamp(test).ToString();
            }
            using(var tx=new RegistryTransaction())Check(tx.VerifyLeaf(app),"can stage an exact leaf in the private test tree");
            using(var test=Registry.CurrentUser.OpenSubKey(fixture))Check(test!=null,"abandoned transaction preserves original");
            using(var tx=new RegistryTransaction()) {
                Check(tx.VerifyLeaf(app),"recheck before commit");
                tx.Commit();
            }
            using(var test=Registry.CurrentUser.OpenSubKey(fixture))Check(test==null,"only the private test leaf was removed");
        } finally {
            if(System.Text.RegularExpressions.Regex.IsMatch(fixture,@"^Software\\ClearSweepPrivilegeTest-[0-9a-f]{32}$"))
                Registry.CurrentUser.DeleteSubKeyTree(fixture,false);
        }
    }

    static void VerifyExplorer()
    {
        string root=@"Software\ClearSweepMenuTest-"+Guid.NewGuid().ToString("N");
        string user=root+@"\User",machine=root+@"\Machine";
        string sid="S-1-5-21-129",exe=@"C:\Apps\工具 & Software\ClearSweep .exe";
        const string verb=@"\Directory\shell\ClearSweep.Locate";
        var hk=Registry.CurrentUser;
        var menu=new ExplorerMenu(sid,exe,"zh-CN",root);
        if(hk.OpenSubKey(root)!=null)throw new IOException("fixture already exists");
        Func<ExplorerMenu.Report> read=()=>menu.Run("explorer-menu","");
        Action<Action,string> blocked=(task,label)=>{
            bool denied=false;try{task();}catch(IOException){denied=true;}
            Check(denied,label);
        };
        try {
            using(hk.CreateSubKey(user)){}
            using(hk.CreateSubKey(machine)){}
            var preview=ExplorerMenu.LivePreview();
            Check(preview.rows.Length==3&&preview.account==DesktopAccount.Require(),"read actual current account classes without writing");
            var off=read();
            Check(off.rows.All(r=>r.state=="off")&&off.rows.Length==3,"starts off without changing user settings");
            using(var key=hk.OpenSubKey(user))Check(key.SubKeyCount==0,"read does not create parents");
            blocked(()=>menu.Run("enable-menu",""),"missing approval rejected");
            menu.AfterFirst=()=>{throw new IOException("cancel");};
            blocked(()=>menu.Run("enable-menu",off.revision),"interrupted after first verb");
            menu.AfterFirst=null;
            using(var key=hk.OpenSubKey(user))Check(key.SubKeyCount==0,"mid-write rollback removes partial hierarchy");
            menu.BeforeCommit=()=>{throw new IOException("cancel");};
            blocked(()=>menu.Run("enable-menu",off.revision),"interrupted transaction fails");
            menu.BeforeCommit=null;
            using(var key=hk.OpenSubKey(user))Check(key.SubKeyCount==0,"rollback preserves empty root");
            var on=menu.Run("enable-menu",off.revision);
            Check(on.rows.All(r=>r.state=="active"&&r.command=="\""+exe+"\" --locate \"%1\""),
                  "all verbs use one quoted local path and no execution flags");
            using(var key=hk.OpenSubKey(user+verb)) {
                Check((string)key.GetValue("MultiSelectModel")=="Single"&&(string)key.GetValue("NeverDefault")=="",
                      "single selection never becomes default");
                Check((string)key.GetValue("MUIVerb")=="用 ClearSweep 定位软件","localized menu caption");
            }
            blocked(()=>menu.Run("enable-menu",off.revision),"stale approval rejected");
            var different=new ExplorerMenu("S-1-5-21-500",exe,"zh-CN",root);
            Check(different.Run("explorer-menu","").rows.All(r=>r.state=="conflict"),"another account cannot own an existing verb");
            var moved=new ExplorerMenu(sid,@"D:\New\ClearSweep.exe","en-US",root);
            var old=moved.Run("explorer-menu","");
            Check(old.rows.All(r=>r.state=="moved"&&r.command==on.command),"old EXE path is visible and removable");
            blocked(()=>moved.Run("enable-menu",old.revision),"moved EXE never overwrites a previous registration");
            menu.BeforeCommit=()=>{throw new IOException("cancel");};
            blocked(()=>menu.Run("disable-menu",on.revision),"rollback on interruption during removal");
            menu.BeforeCommit=null;
            Check(read().revision==on.revision,"original verbs survived interrupted removal");
            moved.Run("disable-menu",old.revision);
            using(var key=hk.OpenSubKey(user))Check(key.SubKeyCount==0,"fresh hierarchy removed including created parents");
            using(var key=hk.CreateSubKey(machine+verb))key.SetValue("MUIVerb","machine");
            var conflict=read();
            Check(conflict.rows[2].state=="conflict","conflict in machine scope visible");
            blocked(()=>menu.Run("enable-menu",conflict.revision),"machine conflict blocks registration");
            hk.DeleteSubKey(machine+verb);
            using(var key=hk.CreateSubKey(user+@"\Directory\shell\Other"))key.SetValue("MUIVerb","other");
            on=menu.Run("enable-menu",read().revision);
            using(var key=hk.OpenSubKey(user+verb+@"\command",true))key.SetValue("","changed");
            blocked(()=>menu.Run("disable-menu",on.revision),"changed command invalidates removal confirmation");
            conflict=read();
            Check(conflict.rows[2].state=="conflict"&&conflict.rows[2].command=="","tampered verb not attributed to application");
            var kept=menu.Run("disable-menu",conflict.revision);
            Check(kept.rows.Count(r=>r.state=="off")==2&&kept.rows[2].state=="conflict","only intact entries are removed");
            using(var key=hk.OpenSubKey(user+verb+@"\command"))Check((string)key.GetValue("")=="changed","changed command preserved");
            using(var key=hk.OpenSubKey(user+@"\Directory\shell\Other"))Check((string)key.GetValue("MUIVerb")=="other","sibling menu preserved");
            using(var key=hk.OpenSubKey(user+verb+@"\command",true))key.SetValue("",on.command);
            using(var key=hk.CreateSubKey(user+verb+@"\extra"))key.SetValue("x",7);
            Check(read().rows[2].state=="conflict","unknown child protects verb");
            hk.DeleteSubKey(user+verb+@"\extra");
            using(var key=hk.OpenSubKey(user+verb,true))key.SetValue("CreatedParents","3");
            Check(read().rows[2].state=="conflict","changed parent ownership is not trusted");
            using(var key=hk.OpenSubKey(user+verb,true))key.SetValue("CreatedParents","0");
            Check(read().rows[2].state=="active","restored original parent data rechecks");
            using(var key=hk.OpenSubKey(user+verb,true))key.SetValue("MUIVerb",on.caption,RegistryValueKind.ExpandString);
            Check(read().rows[2].state=="conflict","registry value type included in ownership check");
            using(var key=hk.OpenSubKey(user+verb,true))key.SetValue("MUIVerb",on.caption,RegistryValueKind.String);
            using(hk.CreateSubKey(machine+verb)){}
            conflict=read();
            Check(conflict.rows[2].state=="overlap","late machine overlap does not hide owned entry");
            menu.Run("disable-menu",conflict.revision);
            using(var key=hk.OpenSubKey(machine+verb))Check(key!=null,"removal never touches the machine tree");
            foreach(string invalid in new[]{@"\\host\app.exe",@"C:\Test%1\App.exe",@"C:\Test\bad.exe:stream",@"C:\A\..\app.exe"})
                blocked(()=>new ExplorerMenu(sid,invalid,"en-US",root),"unsupported executable path rejected");
        } finally {
            if(System.Text.RegularExpressions.Regex.IsMatch(root,@"^Software\\ClearSweepMenuTest-[0-9a-f]{32}$"))
                hk.DeleteSubKeyTree(root,false);
        }
        Check(hk.OpenSubKey(root)==null,"removed isolated test keys");
    }

    static void VerifySignature()
    {
        var bytes=System.Text.Encoding.ASCII.GetBytes(new string('a',64)+"  ClearSweep.exe\n");
        var change=System.Text.Encoding.ASCII.GetBytes(new string('b',64)+"  ClearSweep.exe\n");
        var proof=new ReleaseProof.Evidence();
        var empty=new string[0];
        Check(ReleaseProof.CheckManifest(bytes,new byte[]{1,2,3},empty,proof)=="invalid","damaged release signature");
        Check(ReleaseProof.CheckManifest(bytes,new byte[131073],empty,proof)=="invalid","limit detached signature size");
        string path=System.Reflection.Assembly.GetExecutingAssembly().Location;
        var local=ReleaseProof.Inspect(path,"","");
        Check(local.windows=="absent"&&local.publisher==""&&local.digest.Length==64,"unsigned fixture has no publisher claim");
        string part=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N")+".exe.clearsweep-part");
        File.Copy(path,part,false);
        try {
            var staged=ReleaseProof.Inspect(part,"","");
            Check(staged.digest==local.digest&&staged.windows=="absent","staging supports proof with no trust claim");
            bool rejected=false;
            try { Rescue.RequireExecutable(part); } catch(IOException) { rejected=true; }
            Check(rejected,"staging path cannot pass executable validation");
        } finally { File.Delete(part); }
        // Disposable key and certificate in memory only. No store or trust settings are changed.
        using(var key=new System.Security.Cryptography.RSACng(2048)) {
            var request=new System.Security.Cryptography.X509Certificates.CertificateRequest(
                "CN=ClearSweep ephemeral fixture",key,System.Security.Cryptography.HashAlgorithmName.SHA256,
                System.Security.Cryptography.RSASignaturePadding.Pkcs1);
            using(var cert=request.CreateSelfSigned(DateTimeOffset.UtcNow.AddDays(-1),DateTimeOffset.UtcNow.AddDays(1))) {
                var signer=new System.Security.Cryptography.Pkcs.CmsSigner(cert);
                signer.IncludeOption=System.Security.Cryptography.X509Certificates.X509IncludeOption.EndCertOnly;
                signer.DigestAlgorithm=new System.Security.Cryptography.Oid("2.16.840.1.101.3.4.2.1");
                var content=new System.Security.Cryptography.Pkcs.ContentInfo(bytes);
                var detached=new System.Security.Cryptography.Pkcs.SignedCms(content,true);
                detached.ComputeSignature(signer,true);
                var signature=detached.Encode();
                string fingerprint;
                using(var sha=System.Security.Cryptography.SHA256.Create())
                    fingerprint=BitConverter.ToString(sha.ComputeHash(cert.RawData)).Replace("-","").ToLowerInvariant();
                var allow=new[]{fingerprint};
                Check(ReleaseProof.CheckManifest(bytes,signature,allow,proof)=="verified"&&proof.signerId==fingerprint,
                      "verified detached CMS over the exact bytes using the explicit fixture pin");
                Check(ReleaseProof.CheckManifest(bytes,signature,empty,new ReleaseProof.Evidence())=="unrecognized",
                      "unknown signer cannot establish project identity");
                Check(ReleaseProof.CheckManifest(change,signature,allow,new ReleaseProof.Evidence())=="invalid",
                      "signature does not apply to changed manifest");
                Check(ReleaseProof.Inspect(path,Convert.ToBase64String(bytes),Convert.ToBase64String(signature)).signature=="unrecognized",
                      "fixture pin not accepted by the live verification path");
                var embedded=new System.Security.Cryptography.Pkcs.SignedCms(content,false);
                embedded.ComputeSignature(signer,true);
                Check(ReleaseProof.CheckManifest(bytes,embedded.Encode(),allow,new ReleaseProof.Evidence())=="invalid",
                      "embedded content cannot replace the selected manifest");
            }
        }
    }

    static void VerifyAdvanced()
    {
        string folder=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Evidence."+Guid.NewGuid().ToString("N"));
        string key=ShellCatalog.Classes;
        if(!key.StartsWith(@"Software\ClearSweep.Test.")||!key.EndsWith(@"\Classes"))throw new Exception("Unisolated evidence key");
        string branch=key.Substring(0,key.LastIndexOf('\\'));
        using(var user=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry64)) {
            if(user.OpenSubKey(branch)!=null||Directory.Exists(folder))throw new Exception("Existing fixture");
            Directory.CreateDirectory(folder);
            if((File.GetAttributes(folder)&FileAttributes.ReparsePoint)!=0)throw new Exception("Redirected fixture");
            Maintenance.TestHistoryFile=Path.Combine(folder,"history.json");
            ScanExclusions.TestFile=Path.Combine(folder,"rules.json");
            try {
                string sid=DesktopAccount.Require();
                string library=Path.Combine(folder,"Fixture.dll");
                string missing=Path.Combine(folder,"Client demo.exe");
                string other=Path.Combine(folder+"-Other","Client demo.exe");
                File.WriteAllText(library,"plain text, not a module");
                string clsid=Guid.NewGuid().ToString("B").ToUpperInvariant();
                string localId=Guid.NewGuid().ToString("B").ToUpperInvariant();
                Action<string,string> add=(path,value)=>{using(var sub=user.CreateSubKey(key+@"\"+path))sub.SetValue("",value);};
                add(@"CLSID\"+clsid+@"\InprocServer32",library);
                add(@"CLSID\"+localId+@"\LocalServer32",Util.Quote(missing)+" /private");
                add(@"CLSID\"+Guid.NewGuid().ToString("B")+@"\LocalServer32",Util.Quote(other));
                add(@"Demo.Prog\shellex\ContextMenuHandlers\Demo",clsid);
                add(".one","Demo.Prog");
                using(var open=user.CreateSubKey(key+@"\.two\OpenWithProgids"))open.SetValue("Demo.Prog","");
                add(@"Demo.Prog\shell\open\command",Util.Quote(missing)+" /private");
                add(".other","Other.Prog");
                add(@"Other.Prog\shell\open\command",Util.Quote(other));
                add(".delegate","Delegate.Prog");
                using(var cmd=user.CreateSubKey(key+@"\Delegate.Prog\shell\open\command"))cmd.SetValue("DelegateExecute",localId);
                var app=Record(RegistryHive.CurrentUser,RegistryView.Registry64,Inventory.UninstallKey+@"\Example");
                app.RegistryRevision="123";app.Location=folder;
                var all=new List<AppEntry>{app};
                Func<AdvancedEvidence> fresh=()=>new AdvancedEvidence(null,all,sid);
                var inspect=fresh();
                Check(inspect.Resolve(app)==app&&inspect.Finish().origin=="live","verify current identity before collecting evidence");
                inspect.Classes();
                var parent=(StartupOrigins.Detail)StartupOrigins.Service("Fixture","Example","Disabled","LocalService",Util.Quote(missing),"Stopped");
                var child=(StartupOrigins.Detail)StartupOrigins.Service("Other","Other","Manual","LocalService",Util.Quote(other),"Running");
                StartupOrigins.AssignDependencies(parent,new[]{"Network","+Group"});
                StartupOrigins.AssignDependencies(child,new[]{"Fixture"});
                var services=new List<StartupOrigins.Detail>{parent,child};
                StartupOrigins.ReverseDependencies(services);
                inspect.Services(services);
                inspect.Component("P","Main",library,3,new List<string>{"P","OtherClient"},false);
                inspect.Component("P","Absent","00:Unresolved",2,new List<string>{"P"},true);
                inspect.Component("P","Different",missing,3,new List<string>{"OtherClient"},false);
                var result=inspect.Finish();
                Check(result.items.Length==6&&!result.gaps.Any(),"merge registry views without matching neighboring names, other clients or unrelated services");
                var dll=result.items.Single(r=>r.role=="inproc");
                var exe=result.items.Single(r=>r.role=="local");
                Check(dll.status=="present"&&dll.references.Single().EndsWith(@"\ContextMenuHandlers\Demo")&&dll.view=="both",
                    "COM library and handler with HKCU dual-view registration, no loading");
                Check(exe.status=="missing"&&exe.references.Single().EndsWith(@"Delegate.Prog\shell\open\command")&&exe.shared,
                    "local server and delegate reference to shared missing file");
                var assoc=result.items.Single(r=>r.kind=="association");
                Check(assoc.references.Length==2&&assoc.shared&&assoc.target==missing,"extension and OpenWithProgids show possible sharing");
                var service=result.items.Single(r=>r.kind=="service");
                Check(service.use=="stopped"&&service.start=="disabled"&&service.needs.Contains("+Group")&&
                    service.needs.Contains("Network")&&service.references.Single()=="Other","disabled service with direct, reverse and group dependencies");
                Check(result.items.Single(r=>r.name=="Main").references.Single()=="OtherClient"&&result.items.Single(r=>r.name=="Main").shared,
                    "MSI component lists other clients without private path arguments");
                Check(result.items.Single(r=>r.name=="Absent").partial&&result.items.Single(r=>r.name=="Absent").status=="unknown",
                    "non-file MSI key path and incomplete client list remain uncertain");
                string json=new JavaScriptSerializer().Serialize(result);
                Check(!json.Contains("/private")&&!json.Contains("canClean")&&!json.Contains("canRemove")&&!json.Contains("registryBackup")&&
                      !json.Contains("command\":")&&!json.Contains("-Other"),"evidence contains no commands or cleanup grants");
                var stale=Record(app.Hive,app.View,app.Key);
                stale.Location=folder;stale.RegistryRevision="456";
                var changed=fresh();
                Check(changed.Resolve(stale)==null&&changed.Finish().gaps.Contains("changed"),"refuse registration revision change");
                ScanExclusions.Change("path",library,true);
                ScanExclusions.Change("registry",child.source,true);
                ScanExclusions.Change("registry",assoc.source,true);
                var filtered=fresh();
                filtered.Resolve(app);filtered.Classes();filtered.Services(services);
                filtered.Component("P","Main",library,3,new List<string>{"P"},false);
                var visible=filtered.Finish();
                Check(visible.gaps.Contains("excluded")&&visible.items.Length==2&&!visible.items.Any(r=>r.target==library||r.kind=="association"),
                    "respect both path and key exclusions across all evidence sources");
                Check(visible.items.Single(r=>r.kind=="service").partial&&!visible.items.Any(r=>r.references.Contains("Other")),
                    "excluded service name not disclosed through dependency lists");
                var stop=new ScanControl((stage,n)=>{});
                var interrupted=new AdvancedEvidence(stop,all,sid);
                interrupted.Resolve(app);stop.Cancel();interrupted.Classes();interrupted.Services(services);
                Check(interrupted.Finish().items.Length==0,"cancel before traversing classes and services");
                var old=MissingRecord(folder,"Example");
                File.WriteAllText(Maintenance.TestHistoryFile,new JavaScriptSerializer().Serialize(new[]{old}));
                var historic=new AdvancedEvidence(null,new List<AppEntry>(),sid);
                Check(historic.Resolve(old.ToApp())!=null&&historic.Finish().origin=="history","accept a unique recent local history record");
                var many=fresh();
                many.Add(new AdvancedEvidence.Entry{kind="com",source="Test",name="Fixture"},Enumerable.Range(0,50).Select(i=>i.ToString()));
                Check(many.Finish().items.Single().partial&&many.Finish().items.Single().references.Length==48,
                    "truncate and mark large reference lists");
            } finally {
                Maintenance.TestHistoryFile=null;
                ScanExclusions.TestFile=null;
                user.DeleteSubKeyTree(branch,false);
                if((File.GetAttributes(folder)&FileAttributes.ReparsePoint)==0)Directory.Delete(folder,true);
            }
            Check(user.OpenSubKey(branch)==null&&!Directory.Exists(folder),"remove only isolated evidence fixtures");
        }
    }

    static void VerifyShellCatalog()
    {
        string folder=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Shell."+Guid.NewGuid().ToString("N"));
        ShellCatalog.SendFolder=Path.Combine(folder,"SendTo");
        ShellCatalog.BackupFolder=Path.Combine(folder,"Archive");
        ScanExclusions.TestFile=Path.Combine(folder,"ScanExclusions.json");
        string key=ShellCatalog.Classes;
        if(!key.StartsWith(@"Software\ClearSweep.Test."))throw new Exception("Unisolated shell key");
        string branch=key.Substring(0,key.LastIndexOf('\\'));
        using(var user=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry64)) {
            if(user.OpenSubKey(branch)!=null||Directory.Exists(folder))throw new Exception("Existing fixture");
            Directory.CreateDirectory(ShellCatalog.SendFolder);
            try {
                string target=Path.Combine(folder,"Fixture.dll");
                File.WriteAllText(target,"plain text fixture, not a module");
                string link=Path.Combine(ShellCatalog.SendFolder,"Fixture.DeskLink");
                File.WriteAllText(link,"local fixture");
                File.WriteAllText(Path.Combine(ShellCatalog.SendFolder,"Private.txt"),"unsupported");
                File.WriteAllText(Path.Combine(ShellCatalog.SendFolder,"desktop.ini"),"ignored");
                string clsid=Guid.NewGuid().ToString("B").ToUpperInvariant();
                string ext=key+@"\Example\shellex\ContextMenuHandlers\Fixture";
                string verb=key+@"\Directory\Background\shell\Example";
                string program=Path.Combine(folder,"Absent.exe");
                using(var container=user.CreateSubKey(ext))container.SetValue("",clsid);
                using(var container=user.CreateSubKey(key+@"\CLSID\"+clsid+@"\InprocServer32"))container.SetValue("",target);
                using(var container=user.CreateSubKey(verb+@"\command"))container.SetValue("","\""+program+"\" /private");
                using(var container=user.CreateSubKey(key+@"\.sample\shellex\IconHandler"))container.SetValue("",Guid.NewGuid().ToString("B"));
                string[] gaps;
                var data=ShellCatalog.CollectRows(null,out gaps);
                Check(!gaps.Contains("registry")&&data.Length==5,"scan only isolated verbs, extensions and Send To entries");
                var item=data.Single(i=>i.path==link);
                var menu=data.Single(i=>i.kind=="verb");
                var handler=data.Single(i=>i.clsid==clsid);
                Check(handler.target==target&&handler.state=="present"&&handler.canBackup,"resolve in-process handler without loading the DLL");
                Check(data.Single(i=>i.handler=="IconHandler").state=="unknown","unresolved COM server not declared missing");
                Check(menu.target==program&&menu.state=="missing"&&!menu.target.Contains("private"),"missing local menu executable without arguments");
                Check(ShellCatalog.State(@"\\server\share\never-query.dll")=="unknown","no remote access or missing verdict");
                Check(item.canBackup&&item.state=="system"&&data.Single(i=>i.name=="Private.txt").limit=="type",
                    "only recognized Send To types have backup controls");
                string archive=ShellCatalog.Backup(item.path,item.revision);
                using(var input=File.OpenRead(archive))using(var zip=new ZipArchive(input,ZipArchiveMode.Read)) {
                    Check(zip.Entries.Count==2&&zip.GetEntry("source.json")!=null,"ZIP contains a source receipt and exactly one payload");
                    using(var reader=new StreamReader(zip.GetEntry("Fixture.DeskLink").Open()))
                        Check(reader.ReadToEnd()=="local fixture","archived exact Send To bytes");
                }
                Check(File.Exists(link),"backup leaves Send To original untouched");
                File.WriteAllText(link,"changed");
                Rejected(()=>ShellCatalog.Backup(item.path,item.revision),"changed Send To source rejected");
                Rejected(()=>ShellCatalog.Backup(target,item.revision),"arbitrary path rejected");
                archive=ShellCatalog.Backup(handler.path,handler.revision);
                using(var input=File.OpenRead(archive))using(var zip=new ZipArchive(input,ZipArchiveMode.Read))
                using(var reader=new StreamReader(zip.GetEntry("registration.reg").Open())) {
                    string text=reader.ReadToEnd();
                    Check(text.Contains(handler.path)&&text.Contains(clsid)&&!text.Contains(target),
                        "backup contains only the selected registration, not its referenced server");
                }
                using(var container=user.OpenSubKey(ext))Check((string)container.GetValue("")==clsid,"original registration unchanged");
                ScanExclusions.Change("registry",@"HKCU\Software\Unrelated",true);
                Check(!ScanExclusions.Load().BlocksKey(@"HKEY_CURRENT_USER\Software\Classes\*\shell\Test"),
                    "literal all-files class can be checked alongside unrelated exclusions");
                ScanExclusions.Change("registry",@"HKCU\Software\Classes",true);
                Check(ScanExclusions.Load().BlocksKey(@"HKEY_CURRENT_USER\Software\Classes\*\shell\Test"),
                    "class exclusion includes the literal all-files class");
                bool invalid=false;
                try {ScanExclusions.NormalizeKey(@"HKCU\Software\Classes\*\shell\Test");}catch(ArgumentException){invalid=true;}
                Check(invalid,"user rules still reject wildcard input");
                ScanExclusions.Change("registry",handler.path,true);
                Rejected(()=>ShellCatalog.Backup(handler.path,handler.revision),"a new exclusion blocks backup");
                using(var container=user.OpenSubKey(verb+@"\command",true))container.SetValue("","\""+program+"\" /changed");
                Rejected(()=>ShellCatalog.Backup(menu.path,menu.revision),"changed command argument invalidates earlier review");
                Check(Directory.GetFiles(ShellCatalog.BackupFolder,"*.zip").Length==2&&
                      Directory.GetFiles(ShellCatalog.BackupFolder,"*.tmp").Length==0,"no extra archives or temporary files");
            } finally {
                user.DeleteSubKeyTree(branch,false);
                foreach(string child in new[]{ShellCatalog.BackupFolder,ShellCatalog.SendFolder,folder})
                    if(Directory.Exists(child)) {
                        foreach(string file in Directory.GetFiles(child))File.Delete(file);
                        Directory.Delete(child);
                    }
                ScanExclusions.TestFile=null;
            }
        }
    }

    static void VerifyStartupOrigins()
    {
        var app=Record(RegistryHive.CurrentUser,RegistryView.Registry64);
        app.IconLocation="\"D:\\Icons\\Example.exe\",-2";
        app.Command="\"D:\\Removal\\remove.exe\" /uninstall";
        var owners=new StartupOrigins.Owners(new[]{app},true);
        Func<string,StartupOrigins.Row> resolve=command=>{
            var row=new StartupOrigins.Row();
            StartupOrigins.Target(row,command,true);
            owners.Match(row);
            return row;
        };
        var target=resolve("\"C:\\ExAMPle\\part one\\helper.exe\" /private keep-out");
        Check(target.owner==app.Name && target.proof=="directory" && target.evidence==app.Location,
            "unique install directory match ignores case");
        Check(!new JavaScriptSerializer().Serialize(target).Contains("keep-out"),"arguments never leave the reader");
        Check(resolve(@"C:\Examples\helper.exe").proof=="none","directory prefix collision rejected");
        Check(resolve(@"D:\icons\example.exe").proof=="program","icon executable and signed icon index");
        Check(resolve(@"D:\Removal\remove.exe /after").proof=="program","exact uninstaller path");
        Check(resolve(@"C:\Example\cmd.exe /c D:\Icons\Example.exe").proof=="host","host never attributed to argument or folder");
        Check(resolve(@"C:\Example\Sub Dir\tool.exe -token").proof=="ambiguous","unquoted command ambiguity retained");
        Check(resolve(@"\\server\share\Example.exe").target=="" && resolve("relative.exe").proof=="unresolved",
            "remote and relative commands not used");
        Check(resolve(@"%USERPROFILE%\app.exe").target=="","other account variables not expanded locally");
        var shared=Record(RegistryHive.CurrentUser,RegistryView.Registry64,"second");
        shared.Location=@"C:\Example\child";
        var conflict=new StartupOrigins.Row{target=@"C:\Example\child\helper.exe"};
        new StartupOrigins.Owners(new[]{app,shared},true).Match(conflict);
        Check(conflict.proof=="shared"&&conflict.owner=="","nested installations do not claim a shared target");
        var partial=new StartupOrigins.Row{target=@"C:\Example\helper.exe"};
        new StartupOrigins.Owners(new[]{app},false).Match(partial);
        Check(partial.owner==""&&partial.proof=="inventory","incomplete inventory suppresses attribution");
        var systemHost=StartupOrigins.Service("Fixture","Display","Auto","LocalSystem",@"%SystemRoot%\System32\svchost.exe -k test");
        Check(systemHost.state=="auto"&&systemHost.proof=="host"&&systemHost.account=="LocalSystem",
            "service account, mode and shared host are separate");
        Check(StartupOrigins.Service("S","","Manual","","").state=="manual"&&
            StartupOrigins.Service("S","","Disabled","","").state=="disabled"&&
            StartupOrigins.Service("S","","Unexpected","","").state=="unknown","service modes never claim running state");
        const string xml=@"<Task xmlns='http://schemas.microsoft.com/windows/2004/02/mit/task'>
          <Triggers><BootTrigger/><LogonTrigger><UserId>DOMAIN\Reader</UserId></LogonTrigger>
          <LogonTrigger><Enabled>false</Enabled></LogonTrigger></Triggers>
          <Principals><Principal id='User'><UserId>DOMAIN\Agent</UserId></Principal></Principals>
          <Actions Context='User'><Exec><Command>C:\Example\part one\helper.exe</Command>
          <Arguments>private-arguments</Arguments></Exec><ComHandler><Data>private-data</Data></ComHandler></Actions>
          </Task>";
        var tasks=StartupOrigins.LogonRows(@"\Folder\Task",xml).ToArray();
        Check(tasks.Length==4&&tasks[0].name=="Task"&&tasks[0].source.EndsWith("#1")&&tasks[1].source.EndsWith("#2"),
            "every logon trigger and action pair, without boot trigger");
        Check(tasks[0].trigger==@"DOMAIN\Reader"&&tasks[0].account==@"DOMAIN\Agent"&&tasks[0].state=="enabled",
            "trigger identity is not substituted for principal");
        Check(tasks[2].state=="trigger-off"&&tasks[2].trigger==""&&tasks[1].proof=="non-exec",
            "disabled logon trigger, unspecified user and COM handler");
        Check(!new JavaScriptSerializer().Serialize(tasks).Contains("private-"),"XML and arguments stay private");
        Check(StartupOrigins.LogonRows("Task",xml.Replace("<Triggers>","<Settings><Enabled>false</Enabled></Settings><Triggers>"))
            .All(i=>i.state=="disabled"),"task disable takes priority");
        Check(StartupOrigins.LogonRows("Task",xml.Replace("<UserId>DOMAIN\\Agent</UserId>","<GroupId>Team</GroupId>"))
            .All(i=>i.account=="Team"&&i.scope=="group"),"group principal preserved");
        Check(!StartupOrigins.LogonRows("Task","<Task><Triggers><TimeTrigger/></Triggers></Task>").Any(),
            "only logon triggers are in scope");
        bool blocked=false;
        try { StartupOrigins.LogonRows("Task","<!DOCTYPE a [<!ENTITY fake 'text'>]>"+xml).ToArray(); }
        catch(System.Xml.XmlException){blocked=true;}
        Check(blocked,"task XML DTD prohibited");
        var catalog=StartupOrigins.TaskRows(@"\Folder\Task",xml,true,4).Cast<StartupOrigins.Detail>().ToArray();
        Check(catalog.Length==2&&catalog.All(r=>r.code==@"\Folder\Task"&&r.runtime=="running"&&r.state=="enabled"),
            "tasks have one detailed row for each action rather than each trigger");
        Check(catalog[0].triggers.SequenceEqual(new[]{"boot","logon","logon:off"})&&catalog[1].proof=="non-exec"
            &&catalog[1].conditions.SequenceEqual(new[]{"ac"}),"ordered triggers, disabled trigger and default power requirement");
        Check(!new JavaScriptSerializer().Serialize(catalog).Contains("private-"),"no task body or arguments in detailed rows");
        const string daily=@"<Task><Settings><RunOnlyIfIdle>true</RunOnlyIfIdle><RunOnlyIfNetworkAvailable>1</RunOnlyIfNetworkAvailable>
            <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries></Settings>
            <Triggers><WnfStateChangeTrigger/><CalendarTrigger/><TimeTrigger/><EventTrigger/></Triggers>
            <Actions><Exec><Command>C:\Studio\job.exe</Command></Exec></Actions></Task>";
        var recurring=(StartupOrigins.Detail)StartupOrigins.TaskRows(@"\Report",daily,true,3).Single();
        Check(recurring.triggers.SequenceEqual(new[]{"wnf","calendar","time","event"})&&
            recurring.conditions.SequenceEqual(new[]{"idle","network"})&&recurring.runtime=="ready","task conditions and scheduler state");
        var demand=(StartupOrigins.Detail)StartupOrigins.TaskRows("Manual","<Task><Actions><ComHandler/></Actions></Task>",true,-1).Single();
        Check(demand.triggers.Length==0&&demand.runtime=="unknown","on-demand only and unknown runtime retained");
        var parent=(StartupOrigins.Detail)StartupOrigins.Service("Parent","A","Manual","","","Running");
        var child=(StartupOrigins.Detail)StartupOrigins.Service("Child","B","Auto","","","Stopped");
        StartupOrigins.AssignDependencies(parent,null);
        StartupOrigins.AssignDependencies(child,new[]{"parent","Parent","+Audio","Another"});
        StartupOrigins.ReverseDependencies(new[]{parent,child});
        Check(parent.state=="manual"&&parent.runtime=="running"&&child.state=="auto"&&child.runtime=="stopped",
            "configured and running state are independent");
        Check(!parent.complete&&parent.requiredBy.SequenceEqual(new[]{"Child"})&&child.complete&&
            child.groups.SequenceEqual(new[]{"Audio"})&&child.requires.Length==2,"direct dependencies, groups and partial reverse links");
        var pinned=System.Runtime.InteropServices.Marshal.StringToHGlobalUni("A\0B\0");
        try {
            Check(StartupOrigins.ReadMultiString(pinned,10,pinned).SequenceEqual(new[]{"A","B"}),"service MULTI_SZ");
            foreach(int count in new[]{0,1,8}) {
                bool invalid=false;
                try{StartupOrigins.ReadMultiString(pinned,count,pinned);}catch(InvalidDataException){invalid=true;}
                Check(invalid,"reject out-of-bounds dependency array");
            }
        } finally {System.Runtime.InteropServices.Marshal.FreeHGlobal(pinned);}
        string path=StartupStore.Run+"Once";
        if(!path.StartsWith(@"Software\ClearSweep.Test.",StringComparison.Ordinal))throw new Exception("Not a fixture path");
        using(var root=RegistryKey.OpenBaseKey(RegistryHive.CurrentUser,RegistryView.Registry64)) {
            if(root.OpenSubKey(path)!=null)throw new Exception("Existing fixture");
            try {
                using(var key=root.CreateSubKey(path))key.SetValue("!Example",@"C:\Example\helper.exe /never-launch");
                var warnings=new List<string>();
                var once=StartupStore.ReadEntries(warnings,null,true).Single(i=>i.Path==path&&i.Name=="!Example");
                var row=StartupOrigins.FromEntry(once);
                Check(row.kind=="once"&&row.state=="once"&&row.scope=="current"&&!once.Manage,"RunOnce is read only");
                Check(!StartupStore.ReadEntries(warnings).Any(i=>i.Path==path),"RunOnce absent from normal management");
                using(var key=root.OpenSubKey(path))Check((string)key.GetValue("!Example")==@"C:\Example\helper.exe /never-launch",
                    "RunOnce probe did not alter its fixture");
            } finally {root.DeleteSubKey(path,false);}
        }
    }

    static void VerifyStartupApproval()
    {
        foreach(byte flag in new byte[]{2,3,6,7}) {
            var data=new byte[12];
            data[0]=flag;
            if(flag==3||flag==7)BitConverter.GetBytes(DateTime.UtcNow.ToFileTimeUtc()).CopyTo(data,4);
            Check(StartupStore.ApprovalState(data)==(flag==2||flag==6?"enabled":"disabled"),"startup status "+flag);
        }
        Check(StartupStore.ApprovalState(null)=="unknown"&&StartupStore.ApprovalState(new byte[11])=="unknown"
              &&StartupStore.ApprovalState(new byte[13])=="unknown","only complete approval flags are recognized");
        foreach(byte flag in new byte[]{0,1,4,5,8,255}) {
            var data=new byte[12];
            data[0]=flag;
            Check(StartupStore.ApprovalState(data)=="unknown","unsupported startup status "+flag);
        }
        var stale=new byte[12];
        stale[0]=2;stale[4]=1;
        Check(StartupStore.ApprovalState(stale)=="unknown","enabled with unexpected timestamp stays unknown");
        stale[0]=3;stale[11]=255;
        Check(StartupStore.ApprovalState(stale)=="unknown","invalid disable timestamp stays unknown");
    }

    static void VerifyFileRecovery()
    {
        string root=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Recovery."+Guid.NewGuid().ToString("N"));
        string parent=Path.Combine(root,"parent"), original=Path.Combine(parent,"sample");
        string batch=Guid.NewGuid().ToString("N");
        FileBackups.TestDataRoot=Path.Combine(root,"data");
        Directory.CreateDirectory(original);
        try {
            string file=Path.Combine(original,"sample.txt");
            File.WriteAllText(file,"version1");
            string id=FileBackups.Create(batch,original);
            string backup=Path.Combine(FileBackups.TestDataRoot,"FileBackups",batch,id);
            string manifest=Path.Combine(backup,"snapshot.json"), content=Path.Combine(backup,"files");
            string copy=Path.Combine(content,"sample.txt");
            Func<string> state=()=>FileBackups.RecoveryStatus(batch,id,original);
            Check(state()=="conflict","existing original directory blocks restoration");
            File.Delete(file);
            Directory.Delete(original);
            Check(state()=="present","complete manifest and file contents pass read-only preflight");
            File.WriteAllText(copy,"version2");
            Check(state()=="modified","same-length content changes detected before confirmation");
            Rejected(()=>FileBackups.Restore(batch,id,original),"final restore independently verifies content");
            File.Delete(copy);
            Check(state()=="modified"&&!Directory.Exists(original),"missing child cannot publish an empty directory");
            File.WriteAllText(copy,"version1");
            using(File.Open(copy,FileMode.Open,FileAccess.ReadWrite,FileShare.None))
                Check(state()=="unknown","unreadable file is not cleared for restore");
            Directory.Move(content,content+".held");
            Check(state()=="backup-incomplete","missing content directory is distinguished from an empty backup");
            Directory.Move(content+".held",content);
            string json=File.ReadAllText(manifest);
            File.Delete(manifest);
            Check(state()=="backup-incomplete","missing manifest blocks recovery");
            File.WriteAllText(manifest,json.Replace(DesktopAccount.Require(),"S-1-5-21-1-2-3-1234"));
            Check(state()=="other-account","snapshot owned by another account blocked");
            File.WriteAllText(manifest,json);
            Directory.Delete(parent);
            Check(state()=="blocked","missing parent is not recreated");
            Directory.CreateDirectory(parent);
            Check(state()=="present","recheck can clear the previous failure");
            File.WriteAllText(original,"other");
            Check(state()=="conflict","new file in original position blocks restore");
            Rejected(()=>FileBackups.Restore(batch,id,original),"final check also blocks a late conflict");
            Check(File.ReadAllText(original)=="other","conflict preserves the new file");
            File.Delete(original);
            FileBackups.Restore(batch,id,original);
            Check(File.ReadAllText(file)=="version1"&&File.ReadAllText(copy)=="version1"&&state()=="conflict",
                  "restored bytes match and the backup remains available");
        } finally {
            FileBackups.TestDataRoot=null;
            RemoveRecoveryFixture(root);
        }
    }

    static void RemoveRecoveryFixture(string folder)
    {
        string prefix=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Recovery.");
        if(!Path.GetFullPath(folder).StartsWith(prefix,StringComparison.OrdinalIgnoreCase) ||
           (File.GetAttributes(folder)&FileAttributes.ReparsePoint)!=0)
            throw new IOException("Unexpected fixture location");
        foreach(string child in Directory.GetDirectories(folder))RemoveRecoveryFixture(child);
        foreach(string file in Directory.GetFiles(folder))File.Delete(file);
        Directory.Delete(folder);
    }

    static void VerifyShortcutBackup()
    {
        string root=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Shortcut."+Guid.NewGuid().ToString("N"));
        string startup=Path.Combine(root,"startup"), backup=Path.Combine(root,"backup");
        StartupStore.TestStartup=startup;StartupStore.TestFolder=backup;
        Directory.CreateDirectory(startup);
        string link=Path.Combine(startup,"sample.lnk");
        var entry=new StartupEntry{Name="sample.lnk",Command=link,Path=link,Kind="File",Manage=true,Account=DesktopAccount.Require()};
        try {
            try { StartupStore.Disable(entry); throw new Exception("Missing shortcut was accepted"); }
            catch(InvalidOperationException) {}
            Check(Directory.GetFiles(backup).Length==0,"missing shortcut does not create a phantom backup");
            File.WriteAllText(link,"owned shortcut fixture");
            StartupStore.Disable(entry);
            var record=Directory.GetFiles(backup,"*.xml")[0];
            Check(!File.Exists(link)&&File.Exists(Path.ChangeExtension(record,".lnk")),"shortcut moves into the backup folder");
            var saved=StartupStore.Scan(new List<string>()).Single(item=>item.Record==record);
            Check(saved.Batch.Length==32&&saved.SavedUtc.EndsWith("Z"),"shortcut gets session and save time");
            string copy=Path.ChangeExtension(record,".lnk");
            File.Move(copy,copy+".held");
            Check(StartupStore.RecoveryStatus(record)=="shortcut-missing","XML alone cannot authorize shortcut recovery");
            Check(StartupStore.Scan(new List<string>()).Single(i=>i.Record==record).Batch==saved.Batch,
                "missing shortcut remains visible in its original group");
            Check(!StartupStore.Scan(new List<string>()).Single(i=>i.Record==record).Manage,"missing shortcut disables action in inventory");
            File.Move(copy+".held",copy);
            File.Move(record,record+".held");
            Check(StartupStore.RecoveryStatus(record)=="missing","shortcut alone cannot authorize recovery");
            File.Move(record+".held",record);
            var xml=XElement.Load(record);
            var legacy=new XElement(xml);
            legacy.Element("Digest").Remove();
            legacy.Save(record);
            Check(StartupStore.RecoveryStatus(record)=="backup-incomplete","missing digest does not silently turn a new backup into legacy");
            legacy.Attribute("Format").Remove();
            legacy.Save(record);
            var older=StartupStore.Scan(new List<string>()).Single(i=>i.Record==record);
            Check(older.BackupStatus=="startup-legacy"&&older.Manage,"legacy record advertises that no initial digest exists");
            File.WriteAllText(copy,"different");
            Rejected(()=>StartupStore.Restore(older),"legacy shortcut cannot change after review");
            File.WriteAllText(copy,"owned shortcut fixture");
            xml.Save(record);
            File.WriteAllText(link,"conflict");
            Check(StartupStore.RecoveryStatus(record)=="conflict","startup shortcut target already occupied");
            Rejected(()=>StartupStore.Restore(saved),"conflict is checked again by the startup engine");
            Check(File.ReadAllText(link)=="conflict"&&File.Exists(record),"shortcut conflict leaves both intact");
            File.Delete(link);
            File.WriteAllText(copy,"changed");
            Check(StartupStore.RecoveryStatus(record)=="modified","changed shortcut is not ready");
            Rejected(()=>StartupStore.Restore(saved),"final check blocks changed shortcut");
            File.WriteAllText(copy,"owned shortcut fixture");
            Check(StartupStore.RecoveryStatus(record)=="present","shortcut repair passes a recheck");
            saved.Account="";
            try { StartupStore.Restore(saved); throw new Exception("Missing account was accepted"); }
            catch(IOException) {}
            if(File.Exists(link)||!File.Exists(record))throw new Exception("Blocked shortcut restore changed state");
            saved.Account=entry.Account;
            StartupStore.Restore(saved);
            Check(StartupStore.RecoveryStatus(record)=="missing","consumed XML no longer available");
            Check(File.ReadAllText(link)=="owned shortcut fixture"&&!File.Exists(record),"restore returns the original shortcut");
        } finally {
            foreach(string folder in new[]{startup,backup})if(Directory.Exists(folder)) {
                foreach(string file in Directory.GetFiles(folder))File.Delete(file);
                Directory.Delete(folder);
            }
            Directory.Delete(root);
            StartupStore.TestStartup=null;StartupStore.TestFolder=null;
        }
    }

    static void VerifyExclusions()
    {
        string folder=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Rules."+Guid.NewGuid().ToString("N"));
        string parent=Path.Combine(folder,"App"), protectedFile=Path.Combine(parent,"keep.txt");
        Directory.CreateDirectory(parent);
        File.WriteAllText(protectedFile,"owned fixture");
        ScanExclusions.TestFile=Path.Combine(folder,"ScanExclusions.json");
        try {
            Check(!ScanExclusions.Load().BlocksPath(protectedFile),"older installations start with empty exclusion rules");
            ScanExclusions.Change("path",protectedFile,true);
            var rules=ScanExclusions.Load();
            Check(rules.BlocksPath(protectedFile.ToUpperInvariant())&&rules.BlocksPath(parent),
                  "path rule protects the file and prevents moving its parent");
            Check(!rules.BlocksPath(Path.Combine(parent,"keep.txt.old")),"similar sibling name remains available");
            var app=Record(RegistryHive.CurrentUser,RegistryView.Registry64,"Owned fixture");
            app.Location=parent;
            app.Name=Path.GetFileName(folder);
            var rows=Cleanup.Scan(app,new AppEntry[0],true,null,rules);
            Check(rows.Count==1&&!rows[0].CanClean&&!rows[0].Measured&&rows[0].Risk.Contains("排除"),
                  "excluded descendant blocks parent cleanup and size traversal");
            try { ShellRecycle.Move(parent); throw new Exception("A stale result was accepted"); }
            catch(IOException error) { Check(error.Message.Contains("排除规则")&&File.Exists(protectedFile),
                                            "new path rules block stale requests at the recycle boundary"); }
            var key=@"HKLM\SOFTWARE\WOW6432Node\Vendor\Product\Keep [Registry32]";
            ScanExclusions.Change("registry",key,true);
            rules=ScanExclusions.Load();
            Check(rules.BlocksKey(@"HKEY_LOCAL_MACHINE\Software\Vendor\Product") &&
                  rules.BlocksKey(@"HKLM\SOFTWARE\Vendor\Product\Keep\Nested") &&
                  !rules.BlocksKey(@"HKCU\Software\Vendor\Product"),
                  "registry rule protects children and parents in the selected hive across views");
            bool attempted=false;
            try {
                ScanExclusions.ProtectKey(@"HKLM\Software\Vendor\Product", () => attempted=true);
                throw new Exception("Excluded registration was accepted");
            } catch(IOException error) { Check(!attempted&&error.Message.Contains("排除规则"),"stale registry mutations are rejected"); }
            ScanExclusions.Change("path",protectedFile.Replace('\\','/'),false);
            Check(!ScanExclusions.Load().BlocksPath(parent)&&File.Exists(protectedFile),"removing a rule keeps the original file");
            File.WriteAllText(ScanExclusions.TestFile,"{malformed");
            try { ScanExclusions.ProtectPath(protectedFile, () => true); throw new Exception("Unreadable rules were ignored"); }
            catch(IOException error) { Check(error.Message.Contains("无法读取排除规则"),"invalid settings fail closed before mutation"); }
        } finally {
            File.Delete(ScanExclusions.TestFile);
            ScanExclusions.TestFile=null;
            File.Delete(protectedFile);
            Directory.Delete(parent);
            Directory.Delete(folder);
        }
    }

    static void VerifyRuleTransfer()
    {
        string folder = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "ClearSweep.RuleTransfer." + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(folder);
        string source = Path.Combine(folder, "source.json");
        string destination = Path.Combine(folder, "destination.json");
        string exported = Path.Combine(folder, "transfer.json");
        string invalid = Path.Combine(folder, "invalid.json");
        string pathRule = Path.Combine(folder, "保留目录");
        const string sharedKey = @"HKLM\Software\TransferFixture";
        var json = new JavaScriptSerializer();
        Func<object,Dictionary<string,object>> result = value => json.Deserialize<Dictionary<string,object>>(json.Serialize(value));
        try {
            ScanExclusions.TestFile = source;
            ScanExclusions.Change("path", pathRule, true);
            ScanExclusions.Change("registry", sharedKey, true);
            Check((int)result(ScanExclusions.Export(exported))["count"] == 2, "export includes both kinds of rule");
            string profile = File.ReadAllText(exported);
            Check(profile.Contains("ClearSweep.Configuration") && profile.Contains("保留目录"), "export writes a versioned Unicode profile");

            ScanExclusions.TestFile = destination;
            ScanExclusions.Change("registry", @"HKLM\SOFTWARE\WOW6432Node\TransferFixture [Registry32]", true);
            const string existingKey = @"HKCU\Software\KeepLocally";
            ScanExclusions.Change("registry", existingKey, true);
            string before = File.ReadAllText(destination);
            var preview = result(ScanExclusions.Import(exported, false));
            string revision = (string)preview["revision"];
            Check((string)result(ScanExclusions.Import(null, false, null, profile))["revision"] == revision,
                  "combined profile binds the same scan rules to the preview");
            Check((int)preview["skipped"] == 1 && File.ReadAllText(destination) == before,
                  "preview skips the registered alias without changing local rules");

            ScanExclusions.Change("registry", @"HKCU\Software\ConcurrentRule", true);
            try { ScanExclusions.Import(null, true, revision, profile); throw new Exception("Accepted a stale combined preview"); }
            catch (IOException error) { Check(error.Message.Contains("已变化"), "combined import also checks the local revision"); }
            try { ScanExclusions.Import(exported, true, revision); throw new Exception("Accepted a stale preview"); }
            catch (IOException error) { Check(error.Message.Contains("已变化"), "apply rejects a changed local rule set"); }
            revision = (string)result(ScanExclusions.Import(exported, false))["revision"];
            File.WriteAllText(exported, profile.Replace("保留目录", "另一个目录"));
            try { ScanExclusions.Import(exported, true, revision); throw new Exception("Accepted a changed profile"); }
            catch (IOException error) { Check(error.Message.Contains("已变化"), "apply rejects a profile changed after preview"); }
            File.WriteAllText(exported, profile);
            var applied = result(ScanExclusions.Import(null, true, revision, profile));
            Check((int)result(ScanExclusions.Import(exported, true,
                    (string)result(ScanExclusions.Import(exported, false))["revision"]))["added"] == 0,
                  "legacy scan rules can still be applied after a combined import");
            var rules = ScanExclusions.Load();
            Check((int)applied["added"] == 1 && rules.BlocksPath(pathRule) && rules.BlocksKey(existingKey),
                  "apply merges rules and leaves existing protections in place");
            Check((int)result(ScanExclusions.Import(exported, false))["skipped"] == 2,
                  "repeated imports do not create duplicate rules");

            Func<string[],string[],string> subset=(p,k)=>json.Serialize(new {format="ClearSweep.Configuration",version=1,
                scanExclusions=new {paths=p,keys=k}});
            string extra=Path.Combine(folder,"选择导入");
            string chosen=subset(new[]{extra},new string[0]);
            string all=subset(new[]{extra,extra+"-unselected"},new[]{existingKey});
            string partial=(string)result(ScanExclusions.Import(null,false,null,all))["revision"];
            try { ScanExclusions.Import(null,true,partial,all,profile); throw new Exception("Accepted unlisted rules"); }
            catch(IOException){Check(File.ReadAllText(destination).Contains("保留目录"),"refuse selection outside preview");}
            Check((int)result(ScanExclusions.Import(null,true,partial,all,chosen))["added"]==1&&
                  !ScanExclusions.Load().BlocksPath(extra+"-unselected"),"import only the selected addition");
            string undo=(string)result(ScanExclusions.Import(null,false,null,chosen,null,true))["revision"];
            try {ScanExclusions.Import(null,true,undo,chosen,null,true);throw new Exception("Unselected rollback");}
            catch(IOException){Check(ScanExclusions.Load().BlocksPath(extra),"rollback requires explicit selection");}
            try {ScanExclusions.Import(null,true,undo,chosen,profile,true);throw new Exception("Unrelated rollback");}
            catch(IOException){Check(ScanExclusions.Load().BlocksKey(sharedKey),"rollback rejects unrelated key");}
            ScanExclusions.Change("registry",@"HKCU\Software\ConcurrentRule",false);
            try {ScanExclusions.Import(null,true,undo,chosen,chosen,true);throw new Exception("Stale rollback");}
            catch(IOException){Check(ScanExclusions.Load().BlocksPath(extra),"rollback rejected under lock after another edit");}
            undo=(string)result(ScanExclusions.Import(null,false,null,chosen,null,true))["revision"];
            var restored=result(ScanExclusions.Import(null,true,undo,chosen,chosen,true));
            Check((int)restored["removed"]==1&&!ScanExclusions.Load().BlocksPath(extra)&&
                  ScanExclusions.Load().BlocksPath(pathRule)&&ScanExclusions.Load().BlocksKey(existingKey),
                  "withdraw just the verified rule and keep existing local protection");
            try {ScanExclusions.Import(null,true,undo,chosen,chosen,true);throw new Exception("Repeated rollback");}
            catch(IOException){Check(!ScanExclusions.Load().BlocksPath(extra),"reject repeated rollback");}
            before = File.ReadAllText(destination);
            File.WriteAllText(invalid, profile.Replace("\"version\":1", "\"version\":2"));
            try { ScanExclusions.Import(invalid, false); throw new Exception("Accepted an unsupported format"); }
            catch (IOException error) { Check(error.Message.Contains("版本"), "unsupported transfer versions fail before writing"); }
            File.WriteAllText(invalid, profile.Replace("HKEY_LOCAL_MACHINE", "HKEY_CLASSES_ROOT"));
            try { ScanExclusions.Import(invalid, false); throw new Exception("Accepted an unsupported hive"); }
            catch (ArgumentException) { Check(File.ReadAllText(destination) == before, "invalid path or key rules leave local settings intact"); }
            File.WriteAllText(invalid, json.Serialize(new {format="ClearSweep.Configuration",version=1,
                scanExclusions=new {paths=new string[0],keys=Enumerable.Range(1,256).Select(i=>@"HKCU\Software\TransferLimit\"+i).ToArray()}}));
            try { ScanExclusions.Import(invalid, false); throw new Exception("Accepted too many rules"); }
            catch (IOException error) { Check(error.Message.Contains("256") && File.ReadAllText(destination) == before,
                                             "the combined rule limit is enforced during preview"); }
            try { ScanExclusions.Export(destination); throw new Exception("Overwrote live scan rules"); }
            catch (IOException) { Check(File.ReadAllText(destination) == before, "export cannot replace the active rule database"); }
        } finally {
            ScanExclusions.TestFile = null;
            foreach (string file in new[]{source,destination,exported,invalid}) File.Delete(file);
            Directory.Delete(folder);
        }
    }

    static void VerifyDesktopCleanup()
    {
        const string root = @"D:\";
        const string volume = "fixture-volume";
        const string account = "desktop-account";
        var before = new DesktopCleanup.Bin {root=root, readable=true, volume=volume, bytes=900, count=3};
        var after = new DesktopCleanup.Bin {root=root, readable=true, volume=volume, bytes=0, count=0};
        var attempts = new List<string>();
        Func<string,int> empty = drive => { attempts.Add(drive); return 0; };
        Func<string,DesktopCleanup.Bin> query = drive => attempts.Count == 0 ? before : after;
        try {
            DesktopCleanup.EmptyVerifiedBin("other-account", account, root, volume, 3, 900, query, empty);
            throw new Exception("Cleared another account");
        } catch(IOException) { Check(attempts.Count==0, "a changed Windows account blocks clearing the bin"); }
        try {
            DesktopCleanup.EmptyVerifiedBin(account, account, "", volume, 3, 900, query, empty);
            throw new Exception("Cleared an unspecified drive");
        } catch(ArgumentException) { Check(attempts.Count==0, "an empty drive cannot mean all recycle bins"); }
        try {
            DesktopCleanup.EmptyVerifiedBin(account, account, root, "other-volume", 3, 900, query, empty);
            throw new Exception("Cleared a replaced drive");
        } catch(IOException) { Check(attempts.Count==0, "a changed volume blocks clearing the bin"); }
        try {
            DesktopCleanup.EmptyVerifiedBin(account, account, root, volume, 2, 900, query, empty);
            throw new Exception("Cleared changed contents");
        } catch(IOException) { Check(attempts.Count==0, "a changed item count blocks clearing the bin"); }
        try {
            DesktopCleanup.EmptyVerifiedBin(account, account, root, volume, 3, 899, query, empty);
            throw new Exception("Cleared against a changed size");
        } catch(IOException) { Check(attempts.Count==0, "a changed total size blocks clearing the bin"); }
        var json = new JavaScriptSerializer();
        var result = DesktopCleanup.EmptyVerifiedBin(account, account, root, volume, 3, 900, query, empty);
        Check(attempts.SequenceEqual(new[]{root}) && json.Serialize(result).Contains("已清空")
              && json.Serialize(result).Contains("\"verifiedEmpty\":true"),
              "only the confirmed drive is cleared and the post-check verifies an empty bin");
        result = DesktopCleanup.EmptyVerifiedBin(account, account, root, volume, 3, 900, drive=>before, drive=>unchecked((int)0x80070005));
        Check(json.Serialize(result).Contains("0x80070005") && json.Serialize(result).Contains("\"verifiedEmpty\":false"),
              "a Shell failure reports the actual result");
        result = DesktopCleanup.EmptyVerifiedBin(account, account, root, volume, 3, 900, drive=>before, drive=>0);
        Check(json.Serialize(result).Contains("仍报告") && json.Serialize(result).Contains("\"verifiedEmpty\":false"),
              "remaining items are reported after the Shell completes");

        int clears = 0;
        Func<bool> clear = () => { clears++; return true; };
        try {
            DesktopCleanup.ClearVerifiedClipboard(10, () => 11, () => 1, clear);
            throw new Exception("Cleared a different clipboard entry");
        } catch(IOException) { Check(clears==0, "clipboard changes invalidate the confirmation"); }
        Check(!DesktopCleanup.ClearVerifiedClipboard(10, () => 10, () => 0, clear) && clears==0,
              "an empty clipboard needs no mutation");
        Check(DesktopCleanup.ClearVerifiedClipboard(10, () => 10, () => 1, clear) && clears==1,
              "the current clipboard is cleared after confirming its sequence");
    }

    static void VerifyRecycleCallback()
    {
        int checkedAtShell = 0;
        var sink = new RecycleSink {BeforeRecycle=() => { checkedAtShell++; }};
        Check(sink.PreDeleteItem(0,null)<0 && checkedAtShell==0, "the Shell callback denies permanent deletion");
        Check(sink.PreDeleteItem(0x80,null)==0 && checkedAtShell==1, "the reviewed candidate is checked at the Shell boundary");
        sink.BeforeRecycle=() => { throw new IOException("the directory is no longer empty"); };
        Check(sink.PreDeleteItem(0x80,null)<0 && sink.ValidationError is IOException,
              "a changed candidate aborts the Shell callback and keeps the validation error");
    }
}
