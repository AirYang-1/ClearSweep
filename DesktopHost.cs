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
        [DllImport("kernel32.dll")] static extern IntPtr GetStdHandle(int kind);
        [DllImport("kernel32.dll")] static extern uint GetFileType(IntPtr handle);
        [DllImport("kernel32.dll")] static extern bool GetConsoleMode(IntPtr handle,out uint mode);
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
        // The build embeds inventory_cli.USAGE verbatim. Help needs neither
        // desktop inventory nor a temporary copy of the Python/Qt runtime.
        static int PrintUsage() {
            IntPtr handle=GetStdHandle(-11);
            uint mode;
            if(handle==IntPtr.Zero||handle==new IntPtr(-1))return 4;
            var kind=GetFileType(handle);
            if(kind!=1&&kind!=3&&!GetConsoleMode(handle,out mode))return 4;
            try {
                using(var input=Assembly.GetExecutingAssembly().GetManifestResourceStream("ClearSweep.Usage"))
                using(var output=Console.OpenStandardOutput()) {
                    if(input==null||input.Length<1||input.Length>16384)return 4;
                    input.CopyTo(output);
                    output.Flush();
                }
                return 0;
            } catch(IOException) {return 4;}
        }
        static int Error(string[] args,string message) {
            if(Cli(args))Console.Error.WriteLine(message);
            else MessageBoxW(IntPtr.Zero,message,"ClearSweep",0x10);
            return 5;
        }
        // A fresh private directory prevents a second instance from replacing
        // a running payload. Never reuse a pre-existing file or clean recursively.
        static int RunDesktop(string[] args,long began) {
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
                    // Timing only. Both clocks use the Windows performance counter.
                    start.EnvironmentVariables.Remove("CLEARSWEEP_START_TICKS");
                    if(Stopwatch.IsHighResolution)
                        start.EnvironmentVariables["CLEARSWEEP_START_TICKS"]=String.Format(
                            System.Globalization.CultureInfo.InvariantCulture,"{0}:{1}",began,Stopwatch.Frequency);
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
            long began=Stopwatch.GetTimestamp();
            SetDllDirectoryW("");
            bool worker=args.Length>0&&args[0]=="--system-action";
            try {
                if(worker)return MachineActions.Serve(args);
                if(Cli(args))AttachConsole(-1);
                if(Elevated())return Error(args,MachineActions.NormalLaunchMessage());
                if((args.Length==1&&(args[0]=="--help"||args[0]=="-h"))||
                   (args.Length==2&&args[0]=="--list"&&args[1]=="--help"))return PrintUsage();
                return RunDesktop(args,began);
            } catch(Exception error) {
                if(worker)return 10;
                return Error(args,"ClearSweep · "+error.Message);
            }
        }
    }
}
