using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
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
        VerifyShortcutBackup();
        VerifyExclusions();
        VerifyRuleTransfer();
        VerifyRecycleCallback();
        VerifyDesktopCleanup();
    }

    static void VerifyShortcutBackup()
    {
        string root=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"ClearSweep.Shortcut."+Guid.NewGuid().ToString("N"));
        string startup=Path.Combine(root,"startup"), backup=Path.Combine(root,"backup");
        StartupStore.TestStartup=startup;StartupStore.TestFolder=backup;
        Directory.CreateDirectory(startup);
        string link=Path.Combine(startup,"sample.lnk");
        var entry=new StartupEntry{Name="sample.lnk",Command=link,Path=link,Kind="File",Manage=true};
        try {
            try { StartupStore.Disable(entry); throw new Exception("Missing shortcut was accepted"); }
            catch(InvalidOperationException) {}
            Check(Directory.GetFiles(backup).Length==0,"missing shortcut does not create a phantom backup");
            File.WriteAllText(link,"owned shortcut fixture");
            StartupStore.Disable(entry);
            var record=Directory.GetFiles(backup,"*.xml")[0];
            Check(!File.Exists(link)&&File.Exists(Path.ChangeExtension(record,".lnk")),"shortcut moves into the backup folder");
            StartupStore.Restore(new StartupEntry{Disabled=true,Record=record});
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
        Check(attempts.SequenceEqual(new[]{root}) && json.Serialize(result).Contains("已清空"),
              "only the confirmed drive is cleared and the post-check verifies an empty bin");
        result = DesktopCleanup.EmptyVerifiedBin(account, account, root, volume, 3, 900, drive=>before, drive=>unchecked((int)0x80070005));
        Check(json.Serialize(result).Contains("0x80070005"), "a Shell failure reports the actual result");
        result = DesktopCleanup.EmptyVerifiedBin(account, account, root, volume, 3, 900, drive=>before, drive=>0);
        Check(json.Serialize(result).Contains("仍报告"), "remaining items are reported after the Shell completes");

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
