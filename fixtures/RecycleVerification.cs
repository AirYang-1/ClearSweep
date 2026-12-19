using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Text;
using ClearSweep;

class RecycleVerification
{
    static List<string> checks=new List<string>();
    static void Check(bool value,string label){if(!value)throw new Exception("FAIL: "+label);checks.Add("PASS: "+label);}
    [STAThread]static int Main(string[] args)
    {
        var root=Path.GetFullPath(args[0]);Directory.CreateDirectory(root);
        try {
            string path=Path.Combine(root,"ClearSweep 回收测试-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(Path.Combine(path,"中文子目录"));
            File.WriteAllText(Path.Combine(path,"中文子目录","验证.txt"),"ClearSweep temporary fixture",Encoding.UTF8);
            var fake=new AppEntry{Name="ClearSweep fixture",Location=path,Command="\""+Path.Combine(path,"missing.exe")+"\"",Hive=Microsoft.Win32.RegistryHive.CurrentUser,View=Microsoft.Win32.RegistryView.Registry64,Key="Software\\ClearSweepFixture\\Missing"};
            var removed=new AppEntry[0];
            var candidates=Cleanup.Scan(fake,removed);
            Check(candidates.Count==1&&candidates[0].CanClean,"fixture candidate is eligible");
            Cleanup.Recycle(fake,removed,candidates);
            Check(Directory.Exists(path),"unselected directory remains");
            Check(new RecycleSink().PreDeleteItem(0,null)<0,"permanent-delete callback rejected");
            candidates[0].Selected=true;
            Cleanup.Recycle(fake,removed,candidates);
            Check(!Directory.Exists(path),"selected directory is removed from original location");
            // Verify actual Recycle Bin destination and preserved bytes with a second own fixture.
            string direct=Path.Combine(root,"ClearSweep 回收凭据-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(direct);File.WriteAllText(Path.Combine(direct,"proof.txt"),"reversible fixture");
            string recycled=ShellRecycle.Move(direct);
            Check(!String.IsNullOrEmpty(recycled)&&Directory.Exists(recycled),"Shell supplies a real Recycle Bin destination");
            Check(File.ReadAllText(Path.Combine(recycled,"proof.txt"))=="reversible fixture","recycled bytes remain recoverable");
            checks.Add("RECYCLED: "+recycled);
            string locked=Path.Combine(root,"ClearSweep 锁定测试-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(locked);
            using(var handle=new FileStream(Path.Combine(locked,"locked.txt"),FileMode.Create,FileAccess.ReadWrite,FileShare.None)) {
                bool failed=false;try {ShellRecycle.Move(locked);}catch(IOException e){failed=true;checks.Add("EXPECTED ERROR: "+e.Message);}
                Check(failed&&Directory.Exists(locked)&&File.Exists(Path.Combine(locked,"locked.txt")),"locked fixture fails without permanent deletion");
            }
            File.WriteAllLines(Path.Combine(root,"results.txt"),checks,new UTF8Encoding(true));Console.WriteLine(String.Join("\n",checks));return 0;
        }catch(Exception e){Console.Error.WriteLine(e);return 1;}
    }
}
