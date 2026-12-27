using System;
using System.Collections.Generic;
using System.Management;
using System.Runtime.InteropServices;

namespace ClearSweep
{
    // Nothing from a provider is copied as free text. In particular, no names,
    // serial numbers, model strings, volume labels, drive letters or PNP IDs.
    internal static class SystemSnapshot
    {
        static List<object> Query(string scope, string fields, Func<ManagementBaseObject,object> project)
        {
            try {
                var rows = new List<object>();
                using (var query = new ManagementObjectSearcher(scope, "SELECT " + fields)) {
                    query.Options.Timeout = TimeSpan.FromSeconds(3);
                    query.Options.Rewindable = false;
                    using (var result = query.Get()) {
                        foreach (ManagementBaseObject row in result) using (row) {
                            if (rows.Count == 128) return null;
                            object item = project(row);
                            if (item == null) return null;
                            rows.Add(item);
                        }
                    }
                }
                return rows;
            } catch (ManagementException) { return null; }
              catch (COMException) { return null; }
              catch (UnauthorizedAccessException) { return null; }
              catch (InvalidOperationException) { return null; }
              catch (TimeoutException) { return null; }
              catch (InvalidCastException) { return null; }
              catch (FormatException) { return null; }
              catch (OverflowException) { return null; }
        }

        static string Vendor(object value)
        {
            string name = Convert.ToString(value).ToUpperInvariant();
            if (name.Contains("INTEL")) return "Intel";
            if (name.Contains("AMD") || name.Contains("ADVANCED MICRO DEVICES")) return "AMD";
            if (name.Contains("NVIDIA")) return "NVIDIA";
            if (name.Contains("QUALCOMM")) return "Qualcomm";
            if (name.Contains("MICROSOFT")) return "Microsoft";
            return "other";
        }

        const string Cim = @"root\cimv2";
        public static object Hardware()
        {
            var processors = Query(Cim, "Manufacturer,NumberOfCores,NumberOfLogicalProcessors FROM Win32_Processor", row=>{
                int cores = Convert.ToInt32(row["NumberOfCores"]), threads = Convert.ToInt32(row["NumberOfLogicalProcessors"]);
                if (cores <= 0 || threads <= 0) return null;
                return new { vendor=Vendor(row["Manufacturer"]), cores, threads };
            });
            var memory = Query(Cim, "TotalPhysicalMemory FROM Win32_ComputerSystem", row=>{
                long size = Convert.ToInt64(row["TotalPhysicalMemory"]);
                if (size <= 0) return null;
                return new { size };
            });
            var graphics = Query(Cim, "AdapterCompatibility FROM Win32_VideoController",
                row=>new { vendor=Vendor(row["AdapterCompatibility"]) });
            return new { processors, memory, graphics };
        }

        public static object Storage()
        {
            var volumes = Query(Cim, "Size,FreeSpace FROM Win32_LogicalDisk WHERE DriveType=3", row=>{
                long size = Convert.ToInt64(row["Size"]), free = Convert.ToInt64(row["FreeSpace"]);
                // Locked volumes can lack a size. Do not report them as empty disks.
                if (row["FreeSpace"] == null || size <= 0 || free < 0 || free > size)
                    return new { size=(long?)null, free=(long?)null };
                return new { size=(long?)size, free=(long?)free };
            });
            var disks = Query(@"root\Microsoft\Windows\Storage","MediaType,BusType,Size FROM MSFT_PhysicalDisk", row=>{
                int type = Convert.ToInt32(row["MediaType"]), bus = Convert.ToInt32(row["BusType"]);
                long size = Convert.ToInt64(row["Size"]);
                if (size <= 0) return null;
                return new { media=type==3?"HDD":type==4?"SSD":type==5?"SCM":"other",
                             bus=bus==17?"NVMe":bus==11?"SATA":bus==7?"USB":bus==8?"RAID":"other", size };
            });
            return new { volumes, disks };
        }
    }
}
