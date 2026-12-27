using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Xml.Linq;

namespace ClearSweep
{
    internal static partial class StartupOrigins
    {
        // Extra evidence is kept separate from the writable startup entry contract.
        internal sealed class Detail : Row
        {
            public string code="",runtime="unknown";
            public bool complete;
            public string[] requires=new string[0],groups=new string[0],requiredBy=new string[0],
                triggers=new string[0],conditions=new string[0];
        }

        static string ServiceState(string state)
        {
            switch((state??"").ToLowerInvariant()) {
                case "running":return "running";
                case "stopped":return "stopped";
                case "paused":return "paused";
                case "start pending":case "stop pending":case "pause pending":case "continue pending":return "pending";
                default:return "unknown";
            }
        }

        static string TriggerName(string type)
        {
            switch(type) {
                case "BootTrigger":return "boot";
                case "LogonTrigger":return "logon";
                case "TimeTrigger":return "time";
                case "CalendarTrigger":return "calendar";
                case "RegistrationTrigger":return "registration";
                case "IdleTrigger":return "idle";
                case "SessionStateChangeTrigger":return "session";
                case "EventTrigger":return "event";
                case "WnfStateChangeTrigger":return "wnf";
                default:return "other";
            }
        }

        static Detail TaskDetail(string path,XNamespace ns,XElement triggers,XElement settings,int runtime)
        {
            var states=new[]{"unknown","disabled","queued","ready","running"};
            var row=new Detail{code=path,complete=true,runtime=runtime>=0&&runtime<states.Length?states[runtime]:"unknown"};
            if(triggers!=null) {
                if(triggers.Elements().Skip(48).Any())throw new InvalidDataException();
                row.triggers=triggers.Elements().Select(t=>TriggerName(t.Name.LocalName)+
                    (Enabled(t.Element(ns+"Enabled"))?"":":off")).ToArray();
            }
            // These are configured prerequisites. They do not indicate current network, power or idle state.
            var conditions=new List<string>();
            if(settings==null||Enabled(settings.Element(ns+"DisallowStartIfOnBatteries")))conditions.Add("ac");
            foreach(var key in new[]{"RunOnlyIfIdle","RunOnlyIfNetworkAvailable"}) {
                var flag=settings==null?null:settings.Element(ns+key);
                if(flag!=null&&Enabled(flag))conditions.Add(key=="RunOnlyIfIdle"?"idle":"network");
            }
            row.conditions=conditions.ToArray();
            return row;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct ServiceConfig
        {
            internal uint type,start,error;
            internal IntPtr binary,loadGroup;
            internal uint tag;
            internal IntPtr dependencies,account,name;
        }
        [DllImport("advapi32.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
        static extern IntPtr OpenSCManagerW(string machine,string database,uint access);
        [DllImport("advapi32.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
        static extern IntPtr OpenServiceW(IntPtr manager,string name,uint access);
        [DllImport("advapi32.dll",ExactSpelling=true)]
        static extern bool QueryServiceConfigW(IntPtr service,IntPtr config,int size,out int needed);
        [DllImport("advapi32.dll")]
        static extern bool CloseServiceHandle(IntPtr handle);

        internal static string[] ReadMultiString(IntPtr buffer,int bytes,IntPtr pointer)
        {
            if(pointer==IntPtr.Zero)return new string[0];
            long offset=pointer.ToInt64()-buffer.ToInt64();
            if(offset<0||offset>=bytes||(offset&1)!=0)throw new InvalidDataException();
            var names=new List<string>();
            int start=(int)offset;
            for(int pos=start;pos<=bytes-2;pos+=2) {
                if(Marshal.ReadInt16(buffer,pos)!=0)continue;
                if(pos==start)return names.ToArray();
                names.Add(Marshal.PtrToStringUni(IntPtr.Add(buffer,start),(pos-start)/2));
                start=pos+2;
            }
            throw new InvalidDataException();
        }

        static string[] QueryDependencies(IntPtr manager,string name)
        {
            const int bytes=8192; // Maximum documented QueryServiceConfig result.
            if(manager==IntPtr.Zero)return null;
            var service=OpenServiceW(manager,name,1); // SERVICE_QUERY_CONFIG only
            if(service==IntPtr.Zero)return null;
            IntPtr buffer=IntPtr.Zero;
            try {
                int needed;
                buffer=Marshal.AllocHGlobal(bytes);
                if(!QueryServiceConfigW(service,buffer,bytes,out needed))return null;
                var config=(ServiceConfig)Marshal.PtrToStructure(buffer,typeof(ServiceConfig));
                return ReadMultiString(buffer,bytes,config.dependencies);
            } finally {
                if(buffer!=IntPtr.Zero)Marshal.FreeHGlobal(buffer);
                CloseServiceHandle(service);
            }
        }

        internal static void AssignDependencies(Detail row,string[] names)
        {
            if(names==null)return;
            row.requires=names.Where(n=>!n.StartsWith("+",StringComparison.Ordinal)).Distinct(Paths).OrderBy(n=>n,Paths).ToArray();
            row.groups=names.Where(n=>n.StartsWith("+",StringComparison.Ordinal)).Select(n=>n.Substring(1))
                .Distinct(Paths).OrderBy(n=>n,Paths).ToArray();
            row.complete=true;
        }

        internal static void ReverseDependencies(IEnumerable<Detail> rows)
        {
            var byName=rows.SelectMany(r=>r.requires.Select(name=>new {name,source=r.code})).ToLookup(p=>p.name,p=>p.source,Paths);
            foreach(var row in rows)row.requiredBy=byName[row.code].Distinct(Paths).OrderBy(n=>n,Paths).ToArray();
        }

        static void Dependencies(List<Detail> rows,ScanControl scan,HashSet<string> gaps)
        {
            IntPtr manager=OpenSCManagerW(null,null,1); // local SC_MANAGER_CONNECT
            try {
                foreach(var row in rows) {
                    if(scan!=null&&!scan.Step()){gaps.Add("dependency");break;}
                    try {AssignDependencies(row,QueryDependencies(manager,row.code));}
                    catch(InvalidDataException){row.complete=false;}
                    if(!row.complete)gaps.Add("dependency");
                }
            } finally {
                if(manager!=IntPtr.Zero)CloseServiceHandle(manager);
            }
            ReverseDependencies(rows);
        }
    }
}
