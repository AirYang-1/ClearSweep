using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;
internal static class FakeUninstaller {
    static int Main(string[] args) {
        if(args.Length>0 && args[0]=="--cancel")return 1602;
        if(args.Length>0 && args[0]=="--fail")return 1603;
        if(args.Length>0 && args[0]=="--restart")return 3010;
        if(args.Length==2 && args[0]=="--cwd") {
            File.WriteAllText(args[1],Environment.CurrentDirectory);return 0;
        }
        if(args.Length>1 && args[0]=="--child") {
            Thread.Sleep(1000);
            File.WriteAllText(args[1],"mock uninstall child completed");
            return 0;
        }
        if(args.Length!=1)return 2;
        Process.Start(new ProcessStartInfo(Assembly.GetExecutingAssembly().Location,"--child \""+args[0]+"\""){UseShellExecute=false,CreateNoWindow=true});
        return 0;
    }
}

