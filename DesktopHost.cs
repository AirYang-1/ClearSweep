using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;

namespace ClearSweep
{
    // Only this outer executable has a UAC entry point. The Qt bundle and its
    // unpacked components are never used to service an elevated request.
    internal static class DesktopHost
    {
        [DllImport("kernel32.dll")] static extern bool AttachConsole(int pid);
        [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int MessageBoxW(IntPtr owner,string message,string title,uint flags);
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode)] static extern bool SetDllDirectoryW(string path);

        internal static string Quote(string text) {
            var output=new StringBuilder("\"");
            int slashes=0;
            foreach(char c in text) {
                if(c=='\\'){++slashes;continue;}
                if(c=='"')output.Append('\\',slashes+1);
                output.Append('\\',slashes).Append(c);
                slashes=0;
            }
            return output.Append('\\',slashes*2).Append('"').ToString();
        }
        internal static bool Elevated() {
            using(var user=WindowsIdentity.GetCurrent())
                return new WindowsPrincipal(user).IsInRole(WindowsBuiltInRole.Administrator);
        }
        static bool Cli(string[] args) {
            return args.Length!=0&&new[]{"--list","--help","-h","--output","--category","--search","--sort"}.Contains(args[0]);
        }
        static int Error(string[] args,string message) {
            if(Cli(args))Console.Error.WriteLine(message);
            else MessageBoxW(IntPtr.Zero,message,"ClearSweep",0x10);
            return 5;
        }
        // A fresh private directory prevents a second instance from replacing
        // a running payload. Never reuse a pre-existing file or clean recursively.
        static int RunDesktop(string[] args) {
            var program=Assembly.GetExecutingAssembly();
            string parent=Path.GetFullPath(Path.GetTempPath());
            if(!Path.IsPathRooted(parent)||parent.StartsWith(@"\\")||
               new DriveInfo(Path.GetPathRoot(parent)).DriveType!=DriveType.Fixed)
                throw new IOException("A local temporary directory is required.");
            string folder=Path.Combine(parent,"ClearSweep-"+Guid.NewGuid().ToString("N"));
            string path=Path.Combine(folder,"ClearSweep.exe");
            var access=new DirectorySecurity();
            access.SetAccessRuleProtection(true,false);
            using(var user=WindowsIdentity.GetCurrent())
                access.AddAccessRule(new FileSystemAccessRule(user.User,FileSystemRights.FullControl,
                    InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit,PropagationFlags.None,AccessControlType.Allow));
            if(Directory.Exists(folder))throw new IOException();
            Directory.CreateDirectory(folder,access);
            bool created=false;
            try {
                using(var input=program.GetManifestResourceStream("ClearSweep.UI"))
                using(var output=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None,131072)) {
                    created=true;
                    if(input==null||input.Length==0)throw new IOException();
                    input.CopyTo(output,131072);
                }
                using(var keep=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read)) {
                    var start=new ProcessStartInfo(path,String.Join(" ",args.Select(Quote))) {
                        UseShellExecute=false,WorkingDirectory=Environment.CurrentDirectory
                    };
                    start.EnvironmentVariables["CLEARSWEEP_HOST"]=program.Location;
                    start.EnvironmentVariables["PYINSTALLER_RESET_ENVIRONMENT"]="1";
                    using(var child=Process.Start(start)) {
                        if(child==null)throw new IOException();
                        child.WaitForExit();
                        return child.ExitCode;
                    }
                }
            } finally {
                try {
                    if((File.GetAttributes(folder)&FileAttributes.ReparsePoint)==0) {
                        if(created)File.Delete(path);
                        Directory.Delete(folder,false);
                    }
                }catch(IOException){}catch(UnauthorizedAccessException){}
            }
        }

        [STAThread] static int Main(string[] args) {
            SetDllDirectoryW("");
            bool worker=args.Length>0&&args[0]=="--system-action";
            try {
                if(worker)return MachineActions.Serve(args);
                if(Cli(args))AttachConsole(-1);
                if(Elevated())return Error(args,MachineActions.NormalLaunchMessage());
                return RunDesktop(args);
            } catch(Exception error) {
                if(worker)return 10;
                return Error(args,"ClearSweep · "+error.Message);
            }
        }
    }
}
