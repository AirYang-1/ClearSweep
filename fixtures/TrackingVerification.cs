#if INVENTORY_FIXTURE
using System;
using System.IO;
using System.Collections.Generic;
using System.Security.Principal;
using System.Web.Script.Serialization;
using Microsoft.Win32;
using System.Runtime.InteropServices;

namespace ClearSweep
{
    internal static partial class Bridge
    {
        static List<AppEntry> TestInventory;
        static string S(Dictionary<string,object> d,string name) {return d.ContainsKey(name)?Util.Text(d[name]):"";}
        static string CurrentAccount() {using(var user=WindowsIdentity.GetCurrent())return user.User.Value;}
        static object Pack(AppEntry app,bool icons) {return app;}

        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
        static extern bool CreateHardLink(string path,string original,IntPtr security);

        static void Refused(Action test,string label)
        {
            try { test(); }
            catch(IOException){Console.WriteLine("PASS refused: "+label);return;}
            catch(InvalidOperationException){Console.WriteLine("PASS refused: "+label);return;}
            throw new Exception("did not refuse "+label);
        }

        internal static void VerifyTracking(bool recycle)
        {
            var json = new JavaScriptSerializer();
            string id = Guid.NewGuid().ToString("N");
            string sandbox = Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"Tracked."+id);
            string root = Path.Combine(sandbox,"Example");
            Directory.CreateDirectory(root);
            string file = Path.Combine(root,"ClearSweep-test-"+id+".txt"), extra=Path.Combine(root,"another.txt");
            Maintenance.TestHistoryFile = Path.Combine(sandbox,"history.json");
            ScanExclusions.TestFile = Path.Combine(sandbox,"rules.json");
            try {
                File.WriteAllText(file,"first");
                File.WriteAllText(extra,"other");
                var owner = new AppEntry {Name="Example",Publisher="Fixture",Version="1",Location=root,
                    Command="\""+Path.Combine(root,"gone.exe")+"\"",Key=Inventory.UninstallKey+"\\"+id,
                    Hive=RegistryHive.CurrentUser,View=RegistryView.Registry64,Category="apps",RegistryRevision="42"};
                var history = new Maintenance.Record {Id=owner.Id,Name=owner.Name,Version=owner.Version,
                    Publisher=owner.Publisher,Location=root,Command=owner.Command,Hive=owner.Hive,View=owner.View,
                    Key=owner.Key,Seen=DateTime.UtcNow.Ticks};
                File.WriteAllText(Maintenance.TestHistoryFile,json.Serialize(new[]{history}));
                TestInventory = new List<AppEntry>{owner};
                var fields = new Dictionary<string,object> {{"name",owner.Name},{"publisher",owner.Publisher},
                    {"location",root},{"view","Registry64"},{"source",owner.NativeKey},{"version","1"},
                    {"revision","42"},{"session",id}};
                var input = new Dictionary<string,object>{{"tracking",fields},{"paths",new[]{file,extra}}};
                var proof = json.Deserialize<Dictionary<string,object>>(json.Serialize(TrackingProof(input)));
                var stamps = (System.Collections.ArrayList)proof["stamps"];
                if(((string)stamps[0]).Length!=64 || ((string)stamps[1]).Length!=64)throw new Exception("missing stamps");
                Console.WriteLine("PASS identity stamps");
                input["rootId"]=proof["rootId"];
                input["path"]=file;
                input["stamp"]=stamps[0];
                Refused(()=>VerifyTrackedFile(input),"still installed");
                fields["revision"]="99";
                Refused(()=>TrackingProof(input),"registration revision change");
                fields["revision"]="42";
                TestInventory.Add(new AppEntry{Location=root,Command="",Key="other",Hive=owner.Hive,View=owner.View});
                Refused(()=>TrackingProof(input),"shared install path");
                TestInventory.Clear();
                VerifyTrackedFile(input);
                Console.WriteLine("PASS independent verification of one file after removal");
                if(recycle) {
                    string destination = null;
                    Exception failure = null;
                    var worker = new System.Threading.Thread(()=> {
                        try {
                            RecycleTrackedFile(input,(source,moved)=> {
                                if(!String.Equals(file,source,StringComparison.Ordinal))
                                    throw new Exception("unexpected source");
                                destination=moved;
                            });
                        } catch (Exception e) { failure=e; }
                    });
                    worker.SetApartmentState(System.Threading.ApartmentState.STA);
                    worker.Start();
                    worker.Join();
                    if(failure!=null)throw failure;
                    if(File.Exists(file) || String.IsNullOrEmpty(destination) || File.ReadAllText(destination)!="first" ||
                            File.ReadAllText(extra)!="other")throw new Exception("receipt or contents incorrect");
                    File.Copy(destination,file,false);
                    if(File.ReadAllText(file)!="first")throw new Exception("restored copy incorrect");
                    Console.WriteLine("PASS one generated file recycled, receipt read back, copy restored, sibling unchanged");
                    return;
                }
                input["path"]=extra;
                Refused(()=>VerifyTrackedFile(input),"another file");
                input["path"]=file;
                fields["session"]=Guid.NewGuid().ToString("N");
                Refused(()=>VerifyTrackedFile(input),"copied to a different session");
                fields["session"]=id;
                var stamp = File.GetLastWriteTimeUtc(file);
                System.Threading.Thread.Sleep(30);
                File.WriteAllText(file,"later");
                File.SetLastWriteTimeUtc(file,stamp);
                Refused(()=>VerifyTrackedFile(input),"same length and restored modified time");
                input["path"]=extra;
                input["stamp"]=stamps[1];
                VerifyTrackedFile(input);
                if(!CreateHardLink(Path.Combine(root,"shared.txt"),extra,IntPtr.Zero))throw new IOException("fixture link");
                Refused(()=>VerifyTrackedFile(input),"hard link");
                File.Delete(Maintenance.TestHistoryFile);
                Refused(()=>VerifyTrackedFile(input),"no independent history");
                if(File.ReadAllText(file)!="later" || File.ReadAllText(extra)!="other")throw new Exception("verification wrote files");
                Console.WriteLine("PASS isolated checks left both samples untouched");
            } finally {
                TestInventory=null;
                Maintenance.TestHistoryFile=null;
                ScanExclusions.TestFile=null;
                Directory.Delete(sandbox,true);
            }
        }
    }
}
#endif
