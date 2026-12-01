using System;
using System.IO;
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
    static void Main()
    {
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
}
