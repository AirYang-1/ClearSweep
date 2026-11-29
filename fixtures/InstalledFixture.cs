// Self-contained test software. All operations are restricted to its own GUID directory/key.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;
using Microsoft.Win32;

class InstalledFixture
{
    static string Root(string path) {
        path=Path.GetFullPath(path).TrimEnd(Path.DirectorySeparatorChar);
        string leaf=Path.GetFileName(path);Guid id;
        if(!leaf.StartsWith("ClearSweep-E2E-")||!Guid.TryParseExact(leaf.Substring(15),"N",out id)||File.ReadAllText(Path.Combine(path,"fixture-owner.txt"))!=id.ToString("N"))throw new InvalidOperationException("Not an owned fixture directory");
        if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)throw new InvalidOperationException("Fixture cannot be a link");
        return path;
    }
    static string Quote(string path){return "\""+path.Replace("\"","")+"\"";}
    static int Main(string[] args) {
        try {
            if(args.Length<2)return 2;
            string root=Root(args[1]),id=Path.GetFileName(root).Substring(15);
            if(args[0]=="--uninstall") {
                Process.Start(new ProcessStartInfo(Path.Combine(root,"helper.exe"),"--complete "+Quote(root)+" "+Process.GetCurrentProcess().Id){UseShellExecute=false,CreateNoWindow=true});return 0;
            }
            if(args[0]=="--complete") {
                try {using(var parent=Process.GetProcessById(Int32.Parse(args[2])))parent.WaitForExit(10000);}catch(ArgumentException){}
                string key=@"Software\Microsoft\Windows\CurrentVersion\Uninstall\ClearSweep.E2E."+id;
                using(var record=Registry.CurrentUser.OpenSubKey(key))if(record==null||(string)record.GetValue("ClearSweepFixture")!=id)throw new InvalidOperationException("Fixture registration changed");
                File.Delete(Path.Combine(root,"installed","uninstall.exe"));Registry.CurrentUser.DeleteSubKeyTree(key);
                File.WriteAllText(Path.Combine(root,"uninstalled.receipt"),id);return 0;
            }
            if(args[0]=="--restore") {
                string original=Path.Combine(root,"installed");
                if(Directory.Exists(original))throw new InvalidOperationException("Restore target already exists");
                dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("Shell.Application"));
                dynamic bin=shell.NameSpace(10);
                foreach(dynamic item in bin.Items()) {
                    string from=Convert.ToString(item.ExtendedProperty("System.Recycle.DeletedFrom"));
                    if(String.Equals(from,root,StringComparison.OrdinalIgnoreCase)&&Convert.ToString(item.Name)=="installed") {
                        if(File.ReadAllText(Path.Combine(Convert.ToString(item.Path),"fixture-data.txt"))!=id)throw new InvalidOperationException("Recycled fixture content mismatch");
                        item.InvokeVerb("undelete");
                        for(int n=0;n<100&&!Directory.Exists(original);n++)Thread.Sleep(50);
                        if(!Directory.Exists(original)||File.ReadAllText(Path.Combine(original,"fixture-data.txt"))!=id)throw new IOException("Fixture restore did not complete");
                        return 0;
                    }
                }
                throw new IOException("Owned fixture was not found in Recycle Bin");
            }
            return 2;
        }catch(Exception e){Console.Error.WriteLine(e);return 1;}
    }
}
